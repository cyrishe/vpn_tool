# 0.3 四端测试和发布检查

当前为源码和内测包。用户版只安装经纬，直接使用系统 IKEv2。普通网页没有设置系统隧道的权限，仅用于账号联调、手动配置和 IP 检测。管理后台、节点密码和服务器密钥都不应打进用户版。

## 按平台构建

请把示例里的 https://vpn.example.org 统一替换为你实际部署的后端，地址不带末尾斜线。客户端不接受用户任意指定控制站点。

| 系统 | 构建方式 | 本次状态 |
| --- | --- | --- |
| iOS 17+ | 在 macos/RegionalVPNClient 运行 xcodegen generate，选择 RegionalVPNPhone | 共享 Swift 源码与工程描述，待 Xcode 构建、签名和真机授权测试 |
| macOS 14+ | 同一工程选择 RegionalVPNMac | 已编译 SwiftUI 内测包，Debug 和 Release 已做命令行编译检查。待 [签名、授权和实机验证](../macos/RegionalVPNClient/README.md) |
| Android 11+ | clients/android 下使用 JDK 17、Android SDK 35、Gradle 8.11.1 构建 | 已有系统 VPN 接入源码，尚未构建实机 APK |
| Windows x64 | 从仓库根目录执行脚本，生成 output/RegionalVPN.exe | 已交叉编译，未做 Windows 实机拨号与签名 |

**Apple**　在 Xcode 中为两个目标设置自己的 Bundle ID、Team、CONTROL_ORIGIN，检查 Info.plist 的 ControlOrigin 值和签名中的 [Personal VPN](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.networking.vpn.api)。使用系统钥匙串存储本次连接的临时密码。打开系统授权，测试允许和取消、后台切换及睡眠唤醒。SwiftPM 构建仅用于本机联调，不能代替这步。

**Android**　系统需支持 [VpnManager](https://developer.android.com/reference/android/net/VpnManager) 和 [IKEv2](https://developer.android.com/reference/android/net/Ikev2VpnProfile.Builder)。在 clients/android 执行

```bash
gradle -PcontrolOrigin=https://vpn.example.org :app:assembleDebug
```

在 API 30 和 API 33 以上真机分别测试，检查系统授权、返回应用、断开和清除配置。发布使用自己的签名密钥并复核目标 API 与分发渠道要求。

**Windows**　节点在后台必须填入匹配证书的域名。构建时执行

```bash
VPN_PUBLIC_URL=https://vpn.example.org ./scripts/build-windows.sh
```

程序使用本机随机端口和默认浏览器，连接时调用 Windows 自带的 [VpnClient](https://learn.microsoft.com/en-us/powershell/module/vpnclient/add-vpnconnection) 和 RAS。运行期间保持程序窗口开启。保留配置名 RegionalVPN-Managed 供本程序使用，连接及断开会替换或移除该名称的系统配置。实机验证普通用户权限、系统策略、凭据清理和退出后路由恢复，完成代码签名。

## 对外测试前

- 仅在获准的测试环境接入云主机。使用有效 HTTPS 和受控反向代理，隔离后台。验证指纹不符、错误密码、重试、证书续期、重启和节点不可达。控制端当前使用单进程 SQLite，不能开多个独立的协调进程。
- 用至少两个地区和同地区两台机器做真实四端连接测试。分别核查 IPv4、IPv6、DNS、热点、睡眠唤醒、系统拒绝授权和流量统计。IPv6 和断线阻断尚未实现。必须确认这个限制符合实际产品要求。
- 对照内测手册验证账号隔离、过期、暂停、改套餐、节点满载、断线、登录过期后的回收。离线节点无法即时收到提前撤销命令，实际回收依赖节点定时器和授权有效期。
- 记录收款金额和地区对应关系的功能可用于人工开通。自动定价、自动支付及退款、逐字节计费未实现。为正式运营补齐密码重置、管理操作审计、备份恢复、数据留存与删除流程。
- 复核独立机构的安全评估、云服务条款、所在地区网络服务运营要求、隐私披露、第三方 IP 检测和商店上架资格。未完成这些验证前仅限受控测试。
