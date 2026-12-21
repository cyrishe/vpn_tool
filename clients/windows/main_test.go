package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func requestClient(c *client, path, origin, session string) *httptest.ResponseRecorder {
	r := httptest.NewRequest("POST", "http://"+c.host+path, strings.NewReader("{}"))
	r.Header.Set("Origin", origin)
	r.Header.Set("X-Desktop-Session", session)
	w := httptest.NewRecorder()
	c.ServeHTTP(w, r)
	return w
}

func TestLocalOnly(t *testing.T) {
	c := &client{host: "127.0.0.1:3132", key: random()}
	for _, r := range []*httptest.ResponseRecorder{
		requestClient(c, "/v2/admin/nodes", "http://"+c.host, c.key),
		requestClient(c, "/v2/login", "https://other.invalid", c.key),
		requestClient(c, "/v2/login", "http://"+c.host, ""),
		requestClient(c, "/v2/desktop/connect", "http://"+c.host, "incorrect"),
	} {
		if r.Code != 404 {
			t.Fatalf("unexpected response: %d", r.Code)
		}
	}
}

func TestKeepCredentialOutOfBrowser(t *testing.T) {
	endpoint := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v2/connections" {
			t.Error("invalid route")
		}
		json.NewEncoder(w).Encode(lease{ID: "test-id", Server: "sh.example.org", Username: "temp-user", Password: "temporary-password"})
	}))
	defer endpoint.Close()
	old := origin
	origin = endpoint.URL
	defer func() { origin = old }()
	c := &client{host: "127.0.0.1:3132", key: random()}
	r := requestClient(c, "/v2/connections", "http://"+c.host, c.key)
	var msg map[string]string
	if r.Code != 200 || json.Unmarshal(r.Body.Bytes(), &msg) != nil || len(msg) != 1 || msg["id"] != "test-id" || c.pending.Password != "temporary-password" {
		t.Fatal("unexpected lease handling")
	}
	if r.Header().Get("Cache-Control") != "no-store" {
		t.Fatal("must not cache")
	}
}
