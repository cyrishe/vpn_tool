"use strict";

// Only this browser calls the geolocation provider. No coordinates or readings go to the control plane.
function timeoutSignal(ms) {
  if (AbortSignal.timeout) return AbortSignal.timeout(ms);
  const controller=new AbortController();
  setTimeout(()=>controller.abort(),ms);
  return controller.signal;
}

async function sample() {
  try {
    const response = await fetch("https://ipapi.co/json/", {
      cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer",
      redirect: "error", signal: timeoutSignal(6500)
    });
    if (!response.ok) return null;
    const data = await response.json();
    if (data.error || typeof data.ip !== "string" ||
        !/^[0-9a-f:.]{3,45}$/i.test(data.ip) || !/[.:]/.test(data.ip)) return null;
    return {
      ip: data.ip, country: data.country_code, region: data.region_code,
      place: [...new Set([data.country_name, data.region, data.city].filter(Boolean))].join(" · ") || "地区未知",
      time: new Date().toLocaleTimeString("zh-CN", {hour12:false})
    };
  } catch {
    return null;
  }
}

function compare(before, after, target, original) {
  if (!after) return ["检测失败，请检查网络或稍后重试。尚未验证出口。", "warn"];
  if (!before) return ["已获得当前读数，缺少切换前的样本，无法确认变化。", ""];
  if (before.ip === after.ip) return ["公网 IP 未变，请检查代理、出口和浏览器连接。", "warn"];
  if (before.ip.includes(":") !== after.ip.includes(":"))
    return ["两次检测的 IP 协议不同，无法确认同一协议的出口变化。", "warn"];
  if (target) {
    if (after.ip !== target.address)
      return ["IP 已变化，但与节点公网 IPv4 不符。请核对云平台 NAT、IPv6 或代理。", "warn"];
    const regionMatches = ["HK", "MO", "TW"].includes(target.province)
      ? after.country === target.province
      : after.country === "CN" && after.region === target.province;
    if (!regionMatches) return ["已匹配节点 IP，但定位地区不符或未知。请核对 IP 归属地。", "warn"];
    return ["已生效 · 浏览器公网 IP 已切换，节点地址和目标地区均匹配。", "good"];
  }
  if (original) return original.ip === after.ip
    ? ["已恢复 · 当前公网 IP 与首次连接前一致。", "good"]
    : ["出口已变化，但与首次连接前的公网 IP 不同。", "warn"];
  return ["浏览器公网 IP 已变化，请核对地区和预期出口。", ""];
}

function paintReading(slot, value) {
  document.getElementById(slot + "IP").textContent = value?.ip || "—";
  document.getElementById(slot + "Geo").textContent = value ? value.place + " · " + value.time : "暂无读数";
}

function verdict(message, tone = "") {
  const label = document.getElementById("verdict");
  label.className = "result " + tone;
  label.textContent = message;
}

if (typeof module !== "undefined") module.exports = {compare, sample};
