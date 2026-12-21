"use strict";
let account, current, baseline, prior, automatic, busy=false;
const apple = window.webkit?.messageHandlers?.regional;
const platform = () => localKey ? "windows" : apple ? (navigator.userAgent.includes("Macintosh") && navigator.maxTouchPoints<2 ? "macos":"ios") : window.regionalPort ? "android":"browser";
const device = window.regionalDevice || (localKey && sessionStorage.getItem("device")) ||
  localStorage.getItem("regionalDevice") || Array.from(crypto.getRandomValues(new Uint8Array(16)),
    b=>b.toString(16).padStart(2,"0")).join("");
localStorage.setItem("regionalDevice",device);
window.addEventListener("message", event => {
  if (event.data === "regional-port" && event.ports.length && !event.source && !window.regionalPort) {
    window.regionalPort = event.ports[0];
    if (account) draw();
  }
});

async function vpn(action, profile={}) {
  if(platform()==="browser") return;
  if(localKey) return request("desktop/"+action, {id:profile.id});
  const command=JSON.stringify({action,server:profile.server,username:profile.username,password:profile.password});
  const result = await new Promise((resolve,reject)=>{
    const timer = setTimeout(()=>reject(Error("系统授权超时。请检查 VPN 设置。")),60000);
    const done = value=>{clearTimeout(timer);resolve(value);};
    if(apple) {
      window.regionalResponse=done;
      apple.postMessage(command);
    } else {
      window.regionalPort.onmessage=event=>done(event.data);
      window.regionalPort.postMessage(command);
    }
  });
  if(result!=="ok") throw Error("系统 VPN 未能启动，请确认授权和网络设置。");
}

function draw() {
  const previous=$("region").value;
  current=account.connections.find(c=>c.device===device && !c.closed_at);
  $("plan").textContent=(account.plan||"暂无订阅")+" · "+(account.active?"生效中":"未生效");
  $("member").textContent=account.email;
  const shortDate=value=>value?new Date(value).toLocaleString("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}):"—";
  $("dates").textContent="有效期　"+shortDate(account.starts_at)+" 至 "+shortDate(account.ends_at);
  $("regions").textContent="开通地区　"+(account.regions.map(r=>r.name).join("、")||"暂无");
  $("traffic").textContent="累计 ↑ "+volume(account.upload)+"　↓ "+volume(account.download);
  const available=account.regions.filter(r=>r.available);
  $("region").replaceChildren(...account.regions.map(r=>{
    const option=new Option(r.name+(r.available?"":" · 暂不可用"),r.province);
    option.disabled=!r.available;
    return option;
  }));
  $("region").value=available.find(r=>r.province===previous)?.province||available[0]?.province||"";
  $("region").hidden=!!current||!account.regions.length;
  $("connect").hidden=!!current;
  $("disconnect").hidden=!current;
  $("mode").textContent=platform()==="browser"?"系统 VPN · 手动设置":"系统 VPN · IKEv2";
  $("connect").textContent=platform()==="browser"?"获取连接配置":"连接";
  $("connect").disabled=busy||!account.active||!available.length;
  $("current").textContent=current ? (account.regions.find(r=>r.province===current.province)?.name||current.province)+" · "+statuses[current.status] : "尚未连接";
  $("info").textContent=current ? current.node+" · 本次授权至 "+dateText(current.ends_at) :
    !account.active?"请联系管理员续订。":!available.length?"开通地区暂无可用节点，请稍后刷新。":"选择地区，系统将自动分配可用节点。";
  if (!current || current.status!=="pending") {
    $("manual").hidden=true;
    $("credentials").replaceChildren();
  }
  records(account.connections,false,c=>run(()=>disconnect(c)));
}
async function refresh() {
  const old=current;
  account=await request("me?platform="+platform());
  draw();
  if (current?.status==="unconfirmed") {
    notice("暂时无法联系节点，请检查系统 VPN 或结束连接。","warn");
    verdict("上次检测结果可能已失效。节点恢复后请重新检测。","warn");
  } else if (old?.status==="unconfirmed" && current?.status==="connected") {
    notice("节点已恢复，可以重新检测出口。");
  }
  if(old && !current) {
    automatic=false;
    if (old.status!=="closing") await vpn("disconnect",old).catch(()=>notice("请检查系统 VPN 是否已断开。","warn"));
    verdict("连接已结束，请复测当前出口。");
  }
}
function manual(cred) {
  const fields=[["服务器及远程 ID",cred.server],["用户名及本地 ID",cred.username],["临时密码",cred.password]];
  $("credentials").replaceChildren(...fields.map(([name,value])=>{
    const line=element("div","","heading");
    const copy=element("button","复制");
    copy.onclick=async()=>{try{await navigator.clipboard.writeText(value);copy.textContent="已复制";}catch{copy.textContent="请手动复制";}};
    line.append(element("small",name),element("code",value),copy);
    return line;
  }));
  $("manual").hidden=false;
}
async function measure(restoring=false) {
  verdict("正在获取当前公网 IP…");
  const reading=await sample();
  paintReading("after",reading);
  if (!reading) { verdict(...compare(null,null));return; }
  if (restoring) verdict(...compare(prior,reading,null,baseline));
  else if (current?.status==="connected") verdict(...compare(baseline,reading,current));
  else if(current) verdict("节点尚未确认连接，暂时无法判定是否生效。","warn");
  else {
    baseline=reading;
    paintReading("before",baseline);
    verdict("已记录原网络。连接后可比较 IP 和地区。");
  }
}
async function connect() {
  if($("auto").checked) {baseline=null;await measure();}
  prior=null;
  paintReading("before",baseline);
  paintReading("after",null);
  verdict("等待节点确认连接。");
  const profile=await request("connections",{province:$("region").value,device,platform:platform()});
  automatic=$("auto").checked;
  try {
    if(platform()==="browser") manual(profile);
    else await vpn("connect",profile);
  } catch(e) {
    await request("connections/"+profile.id+"/close",{}).catch(()=>{});
    await refresh();
    throw e;
  }
  await refresh();
  if(!current) {notice("授权未生效，请重试。","warn");return;}
  notice("请完成系统授权。节点确认后将更新状态。");
}
async function disconnect(row) {
  const local=row.device===device;
  if(local && $("auto").checked) prior=await sample();
  let stopped=true;
  if(local) {
    try {await vpn("disconnect",row);} catch {stopped=false;}
    if (current) current.status="closing";
  }
  const result=await request("connections/"+row.id+"/close",{});
  await refresh();
  if(result.status==="closing") { notice("正在等待节点撤销授权，请检查系统 VPN。","warn");return; }
  if(!stopped) {notice("授权已回收。系统未确认断开，请检查 VPN 设置。","warn");return;}
  notice(local?"已回收本次授权。":"已结束这台设备的连接。");
  if(local && $("auto").checked) {paintReading("before",prior);await measure(true);}
}
async function run(fn) {
  if(busy)return;
  busy=true;
  notice("");
  for(const b of document.querySelectorAll("button")) b.disabled=true;
  try {await fn();}
  catch(error){notice(message(error),"warn");}
  finally {
    busy=false;
    for(const b of document.querySelectorAll("button")) b.disabled=false;
    if(account)draw();
  }
}
$("unlock").onsubmit=async event=>{
  event.preventDefault();
  const button=$("unlock").querySelector("button");
  if(button.disabled)return;
  button.disabled=true;
  try {
    const login=request("login",{email:$("email").value.trim(),password:$("password").value});
    $("password").value="";
    token=(await login).token;
    await refresh();
    $("gate").hidden=true;
    $("desk").hidden=$("logout").hidden=false;
  } catch(e){ $("gateError").textContent=message(e); }
  finally{button.disabled=false;}
};
$("refresh").onclick=()=>run(refresh);
$("logout").onclick=()=>run(async()=>{
  if(current)await disconnect(current);
  await request("logout",{});
  location.reload();
});
$("connect").onclick=()=>run(connect);
$("disconnect").onclick=()=>run(()=>disconnect(current));
$("test").onclick=()=>run(async()=>{await refresh();await measure();});
setInterval(async()=>{
  if(!token||!current||busy||document.hidden)return;
  busy=true;
  try {
    await refresh();
    if(current?.status==="connected" && automatic) {
      automatic=false;
      notice("节点已确认连接。","good");
      await measure();
    }
  } catch(e){notice(message(e),"warn");}
  finally {busy=false;if(account)draw();}
},5000);
