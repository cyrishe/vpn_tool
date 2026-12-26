package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"syscall"
	"time"
	"unsafe"
)

//go:embed vpn.ps1
var script string

var (
	kernel = syscall.NewLazyDLL("kernel32.dll")
	crypt  = systemDLL("crypt32.dll")
	ras    = systemDLL("rasapi32.dll")
)

func systemDir(path ...string) string {
	return filepath.Join(filepath.Join(os.Getenv("SystemRoot"), "System32"), filepath.Join(path...))
}
func systemDLL(name string) *syscall.LazyDLL { return syscall.NewLazyDLL(systemDir(name)) }

type dataBlob struct {
	Size uint32
	Data *byte
}

func blob(data []byte) dataBlob { return dataBlob{uint32(len(data)), &data[0]} }

// Bind remembered sessions to both this Windows user and the build's service.
// A loopback trial never persists a bearer token.
func protect(data []byte, encrypt bool) ([]byte, error) {
	if len(data) == 0 || len(data) > 16384 {
		return nil, errInvalid
	}
	action := "CryptProtectData"
	if !encrypt {
		action = "CryptUnprotectData"
	}
	in, salt := blob(data), blob([]byte(origin))
	var out dataBlob
	ok, _, err := crypt.NewProc(action).Call(uintptr(unsafe.Pointer(&in)), 0, uintptr(unsafe.Pointer(&salt)), 0, 0, 1, uintptr(unsafe.Pointer(&out)))
	runtime.KeepAlive(in)
	runtime.KeepAlive(salt)
	if ok == 0 {
		return nil, err
	}
	defer kernel.NewProc("LocalFree").Call(uintptr(unsafe.Pointer(out.Data)))
	raw := unsafe.Slice(out.Data, out.Size)
	result := bytes.Clone(raw)
	clear(raw)
	return result, nil
}
func sessionPath(dir string) string {
	hash := sha256.Sum256([]byte(origin))
	return filepath.Join(dir, fmt.Sprintf("session-%x", hash[:8]))
}
func readToken(dir string) string {
	if origin == local {
		return ""
	}
	raw, err := os.ReadFile(sessionPath(dir))
	if err != nil {
		return ""
	}
	data, err := protect(raw, false)
	if err == nil && tokenFormat.Match(data) {
		defer clear(data)
		return string(data)
	}
	return ""
}
func remember(dir, token string) error {
	if origin == local {
		return nil
	}
	path := sessionPath(dir)
	if token == "" {
		err := os.Remove(path)
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	data, err := protect([]byte(token), true)
	if err != nil {
		return err
	}
	return os.WriteFile(path, data, 0600)
}

type windowsVPN string

func hidden(timeout time.Duration, stdin []byte, program string, args ...string) error {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, program, args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	cmd.Stdin = bytes.NewReader(stdin)
	return cmd.Run()
}
func (w windowsVPN) profile(action, server string) error {
	raw, _ := json.Marshal(map[string]string{"action": action, "server": server, "name": string(w)})
	return hidden(25*time.Second, raw, systemDir("WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", script)
}

// RASDIALPARAMSW is packed to four bytes by ras.h. The two pointer-sized
// fields are unused and represented as DWORD pairs on amd64 and arm64.
type rasDialParams struct {
	Size              uint32
	Entry             [257]uint16
	Phone, Callback   [129]uint16
	User, Password    [257]uint16
	Domain            [16]uint16
	SubEntry          uint32
	CallbackID        [2]uint32
	IfIndex           uint32
	EncryptedPassword [2]uint32
}

func (w windowsVPN) start(l lease) error {
	if err := w.profile("connect", l.Server); err != nil {
		return errors.New("无法创建 VPN，请检查 Windows 系统策略与 IKEv2 支持。")
	}
	// The validated lease and profile name are short ASCII strings. Pass the
	// per-connection secret directly to RAS, never to a command line or disk.
	var p rasDialParams
	p.Size = uint32(unsafe.Sizeof(p))
	for i := range w {
		p.Entry[i] = uint16(w[i])
	}
	for i := range l.Username {
		p.User[i] = uint16(l.Username[i])
	}
	for i := range l.Password {
		p.Password[i] = uint16(l.Password[i])
	}
	var handle uintptr
	status, _, _ := ras.NewProc("RasDialW").Call(0, 0, uintptr(unsafe.Pointer(&p)), 0, 0, uintptr(unsafe.Pointer(&handle)))
	clear(p.Password[:])
	if status != 0 {
		if handle != 0 {
			ras.NewProc("RasHangUpW").Call(handle)
		}
		return fmt.Errorf("Windows 连接失败（%d），请重试或更换地区。", status)
	}
	return nil
}
func (w windowsVPN) stop() error {
	if err := w.profile("disconnect", ""); err != nil {
		return err
	}
	if w.connected() {
		return errClose
	}
	return nil
}

// Ras.h uses 4-byte packing on x64 and ARM64. The HRASCONN field is an
// opaque 64-bit handle aligned to four bytes, represented by two DWORDs.
type rasConnection struct {
	Size        uint32
	Handle      [2]uint32
	Name        [257]uint16
	Kind        [17]uint16
	Device      [129]uint16
	Book        [260]uint16
	SubEntry    uint32
	EntryGUID   [4]uint32
	Flags       uint32
	LUID        [2]uint32
	Correlation [4]uint32
}

func (w windowsVPN) connected() bool {
	const recordSize = uint32(unsafe.Sizeof(rasConnection{}))
	entries := make([]rasConnection, 8)
	var count uint32
	for attempt := 0; attempt < 2; attempt++ {
		size := uint32(len(entries)) * recordSize
		entries[0].Size = recordSize
		result, _, _ := ras.NewProc("RasEnumConnectionsW").Call(
			uintptr(unsafe.Pointer(&entries[0])), uintptr(unsafe.Pointer(&size)), uintptr(unsafe.Pointer(&count)))
		if result == 603 && size < 1<<22 { // ERROR_BUFFER_TOO_SMALL
			entries = make([]rasConnection, size/recordSize+1)
			continue
		}
		if result != 0 || count > uint32(len(entries)) {
			return false
		}
		for i := uint32(0); i < count; i++ {
			if syscall.UTF16ToString(entries[i].Name[:]) == string(w) {
				return true
			}
		}
		break
	}
	return false
}
