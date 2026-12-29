# 0.3 四端测试和发布检查

当前为源码和内测包。用户版只安装经纬，直接使用系统 IKEv2。普通网页没有设置系统隧道的权限，仅用于账号联调、手动配置和 IP 检测。管理后台、节点密码和服务器密钥都不应打进用户版。

## 2026 年 12 月 28 日测试进展

| 范围 | 已验证 | 需要继续验证 |
| --- | --- | --- |
| 节点和订阅 | 隔离后台通过同机 SSH 注册上海节点。锁定初始密码后，公钥管理正常。上海订阅、连接记录、流量采样和名额回收通过 | 独立机器接入、公网证书签发与续期、同地区多节点实机分配 |
| Windows | 成都云机两次得到成都 → 上海 → 成都的 IPv4 读数。第二轮使用原生窗口按钮，测试后无残留配置。[查看证据和复测方法](windows-cloud-test.md) | Windows 10 / 11 普通用户桌面、ARM64、浏览器出口、休眠和换网 |
| Android | 调试包通过构建、规则测试和 Lint。[Android 11 至 17 软件模拟](android-compatibility.md)共 16 项通过。Android 11、13、15 完整模拟器分别验证登录、选区、取消系统授权及名额回收，修复 Android 11 时间解析。Android 13 另测授权中断和离线断开重试 | 完整模拟器还需覆盖较新版本。后续验收真实拨号、断开恢复、切换 Wi-Fi 和移动网络 |
| [浏览器助手](browser.md) | Chromium 及预授权 Firefox 临时副本通过本地代理切换与恢复。[macOS 独立 Chromium 实测](browser.md#macos-双窗口出口复测)通过受限 SSH 中转验证上海 → 北京 → 上海，对照窗口仍为上海。浏览器相关离线测试 8 项通过 | Firefox 首次授权、Edge、会员鉴权及远程 HTTPS 正向代理、通用网页跨省访问、商店签名 |
| 本地回归 | 后端 40 项、网页出口检测 3 项、Swift 11 项通过。Go 竞态检查、Windows x64 和 ARM64 静态检查通过 | 本地回归不覆盖运营商网络、真实系统授权或应用商店签名 |

**下轮优先级**　Android 优先复用同一个 APK，先运行[跨版本软件测试](android-compatibility.md)，再用较新版本完整模拟器复测授权和网络恢复。暂不安排厂商云真机或线下设备测试。另在隔离环境准备可信 HTTPS 用户接口和带域名证书的节点，保持管理接口仅供后台本机访问。当前公网用户接口未开放，默认包使用设备本机回环地址。

**复现本地检查**　在仓库根目录运行 `./scripts/verify.sh`。配置 Android SDK 后才执行 Android 规则测试及 APK 构建。另在 `clients/android` 运行 `./gradlew :app:lintDebug`。在 `clients/windows` 运行 `go test -race -count=1 .`，并分别以 `GOOS=windows GOARCH=amd64` 和 `GOOS=windows GOARCH=arm64` 运行 `go vet -tags cloudqa .`。这些检查不会启动真实 VPN。跨地区实测要单独构建并显式启用。

## 按平台构建

请把示例里的 https://vpn.example.org 统一替换为你实际部署的后端，地址不带末尾斜线。客户端不接受用户任意指定控制站点。

| 系统 | 构建方式 | 本次状态 |
| --- | --- | --- |
| iOS 17+ | 在 macos/RegionalVPNClient 运行 xcodegen generate，选择 RegionalVPNPhone | 共享 Swift 源码与工程描述，待 Xcode 构建、签名和真机授权测试 |
| macOS 14+ | 同一工程选择 RegionalVPNMac | 已编译 SwiftUI 内测包，Debug 和 Release 已做命令行编译检查。待 [签名、授权和实机验证](../macos/RegionalVPNClient/README.md) |
| Android 11+ | 在根目录执行 `./scripts/build-android.sh`，使用 JDK 17、Android SDK 35 和自带的 Gradle Wrapper | 已构建调试 APK，Android 11、13、15 模拟器分别完成登录、选区、授权取消和回收测试，待真机拨号与发布签名 |
| Windows 10 / 11 x64 和 Windows 11 ARM64 | 在根目录执行 `./scripts/build-windows.sh` | 已交叉编译。Windows Server 2022 x64 云机通过进程、控件、订阅 API、DPAPI、RAS 和[跨地区拨号、核验与恢复](windows-cloud-test.md)测试。Windows 10 / 11 普通用户桌面、ARM64 实机和签名仍待验收 |

**Apple**　在 Xcode 中为两个目标设置自己的 Bundle ID、Team、CONTROL_ORIGIN，检查 Info.plist 的 ControlOrigin 值和签名中的 [Personal VPN](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.networking.vpn.api)。使用系统钥匙串存储本次连接的临时密码。打开系统授权，测试允许和取消、后台切换及睡眠唤醒。SwiftPM 构建仅用于本机联调，不能代替这步。

**Android**　系统需支持 [VpnManager](https://developer.android.com/reference/android/net/VpnManager) 和 [IKEv2](https://developer.android.com/reference/android/net/Ikev2VpnProfile.Builder)。在 clients/android 执行

```bash
./gradlew -PcontrolOrigin=https://vpn.example.org :app:assembleDebug :app:lintDebug
./gradlew -PcontrolOrigin=https://vpn.example.org :app:assembleRelease
```

在 API 30 和 API 33 以上真机分别测试，检查系统授权、返回应用、断开和清除配置。调试包用独立应用 ID。Release 要求设置 HTTPS 地址，默认输出未签名。发布使用自己的签名密钥并复核目标 API 与分发渠道要求。

**Windows**　节点在后台必须填入匹配证书的域名。构建时执行

```bash
VPN_PUBLIC_URL=https://vpn.example.org ./scripts/build-windows.sh
```

程序直接显示 Win32 窗口，连接时调用 Windows 自带的 [VpnClient](https://learn.microsoft.com/en-us/powershell/module/vpnclient/add-vpnconnection) 和 RAS。每个安装使用独立的用户级配置名 `RegionalVPN-<12 位标识>`。在 Windows 的 `clients/windows` 目录运行 `go test .` 可覆盖原生控件测试。实机验证普通用户权限、系统策略、凭据清理和退出后路由恢复，完成代码签名。

两端可以用 `VPN_PUBLIC_URL=https://vpn.example.org/vpn/client ./scripts/package-clients.sh` 一起构建内测包。详见[安装、联调和验收](clients.md)。

## 对外测试前

- 按[域名与 IKEv2 指南](domains-and-ikev2.md)分别验收用户 API 和地区节点证书。核对续签后 strongSwan 已加载的证书，再发起一次真实连接。核实备案、接入商限制、业务许可与用户实名要求。
- 仅在获准的测试环境接入云主机。使用有效 HTTPS 和受控反向代理，隔离后台。验证指纹不符、错误密码、重试、证书续期、重启和节点不可达。控制端当前使用单进程 SQLite，不能开多个独立的协调进程。
- 用至少两个地区和同地区两台机器做真实四端连接测试。分别核查 IPv4、IPv6、DNS、热点、睡眠唤醒、系统拒绝授权和流量统计。IPv6 和断线阻断尚未实现。必须确认这个限制符合实际产品要求。
- 对照内测手册验证账号隔离、过期、暂停、改套餐、节点满载、断线、登录过期后的回收。离线节点无法即时收到提前撤销命令，实际回收依赖节点定时器和授权有效期。
- 记录收款金额和地区对应关系的功能可用于人工开通。自动定价、自动支付及退款、逐字节计费未实现。为正式运营补齐密码重置、管理操作审计、备份恢复、数据留存与删除流程。
- 复核独立机构的安全评估、云服务条款、所在地区网络服务运营要求、隐私披露、第三方 IP 检测和商店上架资格。未完成这些验证前仅限受控测试。
