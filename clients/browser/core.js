"use strict";
// Shared by the popup, the service worker, and offline tests.
const JW = (() => {
  function ipv4(s) {
    return typeof s === "string" && s.split(".").length === 4 &&
      s.split(".").every(n => /^(0|[1-9]\d{0,2})$/.test(n) && Number(n) <= 255);
  }

  function profile(data) {
    const name = String(data.name || "").trim();
    const endpoint = String(data.endpoint || "").trim();
    const expected = String(data.expected || "").trim();
    if (!name || name.length > 24 || /[\x00-\x1f\u202a-\u202e\u2066-\u2069]/.test(name))
      throw Error("请填入地区或节点名称，最多 24 个字符。");
    if (!/^(https|http):\/\/[a-z0-9.-]+(?::\d{1,5})?\/?$/i.test(endpoint))
      throw Error("填写 HTTPS 代理地址，不要包含账号、密码、路径或参数。");
    let url;
    try { url = new URL(endpoint); } catch { throw Error("请检查域名和端口。"); }
    const host = url.hostname;
    const local = host === "127.0.0.1" || host === "localhost";
    const protocol = url.protocol.slice(0, -1);
    if (!local && protocol !== "https") throw Error("远程代理必须使用 HTTPS。");
    if (url.port === "0" || host.length > 253 || host.split(".").some(
      x => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(x)))
      throw Error("请检查域名和端口。");
    if (expected && !ipv4(expected)) throw Error("预期出口应为 IPv4，可留空。");
    return {name, endpoint: url.origin, host, port: Number(url.port || (local && protocol === "http" ? 80 : 443)), protocol, expected};
  }

  function reading(text) {
    const m = text.trim().match(/^当前\s*IP\s*[：:]\s*([0-9.]+)\s+来自于\s*[：:]\s*([^<>\r\n]{1,100})$/);
    if (!m || !ipv4(m[1])) throw Error("未取得有效的 IPv4 读数。");
    const place = [...new Set(m[2].trim().split(/\s+/))].join(" · ");
    return {ip: m[1], place, at: Date.now()};
  }

  function verdict(before, now, expected, restored) {
    if (!now) return ["尚未验证当前出口", "wait"];
    if (restored && before) return now.ip === before.ip
      ? ["公网 IP 已恢复", "good"] : ["已断开，出口与原网络不同", "warn"];
    if (expected && expected !== now.ip) return ["出口与预期 IP 不符", "warn"];
    if (!before) return ["已记录当前出口", "wait"];
    if (before.ip === now.ip) return ["公网 IP 没有变化", "warn"];
    return [expected ? "已切换到预期出口" : "公网 IP 已改变，请核对地区", expected ? "good" : "wait"];
  }

  const bypass = ["<local>","localhost","*.localhost","*.local","127.0.0.0/8","10.0.0.0/8",
    "172.16.0.0/12","192.168.0.0/16","169.254.0.0/16","[::1]","fc00::/7","fe80::/10"];
  function skip(host) {
    if (host.startsWith("[")) return /^\[(?:::|f[cd]|fe[89ab])/i.test(host);
    host = host.replace(/\.$/, "");
    if (!host.includes(".") || /\.(localhost|local)$/i.test(host)) return true;
    // A DNS name such as 10.example.org is not a private IP address.
    return ipv4(host) && /^(?:127|10|192\.168|169\.254|172\.(?:1[6-9]|2\d|3[01]))\./.test(host);
  }
  return {profile, reading, verdict, bypass, skip};
})();
if (typeof module !== "undefined") module.exports = JW;
