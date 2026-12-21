// The desktop client serves only its own UI and a fixed set of account routes.
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/subtle"
	"embed"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"io/fs"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

//go:embed web/*
var assets embed.FS

//go:embed vpn.ps1
var script string
var origin = "http://127.0.0.1:8765"
var allowed = regexp.MustCompile("^/v2/(login|logout|me|connections|connections/[a-f0-9-]{36}/close)$")
var endpoint = regexp.MustCompile("^[a-z0-9.-]{1,253}$")
var httpClient = http.Client{Timeout: 45 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}

type lease struct{ ID, Server, Username, Password string }
type client struct {
	host, key string
	mu        sync.Mutex
	pending   lease
	static    http.Handler
}

func random() string {
	var data [24]byte
	if _, err := rand.Read(data[:]); err != nil {
		panic(err)
	}
	return hex.EncodeToString(data[:])
}

// Keep one random device identifier across local ports. Credentials never go into this file.
func deviceID() string {
	value := random()
	config, err := os.UserConfigDir()
	if err != nil {
		return value
	}
	dir := filepath.Join(config, "RegionalVPN")
	if os.MkdirAll(dir, 0700) != nil {
		return value
	}
	file := filepath.Join(dir, "device")
	if raw, err := os.ReadFile(file); err == nil && len(raw) == 48 {
		if _, err = hex.DecodeString(string(raw)); err == nil {
			return string(raw)
		}
	}
	_ = os.WriteFile(file, []byte(value), 0600)
	return value
}
func fail(w http.ResponseWriter) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(502)
	fmt.Fprint(w, `{"error":{"message":"服务或 Windows VPN 操作失败，请检查网络和系统权限。"}}`)
}
func apply(action string, cred lease) error {
	ctx, cancel := context.WithTimeout(context.Background(), 40*time.Second)
	defer cancel()
	raw, _ := json.Marshal(map[string]any{"action": action, "profile": cred})
	path := filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	cmd := exec.CommandContext(ctx, path, "-NoProfile", "-NonInteractive", "-Command", script)
	cmd.Stdin = bytes.NewReader(raw)
	return cmd.Run()
}
func (c *client) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Referrer-Policy", "no-referrer")
	w.Header().Set("Content-Security-Policy", "default-src 'self'; connect-src 'self' https://ipapi.co; frame-ancestors 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'")
	if r.Host != c.host {
		http.NotFound(w, r)
		return
	}
	path := r.URL.Path
	if !strings.HasPrefix(path, "/v2/") {
		c.static.ServeHTTP(w, r)
		return
	}
	if subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Desktop-Session")), []byte(c.key)) != 1 ||
		(r.Method == "POST" && r.Header.Get("Origin") != "http://"+c.host) {
		http.NotFound(w, r)
		return
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 8192))
	if err != nil {
		fail(w)
		return
	}
	if r.Method == "POST" && (path == "/v2/desktop/connect" || path == "/v2/desktop/disconnect") {
		c.mu.Lock()
		defer c.mu.Unlock()
		var input struct{ ID string }
		if json.Unmarshal(body, &input) != nil || input.ID == "" {
			fail(w)
			return
		}
		action := strings.TrimPrefix(path, "/v2/desktop/")
		cred := c.pending
		if action == "connect" && (input.ID != cred.ID || !endpoint.MatchString(cred.Server)) {
			fail(w)
			return
		}
		c.pending = lease{}
		if apply(action, cred) != nil {
			fail(w)
			return
		}
		fmt.Fprint(w, `{"ok":true}`)
		return
	}
	if !allowed.MatchString(path) || (r.Method != "POST" && !(r.Method == "GET" && path == "/v2/me")) {
		http.NotFound(w, r)
		return
	}
	if path == "/v2/me" {
		path += "?platform=windows"
	}
	req, err := http.NewRequestWithContext(r.Context(), r.Method, origin+path, bytes.NewReader(body))
	if err != nil {
		fail(w)
		return
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", r.Header.Get("Authorization"))
	resp, err := httpClient.Do(req)
	if err != nil {
		fail(w)
		return
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		fail(w)
		return
	}
	if path == "/v2/connections" && resp.StatusCode == 200 {
		var cred lease
		if json.Unmarshal(data, &cred) != nil || cred.Username == "" || cred.Password == "" {
			fail(w)
			return
		}
		c.mu.Lock()
		c.pending = cred
		c.mu.Unlock()
		data, _ = json.Marshal(map[string]string{"id": cred.ID})
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(resp.StatusCode)
	w.Write(data)
}

func main() {
	parsed, err := url.Parse(origin)
	if err != nil || parsed.Host == "" || parsed.User != nil || parsed.Path != "" || parsed.RawQuery != "" ||
		(parsed.Scheme != "https" && origin != "http://127.0.0.1:8765") {
		panic("Invalid server origin")
	}
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	static, _ := fs.Sub(assets, "web")
	c := &client{host: ln.Addr().String(), key: random(), static: http.FileServer(http.FS(static))}
	server := http.Server{Handler: c, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, IdleTimeout: 60 * time.Second}
	page := "http://" + c.host + "/#pc=" + c.key + "&device=" + deviceID()
	launch := exec.Command(filepath.Join(os.Getenv("SystemRoot"), "explorer.exe"), page)
	if launch.Start() != nil {
		fmt.Println("Open", page)
	}
	fmt.Println("Regional VPN - Keep this window open. Disconnect before closing.")
	if err := server.Serve(ln); err != nil {
		panic(err)
	}
}
