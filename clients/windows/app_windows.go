package main

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unsafe"
)

// All HWND mutations run on the message loop. A worker owns a copy of the
// immutable account snapshot until the corresponding completion is dequeued.
func run(message string, work func(*client) error) {
	if ui.busy {
		return
	}
	model, hwnd, dir := ui.model, ui.hwnd, ui.dir
	if ui.cancelPoll != nil {
		// Wait only for cancellation of the in-flight read. Never launch a
		// second tunnel mutation or silently change the requested province.
		if message != "" && ui.queued == nil {
			ui.cancelPoll()
			ui.queued = func() {
				if model.api.token == ui.model.api.token && (ui.closing || model.selected == ui.model.selected) {
					run(message, work)
				} else {
					ui.closing = false
				}
			}
		}
		return
	}
	if message == "" {
		model.api.poll, ui.cancelPoll = context.WithCancel(context.Background())
	} else {
		ui.busy = true
		ui.work = message
		ui.warning = ""
		refreshUI()
	}
	go func() {
		old := model.api.token
		err := work(&model)
		if errors.Is(err, errExpired) {
			var stopErr error
			if model.active() {
				stopErr = model.vpn.stop()
			}
			model.clear()
			if stopErr != nil {
				err = errClose
			}
		}
		if old != model.api.token {
			if save := remember(dir, model.api.token); save != nil && err == nil {
				err = errors.New("Windows 未能更新本机加密登录信息。")
			}
		}
		ui.finished <- result{model, err, message == ""}
		user.NewProc("PostMessageW").Call(hwnd, doneMsg, 0, 0)
	}()
}
func completed(r result) {
	if r.quiet {
		ui.cancelPoll()
		ui.cancelPoll = nil
		r.c.api.poll = nil
		if next := ui.queued; next != nil {
			ui.queued = nil
			defer next()
		}
		if errors.Is(r.err, context.Canceled) {
			return
		}
		if r.c.logged() && !r.c.active() && !ui.model.active() {
			for _, region := range r.c.account.Regions {
				if region.Province == ui.model.selected {
					r.c.selected = ui.model.selected
				}
			}
			r.c.auto = ui.model.auto
		}
	}
	justLoggedIn := !ui.model.logged() && r.c.logged()
	recovered := ui.model.stale && !r.c.stale
	ui.model = r.c
	ui.busy = false
	ui.work = ""
	if !r.quiet || recovered {
		ui.warning = ""
	}
	if r.err != nil {
		ui.warning = r.err.Error()
	}
	if ui.closing && !r.quiet {
		ui.closing = false
		if !r.c.active() && r.err == nil {
			user.NewProc("DestroyWindow").Call(ui.hwnd)
			return
		}
	}
	if justLoggedIn || !r.c.logged() {
		ui.page = homeButton
	}
	if ui.offset >= len(r.c.account.Connections) {
		ui.offset = 0
	}
	refreshUI()
	if justLoggedIn {
		user.NewProc("SetFocus").Call(ui.controls[homeButton].hwnd)
	}
	if !r.c.logged() {
		user.NewProc("SetFocus").Call(ui.controls[emailEdit].hwnd)
	}
}
func onCommand(id, notification int) {
	if notification == 0 {
		switch id {
		case homeButton, historyButton, accountButton:
			ui.page = id
			ui.offset = 0
			refreshUI()
			return
		case nextButton:
			ui.offset += pageSize
			refreshUI()
			return
		case prevButton:
			ui.offset = max(0, ui.offset-pageSize)
			refreshUI()
			return
		}
	}
	if ui.busy {
		return
	}
	if id == selectRegion && notification == 1 {
		selected, _, _ := send.Call(ui.controls[id].hwnd, 0x147, 0, 0)
		if selected < uintptr(len(ui.model.account.Regions)) && !ui.model.active() {
			ui.model.selected = ui.model.account.Regions[selected].Province
			refreshUI()
		}
		return
	}
	if notification != 0 {
		return
	}
	switch id {
	case emailEdit, passwordEdit:
		return
	case autoBox:
		checked, _, _ := send.Call(ui.controls[id].hwnd, 0xf0, 0, 0)
		ui.model.auto = checked == 1
	case loginButton:
		email, pass := strings.TrimSpace(textOf(emailEdit)), textOf(passwordEdit)
		setText.Call(ui.controls[passwordEdit].hwnd, uintptr(unsafe.Pointer(wide(""))))
		run("正在登录…", func(c *client) error { return c.login(email, pass) })
	case demoButton:
		if origin == local {
			ui.model.preview()
			ui.warning = ""
			setText.Call(ui.controls[passwordEdit].hwnd, uintptr(unsafe.Pointer(wide(""))))
			refreshUI()
		}
	case refreshButton:
		run("正在同步订阅和连接记录…", (*client).refresh)
	case powerButton, powerIcon:
		if ui.model.active() {
			run("正在断开并释放名额…", (*client).disconnect)
		} else {
			run("正在申请节点并启动系统 VPN…", (*client).connect)
		}
	case measureButton:
		if ui.model.sharedProbe && ui.model.confirmed() {
			run("正在通过 IPIP 核验出口…", (*client).verifyIPIP)
		} else {
			run("正在核对公网出口…", (*client).measure)
		}
	case signoutButton:
		run("正在退出…", (*client).signout)
	}
}
func paint(hwnd uintptr) {
	var ps paintStruct
	dc, _, _ := user.NewProc("BeginPaint").Call(hwnd, uintptr(unsafe.Pointer(&ps)))
	defer user.NewProc("EndPaint").Call(hwnd, uintptr(unsafe.Pointer(&ps)))
	// Draw to a compatible bitmap to avoid flashing on each status update.
	buf, _, _ := gdi.NewProc("CreateCompatibleDC").Call(dc)
	bmp, _, _ := gdi.NewProc("CreateCompatibleBitmap").Call(dc, px(width), px(height))
	old, _, _ := selectObj.Call(buf, bmp)
	draw(buf)
	gdi.NewProc("BitBlt").Call(dc, 0, 0, px(width), px(height), buf, 0, 0, 0xCC0020)
	selectObj.Call(buf, old)
	deleteObj.Call(bmp)
	gdi.NewProc("DeleteDC").Call(buf)
}
func procedure(hwnd, msg, w, l uintptr) uintptr {
	switch msg {
	case 0xF:
		paint(hwnd)
		return 0
	case 0x14:
		return 1
	case 0x2B: // WM_DRAWITEM, wParam is the control id.
		drawButton(int(w))
		return 1
	case 0x138:
		if ctrl := ui.controls[autoBox]; ctrl != nil && l == ctrl.hwnd {
			gdi.NewProc("SetBkColor").Call(w, rgb(white))
			brush, _, _ := gdi.NewProc("GetStockObject").Call(0)
			return brush
		}
	case 0x111:
		onCommand(int(w&65535), int(w>>16))
		return 0
	case doneMsg:
		select {
		case r := <-ui.finished:
			completed(r)
		default:
		}
		return 0
	case 0x113:
		if !ui.busy && ui.model.logged() && !ui.model.demo &&
			(ui.model.active() || ui.model.stale || w == 2) {
			run("", (*client).refresh)
		}
		return 0
	case 0x10:
		if ui.busy {
			ui.warning = "正在处理请求，请稍候再关闭。"
			invalidate.Call(hwnd, 0, 0)
			return 0
		}
		if ui.model.active() {
			if notice("要先断开经纬 VPN 再退出吗？选择“否”继续使用。", 0x124) == 6 {
				ui.closing = true
				run("正在断开并退出…", (*client).disconnect)
			}
			return 0
		}
	case 2:
		user.NewProc("PostQuitMessage").Call(0)
		return 0
	}
	v, _, _ := user.NewProc("DefWindowProcW").Call(hwnd, msg, w, l)
	return v
}
func main() {
	runtime.LockOSThread()
	if !validOrigin(origin) {
		notice("客户端服务地址无效，请联系管理员。", 0x10)
		return
	}
	mutex, _, err := kernel.NewProc("CreateMutexW").Call(0, 0, uintptr(unsafe.Pointer(wide("Local\\RegionalVPN.Windows.Native"))))
	if mutex == 0 || errors.Is(err, syscall.Errno(183)) {
		existing, _, _ := user.NewProc("FindWindowW").Call(uintptr(unsafe.Pointer(wide(className))), 0)
		if existing != 0 {
			user.NewProc("ShowWindow").Call(existing, 9)
			user.NewProc("SetForegroundWindow").Call(existing)
		} else {
			notice("经纬正在运行，请稍候。", 0x40)
		}
		return
	}
	defer kernel.NewProc("CloseHandle").Call(mutex)
	base := os.Getenv("LOCALAPPDATA")
	if !filepath.IsAbs(base) {
		notice("无法找到本机用户数据目录。", 0x10)
		return
	}
	ui.dir = filepath.Join(base, "RegionalVPN")
	id, err := deviceID(ui.dir)
	if err != nil {
		notice("无法创建本机设备标识，请检查用户目录权限。", 0x10)
		return
	}
	ui.model = client{api: service{base: origin, token: readToken(ui.dir)}, device: id, vpn: windowsVPN("RegionalVPN-" + id[:12]), auto: origin != local}
	user.NewProc("SetProcessDPIAware").Call()
	var bounds rect
	user.NewProc("SystemParametersInfoW").Call(0x30, 0, uintptr(unsafe.Pointer(&bounds)), 0)
	areaW, areaH := int(bounds.R-bounds.L), int(bounds.B-bounds.T)
	dpi := user.NewProc("GetDpiForSystem")
	if dpi.Find() == nil {
		d, _, _ := dpi.Call()
		scale = int(d) * 1000 / 96
	}
	if areaW > 0 && areaH > 0 {
		scale = min(scale, areaW*1000/(width+28), areaH*1000/(height+60))
	}
	ui.instance, _, _ = kernel.NewProc("GetModuleHandleW").Call(0)
	cls := wndClass{Name: wide(className), Proc: syscall.NewCallback(procedure), Instance: ui.instance}
	cls.Cursor, _, _ = user.NewProc("LoadCursorW").Call(0, 32512)
	cls.Icon, _, _ = user.NewProc("LoadIconW").Call(ui.instance, 1)
	if cls.Icon == 0 {
		cls.Icon, _, _ = user.NewProc("LoadIconW").Call(0, 32512)
	}
	if v, _, _ := user.NewProc("RegisterClassW").Call(uintptr(unsafe.Pointer(&cls))); v == 0 {
		notice("Windows 无法初始化经纬。", 0x10)
		return
	}
	const style = 0x02CA0000 // CLIPCHILDREN, CAPTION, SYSMENU, MINIMIZEBOX
	box := rect{0, 0, int32(px(width)), int32(px(height))}
	user.NewProc("AdjustWindowRect").Call(uintptr(unsafe.Pointer(&box)), style, 0)
	w, h := int(box.R-box.L), int(box.B-box.T)
	ui.hwnd = window(className, brand, style, 0, uintptr(int(bounds.L)+(areaW-w)/2), uintptr(int(bounds.T)+(areaH-h)/2), uintptr(w), uintptr(h), 0, 0)
	if ui.hwnd == 0 {
		notice("无法打开经纬窗口。", 0x10)
		return
	}
	initControls()
	refreshUI()
	user.NewProc("ShowWindow").Call(ui.hwnd, 5)
	user.NewProc("SetFocus").Call(ui.controls[emailEdit].hwnd)
	user.NewProc("SetTimer").Call(ui.hwnd, 1, 5000, 0)
	user.NewProc("SetTimer").Call(ui.hwnd, 2, 60000, 0)
	if ui.model.api.token != "" {
		run("正在恢复登录…", (*client).refresh)
	}
	var m message
	for {
		got, _, _ := user.NewProc("GetMessageW").Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(got) <= 0 {
			break
		}
		if m.ID == 0x100 && m.W == 13 && !ui.model.logged() && (m.Window == ui.controls[emailEdit].hwnd || m.Window == ui.controls[passwordEdit].hwnd) {
			onCommand(loginButton, 0)
			continue
		}
		if handled, _, _ := user.NewProc("IsDialogMessageW").Call(ui.hwnd, uintptr(unsafe.Pointer(&m))); handled != 0 {
			continue
		}
		user.NewProc("TranslateMessage").Call(uintptr(unsafe.Pointer(&m)))
		user.NewProc("DispatchMessageW").Call(uintptr(unsafe.Pointer(&m)))
	}
	for _, h := range fonts {
		deleteObj.Call(h)
	}
}
