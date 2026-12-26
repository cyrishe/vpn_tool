//go:build cloudqa

package main

import (
	"io"
	"net"
	"net/http"
	"os"
	"runtime"
	"strings"
	"syscall"
	"testing"
	"time"
	"unsafe"
)

// Real IKEv2 dial on a disposable Windows host only. See docs/windows-cloud-test.md.
// The fixture is restricted to a reserved .test hostname, not the release service.
func TestCloudButtons(t *testing.T) {
	if os.Getenv("JW_DIAL") != "true" || os.Getenv("JW_CLOUD_QA") != "disposable" {
		t.Skip()
	}
	start, target := os.Getenv("JW_START"), os.Getenv("JW_TARGET")
	if net.ParseIP(start).To4() == nil || net.ParseIP(target).To4() == nil || start == target || os.Getenv("JW_QA_PASSWORD") == "" {
		t.Fatal("missing isolated test fixture")
	}
	old := origin
	origin = "https://sh.jingwei.test"
	defer func() { origin = old }()
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	saved := ui
	defer func() { ui = saved }()
	ui.controls = map[int]*control{}
	ui.instance, _, _ = kernel.NewProc("GetModuleHandleW").Call(0)
	const name = "RegionalVPN.Cloud"
	cls := wndClass{Name: wide(name), Proc: syscall.NewCallback(procedure), Instance: ui.instance}
	if atom, _, err := user.NewProc("RegisterClassW").Call(uintptr(unsafe.Pointer(&cls))); atom == 0 {
		t.Fatal(err)
	}
	defer user.NewProc("UnregisterClassW").Call(uintptr(unsafe.Pointer(cls.Name)), ui.instance)
	ui.hwnd = window(name, brand, 0x80000000, 0, 0, 0, width, height, 0, 0)
	if ui.hwnd == 0 {
		t.Fatal("create native window")
	}
	defer user.NewProc("DestroyWindow").Call(ui.hwnd)

	ui.dir = t.TempDir()
	id, err := deviceID(ui.dir)
	if err != nil {
		t.Fatal(err)
	}
	v := windowsVPN("RegionalVPN-" + id[:12])
	ui.model = client{api: service{base: origin}, device: id, vpn: v, auto: true}
	initControls()
	refreshUI()
	press := func(id int) {
		ctrl := ui.controls[id]
		enabled, _, _ := user.NewProc("IsWindowEnabled").Call(ctrl.hwnd)
		if !ctrl.shown || enabled == 0 {
			t.Fatalf("unavailable %d", id)
		}
		send.Call(ctrl.hwnd, 0xf5, 0, 0)
		if !ui.busy {
			t.Fatalf("no action %d", id)
		}
		r := <-ui.finished
		completed(r)
		if r.err != nil {
			t.Fatal(id, r.err)
		}
	}
	setText.Call(ui.controls[emailEdit].hwnd, uintptr(unsafe.Pointer(wide("tester@example.org"))))
	setText.Call(ui.controls[passwordEdit].hwnd, uintptr(unsafe.Pointer(wide(os.Getenv("JW_QA_PASSWORD")))))
	press(loginButton)
	defer func() {
		if ui.model.logged() {
			if err := ui.model.signout(); err != nil {
				t.Error("cleanup", err)
			}
		}
	}()
	if ui.model.selected != "SH" || !ui.model.account.Active || readToken(ui.dir) == "" || textOf(passwordEdit) != "" {
		t.Fatal("login")
	}
	t.Log("Login OK, auto-selected", ui.model.selected, ui.model.account.End)
	check := func(stage, expected string) {
		t.Helper()
		h := http.Client{Timeout: 8 * time.Second, Transport: &http.Transport{DisableKeepAlives: true}, CheckRedirect: httpClient.CheckRedirect}
		resp, err := h.Get("https://myip.ipip.net/")
		if err != nil {
			t.Fatal(stage, err)
		}
		defer resp.Body.Close()
		body, err := io.ReadAll(io.LimitReader(resp.Body, 512))
		prefix, _, ok := strings.Cut(string(body), "来自于")
		if err != nil || resp.StatusCode != 200 || !ok || strings.TrimSpace(prefix) != "当前 IP："+expected {
			t.Fatal(stage, "unexpected external reading")
		}
		t.Log(stage, expected)
	}
	check("initial", start)

	press(powerButton)
	for i := 0; i < 10 && !ui.model.confirmed(); i++ {
		time.Sleep(3 * time.Second)
		run("", (*client).refresh)
		completed(<-ui.finished)
	}
	t.Log("connected", ui.model.confirmed(), ui.model.before, ui.model.after, ui.model.probe)
	if !ui.model.confirmed() {
		t.Fatal("not active")
	}
	if !ui.model.sharedProbe || ui.model.after != "" || !strings.Contains(ui.controls[measureButton].title, "IPIP") {
		t.Fatal("misleading result")
	}
	press(measureButton)
	t.Log("IPIP button", ui.model.after, ui.model.probe)
	if ui.model.after != target || ui.model.before != start {
		t.Error("independent reading")
	}
	check("connected", target)
	time.Sleep(10 * time.Second)
	press(powerButton)
	if ui.model.active() || v.connected() {
		t.Error("still active")
	}
	t.Log("Disconnect button", ui.model.before, ui.model.probe)
	if ui.model.before != start || !strings.Contains(ui.model.probe, "已恢复") {
		t.Error("restore detection")
	}
	check("restored", start)
	onCommand(historyButton, 0)
	paint(ui.hwnd)
	if len(ui.model.account.Connections) == 0 || ui.model.account.Connections[0].Status != "closed" {
		t.Error("missing closed connection")
	} else {
		row := ui.model.account.Connections[0]
		t.Log("record", row.Status, row.Upload, row.Download)
	}
	onCommand(accountButton, 0)
	paint(ui.hwnd)
	press(signoutButton)
	if ui.model.logged() || readToken(ui.dir) != "" {
		t.Error("logout")
	}
}
