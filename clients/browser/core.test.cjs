"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {profile,reading,verdict,skip} = require("./core.js");
const node = endpoint => profile({name:"上海", endpoint});

test("normalizes trusted proxy URLs and permits loopback HTTP for tests", () => {
  assert.equal(node("https://SH.example.org:443/").endpoint, "https://sh.example.org");
  assert.equal(node("http://127.0.0.1:18880").port,18880);
  assert.equal(node("https://example.org").protocol,"https");
  for (const url of ["http://example.org","https://name:pass@host","https://host/path",
    "https://host:65536","https://host:0","https://host?token=1","socks5://127.0.0.1",
    "https://a..b","javascript:alert(1)","http://localhost.example.org"])
    assert.throws(()=>node(url));
  assert.throws(()=>profile({name:"test",endpoint:"https://host",expected:"999.0.0.1"}));
});

test("parses IPIP readings without interpreting HTML or damaged addresses", () => {
  const info=reading("当前 IP：203.0.113.1  来自于：中国 上海 上海 电信\n");
  assert.equal(info.ip,"203.0.113.1");
  assert.equal(info.place,"中国 · 上海 · 电信");
  for(const value of ["","<h1>403</h1>","当前 IP:10.0.01.1 来自于:某地",
    "当前 IP:256.1.2.3 来自于:某地","当前 IP:1.2.3.4 来自于:<script>"])
    assert.throws(()=>reading(value));
});

test("only confirms a matching switch or an exact restoration", () => {
  const a={ip:"192.0.2.1"}, b={ip:"203.0.113.1"};
  assert.equal(verdict(a,b,b.ip)[1],"good");
  assert.equal(verdict(a,b)[1],"wait");
  assert.equal(verdict(a,a,a.ip)[1],"warn");
  assert.equal(verdict(a,b,a.ip)[1],"warn");
  assert.equal(verdict(a,null,b.ip)[1],"wait");
  assert.equal(verdict(null,b,b.ip)[1],"wait");
  assert.equal(verdict(a,a,null,true)[1],"good");
  assert.equal(verdict(a,b,null,true)[1],"warn");
});

test("Firefox leaves LAN, local and loopback hosts untouched",()=>{
  for (const h of ["printer","localhost","printer.local","printer.local.","127.0.0.1","192.168.1.7","10.1.1.1","172.31.1.1","169.254.64.1","[::1]"])
    assert.ok(skip(h),h);
  for (const h of ["example.org","172.32.1.1","myip.ipip.net","10.example.org","192.168.example.org"])
    assert.equal(skip(h),false);
});
