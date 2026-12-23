# 经纬 · Apple 客户端

macOS 14+ 使用 SwiftUI、URLSession 和系统 IKEv2。iOS 17+ 暂时使用原有 SwiftUI、WKWebView 和系统 IKEv2。用户无需另装 Tailscale。

## 在本机测试 Mac 版

从仓库根目录执行 `./scripts/build-macos.sh`，解压 `output/RegionalVPN-Native-<架构>.zip`，将 RegionalVPN-Native.app 拖入应用程序。该包使用本地临时签名，仅适合在构建机自测。

| 构建 | 用户服务 | VPN 控制 | 检测 |
| --- | --- | --- | --- |
| SwiftPM 内测包 | 本机 127.0.0.1:8765 | 手动安装「经纬内测」描述文件 | 用户主动选择后请求 myip.ipip.net |
| Xcode Debug | 同上，可走现有私有通道 | 需要 Personal VPN 签名，直接在应用内操作 | 同上 |
| Xcode Release | 构建时指定 HTTPS 用户接口 | 需要 Personal VPN 签名 | 使用账号自己的 /v2/exit |

1. 启动本机后端并开通测试账号，或者确认指向测试后端的本机私有转发已就绪。两者只选一个。测试版使用明文回环地址，只可用于可信本机和短期测试账户，不要输入管理员凭据。
2. 使用会员邮箱、密码登录，检查「我的订阅」及「连接记录」。内测登录会话仅保存在内存中。正式版将登录令牌存入按服务地址区分的钥匙串项目。应用不保存账号密码。
3. 选地区，按需开启自动检测。内测版点「获取临时配置」，确认后安装描述文件，在系统设置中开启「经纬内测」。文件含临时凭据，请勿转发。应用会在授权结束、确认连接、正常退出或约三分钟后清理临时文件。已安装的系统描述文件需另行移除。
4. 签名版点「连接」，首次允许系统添加 VPN 配置。后续可通过主窗口和菜单栏直接控制。系统允许和节点确认后才显示已连接。取消系统授权后会尝试释放名额。服务暂时不可达时，状态可能延迟，待网络恢复后刷新。
5. 核对出口。检测值只代表这次请求。IP 与分配节点不符、地区冲突、缺少连接前读数和 IP 未变都有单独提示。Release 默认只校验出口 IP，地区由节点登记信息给出。浏览器代理、其他隧道和 IPv6 需要独立核验。
6. 结束时，签名版点「断开连接」。SwiftPM 版先在系统设置关闭 VPN，再点「释放名额」。退出应用或关闭窗口不能保证停止系统 VPN。检查后台连接结束时间、上下行和设备名额。

内测程序也接受 `--session-stdin` 以复用受控测试环境的短期登录会话。仅由确认过本机转发目标的测试启动器传入标准输入。禁止将令牌写入命令参数、日志、包或仓库。Release 不编译这个入口。

## 开发者账号与工程

- [Apple Developer Program](https://developer.apple.com/cn/programs/enroll/) 付费个人会员可用于开发测试，免费个人团队缺少 [Personal VPN 能力](https://developer.apple.com/help/account/reference/supported-capabilities-macos/)。计划通过 App Store 发布提供 VPN 服务的 App，按 [审核指南 5.4](https://developer.apple.com/cn/app-store/review/guidelines/#vpn-apps) 需由组织会员提供，并核查隐私披露和目标市场的许可要求。
- 准备开启双重认证的 Apple 账户，按 [Apple Developer App 注册流程](https://developer.apple.com/cn/help/account/membership/enrolling-in-the-app/) 完成实名、身份核验、选择类型和付款。组织通常还需法人实体资料、授权、D‑U‑N‑S 编号、企业邮箱和官网。
- 使用完整 Xcode 和 XcodeGen。在此目录运行 `xcodegen generate`，打开 RegionalVPN.xcodeproj。选择 RegionalVPNMac，设置自己的 Bundle ID 和 Team，核对 Personal VPN、自动签名及描述文件。重新生成工程会覆盖临时工程设置，持久设置请修改 project.yml。
- Debug 定义 DEBUG 和 REGIONAL_PRIVATE_TEST，可先在本机完成系统授权测试。Release 的 CONTROL_ORIGIN 填写 `https://vpn.example.org` 或 `https://vpn.example.org/vpn/client`，默认占位地址不可登录。归档后复核最终 Info.plist 及 `com.apple.developer.networking.vpn.api` 的 `allow-vpn`。按目标分发渠道完成签名、图标和安装验证。
- 构建和验证使用 `./scripts/verify.sh`（从仓库根目录执行）。命令行编译无法覆盖真实签名、系统授权、钥匙串权限、睡眠唤醒或客户端换网。详见[发布检查](../../docs/release.md)。

## HTTPS 联调边界

正式部署前需另行配置受控 TLS 入口。若使用 /vpn/client 前缀，在反向代理处去掉该前缀，保留公开 Host，VPN_PUBLIC_URL 只填 HTTPS 源站。仅转发用户接口 POST /v2/login、POST /v2/logout、GET /v2/me、GET /v2/exit、POST /v2/connections 和 POST /v2/connections/{uuid}/close。保持管理路由隔离，按来源限制登录频率，确认 TLS 续期、访问日志脱敏和账号隔离。

GET /v2/exit 需要会员认证。若代理直连后端，VPN_TRUSTED_PROXY 应设为后端实际看到的、仅受控代理使用的对端 IP。代理必须用实际客户端地址覆盖 X-Real-IP，禁止透传用户输入。后端不使用 X-Forwarded-For。无法核实公网地址时返回 503。SSH 转发或多层代理不能自动推断真实出口。服务端不在此接口保存检测结果。

发布验收应包含全新 Mac 在没有 SSH、预装描述文件和本地后端时独立完成登录、连接、出口对比、断开及重新登录。
