package main

import (
	"fmt"
	"os"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

// Fixed logical canvas scaled to system DPI (and bounded by the work area).
// Buttons, edits, checkbox and selector are native keyboard-focusable controls.
const (
	width       = 846
	height      = 590
	rail        = 185
	loginButton = 100 + iota
	demoButton
	emailEdit
	passwordEdit
	homeButton
	historyButton
	accountButton
	refreshButton
	selectRegion
	powerButton
	powerIcon
	measureButton
	autoBox
	signoutButton
	prevButton
	nextButton
	doneMsg   = 0x8001
	className = "RegionalVPN.Native.1"
	brand     = "经纬"
	pageSize  = 5
	jade      = 0x007760
	ink       = 0x0D2F33
	mint      = 0x96F3CF
	pale      = 0xE3F5EE
	paper     = 0xF1F6F5
	white     = 0xFFFFFF
	muted     = 0x536E70
	alert     = 0x994909
)

var (
	user       = syscall.NewLazyDLL("user32.dll")
	gdi        = syscall.NewLazyDLL("gdi32.dll")
	send       = user.NewProc("SendMessageW")
	setText    = user.NewProc("SetWindowTextW")
	getText    = user.NewProc("GetWindowTextW")
	invalidate = user.NewProc("InvalidateRect")
	selectObj  = gdi.NewProc("SelectObject")
	deleteObj  = gdi.NewProc("DeleteObject")
	fonts      = map[int]uintptr{}
	scale      = 1000
)

type rect struct{ L, T, R, B int32 }
type message struct {
	Window  uintptr
	ID      uint32
	W, L    uintptr
	Time    uint32
	X, Y    int32
	Private uint32
}
type wndClass struct {
	Style                         uint32
	Proc                          uintptr
	ClassExtra, WndExtra          int32
	Instance, Icon, Cursor, Brush uintptr
	Menu, Name                    *uint16
}
type paintStruct struct {
	DC              uintptr
	Erase           int32
	Area            rect
	Restore, Update int32
	Reserved        [32]byte
}

func wide(s string) *uint16 {
	p, _ := syscall.UTF16PtrFromString(strings.ReplaceAll(s, "\x00", ""))
	return p
}
func rgb(n int) uintptr { return uintptr(n>>16 | n&0xff00 | (n&255)<<16) }
func px(n int) uintptr  { return uintptr((n*scale + 500) / 1000) }
func b(v bool) uintptr {
	if v {
		return 1
	}
	return 0
}
func font(size int) uintptr {
	if fonts[size] == 0 {
		weight := uintptr(400)
		if size >= 17 {
			weight = 650
		}
		fonts[size], _, _ = gdi.NewProc("CreateFontW").Call(0-px(size), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, uintptr(unsafe.Pointer(wide("Microsoft YaHei UI"))))
	}
	return fonts[size]
}
func shape(dc uintptr, x, y, w, h, r, color int) {
	brush, _, _ := gdi.NewProc("CreateSolidBrush").Call(rgb(color))
	nullPen, _, _ := gdi.NewProc("GetStockObject").Call(8)
	oldBrush, _, _ := selectObj.Call(dc, brush)
	oldPen, _, _ := selectObj.Call(dc, nullPen)
	gdi.NewProc("RoundRect").Call(dc, px(x), px(y), px(x+w)+1, px(y+h)+1, px(r), px(r))
	selectObj.Call(dc, oldPen)
	selectObj.Call(dc, oldBrush)
	deleteObj.Call(brush)
}
func label(dc uintptr, x, y, w, h, size, color int, text string, center bool) {
	box := rect{int32(px(x)), int32(px(y)), int32(px(x + w)), int32(px(y + h))}
	old, _, _ := selectObj.Call(dc, font(size))
	gdi.NewProc("SetBkMode").Call(dc, 1)
	gdi.NewProc("SetTextColor").Call(dc, rgb(color))
	// DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX | DT_END_ELLIPSIS
	user.NewProc("DrawTextW").Call(dc, uintptr(unsafe.Pointer(wide(text))), ^uintptr(0), uintptr(unsafe.Pointer(&box)), 0x8824|b(center))
	selectObj.Call(dc, old)
}
func notice(text string, flags uintptr) uintptr {
	r, _, _ := user.NewProc("MessageBoxW").Call(ui.hwnd, uintptr(unsafe.Pointer(wide(text))), uintptr(unsafe.Pointer(wide("经纬"))), flags)
	return r
}
func window(class, title string, styles, ex uintptr, x, y, w, h, parent, id uintptr) uintptr {
	hwnd, _, _ := user.NewProc("CreateWindowExW").Call(ex, uintptr(unsafe.Pointer(wide(class))), uintptr(unsafe.Pointer(wide(title))), styles, x, y, w, h, parent, id, ui.instance, 0)
	return hwnd
}

type control struct {
	hwnd  uintptr
	title string
	w, h  int
	shown bool
}

func add(id int, class, title string, style, ex uintptr, x, y, w, h int) {
	handle := window(class, title, style|0x40010000, ex, px(x), px(y), px(w), px(h), ui.hwnd, uintptr(id))
	if handle == 0 {
		notice("Windows 未能创建界面控件。", 0x10)
		os.Exit(1)
	}
	ui.controls[id] = &control{handle, title, w, h, false}
	send.Call(handle, 0x30, font(15), 0)
}
func button(id int, title string, x, y, w, h int) { add(id, "BUTTON", title, 11, 0, x, y, w, h) }
func initControls() {
	add(emailEdit, "EDIT", "", 0x80, 0x200, 342, 174, 344, 35)
	add(passwordEdit, "EDIT", "", 0xA0, 0x200, 342, 250, 344, 35)
	send.Call(ui.controls[emailEdit].hwnd, 0xC5, 254, 0)
	send.Call(ui.controls[passwordEdit].hwnd, 0xC5, 256, 0)
	button(loginButton, "登录", 342, 347, 344, 44)
	button(demoButton, "离线体验", 342, 404, 344, 34)
	button(homeButton, "网络连接", 17, 130, 151, 46)
	button(historyButton, "连接记录", 17, 186, 151, 46)
	button(accountButton, "我的订阅", 17, 242, 151, 46)
	button(refreshButton, "刷新", 741, 23, 74, 35)
	add(selectRegion, "COMBOBOX", "", 0x00200203, 0, 536, 163, 237, 230)
	button(powerIcon, "连接", 260, 112, 142, 142)
	button(powerButton, "连接", 536, 209, 237, 44)
	button(measureButton, "立即检测", 680, 340, 110, 34)
	add(autoBox, "BUTTON", "连接前后自动检测", 3, 0, 240, 479, 204, 27)
	button(signoutButton, "退出登录", 610, 472, 178, 42)
	button(prevButton, "上一页", 574, 481, 99, 35)
	button(nextButton, "下一页", 690, 481, 99, 35)
}
func textOf(id int) string {
	var raw [512]uint16
	getText.Call(ui.controls[id].hwnd, uintptr(unsafe.Pointer(&raw[0])), uintptr(len(raw)))
	return syscall.UTF16ToString(raw[:])
}
func (k *control) caption(text string) {
	if k.title != text {
		k.title = text
		setText.Call(k.hwnd, uintptr(unsafe.Pointer(wide(text))))
		invalidate.Call(k.hwnd, 0, 0)
	}
}
func (k *control) display(show, enabled bool) {
	user.NewProc("EnableWindow").Call(k.hwnd, b(enabled))
	if show != k.shown {
		user.NewProc("ShowWindow").Call(k.hwnd, 5*b(show))
		k.shown = show
	}
}

type result struct {
	c     client
	err   error
	quiet bool
}

var ui = struct {
	hwnd, instance            uintptr
	controls                  map[int]*control
	model                     client
	page, offset              int
	busy, closing             bool
	cancelPoll                func()
	queued                    func()
	warning, work, dir, items string
	finished                  chan result
}{controls: map[int]*control{}, page: homeButton, finished: make(chan result, 1)}

func refreshUI() {
	c := ui.model
	signed := c.logged()
	ready := !ui.busy
	atHome := signed && ui.page == homeButton
	history := signed && ui.page == historyButton
	for _, i := range []int{emailEdit, passwordEdit, loginButton} {
		ui.controls[i].display(!signed, ready)
	}
	ui.controls[demoButton].display(!signed && origin == local, ready)
	for _, i := range []int{homeButton, historyButton, accountButton} {
		ui.controls[i].display(signed, true)
		invalidate.Call(ui.controls[i].hwnd, 0, 0)
	}
	ui.controls[refreshButton].display(signed && !c.demo, ready)
	ui.controls[prevButton].display(history, ui.offset > 0)
	ui.controls[nextButton].display(history, ui.offset+pageSize < len(c.account.Connections))
	ui.controls[signoutButton].display(signed && ui.page == accountButton, ready)
	if c.demo {
		ui.controls[signoutButton].caption("退出体验")
	} else if c.active() {
		ui.controls[signoutButton].caption("断开并退出登录")
	} else {
		ui.controls[signoutButton].caption("退出登录")
	}
	picker := ui.controls[selectRegion]
	var names []string
	selected := 0
	for n, r := range c.account.Regions {
		title := r.Name
		if !r.Available && r.Province != c.current.Province {
			title += " · 暂不可用"
		}
		if r.Province == c.selected {
			selected = n
		}
		names = append(names, title)
	}
	if len(names) == 0 {
		names = []string{"未开通地区"}
	}
	if key := strings.Join(names, "|"); key != ui.items {
		ui.items = key
		send.Call(picker.hwnd, 0x14b, 0, 0)
		for _, name := range names {
			send.Call(picker.hwnd, 0x143, 0, uintptr(unsafe.Pointer(wide(name))))
		}
	}
	send.Call(picker.hwnd, 0x14e, uintptr(selected), 0)
	picker.display(atHome, ready && !c.active() && len(c.account.Regions) > 0)
	caption := "连接" + c.name(c.selected)
	if c.active() {
		caption = "断开连接"
	}
	if c.demo {
		caption = "体验模式 · 仅预览"
	}
	for _, id := range []int{powerIcon, powerButton} {
		ui.controls[id].caption(caption)
		ui.controls[id].display(atHome, ready && (c.active() || c.blocked() == ""))
	}
	canMeasure := ready && !c.demo && origin != local
	if c.sharedProbe && c.confirmed() {
		ui.controls[measureButton].caption("用 IPIP 核验")
	} else {
		ui.controls[measureButton].caption("立即检测")
	}
	ui.controls[measureButton].display(atHome, canMeasure && (!c.active() || c.confirmed()))
	ui.controls[autoBox].display(atHome, canMeasure && !c.active())
	send.Call(ui.controls[autoBox].hwnd, 0xf1, b(c.auto), 0)
	invalidate.Call(ui.hwnd, 0, 0)
}
func drawButton(id int) {
	k := ui.controls[id]
	if k == nil {
		return
	}
	// Only use our own HWNDs. Never cast the raw message LPARAM to a Go pointer.
	dc, _, _ := user.NewProc("GetDC").Call(k.hwnd)
	if dc == 0 {
		return
	}
	defer user.NewProc("ReleaseDC").Call(k.hwnd, dc)
	state, _, _ := send.Call(k.hwnd, 0xF2, 0, 0) // BM_GETSTATE
	enabled, _, _ := user.NewProc("IsWindowEnabled").Call(k.hwnd)
	back, fill, fore := white, pale, jade
	switch id {
	case homeButton, historyButton, accountButton:
		back, fore, fill = ink, white, ink
		if id == ui.page {
			fill, fore = 0x1D514E, mint
		}
	case loginButton, powerButton, powerIcon:
		fill, fore = jade, white
	case refreshButton:
		back = paper
	}
	if enabled == 0 {
		fill, fore = 0xDFE8E7, muted
	}
	if state&4 != 0 {
		fill, fore = 0x17534D, white
	}
	shape(dc, 0, 0, k.w, k.h, 0, back)
	if id == powerIcon {
		shape(dc, 0, 0, 142, 142, 142, pale)
		shape(dc, 11, 11, 120, 120, 120, white)
		shape(dc, 17, 17, 108, 108, 108, fill)
		shape(dc, 48, 49, 46, 46, 46, white)
		shape(dc, 53, 54, 36, 36, 36, fill)
		shape(dc, 61, 42, 20, 22, 0, fill)
		shape(dc, 68, 40, 6, 33, 6, white)
	} else {
		shape(dc, 0, 0, k.w, k.h, 15, fill)
		label(dc, 0, 0, k.w, k.h, 16, fore, k.title, true)
	}
	if state&8 != 0 {
		box := rect{3, 3, int32(px(k.w)) - 3, int32(px(k.h)) - 3}
		user.NewProc("DrawFocusRect").Call(dc, uintptr(unsafe.Pointer(&box)))
	}
}
func dateLabel(t time.Time) string {
	if t.IsZero() {
		return "—"
	}
	return t.Local().Format("2006.01.02  15:04")
}
func statusText(state string) string {
	switch state {
	case "connected":
		return "已连接"
	case "pending":
		return "等待节点确认"
	case "unconfirmed":
		return "待核实"
	case "closing":
		return "正在回收"
	case "closed":
		return "已断开"
	case "expired":
		return "已到期"
	}
	return "未连通"
}
func drawHome(dc uintptr, c client) {
	shape(dc, 215, 83, 600, 230, 26, white)
	state, detail, color := "未连接", "选择已开通的地区，Windows 将自动配置系统 VPN。", jade
	switch {
	case c.demo:
		state, detail = "离线体验", c.blocked()
	case c.stale:
		state, detail, color = "状态待核实", "请刷新，或在系统设置中检查 VPN 状态。", alert
	case c.confirmed():
		state = "已连接"
		detail = fmt.Sprintf("节点 %s     上传 %s     下载 %s", c.current.Address, size(c.current.Upload), size(c.current.Download))
	case c.active():
		state = statusText(c.current.Status)
		if !c.confirmed() && c.current.Status == "connected" {
			state = "本机待核实"
		}
		detail = "切换地区前请断开，实际连接由节点确认。"
	case c.blocked() != "":
		detail, color = c.blocked(), alert
	}
	label(dc, 536, 107, 253, 41, 27, color, state, false)
	label(dc, 240, 270, 550, 26, 15, muted, detail, false)
	shape(dc, 215, 327, 600, 207, 26, white)
	label(dc, 240, 341, 310, 32, 18, ink, "公网出口检测", false)
	for i, value := range []string{c.before, c.after} {
		x := 240 + i*284
		if value == "" {
			value = "待检测"
		}
		shape(dc, x, 388, 266, 71, 13, paper)
		label(dc, x+14, 393, 230, 25, 14, muted, []string{"连接前", "连接后"}[i], false)
		label(dc, x+14, 419, 236, 34, 17, ink, value, false)
	}
	note := c.probe
	if c.active() && !c.confirmed() {
		note = ""
	}
	if note == "" {
		note = "仅核对本应用请求的出口 IP。"
		if origin == local {
			note = "本机调试通道无法反映真实公网出口。"
		}
	}
	label(dc, 443, 471, 347, 43, 14, muted, note, false)
}
func drawHistory(dc uintptr, c client) {
	shape(dc, 215, 83, 600, 451, 26, white)
	label(dc, 240, 102, 520, 31, 17, ink, fmt.Sprintf("最近 %d 条记录", len(c.account.Connections)), false)
	if len(c.account.Connections) == 0 {
		label(dc, 240, 213, 550, 36, 17, muted, "暂无连接记录", true)
	}
	for i := 0; i < pageSize && i+ui.offset < len(c.account.Connections); i++ {
		v := c.account.Connections[i+ui.offset]
		y := 145 + i*65
		end := "尚未结束"
		if v.Closed != nil {
			end = v.Closed.Local().Format("01.02 15:04")
		}
		label(dc, 240, y, 395, 28, 16, ink, c.name(v.Province)+"    "+v.Platform+"    "+v.Address, false)
		label(dc, 680, y, 108, 28, 15, jade, statusText(v.Status), true)
		label(dc, 240, y+28, 550, 25, 14, muted, dateLabel(v.Start)+"   →   "+end+"      上传 "+size(v.Upload)+"   下载 "+size(v.Download), false)
	}
	label(dc, 240, 483, 200, 29, 14, muted, fmt.Sprintf("第 %d 页", ui.offset/pageSize+1), false)
}
func drawAccount(dc uintptr, c client) {
	a := c.account
	shape(dc, 215, 83, 600, 451, 26, white)
	label(dc, 240, 102, 530, 37, 21, ink, a.Plan, false)
	var regions []string
	for _, r := range a.Regions {
		regions = append(regions, r.Name)
	}
	for i, p := range [][2]string{{"邮箱", a.Email}, {"订阅开始", dateLabel(a.Start)}, {"有效期至", dateLabel(a.End)}, {"同时在线设备上限", fmt.Sprint(a.Max)}, {"已开通地区", strings.Join(regions, "  ·  ")}, {"累计上传", size(a.Upload)}, {"累计下载", size(a.Download)}} {
		label(dc, 240, 145+i*44, 173, 36, 15, muted, p[0], false)
		label(dc, 430, 145+i*44, 357, 36, 16, ink, p[1], false)
	}
}
func draw(dc uintptr) {
	shape(dc, 0, 0, width, height, 0, paper)
	shape(dc, 0, 0, rail, height, 0, ink)
	shape(dc, 28, 41, 37, 37, 37, mint)
	shape(dc, 30, 43, 33, 33, 33, ink)
	shape(dc, 38, 42, 17, 35, 35, mint)
	shape(dc, 40, 44, 13, 31, 31, ink)
	shape(dc, 28, 58, 37, 2, 2, mint)
	shape(dc, 56, 43, 8, 8, 8, white)
	label(dc, 80, 33, 96, 52, 26, white, "经 纬", false)
	c := ui.model
	tag := "Windows"
	if origin == local {
		tag = "本机内测"
	}
	if c.demo {
		tag = "离线体验 · 示例数据"
	}
	label(dc, 21, 496, 152, 31, 15, mint, tag, false)
	label(dc, 21, 529, 152, 30, 14, white, c.account.Email, false)
	if !c.logged() {
		shape(dc, 293, 59, 442, 463, 28, white)
		label(dc, 342, 84, 339, 45, 26, ink, "登录经纬", false)
		label(dc, 342, 139, 300, 31, 15, muted, "邮箱", false)
		label(dc, 342, 216, 300, 31, 15, muted, "密码", false)
		label(dc, 342, 300, 341, 25, 14, muted, "使用账号及设备标识核验订阅并统计连接用量。", false)
		tip := "登录会话由 Windows 加密保存，退出登录后清除。"
		if origin == local {
			tip = "本机内测版需要本地服务或已建立的私有通道。"
		}
		label(dc, 306, 460, 415, 30, 14, muted, tip, true)
	} else {
		title := map[int]string{homeButton: "网络连接", historyButton: "连接记录", accountButton: "我的订阅"}[ui.page]
		label(dc, 215, 18, 216, 44, 24, ink, title, false)
		sub := "有效期至   " + dateLabel(c.account.End)
		if !c.account.Active {
			sub = "订阅未生效"
		}
		if c.demo {
			sub = "离线体验 · 仅展示示例数据"
		}
		label(dc, 474, 24, 255, 35, 15, muted, sub, false)
		switch ui.page {
		case homeButton:
			drawHome(dc, c)
		case historyButton:
			drawHistory(dc, c)
		case accountButton:
			drawAccount(dc, c)
		}
	}
	note, color := ui.warning, alert
	if ui.work != "" {
		note, color = ui.work, jade
	}
	label(dc, 215, 544, 608, 32, 15, color, note, false)
}
