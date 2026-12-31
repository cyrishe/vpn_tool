# 经纬 · Regional VPN 0.3

[本版改动说明](CHANGELOG.md) · [测试进展与发布检查](docs/release.md) · [双端使用指南](docs/clients.md) · [管理员内测手册](docs/internal-test.md)

[域名选购与 IKEv2 节点接入指南](docs/domains-and-ikev2.md) · [离线网页版](docs/domains-and-ikev2.html)（下载后用浏览器打开）。涵盖阿里云与腾讯云报价、子域名规划、证书续期、已有节点迁移和上线前的核实清单。

目标是用户只装一个客户端。登录后看订阅、选地区、点连接，首次按照系统提示允许 VPN。iOS、Android、Windows、macOS 使用同一套账号和地区权限。节点使用 strongSwan，客户端使用系统 IKEv2。新链路无需安装或登录 Tailscale。

**优先内测 Windows 10 / 11 和 Android 11 及以上。** 两端已有原生界面，默认包可点「离线体验」，无需账号。准备好 Go、JDK 17 和 Android SDK 35 后执行 `./scripts/package-clients.sh` 生成 `output/RegionalVPN-Clients.zip`。详见[安装、联调和验收](docs/clients.md)。

[浏览器助手](docs/browser.md)可独立记录和对比浏览器公网 IPv4 与归属地。另配可信的 HTTPS 正向代理，才能在浏览器内切换出口。运行 `./scripts/build-browser.sh` 生成 Chromium 和 Firefox 两个内测包。

[小红书连续录屏演示](media/xiaohongshu-continuous/README.md)包含成片、脱敏录屏素材、剪辑脚本和复现步骤。

[第三版竖屏视频](media/browser-v3/jingwei-v3.mp4) · [录屏素材、剪辑脚本与复现步骤](media/browser-v3/README.md)。浏览器实测上海 → 北京 → 上海，地区列表为界面预览。

在 Mac 上保留现有 VPN 做演示，可按 [macOS 双窗口出口复测](docs/browser.md#macos-双窗口出口复测)生成脱敏截图。已验证两个检测站显示上海 → 北京 → 上海，切换期间对照窗口仍为上海。

**截至 2026 年 12 月 28 日，项目处于受控内测。** 同一台成都 Windows Server 2022 云机完成两轮[上海节点连接与断开恢复](docs/windows-cloud-test.md)。[Android 兼容性测试](docs/android-compatibility.md)在 API 30 至 37 的软件模拟中通过 16 项检查。Android 11、13、15 完整模拟器分别通过登录、选区和取消授权回收测试。Android 13 另测了授权中断和断网恢复。Windows 10 / 11 普通用户桌面与 Android 真机仍待验收。

公网用户接口尚未启用。默认包只连接设备本地服务。Windows 需要有域名证书的地区节点，苹果原生连接需要具备 Personal VPN 权限的签名。源码仓库不包含安装包、云主机密码或测试密钥。请勿向付费用户分发内测工具包。

## 换一台 Mac 继续开发

1. 拉取 `master`，按下方「构建和验证」准备依赖，运行 `./scripts/verify.sh`。仅查看客户端可用 Swift 6 执行 `./scripts/build-macos.sh`。
2. 在新机器上选择本地后端和新建的测试账号，或单独恢复获准的私有通道。广东测试账号有时限，SSH 密钥、登录会话、启动器和签名证书均不随 Git 同步。
3. 目前已核对广东节点的连接记录、订阅和流量。手动连接时曾出现隧道出口与普通请求出口不同的情况，复测时需分别检查其他 VPN、系统代理和浏览器出口。
4. Windows 和 Android 优先按[双端内测指南](docs/clients.md)联调。继续 [Mac 原生授权及一键连接](macos/RegionalVPNClient/README.md)时，在 `macos/RegionalVPNClient` 运行 `xcodegen generate` 重新生成工程。

## 本机试用

准备 Python 3.11 或更高版本，首次联网安装依赖。在仓库根目录运行

```bash
./scripts/start-local.sh
```

1. 打开[管理后台](http://127.0.0.1:8765/admin.html)，输入终端显示的后台管理码，开通一个测试账号的订阅并选择地区。
2. 打开[用户端](http://127.0.0.1:8765/)，用刚创建的账号登录。没有真实节点时可以查看套餐和测试原网络，连接按钮会禁用。
3. 参照[内测手册](docs/internal-test.md)接入有管理权的云主机，再验证切换和断开。网页可用于手动设置 IKEv2，签名的原生客户端负责调用系统 VPN。

Mac 可运行 `./scripts/build-macos.sh` 单独打包原生内测版。解压后打开 RegionalVPN-Native.app，即可使用测试账号登录。参阅 [Mac 签名与私有联调](macos/RegionalVPNClient/README.md)。

## 项目结构

| 角色 | 入口 | 职责 |
| --- | --- | --- |
| 后端 | [服务](service/README.md) | 订阅与收款记录、地区权限、节点接入与分配、会话、流量 |
| 地区服务器 | [初始化脚本](service/gateway/bootstrap.sh)和[节点程序](service/gateway/agent.py) | IKEv2 出口、临时授权、统计和到期回收。后端主机也可以接入 |
| 用户客户端 | [共用界面](service/control_plane/web/index.html)、[Apple](macos/RegionalVPNClient/README.md)、[Android](clients/android)、[Windows](clients/windows) | 账号、原生系统连接、IP 和地区验证 |

## 构建和验证

在安装了 Go、Node.js 20+ 和 Swift 6 的 Mac 上执行

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r service/requirements.txt
./scripts/package-internal.sh
.venv/bin/python scripts/smoke-kit.py "output/RegionalVPN-0.3-internal-$(uname -m).zip"
```

打包会执行 [verify.sh](scripts/verify.sh)，生成后端、Chromium 和 Firefox 扩展、Windows x64 和 ARM64 测试端、与构建机同架构的 macOS 预览端和 SHA-256 校验文件。设置了 ANDROID_HOME 或 ANDROID_SDK_ROOT 时也会测试和打包 Android。冒烟测试在临时目录重新安装并启动后端两次，需 8765 端口空闲。[四端构建及发布检查](docs/release.md)说明外部测试的额外条件。

原始 [v1 模拟架构](docs/mvp-architecture.md)和旧版 Tailscale 脚本仅保留作历史参考，不进入 0.3 内测包。
