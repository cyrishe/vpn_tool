package main

import (
	"bytes"
	"os"
	"testing"
	"unsafe"
)

// A malformed native structure can make every active tunnel look disconnected.
// Ask RAS to validate the record size without creating or changing any entries.
func TestRASRecordLayout(t *testing.T) {
	var entry rasConnection
	size := uint32(unsafe.Sizeof(entry))
	entry.Size = size
	var count uint32
	result, _, _ := ras.NewProc("RasEnumConnectionsW").Call(
		uintptr(unsafe.Pointer(&entry)), uintptr(unsafe.Pointer(&size)), uintptr(unsafe.Pointer(&count)))
	if result != 0 && result != 603 {
		t.Fatalf("RasEnumConnectionsW: status %d, record size %d", result, unsafe.Sizeof(entry))
	}
}

// Only synthetic data in a temporary directory. Does not create a VPN profile.
func TestWindowsSessionStorage(t *testing.T) {
	saved := origin
	defer func() { origin = saved }()
	dir := t.TempDir()
	origin = local
	if err := remember(dir, demoToken); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(sessionPath(dir)); !os.IsNotExist(err) || readToken(dir) != "" {
		t.Fatal("loopback session persisted")
	}
	origin = "https://qa.example.invalid"
	if err := remember(dir, demoToken); err != nil {
		t.Fatal(err)
	}
	ciphertext, err := os.ReadFile(sessionPath(dir))
	if err != nil || len(ciphertext) == 0 || bytes.Contains(ciphertext, []byte(demoToken)) || readToken(dir) != demoToken {
		t.Fatal("Windows session round trip failed")
	}
	origin = "https://other.example.invalid"
	if readToken(dir) != "" {
		t.Fatal("shared account state across services")
	}
	origin = "https://qa.example.invalid"
	if err := remember(dir, ""); err != nil || readToken(dir) != "" {
		t.Fatal("sign out did not remove session")
	}
}

// Compare the Win32 ABI without creating a phonebook entry or dialing.
func TestRASDialParamsLayout(t *testing.T) {
	var p rasDialParams
	if unsafe.Sizeof(p) != 2120 || unsafe.Offsetof(p.User) != 1034 ||
		unsafe.Offsetof(p.Password) != 1548 || unsafe.Offsetof(p.SubEntry) != 2096 {
		t.Fatalf("unexpected RASDIALPARAMSW size or alignment: %d", unsafe.Sizeof(p))
	}
}
