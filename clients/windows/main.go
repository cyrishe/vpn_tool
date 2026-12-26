// The native Windows app talks directly to the subscriber API. No listener,
// browser session or local API proxy is needed.
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptrace"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync/atomic"
	"time"
)

const local = "http://127.0.0.1:8765"

var origin = local // Replaced at build time. Never accepted from a URL or command line.
var (
	domain      = regexp.MustCompile("^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}$")
	uuid        = regexp.MustCompile("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
	regionCode  = regexp.MustCompile("^[A-Z]{2}$")
	secret      = regexp.MustCompile("^[a-zA-Z0-9_-]{32}$")
	tokenFormat = regexp.MustCompile("^[a-zA-Z0-9_-]{32,128}$")
	errExpired  = errors.New("登录已过期，请重新登录。")
	errInvalid  = errors.New("服务返回了无效数据，请刷新后重试。")
	errNode     = errors.New("Windows 需要带域名证书的节点，请联系管理员。")
	errOffline  = errors.New("暂时无法连接服务，请检查网络后重试。")
	errLocal    = errors.New("本机测试服务未就绪。请启动本地后端，或选择离线体验。")
	errClose    = errors.New("未能确认本机断开，请重试或在系统 VPN 设置中检查经纬连接。")
)

func validOrigin(base string) bool {
	if base == local {
		return true
	}
	u, err := url.Parse(base)
	return err == nil && u.Scheme == "https" && u.Hostname() != "" && u.User == nil &&
		(u.Path == "" || u.Path == "/vpn/client") && base == "https://"+u.Host+u.Path
}

func deviceID(dir string) (string, error) {
	if err := os.MkdirAll(dir, 0700); err != nil {
		return "", err
	}
	file := filepath.Join(dir, "device")
	if raw, err := os.ReadFile(file); err == nil && len(raw) == 48 {
		if _, err := hex.DecodeString(string(raw)); err == nil {
			return string(raw), nil
		}
	}
	var data [24]byte
	if _, err := rand.Read(data[:]); err != nil {
		return "", err
	}
	id := hex.EncodeToString(data[:])
	return id, os.WriteFile(file, []byte(id), 0600)
}

type region struct {
	Name, Province string
	Available      bool
	Reason         string `json:"unavailable_reason"`
}

type connection struct {
	ID, Device, Platform, Province, Address, Status string
	Start                                           time.Time  `json:"requested_at"`
	Closed                                          *time.Time `json:"closed_at"`
	End                                             time.Time  `json:"ends_at"`
	Upload, Download                                int64
}
type account struct {
	Start            time.Time `json:"starts_at"`
	Email, Plan      string
	Active           bool
	End              time.Time `json:"ends_at"`
	Max              int       `json:"max_devices"`
	Regions          []region
	Connections      []connection
	Upload, Download int64
}
type lease struct {
	ID, Server, Address, Province, Username, Password string
	End                                               time.Time `json:"ends_at"`
}

func (l lease) validate(province string) error {
	if len(l.Server) > 253 || !domain.MatchString(l.Server) {
		return errNode
	}
	if !uuid.MatchString(l.ID) || l.Username != "rv"+strings.ReplaceAll(l.ID, "-", "") ||
		l.Province != province || !secret.MatchString(l.Password) || !l.End.After(time.Now()) ||
		net.ParseIP(l.Address).To4() == nil {
		return errInvalid
	}
	return nil
}

// Short requests with a fresh connection for /exit so a socket opened on the
// previous route cannot provide the "after" reading.
var httpClient = &http.Client{
	Timeout:       20 * time.Second,
	CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
}

type service struct {
	base, token string
	poll        context.Context
}

func (s service) call(path string, body, out any) error {
	u, err := url.Parse(s.base)
	if err != nil {
		return errInvalid
	}
	method := "GET"
	var raw []byte
	if body != nil {
		method = "POST"
		raw, err = json.Marshal(body)
		if err != nil || len(raw) > 8192 {
			return errInvalid
		}
	}
	req, err := http.NewRequest(method, s.base+"/v2/"+path, bytes.NewReader(raw))
	if err != nil {
		return errInvalid
	}
	if path != "login" {
		req.Header.Set("Authorization", "Bearer "+s.token)
	}
	if body != nil {
		req.Header.Set("Origin", u.Scheme+"://"+u.Host)
		req.Header.Set("Content-Type", "application/json")
	}
	client := httpClient
	if path == "exit" {
		client = &http.Client{Timeout: 7 * time.Second, Transport: &http.Transport{
			Proxy: http.ProxyFromEnvironment, DisableKeepAlives: true,
		}, CheckRedirect: httpClient.CheckRedirect}
	}
	if s.poll != nil {
		req = req.WithContext(s.poll)
	}
	resp, err := client.Do(req)
	if err != nil {
		if s.poll != nil && s.poll.Err() != nil {
			return s.poll.Err()
		}
		if s.base == local {
			return errLocal
		}
		return errOffline
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil || len(data) >= 1<<20 {
		return errInvalid
	}
	if resp.StatusCode != 200 {
		switch resp.StatusCode {
		case 401:
			if path == "login" {
				return errors.New("邮箱或密码不正确，请重新输入。")
			}
			return errExpired
		case 422:
			return errors.New("请检查邮箱和输入格式。")
		case 429:
			return errors.New("请求频繁，请稍后重试。")
		}
		if path == "exit" {
			return errors.New("此服务暂时无法核实公网出口。")
		}
		var failure struct{ Error struct{ Code string } }
		_ = json.Unmarshal(data, &failure)
		switch failure.Error.Code {
		case "device_busy":
			return errors.New("此设备已有连接，请先刷新后断开。")
		case "limit":
			return errors.New("设备名额已满，请先断开其他设备。")
		case "domain_required":
			return errNode
		case "no_capacity":
			return errors.New("暂无可用节点，请稍后刷新。")
		case "inactive", "forbidden_region":
			return errors.New("请检查订阅期限和已开通地区。")
		}
		return errOffline
	}
	if out != nil && json.Unmarshal(data, out) != nil {
		return errInvalid
	}
	return nil
}

type tunnel interface {
	start(lease) error
	stop() error
	connected() bool
}
type client struct {
	api                                 service
	vpn                                 tunnel
	device                              string
	account                             account
	selected                            string
	current                             connection
	online, stale, demo, auto, awaiting bool
	sharedProbe                         bool
	before, after, probe                string
}

func (c client) logged() bool { return c.demo || c.account.Email != "" }
func (c client) active() bool { return c.current.ID != "" }
func (c client) confirmed() bool {
	return c.active() && !c.stale && c.online && c.current.Status == "connected" && c.current.End.After(time.Now())
}
func (c client) name(code string) string {
	for _, r := range c.account.Regions {
		if r.Province == code {
			return r.Name
		}
	}
	return code
}
func (c client) blocked() string {
	switch {
	case c.demo:
		return "离线体验仅展示示例数据，不会更改网络。"
	case c.stale:
		return "上次同步失败。请刷新或检查系统 VPN 设置。"
	case !c.account.Active || !c.account.End.After(time.Now()):
		return "订阅未生效或已到期，请联系管理员。"
	case len(c.account.Regions) == 0:
		return "当前套餐没有开通地区。"
	}
	n := 0
	for _, v := range c.account.Connections {
		if v.Closed == nil {
			n++
		}
	}
	if n >= c.account.Max {
		return "设备名额已满，请先断开其他设备。"
	}
	for _, r := range c.account.Regions {
		if c.selected != r.Province {
			continue
		}
		if r.Available && regionCode.MatchString(r.Province) {
			return ""
		}
		if r.Reason == "domain_required" {
			return errNode.Error()
		}
		return "暂无可用节点，请稍后刷新或请管理员检查节点容量和域名。"
	}
	return "请选择可用地区。"
}
func (c *client) login(email, password string) error {
	if email == "" || password == "" {
		return errors.New("请输入邮箱和密码。")
	}
	var auth struct{ Token string }
	if err := c.api.call("login", map[string]string{"email": email, "password": password}, &auth); err != nil {
		return err
	}
	if !tokenFormat.MatchString(auth.Token) {
		return errInvalid
	}
	c.api.token = auth.Token
	return c.refresh()
}
func (c *client) refresh() error {
	if c.demo {
		return nil
	}
	var a account
	defer func() {
		if c.stale || c.active() && !c.confirmed() {
			c.after, c.probe, c.sharedProbe = "", "", false
		}
	}()
	c.stale = true
	if err := c.api.call("me?platform=windows", nil, &a); err != nil {
		return err
	}
	if a.Email == "" {
		return errInvalid
	}
	var active connection
	selected, first := "", ""
	for _, v := range a.Connections {
		if v.Device == c.device && v.Platform == "windows" && v.Closed == nil {
			if !uuid.MatchString(v.ID) {
				return errInvalid
			}
			active = v
			break
		}
	}
	for _, r := range a.Regions {
		if r.Province == c.selected {
			selected = r.Province
		}
		if first == "" && r.Available {
			first = r.Province
		}
	}
	if selected == "" {
		selected = first
	}
	if selected == "" && len(a.Regions) > 0 {
		selected = a.Regions[0].Province
	}
	c.account = a
	if active.ID != "" {
		selected = active.Province
		c.online = c.vpn.connected()
	} else if c.active() {
		c.resetProbe()
		if err := c.vpn.stop(); err != nil {
			return errClose
		}
		c.online = false
	}
	c.current, c.selected, c.stale = active, selected, false
	if c.awaiting && c.confirmed() {
		c.awaiting = false
		return c.measure()
	}
	return nil
}
func (c *client) connect() error {
	if c.active() || c.demo || c.api.token == "" {
		return errInvalid
	}
	if reason := c.blocked(); reason != "" {
		return errors.New(reason)
	}
	c.after, c.probe, c.sharedProbe = "", "", false
	if c.auto {
		if err := c.measure(); errors.Is(err, errExpired) {
			return err
		}
	}
	var l lease
	err := c.api.call("connections", map[string]string{"device": c.device, "platform": "windows", "province": c.selected}, &l)
	if err != nil {
		// A timed-out response may still have reserved a device slot.
		if !errors.Is(err, errExpired) {
			c.stale = true
		}
		return err
	}
	if !uuid.MatchString(l.ID) {
		c.stale = true
		return errInvalid
	}
	c.current = connection{ID: l.ID, Province: c.selected, Address: l.Address, Status: "pending", End: l.End}
	err = l.validate(c.selected)
	if err == nil {
		err = c.vpn.start(l)
	}
	if err != nil {
		// Do not abandon a reservation when system policy, DNS or consent fails.
		if cleanup := c.disconnect(); cleanup != nil {
			return cleanup
		}
		return err
	}
	c.online = true
	c.awaiting = c.auto
	return c.refresh()
}
func (c *client) resetProbe() {
	c.before, c.after, c.probe, c.awaiting, c.sharedProbe = "", "", "", false, false
}

// Windows keeps a direct host route to the IKEv2 peer. A request to that
// same address cannot tell us which exit unrelated sites will see.
func (s service) exitIP(node string) (string, bool, error) {
	var result struct{ IP string }
	var shared atomic.Bool
	if node != "" {
		ctx := s.poll
		if ctx == nil {
			ctx = context.Background()
		}
		s.poll = httptrace.WithClientTrace(ctx, &httptrace.ClientTrace{
			GotConn: func(info httptrace.GotConnInfo) {
				host, _, err := net.SplitHostPort(info.Conn.RemoteAddr().String())
				if err == nil && net.ParseIP(host).Equal(net.ParseIP(node)) {
					shared.Store(true)
				}
			},
		})
	}
	err := s.call("exit", nil, &result)
	return result.IP, shared.Load(), err
}

func (c *client) measure() error {
	if c.demo || (c.active() && !c.confirmed()) {
		return errInvalid
	}
	if c.active() {
		c.after = ""
	} else {
		c.before = ""
	}
	c.probe = "检测失败，尚未验证实际出口。"
	ip, shared, err := c.api.exitIP(c.current.Address)
	if err != nil {
		return err
	}
	c.sharedProbe = shared && c.active()
	if c.sharedProbe {
		c.probe = "检测服务与节点同址，可让 IPIP 查看出口 IP。"
		return nil
	}
	return c.recordIP(ip)
}

// Only an explicit click on the IPIP button may call this function. The
// independent request has no account credentials, cookies, or referral URL.
func (c *client) verifyIPIP() error {
	if !c.sharedProbe || !c.confirmed() || c.demo {
		return errInvalid
	}
	c.after, c.probe = "", "独立检测暂不可用，可稍后重试。"
	h := &http.Client{Timeout: 7 * time.Second, Transport: &http.Transport{
		Proxy: http.ProxyFromEnvironment, DisableKeepAlives: true,
	}, CheckRedirect: httpClient.CheckRedirect}
	resp, err := h.Get("https://myip.ipip.net/")
	if err != nil {
		return errors.New(c.probe)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 512))
	if err != nil || resp.StatusCode != http.StatusOK || len(raw) == 512 {
		return errors.New(c.probe)
	}
	ip, _, ok := strings.Cut(strings.TrimSpace(string(raw)), "来自于")
	if !ok || !strings.HasPrefix(ip, "当前 IP：") {
		return errors.New(c.probe)
	}
	return c.recordIP(strings.TrimSpace(strings.TrimPrefix(ip, "当前 IP：")))
}

func (c *client) recordIP(ip string) error {
	address := net.ParseIP(ip)
	if address == nil || address.IsPrivate() || !address.IsGlobalUnicast() {
		return errInvalid
	}
	if !c.active() {
		c.before = ip
		c.probe = "已记录连接前的出口。"
		return nil
	}
	c.after = ip
	switch {
	case c.after != c.current.Address:
		c.probe = "出口与节点不符，请检查代理、其他 VPN 或 IPv6。"
	case c.before == "":
		c.probe = "当前出口与节点相符，缺少连接前读数。"
	case c.before == c.after:
		c.probe = "出口与节点相符，但 IP 没有改变。"
	default:
		c.probe = "公网 IP 已切换到所选节点。"
	}
	return nil
}
func (c *client) disconnect() error {
	if !c.active() || c.demo {
		return nil
	}
	before, verify := c.before, c.auto && c.confirmed()
	c.resetProbe()
	stop := c.vpn.stop()
	c.online = false
	var reply struct{ Status string }
	err := c.api.call("connections/"+c.current.ID+"/close", struct{}{}, &reply)
	if err != nil || stop != nil {
		c.stale = true
		if stop != nil {
			return errClose
		}
		return err
	}
	if reply.Status == "closing" {
		c.current.Status = "closing"
		return nil
	}
	c.current = connection{}
	if err := c.refresh(); err != nil {
		return err
	}
	if verify && !c.active() && before != "" {
		if err := c.measure(); errors.Is(err, errExpired) {
			return err
		} else if err != nil {
			c.probe = "已断开，暂时无法检测当前 IP。"
		} else if c.before == before {
			c.probe = "已断开，公网 IP 已恢复。"
		} else {
			c.probe = "已断开，当前 IP 与连接前不同。"
		}
	}
	return nil
}
func (c *client) signout() error {
	if c.active() {
		if err := c.disconnect(); err != nil && !errors.Is(err, errExpired) {
			return err
		}
	}
	var err error
	if c.api.token != "" {
		err = c.api.call("logout", struct{}{}, nil)
	}
	c.clear()
	if err != nil && !errors.Is(err, errExpired) {
		return errors.New("已清除本机登录信息，服务端会话可能尚未撤销。")
	}
	return nil
}
func (c *client) clear() {
	*c = client{api: service{base: c.api.base}, vpn: c.vpn, device: c.device, auto: c.auto}
}
func (c *client) preview() {
	c.clear()
	c.demo = true
	c.selected = "GD"
	c.account = account{Email: "demo@example.invalid", Plan: "双地区月卡 · 示例", Start: time.Now(), Active: true, End: time.Now().Add(30 * 24 * time.Hour),
		Max: 2, Regions: []region{{"广东", "GD", true, ""}, {"上海", "SH", true, ""}}, Upload: 123456789, Download: 987654321}
	closed := time.Now().Add(-20 * time.Minute)
	c.account.Connections = []connection{{Province: "GD", Status: "closed", Platform: "windows", Start: closed.Add(-11 * time.Minute), Closed: &closed, Upload: c.account.Upload, Download: c.account.Download}}
}
func size(value int64) string {
	for _, u := range []struct {
		size int64
		unit string
	}{{1 << 30, "GB"}, {1 << 20, "MB"}, {1 << 10, "KB"}} {
		if value >= u.size {
			return fmt.Sprintf("%.1f %s", float64(value)/float64(u.size), u.unit)
		}
	}
	return fmt.Sprintf("%d B", value)
}
