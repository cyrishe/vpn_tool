"use strict";
const capture = document.getElementById("capture");
const check = document.getElementById("check");
document.getElementById("back").hidden = location.pathname !== "/check.html";
let baseline;
async function measure(first) {
  capture.disabled = check.disabled = true;
  verdict("正在检测…");
  const reading = await sample();
  if (first) {
    baseline = reading;
    paintReading("before", baseline);
    paintReading("after", null);
    if (baseline) verdict("原网络已记录。请切换出口后检测。");
    else verdict("检测失败，请检查网络或稍后重试。", "warn");
  } else {
    paintReading("after", reading);
    if (reading && baseline.ip === reading.ip) verdict("当前公网 IP 与原网络一致。");
    else verdict(...compare(baseline, reading));
  }
  capture.disabled = false;
  check.disabled = !baseline;
}
capture.onclick = () => measure(true);
check.onclick = () => measure(false);
