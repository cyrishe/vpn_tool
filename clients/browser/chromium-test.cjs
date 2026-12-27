// Test a disposable browser profile only. The local proxy answers just a
// synthetic hostname and never relays a request to the Internet.
const { chromium } = require("playwright");
const http = require("node:http");
const path = require("node:path");
const assert = require("node:assert/strict");
const { once } = require("node:events");
async function server(label) {
  const s = http.createServer((req,res) => {
    res.setHeader("Cache-Control","no-store");
    res.end(req.headers.host.startsWith("jw-web.invalid:") ? label : "unexpected");
  });
  s.on("connect", (_,socket) => socket.destroy());
  s.listen(0,"127.0.0.1");
  await once(s,"listening");
  return s;
}
(async () => {
  const site = await server("original"), proxy = await server("proxied");
  const dir = path.resolve("output/RegionalVPN-chromium");
  let ctx;
  try {
    ctx = await chromium.launchPersistentContext("", {
      channel:"chromium",headless:true,
      args:["--proxy-server=http://127.0.0.1:"+site.address().port,"--disable-extensions-except="+dir,"--load-extension="+dir,
        "--host-resolver-rules=MAP jw-web.invalid 127.0.0.1, MAP myip.ipip.net ~NOTFOUND"]
    });
    const worker = ctx.serviceWorkers()[0] || await ctx.waitForEvent("serviceworker",{timeout:15000});
    const page = await ctx.newPage();
    page.setDefaultTimeout(30000);
    page.on("pageerror",e=>console.error(e.message));
    const home = worker.url().replace("worker.js","popup.html");
    await page.goto(home);
    const tab=await ctx.newPage();
    async function actual(expected) {
      const res = await tab.goto("http://jw-web.invalid:"+site.address().port+"/"+expected+Date.now());
      assert.equal(await res.text(),expected);
      console.log("page route",expected);
    }
    await page.getByText("添加代理节点",{exact:true}).click();
    await page.fill("#name","上海测试");
    await page.fill("#endpoint","http://127.0.0.1:"+proxy.address().port);
    await page.fill("#expected","203.0.113.7");
    await page.click("#save");
    await page.waitForSelector("#node");
    await actual("original");
    await page.click("#switch");
    await page.getByText("断开并恢复原设置").waitFor();
    await page.getByText(/已启用代理，但检测失败/).waitFor();
    await actual("proxied");
    await page.reload();
    await page.getByText("断开并恢复原设置").waitFor();
    await page.click("#switch");
    await page.getByText("启用代理并检测").waitFor();
    await actual("original");
    // Supply deterministic IPIP responses in this test worker only. Page
    // traffic still goes through the two actual loopback proxy servers.
    await worker.evaluate(() => {
      self.fetch = async url => {
        if (url !== "https://myip.ipip.net/") throw new Error("Unexpected destination");
        const {active} = await chrome.storage.session.get("active");
        return new Response(active ? "当前 IP：203.0.113.7 来自于：中国 上海" :
          "当前 IP：192.0.2.7 来自于：中国 四川 成都");
      };
    });
    await page.click("#mark");
    await page.getByText(/已记录初始 IP/).waitFor();
    await page.click("#switch");
    await page.getByText("已切换到预期出口").waitFor();
    await actual("proxied");
    await page.click("#switch");
    await page.getByText("公网 IP 已恢复").waitFor();
    await actual("original");
    // A valid-looking line padded beyond the response limit must not leave
    // the previous successful reading visible.
    await worker.evaluate(() => {
      self.fetch = async () => new Response("当前 IP：192.0.2.7 来自于：中国 四川 成都" + " ".repeat(512));
    });
    await page.click("#check");
    await page.getByText(/检测失败，未验证出口/).waitFor();
    assert.equal(await page.locator("#ip").textContent(),"尚未检测");
    await page.click("#reset");
    await page.getByText("尚未检测").waitFor();
    await page.click("#manage");
    await page.getByText("删除",{exact:true}).click();
    await page.locator(".entry").waitFor({state:"detached"});
    await page.click("#manage");
    await page.getByText("添加代理节点",{exact:true}).waitFor();
    await page.locator("body").screenshot({path:"output/browser-preview.png"});
    console.log("Chromium extension PASS");
  } finally {
    if (ctx) await ctx.close();
    site.close();proxy.close();
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
