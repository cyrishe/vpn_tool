"use strict";
// Opt-in macOS rehearsal. No system proxy, route or VPN configuration writes.
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const {isIPv4} = require("node:net");
const {once} = require("node:events");
const {spawn, execFileSync} = require("node:child_process");
const {setTimeout: delay} = require("node:timers/promises");

const output = path.resolve(__dirname, "../../output");
const extension = path.join(output, "RegionalVPN-chromium");
const endpoints = new Set(["myip.ipip.net:443", "whois.pconline.com.cn:443"]);
const stages = ["01-before", "02-active", "03-restored"];
const mask = ip => ip.split(".").slice(0, 2).join(".") + ".••.••";

function targetIP(target) {
  const match = /^([a-z_][a-z0-9_-]{0,31})@([0-9.]+)$/.exec(target || "");
  if (!match || !isIPv4(match[2])) throw Error("请用 DEMO_TARGET 指定 SSH 用户名@IPv4，不要填写密码。");
  return match[2];
}

// Only CONNECT to the two literal HTTPS authorities is permitted. No open proxy.
function bridge(target) {
  targetIP(target);
  const children = new Set(), sockets = new Set();
  const server = http.createServer((req, res) => res.writeHead(403, {Connection:"close"}).end());
  server.maxConnections = 16;
  server.on("connection", socket => {
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
    socket.on("error", () => socket.destroy());
    socket.setTimeout(20000, () => socket.destroy());
  });
  server.on("connect", (req, socket, head) => {
    if (!endpoints.has(req.url) || children.size >= 6)
      return socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    const child = spawn("/usr/bin/ssh", [
      "-T", "-F", "/dev/null", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
      "-oUpdateHostKeys=no", "-oConnectTimeout=8", "-oForwardAgent=no",
      "-oForwardX11=no", "-oControlPath=none", "-W", req.url, target
    ], {timeout:45000, stdio:["pipe","pipe","ignore"]});
    children.add(child);
    child.on("error", () => socket.destroy());
    child.on("close", () => { children.delete(child); socket.end(); });
    child.stdin.on("error", () => socket.destroy());
    child.stdout.on("error", () => socket.destroy());
    socket.on("close", () => { if (child.exitCode === null) child.kill(); });
    socket.write("HTTP/1.1 200 Connection Established\r\n\r\n");
    if (head.length) child.stdin.write(head);
    socket.pipe(child.stdin);
    child.stdout.pipe(socket);
  });
  return {
    async listen() {
      server.listen(0, "127.0.0.1");
      await once(server, "listening");
      return server.address().port;
    },
    close() {
      server.close();
      for (const s of sockets) s.destroy();
      for (const c of children) c.kill();
    }
  };
}

function settings(ip) {
  const read = (cmd, args) => execFileSync(cmd, args, {encoding:"utf8", timeout:5000});
  // macOS can cache a more specific destination after the first SSH connection.
  const route = host => {
    const lines = read("/sbin/route", ["-n","get",host]).split("\n")
      .filter(line => /^\s*(interface|gateway):/.test(line));
    if (!lines.some(line => line.includes("interface:"))) throw Error("无法读取出口接口。");
    return lines.join("\n");
  };
  return [read("/usr/sbin/scutil", ["--proxy"]), route(ip), route("default")].join("\n");
}

function parseWeb(bytes) {
  if (bytes.length > 8192) throw Error("检测响应过长。");
  let text;
  try { text = new TextDecoder("utf-8", {fatal:true}).decode(bytes); }
  catch { text = new TextDecoder("gb18030", {fatal:true}).decode(bytes); }
  const data = JSON.parse(text.trim());
  if (typeof data?.ip !== "string" || !isIPv4(data.ip) ||
      typeof data.pro !== "string" || !/^[\u4e00-\u9fff]{2,20}$/.test(data.pro))
    throw Error("没有可验证的 IPv4 或地区。");
  return {ip:data.ip, place:data.pro};
}

async function webCheck(browser) {
  const page = await browser.newPage();
  try {
    const url = "https://whois.pconline.com.cn/ipJson.jsp?json=true&nonce=" + Date.now();
    const response = await page.goto(url, {timeout:15000, waitUntil:"domcontentloaded"});
    if (!response?.ok() || response.url() !== url) throw Error("独立检测失败或发生重定向。");
    return parseWeb(await response.body());
  } finally { await page.close(); }
}

async function snapshot(panel, ctx, index, originalIP) {
  const ready = () => panel.waitForFunction(() => !document.querySelector("#check").disabled);
  await ready();
  if (await panel.locator("#ip").textContent() === "尚未检测") {
    console.log("IPIP 暂时不可用，14 秒后重试一次。");
    await delay(14000);
    await panel.click(index === 0 ? "#mark" : "#check");
    await ready();
  }
  const ip = await panel.locator("#ip").textContent();
  const probe = ip === "尚未检测" ? null : ip;
  const web = await webCheck(ctx);
  const when = new Date().toLocaleTimeString("zh-CN", {hour12:false});
  console.log(stages[index], web.place, mask(web.ip), probe ? "已取得 IPIP 读数" : "IPIP 暂无读数");
  if (probe && (!isIPv4(probe) || probe !== web.ip)) throw Error("两个检测站的 IP 不一致。");
  // Switching triggers a fresh baseline probe. Do not present an incomplete
  // or changed in-panel baseline as a successful before/after comparison.
  const baseline = await panel.locator("#before").textContent();
  if (isIPv4(baseline) && baseline !== (originalIP || web.ip)) throw Error("面板初始 IP 发生变化。");
  let image;
  if (probe && isIPv4(baseline)) {
    // Only the temporary panel is masked, never the underlying measurements.
    const ids = ["ip","before","place","beforePlace"];
    const original = await panel.evaluate(ids => ids.map(id => {
      const el = document.getElementById(id), text = el.textContent;
      el.textContent = text.replace(/\b(\d+\.\d+)\.\d+\.\d+\b/g,"$1.••.••");
      return text;
    }), ids);
    try { image = await panel.locator("body").screenshot(); }
    finally {
      await panel.evaluate(({ids,original}) => ids.forEach((id,i) => {
        document.getElementById(id).textContent = original[i];
      }), {ids,original});
    }
  }
  return {web, probe, when, image};
}

function verify(rows, control, expected) {
  const [before, active, restored] = rows.map(row => row.web.ip);
  if (before === expected || active !== expected) throw Error("未验证切换到目标 IPv4。");
  if (control.ip !== before) throw Error("对照窗口出口改变。");
  if (restored !== before) throw Error("断开后的出口与原始 IPv4 不同。");
  if (rows.some(row => row.probe !== null && row.probe !== row.web.ip))
    throw Error("两个检测站的 IP 不一致。");
  return rows.every(row => row.probe !== null);
}

async function report(browser, rows, control) {
  const page = await browser.newPage({viewport:{width:1100,height:650}, deviceScaleFactor:2});
  try {
    await page.setContent(fs.readFileSync(path.join(__dirname, "mac-report.html"), "utf8"));
    const cards = rows.map(row => ({
      ip:mask(row.web.ip), place:row.web.place, when:row.when,
      note:row.probe ? "两站 IP 一致" : "IPIP 暂无读数"
    }));
    await page.evaluate(({cards, compared, date}) => {
      document.querySelector("time").textContent = date;
      document.querySelectorAll("article").forEach((card,i) => {
        const row = cards[i];
        card.querySelector("h2").textContent = row.place;
        card.querySelector("b").textContent = row.ip;
        card.querySelector("div").textContent = row.when + "　·　" + row.note;
      });
      document.querySelector("aside span").textContent = compared;
    }, {cards, compared:control.place+"　"+mask(control.ip), date:new Date().toLocaleDateString("zh-CN")});
    return {html:await page.content(), png:await page.locator("main").screenshot()};
  } finally { await page.close(); }
}

async function main() {
  const target = process.env.DEMO_TARGET, expected = targetIP(target);
  if (process.platform !== "darwin") throw Error("此脚本仅供 macOS 自测。");
  if (fs.readFileSync(path.join(extension,"defaults.js"),"utf8").trim() !== "const DEFAULTS = [];")
    throw Error("请先构建没有预置节点的 Chromium 扩展。");
  const {chromium} = require("playwright");
  const baseline = settings(expected);
  function checkSettings() {
    if (settings(expected) !== baseline) throw Error("系统代理或出口路由发生变化，请核实网络。");
  }

  const relay = bridge(target);
  const args = ["--disable-background-networking","--no-first-run","--disable-quic"];
  let ctx, control, result, rows, both;
  async function cleanup() {
    relay.close();
    await Promise.all([ctx?.close(),control?.close()]);
  }
  for (const sig of ["SIGINT","SIGTERM","SIGHUP"]) {
    process.once(sig, () => cleanup().finally(() => process.exit(1)));
  }
  try {
    const port = await relay.listen();
    control = await chromium.launch({channel:"chromium",headless:true,args});
    ctx = await chromium.launchPersistentContext("", {
      channel:"chromium", headless:true, deviceScaleFactor:2, viewport:{width:460,height:760},
      args:[...args,"--disable-extensions-except="+extension,"--load-extension="+extension]
    });
    const worker = ctx.serviceWorkers()[0] || await ctx.waitForEvent("serviceworker",{timeout:15000});
    const panel = await ctx.newPage();
    panel.setDefaultTimeout(20000);
    await panel.goto(worker.url().replace("worker.js","popup.html"));
    await panel.getByText("添加代理节点",{exact:true}).click();
    await panel.fill("#name","演示出口");
    await panel.fill("#endpoint","http://127.0.0.1:"+port);
    await panel.fill("#expected",expected);
    await panel.click("#save");
    await panel.waitForSelector("#node");
    await panel.click("#mark");
    const before = await snapshot(panel,ctx,0);
    if (before.web.ip === expected) throw Error("原始出口已是目标 IPv4，无法验证切换。");
    // Space out measurements against public services.
    await delay(20000);
    await panel.click("#switch");
    await panel.getByText("断开并恢复原设置").waitFor();
    let active, compared;
    try {
      active = await snapshot(panel,ctx,1,before.web.ip);
      compared = await webCheck(control);
      checkSettings();
      await delay(20000);
    } finally {
      await panel.click("#switch");
      await panel.getByText("启用代理并检测").waitFor();
    }
    rows = [before, active, await snapshot(panel,ctx,2,before.web.ip)];
    both = verify(rows,compared,expected);
    checkSettings();
    result = await report(control,rows,compared);
  } finally { await cleanup(); }
  checkSettings();
  const out = fs.mkdtempSync(path.join(output, "mac-coexist-"));
  for (const [i,row] of rows.entries()) {
    if (row.image) fs.writeFileSync(path.join(out,stages[i]+".png"),row.image);
  }
  fs.writeFileSync(path.join(out,"report.png"), result.png);
  fs.writeFileSync(path.join(out,"report.html"), result.html);
  console.log(both ? "三个阶段均由两站交叉确认。" : "网页出口已验证，部分阶段缺少 IPIP 读数。");
  if (rows.some(row => !row.image)) console.log("面板读数不完整的阶段已跳过截图。");
  console.log("临时浏览器已关闭，系统代理与路由检查一致。报告目录",out);
}

module.exports = {targetIP, parseWeb, verify, mask, bridge};
if (require.main === module) {
  process.umask(0o077);
  main().catch(error => {
    // Playwright errors may contain paths, addresses or full request URLs.
    const message = error.message || "";
    console.error(/^[\u4e00-\u9fff]/.test(message) ? message : "自测未完成，请检查浏览器依赖、SSH 和检测站可用性。");
    process.exitCode = 1;
  });
}
