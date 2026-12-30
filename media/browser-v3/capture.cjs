const { bridge } = require("../../clients/browser/mac-check.cjs"),
  { chromium } = require("playwright"),
  path = require("path"),
  fs = require("fs");
process.umask(0o077);
const ext = path.resolve(__dirname, "../../output/RegionalVPN-chromium"),
  target = process.env.DEMO_TARGET;
if (!target || !fs.existsSync(path.join(ext, "manifest.json"))) {
  console.error("请先构建浏览器助手并设置 DEMO_TARGET。");
  process.exit(1);
}
fs.mkdirSync(path.join(__dirname, "build"), { recursive: true });
const dir =
  fs.mkdtempSync(path.join(__dirname, "build", "capture-")) + path.sep;

(async () => {
  const relay = bridge(target);
  let ctx;
  try {
    const port = await relay.listen();
    ctx = await chromium.launchPersistentContext("", {
      headless: true,
      channel: "chromium",
      recordVideo: { dir, size: { width: 740, height: 1300 } },
      viewport: { width: 370, height: 650 },
      deviceScaleFactor: 2,
      args: [
        "--disable-quic",
        "--disable-background-networking",
        "--disable-extensions-except=" + ext,
        "--load-extension=" + ext,
      ],
    });
    const worker =
      ctx.serviceWorkers()[0] ||
      (await ctx.waitForEvent("serviceworker", { timeout: 15000 }));
    let p = await ctx.newPage();
    p.setDefaultTimeout(15000);
    await p.goto(worker.url().replace("worker.js", "popup.html"));
    await p.getByText("添加代理节点", { exact: true }).click();
    await p.fill("#name", "北京");
    await p.fill("#endpoint", "http://127.0.0.1:" + port);
    await p
      .locator("#expected")
      .evaluate((el) => (el.style.visibility = "hidden"));
    await p.locator("#expected").evaluate((el, ip) => {
      el.value = ip;
    }, target.split("@")[1]);
    // Start the usable recording on a fresh page after setup.
    await p.click("#save");
    await p.waitForSelector("#node");
    const setup = p;
    p = await ctx.newPage();
    p.setDefaultTimeout(15000);
    await p.goto(setup.url());
    await setup.close();
    await setup.video().delete();
    await p.waitForSelector("#node");
    // Mask visible public IPv4 fields before any IP check.
    await p.evaluate(() => {
      const mask = () => {
        for (const k of ["ip", "place", "before", "beforePlace"]) {
          const el = document.getElementById(k),
            v = el.textContent.replace(/(\d+\.\d+)\.\d+\.\d+/g, "$1.••.••");
          if (el.textContent !== v) el.textContent = v;
        }
      };
      new MutationObserver(mask).observe(document.body, {
        subtree: true,
        childList: true,
      });
      mask();
    });
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    async function shot(name) {
      const place = await p.innerText("#place"),
        msg = await p.innerText("#message");
      const expected = {
        before: ["上海", "已记录初始 IP"],
        active: ["北京", "已切换到预期出口"],
        restored: ["上海", "公网 IP 已恢复"],
      }[name];
      if (
        expected &&
        (!place.includes(expected[0]) || !msg.includes(expected[1]))
      )
        throw Error("Unexpected reading");
      const visible = (await p.locator("body").innerText()).replaceAll(
        "127.0.0.1",
        "",
      );
      if (/(?:\d{1,3}\.){3}\d{1,3}/.test(visible)) throw Error("Unmasked IP");
      await p.locator("body").screenshot({ path: dir + name + ".png" });
      console.log(name);
    }
    const ready = () =>
      p.waitForFunction(() => !document.querySelector("#check").disabled);
    await p.waitForSelector("#node");
    await shot("open");
    await wait(2300);
    await p.click("#mark");
    await ready();
    await shot("before");
    await wait(16500);
    for (const name of ["active", "restored"]) {
      const box = await p.locator("#switch").boundingBox();
      await p.mouse.move(box.x + box.width * 0.7, box.y + box.height / 2);
      await p.mouse.down();
      await shot(name + "-down");
      await p.mouse.up();
      await shot(name + "-wait");
      await ready();
      await shot(name);
      if (name === "active") await wait(17500);
    }
    const recording = p.video();
    await p.close();
    await recording.saveAs(dir + "session.webm");
    await recording.delete();
    console.log("本地采集已完成，请检查画面后再替换素材。", path.basename(dir));
  } finally {
    relay.close();
    await ctx?.close();
  }
})().catch(() => {
  console.log("Capture incomplete");
  process.exitCode = 1;
});
