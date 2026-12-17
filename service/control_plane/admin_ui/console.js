"use strict";

const byId = (id) => document.getElementById(id);
byId("local-login").hidden = !["localhost", "127.0.0.1"].includes(location.hostname) || location.port !== "8018";
const formValues = (form) => Object.fromEntries(new FormData(form));
const pageSize = 50;
const offsets = { node: 0, region: 0 };
let token = "";
let credential = null;
let enrolledNode = null;
let nodeFilter = "";
let editingRegion = null;
let busy = false;
let currentAccount = null;
let nodeRequest = 0;

function notice(message = "", error = false) {
  const target = byId("notice");
  target.textContent = message;
  target.classList.toggle("error", error);
  target.hidden = !message;
}

function selectPanel(panel) {
  for (const button of document.querySelectorAll("[data-panel]")) {
    const selected = button.dataset.panel === panel;
    if (selected) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
    byId(button.dataset.panel).hidden = !selected;
  }
}

function clearCredential() {
  credential = null;
  enrolledNode = null;
  byId("agent-status").textContent = "";
  byId("enable-node").hidden = true;
  byId("credential-panel").hidden = true;
}

function resetRegion() {
  editingRegion = null;
  const form = byId("region-form");
  form.reset();
  form.elements.code.disabled = false;
  byId("region-form-title").textContent = "新增地域";
}

function lock() {
  token = "";
  nodeRequest++;
  clearAccount();
  byId("node-summary").textContent = "";
  clearCredential();
  resetRegion();
  for (const form of document.forms) form.reset();
  for (const id of ["node-rows", "region-rows", "region-codes", "node-pages", "region-pages", "account-summary"]) {
    byId(id).replaceChildren();
  }
  byId("login-panel").hidden = false;
  byId("console").hidden = true;
  byId("logout").hidden = true;
  byId("bootstrap-result").hidden = true;
  byId("bootstrap-key").hidden = true;
  byId("bootstrap-key").querySelector("code").textContent = "";
  offsets.node = offsets.region = 0;
  nodeFilter = "";
  renderPreparation();
  notice();
}

async function adminRequest(path, method = "GET", body) {
  const sentToken = token;
  const response = await fetch("/admin/api/" + path, {
    method,
    headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
  });
  if (sentToken !== token) {
    throw new Error(response.status === 401 ? "请输入有效的管理员访问密钥。" : "登录状态已变化，请重新登录。");
  }
  if (response.status === 401) lock();
  if (!response.ok) {
    const result = await response.json();
    const fields = result.error?.details?.map((item) => item.loc.at(-1)).join("、");
    throw new Error(fields ? "请检查字段 " + fields : (result.error?.message ?? "请求失败。"));
  }
  return response;
}

async function api(path, method = "GET", body) {
  return (await adminRequest(path, method, body)).json();
}

async function run(action, button) {
  if (busy) return;
  busy = true;
  if (button) button.disabled = true;
  byId("logout").disabled = true;
  notice();
  try {
    await action();
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    if (button) button.disabled = false;
    byId("logout").disabled = false;
  }
}

function onSubmit(id, action) {
  const form = byId(id);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(() => action(form), event.submitter);
  });
}

function actionButton(title, action, style = "subtle") {
  const button = document.createElement("button");
  button.type = "button";
  button.className = style;
  button.textContent = title;
  button.addEventListener("click", () => run(action, button));
  return button;
}

function row(values) {
  const result = document.createElement("tr");
  for (const value of values) {
    const cell = result.insertCell();
    if (value instanceof Node) cell.append(value);
    else cell.textContent = value;
  }
  return result;
}

function renderRows(id, rows, columns, message) {
  const tbody = byId(id);
  tbody.replaceChildren(...rows);
  if (!rows.length) {
    const cell = tbody.insertRow().insertCell();
    cell.colSpan = columns;
    cell.textContent = message;
  }
}

function badge(text, tone) {
  const element = document.createElement("span");
  element.className = "state " + tone;
  element.textContent = text;
  return element;
}

function paginate(kind, count, reload) {
  const previous = actionButton("上一页", async () => reload(Math.max(0, offsets[kind] - pageSize)));
  const next = actionButton("下一页", async () => reload(offsets[kind] + pageSize));
  previous.disabled = offsets[kind] === 0;
  next.disabled = count < pageSize;
  const label = document.createElement("span");
  label.textContent = "第 " + (offsets[kind] / pageSize + 1) + " 页";
  byId(kind + "-pages").replaceChildren(previous, label, next);
}

function nodeStatus(node) {
  const states = {
    provisioning: "等待 Agent",
    verifying: "待核验",
    ready: "可接单",
    draining: "排空中",
    unhealthy: "不健康",
    terminated: "已退役",
  };
  if (node.status === "ready" && !node.accepting_connections) {
    if (!node.simulated && node.heartbeat_age_seconds >= 30) return badge("心跳超时", "attention");
    if (node.current_peers >= node.capacity) return badge("容量已满", "attention");
    return badge("暂停调度", "attention");
  }
  return badge(states[node.status] ?? node.status, node.accepting_connections ? "good" : "");
}

function nodeActions(node) {
  const buttons = document.createElement("div");
  async function change(action, message) {
    if (message && !window.confirm(message)) return;
    await api("nodes/" + node.id + "/state", "POST", { action });
    await loadNodes();
    notice("已更新节点 " + node.name + " 的状态。");
  }
  if (["verifying", "draining"].includes(node.status) && (node.simulated || node.heartbeat_age_seconds < 30)) {
    buttons.append(actionButton("上线", () => change("online", "已核验这个节点的 UDP 和实际出口，可以接收用户连接？")));
  }
  if (node.status === "ready") {
    buttons.append(actionButton("排空", () => change("drain", "停止向此节点分配新连接，保留现有连接？")));
  }
  if (node.status !== "terminated") {
    buttons.append(actionButton("退役", () => change("retire", "退役会撤销节点凭证并释放现有连接。确定退役？"), "danger"));
  }
  return buttons;
}

async function loadNodes(offset = offsets.node) {
  const request = ++nodeRequest;
  const query = new URLSearchParams({ offset });
  if (nodeFilter) query.set("region", nodeFilter);
  const nodes = await api("nodes?" + query);
  if (request !== nodeRequest || !token) return;
  offsets.node = offset;
  const accepting = nodes.filter(node => node.accepting_connections);
  const available = accepting.reduce((sum, node) => sum + node.capacity - node.current_peers, 0);
  byId("node-summary").textContent = "本页可接单 " + accepting.length + " / " + nodes.length +
    " · 剩余名额 " + available + " · " + new Date().toLocaleTimeString() + " 更新";
  renderRows("node-rows", nodes.map((node) => row([
    node.name, node.region, node.endpoint, nodeStatus(node),
    node.simulated ? "模拟节点" : node.heartbeat_age_seconds === null ? "尚未连接" : node.heartbeat_age_seconds + " 秒前",
    node.current_peers + " / " + node.capacity, nodeActions(node),
  ])), 7, "当前没有节点。");
  paginate("node", nodes.length, loadNodes);
}

let polling = false;
setInterval(async () => {
  if (busy || polling || !token || document.hidden || byId("nodes").hidden ||
      !byId("live-nodes").checked || byId("node-rows").contains(document.activeElement)) return;
  polling = true;
  try { await loadNodes(); }
  catch {
    if (token) byId("node-summary").textContent = "刷新失败，列表可能已过时。请手动刷新。";
  } finally { polling = false; }
}, 15000);

function editRegion(region) {
  const form = byId("region-form");
  editingRegion = region;
  form.elements.code.value = region.code;
  form.elements.code.disabled = true;
  form.elements.name.value = region.name;
  form.elements.province_code.value = region.province_code;
  form.elements.is_enabled.checked = region.is_enabled;
  byId("region-form-title").textContent = "编辑 " + region.name;
  byId("region-editor").open = true;
  form.elements.name.focus();
}

async function loadRegions(offset = offsets.region) {
  const regions = await api("regions?" + new URLSearchParams({ offset }));
  offsets.region = offset;
  byId("region-codes").replaceChildren(...regions.map((region) => new Option(region.name, region.code)));
  renderRows("region-rows", regions.map((region) => row([
    region.name, region.code, region.province_code,
    badge(region.is_enabled ? "已开放" : "已停用", region.is_enabled ? "good" : ""),
    actionButton("编辑", () => editRegion(region)),
  ])), 5, "当前没有地域。");
  paginate("region", regions.length, loadRegions);
}

async function loadBootstrapAvailability() {
  const result = await api("gateway-bootstrap");
  byId("bootstrap-node").hidden = !result.enabled;
  byId("bootstrap-disabled").hidden = result.enabled;
}

function clearAccount() {
  currentAccount = null;
  byId("account-summary").hidden = true;
  byId("account-summary").textContent = "";
  byId("renewal").hidden = true;
  byId("account-devices").hidden = true;
  byId("device-rows").replaceChildren();
  byId("device-summary").textContent = "";
  const form = byId("grant");
  form.elements.password.value = "";
  form.elements.regions.value = "";
}

function showAccount(account) {
  const form = byId("grant");
  if (!token || form.elements.email.value.trim().toLowerCase() !== account.email) return;
  currentAccount = account;
  const summary = byId("account-summary");
  const expiration = account.expires_at ? new Date(account.expires_at).toLocaleString() + " 到期" : "无生效授权";
  summary.textContent = [account.email, account.status === "active" ? "正常" : "停用", expiration,
    account.regions.join("、")].filter(Boolean).join(" · ");
  summary.hidden = false;
  form.elements.regions.value = account.regions.join(", ");
  form.elements.password.value = "";
  byId("renewal").hidden = account.status !== "active" || !account.expires_at;
  byId("account-devices").hidden = false;
  byId("device-summary").textContent = "已登记设备 " + account.devices.length +
    (account.max_devices ? " / " + account.max_devices : "");
  renderRows("device-rows", account.devices.map(device => {
    const allocations = document.createElement("div");
    for (const assignment of device.allocations) {
      const entry = document.createElement("div");
      const state = {pending: "等待节点", ready: "待客户端确认", active: "已分配", draining: "排空中"};
      entry.textContent = [assignment.region, assignment.gateway, state[assignment.state] ?? assignment.state].join(" · ");
      allocations.append(entry);
    }
    const release = actionButton("释放连接", async () => {
      if (currentAccount !== account ||
          !window.confirm("释放 " + account.email + " 的设备「" + device.name + "」的全部连接？")) return;
      const result = await api("accounts/devices/" + device.id + "/disconnect", "POST", {
        email: account.email, assignment_ids: device.allocations.map(item => item.id),
      });
      showAccount(result);
      notice("中心已释放连接。网关将在同步或租约到期后移除配置。");
      await loadNodes();
    }, "danger");
    return row([device.name + " · " + device.platform, new Date(device.last_seen_at).toLocaleString(),
      device.allocations.length ? allocations : "未分配", device.allocations.length ? release : "—"]);
  }), 4, "此账号尚未登记设备。");
}

onSubmit("login", async (form) => {
  token = form.elements.token.value.trim();
  form.reset();
  try {
    // Authenticate once before launching the remaining requests.
    await loadNodes();
    await Promise.all([loadRegions(), loadBootstrapAvailability()]);
    selectPanel("nodes");
    byId("login-panel").hidden = true;
    byId("console").hidden = false;
    byId("logout").hidden = false;
  } catch (error) {
    lock();
    throw error;
  }
});
byId("logout").addEventListener("click", lock);
for (const button of document.querySelectorAll("[data-panel]")) {
  button.addEventListener("click", () => selectPanel(button.dataset.panel));
}
byId("refresh-nodes").addEventListener("click", (event) => run(loadNodes, event.currentTarget));
byId("refresh-regions").addEventListener("click", (event) => run(loadRegions, event.currentTarget));
onSubmit("filter-nodes", async (form) => {
  nodeFilter = form.elements.region.value.trim();
  await loadNodes(0);
});

function validIPv4(value) {
  const parts = value.split(".");
  return parts.length === 4 && parts.every((part) => /^(0|[1-9][0-9]{0,2})$/.test(part) && Number(part) <= 255);
}

onSubmit("bootstrap-node", async (form) => {
  const ip = form.elements.ip.value.trim();
  const region = form.elements.region.value.trim();
  if (!validIPv4(ip)) throw new Error("请输入有效的节点公网 IPv4。");
  const status = byId("bootstrap-result");
  const key = byId("bootstrap-key");
  key.hidden = true;
  status.hidden = false;
  status.textContent = "正在连接 " + ip + " 并安装节点，首次安装可能需要几分钟。";
  try {
    const result = await api("gateway-bootstrap", "POST", { ip, region });
    let node = result.node;
    key.querySelector("code").textContent = result.public_key;
    key.hidden = false;
    status.textContent = node.name + " 已登记，正在等 Agent 心跳。";
    for (let count = 0; node.status === "provisioning" && count < 5; count++) {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      node = await api("nodes/" + node.id);
    }
    status.textContent = node.name + (node.status === "verifying" ? " 已收到心跳。请核验后在节点列表点击上线。" :
      node.status === "ready" ? " 已上线。" :
      node.status === "provisioning" ? " 已登记，等待心跳。请稍后刷新节点列表。" :
      " 已登记。请在节点列表查看当前状态。");
    nodeFilter = region;
    byId("filter-nodes").elements.region.value = region;
    await loadNodes(0);
  } catch (error) {
    status.textContent = "本次接入未完成。请按提示处理，再用同一 IP 和地域重试。";
    await loadNodes(0).catch(() => {});
    throw error;
  }
});

function centerOrigin(value) {
  if (!/^https:\/\/[a-z0-9.-]+(?::[0-9]{1,5})?\/?$/i.test(value)) return "";
  try {
    const url = new URL(value);
    if (url.hostname === "localhost" || url.hostname.startsWith("127.") || url.port === "0") return "";
    return url.origin;
  } catch {
    return "";
  }
}

function command(id, lines, canCopy = true) {
  byId(id).textContent = lines.join("\n");
  document.querySelector('[data-copy="' + id + '"]').disabled = !canCopy;
}

function renderPreparation() {
  const ip = byId("enroll").elements.ip.value.trim();
  const valid = validIPv4(ip);
  const host = "ubuntu@" + (valid ? ip : "节点公网IPv4");
  command("prepare-mac", [
    'scp "$HOME/Downloads/regional-vpn-gateway.tar.gz" ' + host + ': &&',
    'ssh ' + host,
  ], valid);
  command("prepare-ubuntu", [
    'mkdir -p "$HOME/regional-vpn-gateway" &&',
    'tar -xzf "$HOME/regional-vpn-gateway.tar.gz" -C "$HOME/regional-vpn-gateway" &&',
    'cd "$HOME/regional-vpn-gateway" &&',
    'sudo bash scripts/setup-wireguard-gateway.sh',
  ]);
}

function renderAgentSetup() {
  if (!enrolledNode) return;
  const filename = "gateway-" + enrolledNode.name + ".json";
  const host = "ubuntu@" + enrolledNode.endpoint.split(":")[0];
  const local = '"$HOME/Downloads/' + filename + '"';
  const center = centerOrigin(byId("center-url").value.trim());
  command("agent-mac", [
    "chmod 600 " + local + " &&",
    "scp " + local + " " + host + ":" + filename,
  ]);
  command("agent-ubuntu", [
    'cd "$HOME/regional-vpn-gateway" &&',
    'sudo bash scripts/install-wireguard-agent.sh ' + (center || "https://中心公网地址") + ' "$HOME/' + filename + '"',
  ], Boolean(center));
}

function downloadFile(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId("enroll").elements.ip.addEventListener("input", renderPreparation);
renderPreparation();
byId("center-url").addEventListener("input", renderAgentSetup);
byId("download-gateway").addEventListener("click", (event) => run(async () => {
  const response = await adminRequest("gateway-bundle");
  downloadFile(await response.blob(), "regional-vpn-gateway.tar.gz");
}, event.currentTarget));
for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(byId(button.dataset.copy).textContent);
      notice("已复制命令。");
    } catch {
      notice("请选中命令并手动复制。", true);
    }
  });
}

onSubmit("enroll", async (form) => {
  if (credential) throw new Error("请先保存或关闭上一个节点凭证。");
  const payload = formValues(form);
  const ip = payload.ip.trim();
  if (!validIPv4(ip)) throw new Error("请输入有效的节点公网 IPv4。");
  payload.endpoint = ip + ":51820";
  delete payload.ip;
  for (const name of ["name", "region", "public_key"]) payload[name] = payload[name].trim();
  payload.capacity = Number(payload.capacity);
  const result = await api("nodes", "POST", payload);
  credential = result.credential;
  enrolledNode = result.node;
  form.reset();
  renderPreparation();
  byId("node-enrollment").open = false;
  byId("center-url").value = centerOrigin(location.origin);
  byId("local-center-hint").hidden = Boolean(centerOrigin(location.origin));
  renderAgentSetup();
  byId("agent-status").textContent = "等待 Agent 首次连接。";
  byId("credential-panel").hidden = false;
  await loadNodes(0);
  notice("节点已登记。请保存凭证并启动 Agent。");
});
byId("close-credential").addEventListener("click", clearCredential);
byId("download-credential").addEventListener("click", () => {
  if (credential) {
    const blob = new Blob([JSON.stringify(credential, null, 2) + "\n"], { type: "application/json" });
    downloadFile(blob, "gateway-" + enrolledNode.name + ".json");
  }
});
byId("check-agent").addEventListener("click", (event) => run(async () => {
  const node = await api("nodes/" + enrolledNode.id);
  const verifying = node.status === "verifying" && node.heartbeat_age_seconds !== null && node.heartbeat_age_seconds < 30;
  byId("enable-node").hidden = !verifying;
  byId("agent-status").textContent = verifying ? "已收到心跳，节点待核验。" :
    node.status === "ready" ? "节点已上线。" :
    node.status === "terminated" ? "节点已退役。" : "未收到近期心跳，请在新机器检查 Agent 日志。";
  await loadNodes();
}, event.currentTarget));
byId("enable-node").addEventListener("click", (event) => run(async () => {
  if (!window.confirm("已核对云安全组和公网出口，允许此节点接收连接？")) return;
  await api("nodes/" + enrolledNode.id + "/state", "POST", { action: "online" });
  byId("enable-node").hidden = true;
  byId("agent-status").textContent = "节点已上线。请用客户端连接该地域验证出口。";
  await loadNodes();
}, event.currentTarget));

onSubmit("region-form", async (form) => {
  const payload = formValues(form);
  payload.is_enabled = form.elements.is_enabled.checked;
  if (editingRegion) {
    if (editingRegion.is_enabled && !payload.is_enabled &&
        !window.confirm("停用地域会停止调度并释放当前连接。确定停用？")) return;
    await api("regions/" + editingRegion.code, "PUT", payload);
  } else {
    await api("regions", "POST", payload);
  }
  resetRegion();
  byId("region-editor").open = false;
  await Promise.all([loadRegions(0), loadNodes()]);
  notice("已保存地域。");
});
byId("reset-region").addEventListener("click", resetRegion);
byId("lookup-account").addEventListener("click", (event) => {
  const input = byId("grant").elements.email;
  if (!input.reportValidity()) return;
  run(async () => showAccount(await api("accounts/lookup", "POST", { email: input.value })), event.currentTarget);
});
byId("grant").elements.email.addEventListener("input", clearAccount);
onSubmit("renew-form", async () => {
  const account = currentAccount;
  const input = byId("renew-days");
  if (!account?.expires_at || !input.reportValidity()) return;
  const days = input.valueAsNumber;
  if (!Number.isInteger(days)) throw new Error("请输入续期天数。");
  const end = new Date(Date.parse(account.expires_at) + days * 86400000);
  if (!window.confirm("将 " + account.email + " 续期至 " + end.toLocaleString() + "？")) return;
  showAccount(await api("accounts/renew", "POST", {email: account.email, expires_at: account.expires_at, days}));
  notice("已按原到期日续期，地域保持不变。");
});
onSubmit("grant", async (form) => {
  const values = formValues(form);
  const payload = {
    email: values.email,
    regions: values.regions.split(/[\s,，]+/).filter(Boolean),
    days: Number(values.days),
  };
  if (values.password) payload.password = values.password;
  if (!window.confirm("确定替换 " + payload.email + " 的地域及有效期？")) return;
  form.elements.password.value = "";
  showAccount(await api("accounts/grant", "PUT", payload));
  notice("已保存账号授权。");
});
