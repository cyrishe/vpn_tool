package main

import (
	"runtime"
	"syscall"
	"testing"
	"unsafe"
)

// Exercise native controls in a hidden window without calling RAS or the API.
func TestNativeScreens(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	saved := ui
	defer func() { ui = saved }()
	ui.controls = map[int]*control{}
	ui.instance, _, _ = kernel.NewProc("GetModuleHandleW").Call(0)
	const name = "RegionalVPN.Tests"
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
	initControls()
	refreshUI()
	if !ui.controls[emailEdit].shown || !ui.controls[demoButton].shown {
		t.Fatal("missing login")
	}
	if mask, _, _ := send.Call(ui.controls[passwordEdit].hwnd, 0xD2, 0, 0); mask == 0 {
		t.Fatal("unmasked password")
	}
	onCommand(demoButton, 0)
	if !ui.model.demo || !ui.controls[powerButton].shown {
		t.Fatal("preview")
	}
	if enabled, _, _ := user.NewProc("IsWindowEnabled").Call(ui.controls[powerButton].hwnd); enabled != 0 {
		t.Fatal("preview can connect")
	}
	box := ui.controls[selectRegion].hwnd
	if n, _, _ := send.Call(box, 0x146, 0, 0); n != 2 {
		t.Fatal("region list", n)
	}
	send.Call(box, 0x14e, 1, 0)
	onCommand(selectRegion, 1)
	if ui.model.selected != "SH" {
		t.Fatal("region selection")
	}
	for _, tab := range []int{homeButton, historyButton, accountButton} {
		onCommand(tab, 0)
		paint(ui.hwnd)
		if ui.page != tab {
			t.Fatal("navigation")
		}
	}
	if !ui.controls[signoutButton].shown {
		t.Fatal("missing signout")
	}
}
