"use strict";
let state, step, target;
const api = (path,data) => request("admin/"+path,data);
function tab(selected) {
  for(const key of ["users","nodes","logs"]) {
    $(key).hidden = key !== selected;
    $(key+"Tab").setAttribute("aria-pressed",String(key === selected));
  }
}
for (const key of ["users","nodes","logs"]) $(key+"Tab").onclick=()=>tab(key);

async function refresh() {
  state = await api("status");
  $("acme").hidden = state.acme;
  $("members").replaceChildren(...state.users.map(u=>entry(u.email+" · "+u.plan,
    u.regions.map(r=>r.name).join("、")+" · 到期 "+dateText(u.ends_at)+" · "+(u.paid?"已收 ¥"+(u.amount_fen/100).toFixed(2):"免费")+
    " · ↑ "+volume(u.upload)+"  ↓ "+volume(u.download),
    u.active?"有效":"已失效","调整订阅",()=>edit(u))));
  if (!state.users.length) $("members").append(element("p","暂无账号，开通订阅后用户即可登录。","card"));
  const labels={provisioning:"部署中",ready:"可用",draining:"已暂停",unhealthy:"检查失败",verifying:"验证中"};
  $("inventory").replaceChildren(...state.nodes.map(n=>entry(
    state.provinces[n.province]+" · "+n.address,
    n.name+(n.cohost?" · 后端同机":"")+" · "+(n.endpoint && n.endpoint!==n.address?n.endpoint:"仅 IP")+" · "+n.used+"/"+n.capacity+" 个占用 · 最近检查 "+dateText(n.heartbeat),
    n.state==="ready"&&!n.available?"满载或离线":labels[n.state],
    !n.endpoint?"继续接入":n.state==="draining"?"恢复":"暂停",async()=>{
      if(!n.endpoint) return openWizard(n);
      try { await api("nodes/"+n.id+"/pause",{paused:n.state!=="draining"});await refresh(); }
      catch(e){notice(message(e),"warn");}
    })));
  if(!state.nodes.length) $("inventory").append(element("p","暂无节点。后端所在的服务器也可按同样流程接入。","card"));
  records(state.history,true);
}
$("refresh").onclick=()=>refresh().catch(e=>notice(message(e),"warn"));
$("lock").onclick=()=>location.reload();
// The dedicated admin site serves this page at the proxy prefix with HTTP Basic login.
if (location.pathname.endsWith("/")) {
  $("gate").hidden=true;
  $("desk").hidden=false;
  refresh().catch(e=>notice(message(e),"warn"));
}
$("unlock").onsubmit=async e=>{
  e.preventDefault();
  token=$("token").value.trim();
  $("token").value="";
  try {
    await refresh();
    $("gate").hidden=true;
    $("desk").hidden=$("lock").hidden=false;
  } catch(err) {token="";$("gateError").textContent=message(err);}
};
function edit(u) {
  $("order").reset();
  $("orderError").textContent="";
  $("orderTitle").textContent=u?"调整订阅":"开通订阅";
  $("email").value=u?.email||"";
  $("email").readOnly=!!u;
  $("newPassword").hidden=!!u;
  $("initial").required=!u;
  $("plan").value=u?.plan||"地区月卡";
  $("concurrency").value=u?.max_devices||3;
  $("price").value=(u?.amount_fen||0)/100;
  $("paid").checked=!!u?.paid;
  const expiry=u?.active?new Date(u.ends_at):new Date(Date.now()+30*86400000);
  $("expiry").value=new Date(expiry.getTime()-expiry.getTimezoneOffset()*60000).toISOString().slice(0,16);
  $("choices").replaceChildren(...Object.entries(state.provinces).map(([code,name])=>{
    const label=element("label","","row"), box=element("input");
    box.type="checkbox";box.value=code;box.checked=!!u?.regions.some(r=>r.province===code);
    label.append(box,name);return label;
  }));
  $("subscription").showModal();
}
$("newUser").onclick=()=>edit(null);
$("cancel").onclick=()=>$("subscription").close();
$("subscription").onclose=()=>{$("initial").value="";};
$("order").onsubmit=async event=>{
  event.preventDefault();
  const provinces=[...document.querySelectorAll("#choices input:checked")].map(box=>box.value);
  if (!provinces.length) { $("orderError").textContent="请至少选择一个地区。";return; }
  const button=$("order").querySelector(".primary");
  if(button.disabled)return;
  button.disabled=true;
  try {
    const req=api("memberships",{email:$("email").value.trim(),password:$("initial").value||null,
      plan:$("plan").value,provinces,amount_fen:Math.round(Number($("price").value)*100),paid:$("paid").checked,
      ends_at:new Date($("expiry").value).toISOString(),max_devices:Number($("concurrency").value)});
    $("initial").value="";
    await req;
    $("subscription").close();
    notice("订阅已更新。","good");
    await refresh();
  } catch(e){$("orderError").textContent=message(e);}
  finally {button.disabled=false;}
};
function verifyHost(retry) {
  step = "verify";
  $("details").hidden = true;

  $("verify").hidden = false;
  $("summary").textContent = state.provinces[target.province] + " · " + target.username + "@" + target.address + (target.cohost ? " · 后端同机，部署将修改后端主机网络" : "");
  $("fingerprint").textContent = target.fingerprint;
  $("accept").required = true;
  $("password").required = !retry;
  $("keyHint").textContent = retry ? "已添加公钥可留空。首次登录失败时可重新输入密码。" :
    "仅用于添加公钥，随后使用管理密钥重新登录。";
  $("submit").textContent = retry ? "继续部署" : "部署并注册";
}

function openWizard(node) {
  $("enroll").reset();
  $("province").replaceChildren(...Object.entries(state.provinces).map(([code, name]) => new Option(name, code)));
  $("stepMessage").textContent = "";

  $("details").hidden = false;
  $("verify").hidden = true;
  $("accept").required = $("password").required = false;
  $("submit").textContent = "读取主机指纹";
  step = "inspect";
  if (node) {
    const {address, username, province, capacity, fingerprint, cohost} = node;
    target = {address, username, province, capacity, fingerprint, cohost};
    $("address").value = address;
    verifyHost(true);
  }
  $("wizard").showModal();
}

$("add").onclick = () => openWizard();
$("close").onclick = () => $("wizard").close();
$("wizard").oncancel = event => { if ($("submit").disabled) event.preventDefault(); };
$("wizard").onclose = () => {
  $("enroll").reset();

};

$("enroll").onsubmit = async event => {
  event.preventDefault();
  if ($("submit").disabled) return;
  $("close").disabled = $("submit").disabled = true;
  $("stepMessage").textContent = step === "inspect" ? "正在读取指纹，尚未发送密码…" : "正在验证密钥及部署，请稍候…";
  try {
    if (step === "inspect") {
      target = {cohost: $("cohost").checked, address: $("address").value.trim(), username: $("username").value.trim(),
        province: $("province").value, capacity: Number($("capacity").value)};
      const result = await api("inspect", {address: target.address,cohost:target.cohost});
      target.fingerprint = result.fingerprint;
      $("stepMessage").textContent = "";
      verifyHost(false);
    } else {
      const pending=api("nodes",{...target,domain:$("domain").value.trim().toLowerCase()||null,password:$("password").value||null});
      $("password").value="";
      await pending;
      $("wizard").close();
      await refresh();
      notice("节点已注册，通过服务检查。请用客户端实测出口。","good");
    }
  } catch (error) {
    if (step !== "inspect") {
      $("password").required = false;
      $("keyHint").textContent = "已写入公钥可留空重试，否则请重新输入一次性密码。";
      try { await refresh(); } catch { /* Keep enrollment error visible. */ }
    }
    $("stepMessage").textContent = message(error);
    if (!$("wizard").open) notice(message(error), "warn");
  } finally {
    $("close").disabled = $("submit").disabled = false;
  }
};
