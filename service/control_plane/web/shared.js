"use strict";
const $ = id => document.getElementById(id);
let token = "";
const launch = new URLSearchParams(location.hash.slice(1));
const loopback = location.hostname === "127.0.0.1" && location.protocol === "http:";
const localKey = loopback && (launch.get("pc") || sessionStorage.getItem("pc"));
if (localKey) {
  sessionStorage.setItem("pc", localKey);
  if (launch.has("device")) sessionStorage.setItem("device",launch.get("device"));
  history.replaceState(null, "", location.pathname);
}

async function request(path, data) {
  const headers = {"Content-Type":"application/json"};
  if (token) headers.Authorization = "Bearer " + token;
  if (localKey) headers["X-Desktop-Session"] = localKey;
  const response = await fetch("./v2/" + path, {
    method: data ? "POST" : "GET", headers,
    credentials: path.startsWith("admin/") && !token ? "same-origin" : "omit", redirect:"error",
    body:data ? JSON.stringify(data) : undefined, signal:timeoutSignal(path === "admin/nodes"?540000:60000)
  });
  const body = await response.json();
  if (!response.ok) {
    if (body.error?.code === "invalid_credentials") throw Error("邮箱或密码不正确。");
    if (body.error?.code === "validation_error") throw Error("请检查必填项、地址和输入格式。");
    if (response.status === 401 && $("gate").hidden) throw Error("登录已过期，请刷新后登录。");
    throw Error(body.error?.message || "服务暂不可用。");
  }
  return body;
}

const message = error => error instanceof TypeError || error instanceof DOMException
  ? "无法访问服务，请检查网络并重试。" : error.message;
function notice(text, tone="") {
  $("notice").className = tone;
  $("notice").textContent = text;
}
const dateText = date => date ? new Date(date).toLocaleString("zh-CN", {hour12:false}) : "—";
const volume = n => n < 1024 ? n+" B" : n < 1048576 ? (n/1024).toFixed(1)+" KB" : (n/1048576).toFixed(2)+" MB";
function element(tag, value="", style="") {
  const el = document.createElement(tag);
  el.textContent = value;
  el.className = style;
  return el;
}
function entry(title, description, label, action, handle) {
  const row = element("div", "", "node");
  const info = element("div");
  info.append(element("strong",title), element("small",description));
  row.append(info,element("span",label));
  if (action) {
    const button = element("button",action);
    button.onclick = handle;
    row.append(button);
  }
  return row;
}
const statuses = {pending:"待连接", connected:"已连接", unconfirmed:"待核实", failed:"未连通", closing:"回收中",closed:"已断开",expired:"已到期"};
function records(rows, admin, terminate) {
  $("records").replaceChildren(...rows.map(c => entry(
    (admin?c.email+" · ":"")+c.node+" · "+c.platform,
    (c.connected_at?"连接 "+dateText(c.connected_at):"申请 "+dateText(c.requested_at))+
      (c.closed_at?" 至 "+dateText(c.closed_at):"")+" · ↑ "+volume(c.upload)+"  ↓ "+volume(c.download),
    statuses[c.status], !admin && !c.closed_at ? "结束连接" : "", () => terminate(c)
  )));
  if (!rows.length) $("records").append(element("p","暂无连接记录"));
}
