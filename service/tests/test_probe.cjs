"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const {compare, sample} = require("../control_plane/web/probe.js");
const before = {ip: "192.0.2.4"};
const after = {ip: "198.51.100.5", country: "CN", region: "SH"};
const node = {address: after.ip, province: "SH"};

test("positive result requires all three matches", () => {
  assert.equal(compare(before, after, node)[1], "good");
  for (const args of [
    [null, after], [before, null], [after, after], [before, {...after, region: "GD"}],
    [before, {...after, country: "US"}], [before, {...after, ip: "198.51.100.6"}],
    [{ip: "2001:db8::1"}, after]
  ]) assert.notEqual(compare(...args, node)[1], "good");
});
test("restore requires the initial address", () => {
  assert.equal(compare(after, before, null, before)[1], "good");
  assert.equal(compare(after, before, null, {ip: "192.0.2.5"})[1], "warn");
});
test("probe never sends credentials or retains failed measurements", async () => {
  global.fetch = async (url, options) => {
    assert.equal(url, "https://ipapi.co/json/");
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "omit");
    return {ok: true, json: async () => ({ip: after.ip, country_code:"CN", region_code:"SH"})};
  };
  assert.equal((await sample()).ip, after.ip);
  global.fetch = async () => ({ok:false});
  assert.equal(await sample(), null);
  global.fetch = async () => { throw Error("No network"); };
  assert.equal(await sample(), null);
});
