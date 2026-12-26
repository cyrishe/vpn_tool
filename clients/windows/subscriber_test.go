package main

import (
	"os"
	"strconv"
	"testing"
)

// The Python test starts an isolated control plane on a random loopback port.
// No tunnel is installed and there are no real users or nodes in its database.
func TestSubscriberService(t *testing.T) {
	raw := os.Getenv("JW_TEST_LOOPBACK_PORT")
	if raw == "" {
		t.Skip("run service/tests/test_windows_client.py")
	}
	port, err := strconv.ParseUint(raw, 10, 16)
	password := os.Getenv("JW_TEST_LOGIN")
	if err != nil || port == 0 || password == "" {
		t.Fatal("incomplete test environment")
	}
	vpn := &fakeVPN{}
	c := client{api: service{base: "http://127.0.0.1:" + raw}, device: device, vpn: vpn}
	const email = "fixture@example.invalid"
	if err := c.login(email, "incorrect-password"); err == nil || c.logged() {
		t.Fatal("accepted invalid password")
	}
	if err := c.login(email, password); err != nil {
		t.Fatal(err)
	}
	a := c.account
	if !c.logged() || !a.Active || a.Email != email || a.Max != 1 || a.Plan != "QA" ||
		!a.End.After(a.Start) || len(a.Regions) != 2 || c.name("GD") != "广东" || c.name("SH") != "上海" {
		t.Fatal("subscription or region response did not match the account")
	}
	if c.blocked() == "" || c.connect() == nil || vpn.started != 0 {
		t.Fatal("an account without available nodes should not dial")
	}
	old := c.api
	if err := c.signout(); err != nil || c.logged() || c.api.token != "" {
		t.Fatal("logout did not clear session")
	}
	if err := old.call("me?platform=windows", nil, nil); err != errExpired {
		t.Fatal("old session was not rejected", err)
	}
}
