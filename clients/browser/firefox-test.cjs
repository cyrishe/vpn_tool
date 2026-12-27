"use strict";
// Use Firefox's temporary add-on installer and a disposable browser profile.
// Only the test copy gets website access up front to avoid a headless prompt.
const {firefox} = require("playwright");
const fs = require("node:fs"), path = require("node:path"), os = require("node:os");
const http = require("node:http"), {once} = require("node:events");
const assert = require("node:assert/strict");
const {randomUUID} = require("node:crypto");

async function server(label) {
  const s = http.createServer((req,res) => {
    res.setHeader("Cache-Control","no-store");
    res.end(req.headers.host === "jw-web.invalid" ? label : "unexpected");
  });
  s.on("connect", (_,socket) => socket.destroy());
  s.listen(0,"127.0.0.1");
  await once(s,"listening");
  return s;
}

(async () => {
  let ctx, ws;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),"jw-firefox-"));
  const site = await server("original"), proxy = await server("proxied");
  try {
    fs.cpSync("output/RegionalVPN-firefox",dir,{recursive:true});
    const file = path.join(dir,"manifest.json"), manifest = require(file);
    const id = manifest.browser_specific_settings.gecko.id, uuid = randomUUID();
    manifest.host_permissions.push(...manifest.optional_host_permissions);
    delete manifest.optional_host_permissions;
    fs.writeFileSync(file,JSON.stringify(manifest));
    const local = await server("unused"), port = local.address().port;
    local.close();
    ctx = await firefox.launchPersistentContext("",{
      headless:true,timeout:90000,args:["--remote-debugging-port="+port],
      firefoxUserPrefs:{
        "extensions.webextensions.uuids":JSON.stringify({[id]:uuid}),
        "network.proxy.type":1,"network.proxy.http":"127.0.0.1",
        "network.proxy.http_port":site.address().port,
        "network.proxy.ssl":"127.0.0.1","network.proxy.ssl_port":site.address().port
      }
    });
    ws = new WebSocket("ws://127.0.0.1:"+port+"/session");
    await once(ws,"open",{signal:AbortSignal.timeout(10000)});
    let seq=0;
    async function cmd(method,params) {
      ws.send(JSON.stringify({id:++seq,method,params}));
      const [e]=await once(ws,"message",{signal:AbortSignal.timeout(30000)});
      const m=JSON.parse(e.data);
      if(m.error) throw Error(m.message);
      return m.result;
    }
    const session = await cmd("session.new",{capabilities:{}});
    console.log("Firefox",session.capabilities.browserVersion);
    await cmd("webExtension.install",{extensionData:{type:"path",path:dir}});
    const context=(await cmd("browsingContext.getTree",{})).contexts[0].context;
    await cmd("browsingContext.navigate",{context,url:"moz-extension://"+uuid+"/popup.html",wait:"complete"});
    async function run(expression, target=context) {
      const m=await cmd("script.evaluate",{expression,target:{context:target},awaitPromise:true});
      if(m.exceptionDetails) throw Error(m.exceptionDetails.text);
      return m.result.value;
    }
    async function waitFor(predicate) {
      for(let i=0;i<65;i++) {
        if(await run(predicate)) return;
        await new Promise(r=>setTimeout(r,250));
      }
      throw Error(await run("document.body.innerText"));
    }
    const tab=(await cmd("browsingContext.create",{type:"tab",background:true})).context;
    async function actual(expected) {
      await cmd("browsingContext.navigate",{context:tab,url:"http://jw-web.invalid/"+Date.now(),wait:"complete"});
      const label=await run("document.body.innerText",tab);
      console.log("page route",label);
      assert.equal(label,expected);
    }
    await waitFor("!document.querySelector('#switch').disabled");
    await run("document.querySelector('#switch').click(); document.querySelector('#name').value='本机';"+
      "document.querySelector('#endpoint').value='http://127.0.0.1:"+proxy.address().port+"';document.querySelector('#save').click()");
    await waitFor("!document.querySelector('#node').hidden");
    await actual("original");
    // Call the same worker message from the real popup, with site permission already granted.
    await run("document.querySelector('#switch').click()");
    await waitFor("document.querySelector('#status').textContent==='已启用'");
    await actual("proxied");
    await run("document.querySelector('#switch').click()");
    await waitFor("document.querySelector('#status').textContent==='未启用'");
    await actual("original");
    console.log("Firefox extension PASS");
  } finally {
    if(ws) ws.close();
    if(ctx) await ctx.close();
    site.close();proxy.close();
    fs.rmSync(dir,{recursive:true,force:true});
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
