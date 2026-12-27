# 经纬 · 浏览器助手 0.1 内测

## 先试出口对比

在电脑浏览器安装后，点「记录初始 IP」，用经纬客户端连接地区，再点「检测当前 IP」。面板会显示两次 IPv4、归属地和最近一次检测时间。断开系统 VPN 后再点检测，核对初始 IP。若电脑本来就有其他代理，浏览器看到的结果可能与客户端不同。

- **Chrome** 打开 `chrome://extensions`，开启开发者模式，点「加载已解压的扩展程序」，选中包含 manifest.json 的 `RegionalVPN-chromium` 文件夹。Edge 在 `edge://extensions` 加载同一个文件夹。可以将「经纬」固定在工具栏。
- **Firefox** 打开 `about:debugging#/runtime/this-firefox`，点「临时载入附加组件」，选中 `RegionalVPN-firefox/manifest.json`。临时安装在重启后失效。
- 这两个 ZIP 都要先解压。尚未上架扩展商店。手机、Safari 和无痕窗口不在本轮测试范围。

## 仅切换浏览器

需要受信任且已限制访问的 HTTPS 正向代理。**现有上海和广东 IKEv2 节点不能直接填写**。扩展不会替用户申请系统 VPN、读取会员信息或登录管理后台。默认包没有代理节点，可直接做出口对比。

1. 管理员可在打包时预置地址。手动添加时点「管理节点」，填名称、代理地址，可选填预期出口 IPv4。请勿填账号、密码、管理站地址或 VPN 服务器 IP。
2. 选节点，点「启用代理并检测」。Firefox 第一次启用需要授权访问网页，拒绝后仍可单独检测。扩展会先记录原 IP，再启用代理并复测。关闭面板后代理仍生效，图标显示 ON。
3. 只有初始与当前读数不同、且当前地址匹配预期值时，才显示「已切换到预期出口」。请核对地区。检测失败时代理仍可能生效，网页无法打开时点「断开并恢复原设置」。断开只撤销经纬设置，并再次核对 IP。

代理可能看到访问的站点和明文 HTTP 流量。请只用可信服务，避免公开无鉴权的代理。Chromium 使用[浏览器代理设置](https://developer.chrome.com/docs/extensions/reference/api/proxy)，Firefox 使用[逐请求代理](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/proxy/onRequest)处理 HTTP 与 HTTPS。扩展不注入网页脚本，不保存访问记录。它会绕过常见本地地址，不能保证所有协议、IPv6、WebRTC、DNS 或已打开的连接都走代理。仅验证本次公网 IPv4，不改变 GPS 或其他应用的出口。

手动记录、检测及代理切换会请求 https://myip.ipip.net/ ，对方可见本次公网 IP。请求不含账号或登录令牌。读数放在会话存储，可手动清除。节点配置保存在该浏览器本地，可删除。当前代理与后端订阅、计费、流量统计相互独立，不能向付费用户开放未受控的代理。

## 构建与复测

在仓库根目录准备 Go、Node.js 20+、zip 和 shasum，运行 `./scripts/build-browser.sh`。输出在 `output/` 下，包括两套解压目录、ZIP 和 SHA-256。要预置节点可给脚本传入本地 JSON 文件路径，最多 32 项。下列为文档示例，不可直接使用。

```json
[{"name":"上海","endpoint":"https://sh.example.org:8443","expected":"203.0.113.7"}]
```

仅允许 HTTPS，回环开发代理额外允许 HTTP。配置会以明文随包分发。打包前另行验证代理访问控制、证书和有效期，禁止嵌入凭据。

```bash
node --test clients/browser/core.test.cjs
# 以下两项使用 Node.js 22.4+、Playwright 和配套的 Chromium 及 Firefox
node clients/browser/chromium-test.cjs
node clients/browser/firefox-test.cjs
```

2026 年 12 月 27 日首次实测，28 日使用独立临时配置复测。两个浏览器的网页请求均经过原测试代理、指定测试代理，再恢复原路径。两个本地代理仅返回测试标记，不转发公网流量。Chromium 另测重开面板、检测失败提示、超长响应不沿用旧结果、模拟 IPIP 读数变化与恢复、清除及删除节点。Firefox 150.0.2 在原包验证临时安装和保存节点，路由测试只在临时副本预授网页权限。仍需测试真实授权弹窗、正式 Chrome 和 Edge、远程 HTTPS 代理及实际跨省出口。


## 提交前检查

- `clients/browser/core.js` 只将符合 IPv4 语法的私网地址按网段绕过。已补充 `10.example.org`、`192.168.example.org` 等域名的回归用例，防止 Firefox 误判。
- `clients/browser/worker.js` 将检测响应限制为 512 字节。Firefox 收到权限移除事件后检查授权，缺少必要权限时丢弃会话代理状态。上架前还需人工验证首次授权、拒绝、撤销与重授。
- `scripts/build-browser.sh` 按文件清单打包。内测工具包内的两个扩展 ZIP 均为空节点版本，管理员打包自用预置节点时应保管好自己的清单和产物。
