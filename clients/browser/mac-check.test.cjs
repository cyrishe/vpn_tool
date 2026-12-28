"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const net = require("node:net");
const {targetIP, parseWeb, verify, mask, bridge} = require("./mac-check.cjs");

const original = "192.0.2.7", expected = "198.51.100.14";
const row = ip => ({web:{ip}, probe:ip});

test("演示目标仅接受用户名和 IPv4，报告隐藏地址后两段", () => {
  assert.equal(targetIP("demo@" + expected), expected);
  assert.equal(mask(expected), "198.51.••.••");
  for (const input of ["", "demo@example.org", "-o@" + expected, "demo:pass@" + expected,
                       "demo@192.0.2.300", "demo@" + expected + ":22", "demo@" + expected + "\n"]) {
    assert.throws(() => targetIP(input), /用户名/);
  }
});

test("独立读数支持 UTF-8 及 GB18030，拒绝异常 IP、地区和超长响应", () => {
  const text = JSON.stringify({ip:original, pro:"上海市"});
  const gb = Buffer.concat([Buffer.from(text.split("上海市")[0]), Buffer.from("c9cfbaa3cad0","hex"), Buffer.from('"}')]);
  for (const input of [Buffer.from(text), gb])
    assert.deepEqual(parseWeb(input), {ip:original, place:"上海市"});
  for (const input of [text.replace(original,"invalid"), text.replace("上海市","<svg>"), " ".repeat(8192)+text])
    assert.throws(() => parseWeb(Buffer.from(input)));
});

test("区分双站一致与部分读数缺失，拒绝错误切换、对照漂移、未恢复及读数冲突", () => {
  const rows = [row(original), row(expected), row(original)];
  const control = {ip:original};
  assert.equal(verify(rows, control, expected), true);
  assert.throws(() => verify(rows, control, original), /目标/);
  assert.throws(() => verify([row(original),row(original),row(original)], control, expected), /目标/);
  assert.throws(() => verify(rows, {ip:expected}, expected), /对照/);
  assert.throws(() => verify([row(original),row(expected),row(expected)], control, expected), /断开/);
  rows[1].probe = original;
  assert.throws(() => verify(rows, control, expected), /不一致/);
  rows[1].probe = null;
  assert.equal(verify(rows, control, expected), false);
});

test("本地中转拒绝普通 HTTP、其他域名、端口及带用户信息的请求", async t => {
  const relay = bridge("demo@" + expected);
  const port = await relay.listen();
  t.after(() => relay.close());
  for (const request of ["GET /", "CONNECT myip.ipip.net.example.org:443",
                         "CONNECT whois.pconline.com.cn:80", "CONNECT a@myip.ipip.net:443",
                         "CONNECT 127.0.0.1:443"]) {
    const socket = net.connect(port, "127.0.0.1");
    socket.setTimeout(2000, () => socket.destroy(Error("timeout")));
    socket.write(request + " HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n");
    let response = "";
    for await (const chunk of socket) response += chunk;
    assert.match(response, /^HTTP\/1\.1 403 /);
  }
});
