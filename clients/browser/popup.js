"use strict";
const $ = id => document.getElementById(id);
const ff = typeof browser !== "undefined" && !!browser.proxy?.onRequest;
const api = ff ? browser : chrome;
let state, busy = false;

function notice(text, kind = "wait") {
  $("message").textContent = text;
  $("message").className = kind;
}
function page(settings) {
  $("settings").hidden = !settings;
  $("home").hidden = settings;
  $("manage").textContent = settings ? "返回" : "管理节点";
  notice("");
  if (!settings && state) render(state);
}

function render(s) {
  state = s;
  const {nodes, active, connected, before, current, conflict} = s;
  $("ip").textContent = current?.ip || "尚未检测";
  $("place").textContent = current?.place || "点下方按钮查看公网 IPv4 和地区";
  $("before").textContent = before?.ip || "未记录";
  $("beforePlace").textContent = before?.place || "";
  $("beforePlace").hidden = !before || before.at === current?.at;
  $("stamp").textContent = current ? new Date(current.at).toLocaleTimeString("zh-CN",{hour12:false}) : "";
  $("reset").hidden = !(before || current);
  const canStop = connected || s.pendingRelease;
  $("mark").disabled = canStop;
  $("mark").textContent = before ? "重记初始 IP" : "记录初始 IP";
  $("status").textContent = connected ? "已启用" : conflict ? "其他程序控制" : "未启用";
  $("status").className = connected ? "tag on" : "tag";
  $("manage").disabled = canStop;
  $("switch").textContent = s.pendingRelease ? "清除经纬代理设置" : connected ? "断开并恢复原设置" : nodes.length ? "启用代理并检测" : "添加代理节点";
  $("switch").disabled = !canStop && conflict && !!nodes.length;
  $("switch").className = canStop || !nodes.length ? "wide" : "wide primary";
  $("hint").textContent = connected ? (active?.name || "经纬代理") + " · 仅本浏览器普通窗口，关闭面板仍生效。" :
    s.pendingRelease ? "经纬已失去控制权，请清除残留设置，避免稍后自动接管。" :
    conflict ? "请先处理其他扩展或策略的代理设置。仍可检测出口。" :
    nodes.length ? "仅切换普通浏览窗口。断开时交还代理控制权。" :
    "用系统 VPN 时，先记录初始 IP，连接后再检测。仅浏览器切换需要单独的代理节点。";
  const prev = $("node").value;
  $("node").replaceChildren();
  $("node").hidden = canStop || !nodes.length;
  $("saved").replaceChildren();
  for (const item of nodes) {
    $("node").add(new Option(item.name + " · " + item.host, item.endpoint));
    const row = document.createElement("div"), name = document.createElement("span");
    row.className = "entry";
    name.textContent = item.name + " · " + item.endpoint;
    const remove = document.createElement("button");
    remove.textContent = "删除";
    remove.onclick = () => send("remove", item.endpoint);
    row.append(name,remove);
    $("saved").append(row);
  }
  if (nodes.some(n => n.endpoint === prev)) $("node").value = prev;
  if (s.note) notice(s.note, "warn");
  else if (before && current?.at === before.at) notice("已记录初始 IP，连接后请再检测。");
  else if (current) notice(...JW.verdict(before,current,active?.expected,s.restoring));
  else notice("");
}

async function send(action, data) {
  if (busy) return;
  busy = true;
  const buttons = [...document.querySelectorAll("button,select")];
  for (const b of buttons) b.disabled = true;
  notice(action === "read" ? "" : "正在处理…");
  try {
    const r = await api.runtime.sendMessage({action,data});
    if (!r || r.error) throw Error(r?.error || "服务未响应，请重新打开扩展。");
    buttons.forEach(b => b.disabled = false);
    render(r);
    if (action === "save") {
      $("form").reset();
      page(false);
      $("node").value = data.endpoint;
    }
  } catch (e) {
    buttons.forEach(b => b.disabled = false);
    if (state) render(state);
    else $("switch").disabled = true;
    notice(e.message, "warn");
  } finally { busy = false; }
}

$("manage").onclick = () => page($("settings").hidden);
for (const key of ["check","mark","reset"]) $(key).onclick = () => send(key);
$("form").onsubmit = event => {
  event.preventDefault();
  try {
    send("save", JW.profile({name:$("name").value, endpoint:$("endpoint").value, expected:$("expected").value}));
  } catch (e) { notice(e.message,"warn"); }
};
$("switch").onclick = async () => {
  if (state?.connected || state?.pendingRelease) return send("stop");
  if (!state.nodes.length) return page(true);
  if (ff && !state.permitted) {
    try {
      if (!await api.permissions.request({origins:["http://*/*","https://*/*"]})) {
        notice("未授权网页代理，仍可检测出口。","warn");
        return;
      }
    } catch {
      notice("无法申请网页代理权限，请重新打开扩展再试。","warn");
      return;
    }
  }
  send("start", $("node").value);
};
send("read");
