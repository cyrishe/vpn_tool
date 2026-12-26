package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const sampleID = "75d6c308-293d-4fb9-9e10-2623f3426253"
const device = "win-device"
const demoToken = "abcdefghijklmnopqrstuvwxyzABCDEF"

func sampleLease() lease {
	return lease{ID: sampleID, Address: "203.0.113.10", Province: "GD", Server: "gd.example.org", Username: "rv" + strings.ReplaceAll(sampleID, "-", ""), Password: demoToken, End: time.Now().Add(time.Hour)}
}

type fakeVPN struct {
	active, reject, failStop bool
	started, stopped         int
}

func (f *fakeVPN) start(l lease) error {
	f.started++
	if f.reject {
		return errors.New("rejected")
	}
	f.active = true
	return nil
}
func (f *fakeVPN) stop() error {
	f.stopped++
	if f.failStop {
		return errors.New("stop failed")
	}
	f.active = false
	return nil
}
func (f *fakeVPN) connected() bool { return f.active }

type fixture struct {
	api                                               *httptest.Server
	vpn                                               *fakeVPN
	c                                                 client
	granted, confirmed, expired, failedRead, mismatch atomic.Bool
	closes, checks                                    atomic.Int32
}

func setup(t *testing.T) *fixture {
	f := &fixture{vpn: &fakeVPN{}}
	f.api = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == "POST" && (r.Header.Get("Origin") != "http://"+r.Host || r.ContentLength <= 0) {
			t.Error("invalid POST")
		}
		send := json.NewEncoder(w)
		if r.URL.Path == "/vpn/client/v2/login" {
			if r.Header.Get("Authorization") != "" {
				t.Error("login sent stale bearer")
			}
			_ = send.Encode(map[string]string{"token": demoToken})
			return
		}
		if r.Header.Get("Authorization") != "Bearer "+demoToken {
			t.Error("missing bearer")
		}
		if f.expired.Load() {
			w.WriteHeader(401)
			return
		}
		switch r.URL.Path {
		case "/vpn/client/v2/me":
			if r.Method != "GET" || r.URL.Query().Get("platform") != "windows" {
				t.Error("incorrect platform")
			}
			if f.failedRead.Load() {
				w.WriteHeader(503)
				return
			}
			row := ""
			if f.granted.Load() {
				status := "pending"
				if f.confirmed.Load() {
					status = "connected"
				}
				row = fmt.Sprintf("{\"id\":%q,\"device\":%q,\"platform\":\"windows\",\"status\":%q,\"address\":\"203.0.113.10\",\"province\":\"GD\",\"ends_at\":%q}", sampleID, device, status, time.Now().Add(time.Hour).Format(time.RFC3339))
			}
			fmt.Fprintf(w, "{\"email\":\"demo@example.invalid\",\"active\":true,\"max_devices\":1,\"ends_at\":%q,\"regions\":[{\"province\":\"SH\",\"name\":\"上海\",\"available\":false,\"unavailable_reason\":\"domain_required\"},{\"province\":\"GD\",\"name\":\"广东\",\"available\":true}],\"connections\":[%s]}", time.Now().Add(time.Hour).Format(time.RFC3339), row)
		case "/vpn/client/v2/connections":
			var req map[string]string
			if json.NewDecoder(r.Body).Decode(&req) != nil || req["province"] != "GD" || req["device"] != device || req["platform"] != "windows" {
				t.Error("invalid request")
			}
			f.granted.Store(true)
			_ = send.Encode(sampleLease())
		case "/vpn/client/v2/connections/" + sampleID + "/close":
			f.closes.Add(1)
			f.granted.Store(false)
			_ = send.Encode(map[string]string{"status": "closed"})
		case "/vpn/client/v2/logout":
			fmt.Fprint(w, "{}")
		case "/vpn/client/v2/exit":
			f.checks.Add(1)
			ip := "198.51.100.11"
			if f.granted.Load() && !f.mismatch.Load() {
				ip = "203.0.113.10"
			}
			_ = send.Encode(map[string]string{"ip": ip})
		default:
			t.Error("unexpected request", r.URL.Path)
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(f.api.Close)
	f.c = client{device: device, vpn: f.vpn, api: service{base: f.api.URL + "/vpn/client"}}
	if err := f.c.login("demo@example.invalid", "example-password"); err != nil {
		t.Fatal(err)
	}
	return f
}
func TestFullLifecycle(t *testing.T) {
	f := setup(t)
	c := &f.c
	if c.selected != "GD" || c.blocked() != "" {
		t.Fatal("selection")
	}
	c.selected = "SH"
	if c.blocked() != errNode.Error() || c.connect() == nil || f.vpn.started != 0 {
		t.Fatal("no Windows node available")
	}
	c.selected = "GD"
	c.auto = true
	if c.connect() != nil || c.confirmed() || f.checks.Load() != 1 || c.before == "" {
		t.Fatal("pending")
	}
	f.confirmed.Store(true)
	if c.refresh() != nil || !c.confirmed() || c.after != "203.0.113.10" || f.checks.Load() != 2 {
		t.Fatal("confirmation")
	}
	f.mismatch.Store(true)
	if c.measure() != nil || !strings.Contains(c.probe, "不符") {
		t.Fatal("mismatched proxy")
	}
	if c.signout() != nil || c.api.token != "" || c.logged() || c.before != "" || f.closes.Load() != 1 || f.vpn.active {
		t.Fatal("signout")
	}
}
func TestRollback(t *testing.T) {
	f := setup(t)
	f.vpn.reject = true
	if f.c.connect() == nil || f.c.active() || f.closes.Load() != 1 || f.checks.Load() != 0 {
		t.Fatal("reservation leaked")
	}
	f.vpn.reject = false
	if f.c.connect() != nil {
		t.Fatal("second attempt")
	}
	f.vpn.failStop = true
	if f.c.disconnect() != errClose || f.closes.Load() != 2 || !f.c.stale {
		t.Fatal("stop fail")
	}
	f.vpn.failStop = false
	if f.c.refresh() != nil || f.vpn.active || f.c.active() {
		t.Fatal("stop recovery")
	}
}
func TestLostNodeOrSession(t *testing.T) {
	f := setup(t)
	f.confirmed.Store(true)
	if f.c.connect() != nil || !f.c.confirmed() {
		t.Fatal("confirmation")
	}
	f.failedRead.Store(true)
	if f.c.refresh() == nil || f.c.confirmed() {
		t.Fatal("stale confirmation")
	}
	f.failedRead.Store(false)
	f.granted.Store(false)
	if f.c.refresh() != nil || f.vpn.active || f.c.active() {
		t.Fatal("not stopped after revoke")
	}
	f.expired.Store(true)
	if f.c.refresh() != errExpired {
		t.Fatal("expired")
	}
}
func TestCredentialsAndOrigin(t *testing.T) {
	for _, base := range []string{"https://vpn.example.org", "https://vpn.example.org:443/vpn/client", local} {
		if !validOrigin(base) {
			t.Fatal(base)
		}
	}
	for _, base := range []string{"https://x@vpn.example.org", "https://example.org?test", "http://example.org", "https://example.org/v2/admin", "https://example.org#x", "http://127.0.0.1:8766"} {
		if validOrigin(base) {
			t.Fatal(base)
		}
	}
	l := sampleLease()
	if l.validate("GD") != nil || l.validate("SH") == nil {
		t.Fatal("region mismatch")
	}
	for _, invalid := range []string{"-gd.example.org", "203.0.113.10", "test.example.org/other", "gd.example.org\n", "x.y..z"} {
		l.Server = invalid
		if l.validate("GD") == nil {
			t.Fatal(invalid)
		}
	}
	l = sampleLease()
	l.Username = "rv" + strings.Repeat("a", 32)
	if l.validate("GD") == nil {
		t.Fatal("wrong id")
	}
	dir := t.TempDir()
	a, err := deviceID(dir)
	b, err2 := deviceID(dir)
	if a != b || len(a) != 48 || err != nil || err2 != nil {
		t.Fatal("unstable identity")
	}
}
func TestOfflinePreview(t *testing.T) {
	var c client
	c.preview()
	if !c.demo || c.connect() == nil || c.measure() == nil || c.signout() != nil || c.logged() {
		t.Fatal("preview must remain isolated")
	}
}
func TestRejectRedirect(t *testing.T) {
	receiver := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { t.Error("redirect followed") }))
	defer receiver.Close()
	relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { http.Redirect(w, r, receiver.URL, 307) }))
	defer relay.Close()
	source := service{base: relay.URL, token: demoToken}
	if source.call("logout", struct{}{}, nil) == nil {
		t.Fatal("redirect accepted")
	}
}

func TestSystemDisconnectClearsMeasurement(t *testing.T) {
	f := setup(t)
	f.confirmed.Store(true)
	f.c.auto = true
	if err := f.c.connect(); err != nil || f.c.after == "" {
		t.Fatal("missing reading")
	}
	f.vpn.active = false
	if f.c.refresh() != nil || f.c.confirmed() || f.c.probe != "" || f.c.after != "" {
		t.Fatal("stale exit")
	}
	ctx, cancel := context.WithCancel(context.Background())
	f.c.api.poll = ctx
	cancel()
	if !errors.Is(f.c.refresh(), context.Canceled) {
		t.Fatal("poll did not cancel")
	}
}

func TestSharedGatewayNeverMistakesPeerRouteForInternet(t *testing.T) {
	f := setup(t)
	f.confirmed.Store(true)
	f.c.auto = true
	if err := f.c.connect(); err != nil {
		t.Fatal(err)
	}
	// Use the test server's actual socket address as the IKEv2 peer.
	f.c.current.Address = "127.0.0.1"
	f.mismatch.Store(true)
	if err := f.c.measure(); err != nil || !f.c.sharedProbe || f.c.after != "" ||
		!strings.Contains(f.c.probe, "IPIP") || f.checks.Load() != 3 {
		t.Fatalf("shared endpoint presented as proof of exit: %v %q", err, f.c.probe)
	}
	f.c.current.Address = sampleLease().Address
	if err := f.c.recordIP(f.c.current.Address); err != nil || !strings.Contains(f.c.probe, "已切换") {
		t.Fatalf("independent check: %v %q", err, f.c.probe)
	}
	before := f.c.before
	if err := f.c.disconnect(); err != nil || f.c.sharedProbe || f.c.after != "" ||
		f.c.before != before || !strings.Contains(f.c.probe, "已恢复") || f.checks.Load() != 4 {
		t.Fatalf("restore: %v %q", err, f.c.probe)
	}
	if !errors.Is(f.c.verifyIPIP(), errInvalid) {
		t.Fatal("independent check allowed after disconnect")
	}
}

func TestNoAutomaticCheckWhenDisabled(t *testing.T) {
	f := setup(t)
	f.confirmed.Store(true)
	if err := f.c.connect(); err != nil || !f.c.confirmed() {
		t.Fatal(err)
	}
	if !errors.Is(f.c.verifyIPIP(), errInvalid) {
		t.Fatal("unexpected external check")
	}
	if err := f.c.disconnect(); err != nil || f.checks.Load() != 0 || f.c.probe != "" {
		t.Fatal("automatic check ran without being enabled", err)
	}
}
