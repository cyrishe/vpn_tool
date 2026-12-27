"use strict";
const fs = require("node:fs");
const JW = require("../clients/browser/core.js");
const ico = fs.readFileSync(process.argv[2]);
const list = process.argv[3] ? JSON.parse(fs.readFileSync(process.argv[3],"utf8")) : [];
if (!Array.isArray(list) || list.length > 32) throw Error("节点清单应为最多 32 项的数组");
const profiles = list.map(JW.profile);
if (new Set(profiles.map(p=>p.endpoint)).size !== profiles.length) throw Error("代理地址重复");
for (const ff of [false,true]) {
  const dir = "output/RegionalVPN-" + (ff ? "firefox" : "chromium");
  fs.mkdirSync(dir,{recursive:true});
  const icons = {};
  for (let i=0; i<ico.readUInt16LE(4); i++) {
    const at = 6 + i*16, size = ico[at];
    if (![16,32,48,128].includes(size)) continue;
    const start = ico.readUInt32LE(at+12);
    icons[size] = "icon"+size+".png";
    fs.writeFileSync(dir+"/"+icons[size], ico.subarray(start,start+ico.readUInt32LE(at+8)));
  }
  const manifest = {
    manifest_version:3, name:"经纬 · 浏览器助手", version:"0.1.0",
    description:"记录浏览器出口 IP、对比地区变化，按需使用可信的网页代理。",
    permissions:["storage","proxy"],host_permissions:["https://myip.ipip.net/*"],
    action:{default_popup:"popup.html",default_icon:icons,default_title:"经纬 · 浏览器助手"},
    icons, incognito:"not_allowed",
    background:ff ? {scripts:["core.js","defaults.js","worker.js"]} : {service_worker:"worker.js"}
  };
  if (ff) {
    manifest.browser_specific_settings = {gecko:{id:"browser-helper@regionalvpn.invalid",strict_min_version:"128.0"}};
    manifest.optional_host_permissions = ["http://*/*","https://*/*"];
  } else manifest.minimum_chrome_version = "110";
  fs.writeFileSync(dir+"/manifest.json",JSON.stringify(manifest,null,2));
  fs.writeFileSync(dir+"/defaults.js","const DEFAULTS = "+JSON.stringify(profiles)+";\n");
  for (const f of ["popup.js","popup.html","popup.css","worker.js","core.js"])
    fs.copyFileSync("clients/browser/"+f,dir+"/"+f);
}
