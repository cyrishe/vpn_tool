"use strict";
if (typeof importScripts === "function") importScripts("core.js", "defaults.js");
const ff = typeof browser !== "undefined" && !!browser.proxy?.onRequest;
const api = ff ? browser : chrome;
const {local, session} = api.storage;
const owned = "controlled_by_this_extension";
const scope = "regular_only";
const allowed = {origins:["http://*/*","https://*/*"]};

// Firefox supports HTTPS proxy selection per web request. Do not access
// page content, keep a URL log or forward private-window traffic.
if (ff) {
  api.proxy.onRequest.addListener(async req => {
    if (req.incognito || JW.skip(new URL(req.url).hostname)) return undefined;
    const {active} = await session.get("active");
    if (!active) return undefined;
    const p = JW.profile(active);
    return {type:p.protocol, host:p.host, port:p.port};
  }, {urls:allowed.origins});
}

async function status() {
  const {nodes = DEFAULTS} = await local.get("nodes");
  const {active, before, current, restoring} = await session.get(null);
  const settings = await api.proxy.settings.get({});
  let connected = ff ? !!active : settings.levelOfControl === owned;
  const permitted = !ff || await api.permissions.contains(allowed);
  if (ff && connected && !permitted) {
    await session.remove(["active","current"]);
    connected = false;
  }
  return {nodes, connected, permitted, pendingRelease:!ff && !!active && !connected, active:connected ? active : null, before,
    current:active && !connected ? null : current, restoring,
    conflict:!connected && !["controllable_by_this_extension",owned].includes(settings.levelOfControl)};
}

async function badge() {
  const {connected} = await status();
  await api.action.setBadgeBackgroundColor({color:"#037962"});
  await api.action.setBadgeText({text:connected ? "ON" : ""});
}

async function release() {
  // Only remove this extension's own entry. Never force "direct" or write
  // back a copy of a system/enterprise configuration.
  if (!ff) await api.proxy.settings.clear({scope});
  await session.remove(["active","current"]);
  await session.set({restoring:true});
  await badge();
}

async function sample() {
  const response = await fetch("https://myip.ipip.net/", {
    credentials:"omit", cache:"no-store", redirect:"error",
    referrerPolicy:"no-referrer", signal:AbortSignal.timeout(6500)
  });
  if (!response.ok) throw Error("probe");
  const reader = response.body.getReader();
  const bytes = new Uint8Array(512);
  let size = 0;
  while (true) {
    const {value, done} = await reader.read();
    if (done) break;
    if (size + value.length > bytes.length) {
      await reader.cancel();
      throw Error("probe");
    }
    bytes.set(value, size);
    size += value.length;
  }
  return JW.reading(new TextDecoder("utf-8", {fatal:true}).decode(bytes.subarray(0,size)));
}

async function measure(baseline) {
  await session.remove(baseline ? ["before","current","restoring"] : ["current"]);
  try {
    const current = await sample();
    await session.set(baseline ? {before:current,current} : {current});
    return "";
  } catch {
    return "检测失败，未验证出口。请检查网络后重试。";
  }
}

async function dispatch({action, data}) {
  if (action === "stop") {
    await release();
    return measure(false);
  }
  const s = await status();
  if (action === "read") return "";
  if (action === "check") return measure(false);
  if (action === "reset") {
    await session.remove(["before","current","restoring"]);
    return "";
  }
  if (s.connected || s.pendingRelease) throw Error("请先断开当前代理。");
  if (action === "mark") return measure(true);
  if (action === "save") {
    const p = JW.profile(data);
    const nodes = s.nodes.filter(n => n.endpoint !== p.endpoint);
    if (nodes.length >= 32) throw Error("最多可保存 32 个节点。");
    await local.set({nodes:[p,...nodes]});
    return "";
  }
  if (action === "remove") {
    await local.set({nodes:s.nodes.filter(p => p.endpoint !== data)});
    return "";
  }
  if (action !== "start") throw Error("无效操作。");
  if (s.conflict) throw Error("代理受其他扩展或策略控制，请先检查。");
  if (ff && !await api.permissions.contains(allowed)) throw Error("需要网页代理权限。");
  const p = JW.profile(s.nodes.find(n => n.endpoint === data) || {});
  const problem = await measure(true);
  if ((await status()).conflict) throw Error("代理设置已由其他程序接管。");
  try {
    await session.set({active:p, restoring:false, current:null});
    if (!ff) {
      const server = {scheme:p.protocol,host:p.host,port:p.port};
      await api.proxy.settings.set({scope,value:{mode:"fixed_servers",rules:{
        singleProxy:server,bypassList:JW.bypass
      }}});
      const applied = await api.proxy.settings.get({});
      if (applied.levelOfControl !== owned || applied.value.mode !== "fixed_servers")
        throw Error("control");
    }
    await badge();
  } catch {
    await release();
    throw Error("无法设置代理，已取消此次操作。");
  }
  const after = await measure(false);
  return after ? "已启用代理，但检测失败。网页打不开时请点断开。" :
    problem ? "连接前的检测失败，仅显示当前出口。" : "";
}

let queue = Promise.resolve();
api.runtime.onMessage.addListener((msg,sender,reply) => {
  if (sender.id !== api.runtime.id || sender.url !== api.runtime.getURL("popup.html")) return;
  const job = async () => {
    try {
      const note = await dispatch(msg);
      reply({...await status(), note});
    } catch (err) {
      reply({error:err.message});
    }
  };
  queue = queue.then(job,job);
  return true;
});
api.runtime.onStartup.addListener(async () => {
  if (!ff && !(await session.get("active")).active) await api.proxy.settings.clear({scope});
  await badge();
});
if (ff) {
  // A revoked permission must not leave a route that reactivates on regrant.
  api.permissions.onRemoved.addListener(async ({origins = []}) => {
    if (origins.length && !await api.permissions.contains(allowed)) {
      await session.remove(["active","current"]);
      await badge();
    }
  });
} else api.proxy.settings.onChange.addListener(badge);
