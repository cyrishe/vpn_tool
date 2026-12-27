# 经纬 · Windows 与 Android 内测

## 第一次打开

| 设备 | 文件 | 使用方法 |
| --- | --- | --- |
| Windows 10 / 11，Intel 或 AMD 处理器 | RegionalVPN.exe | 双击运行，无需安装浏览器组件或独立 VPN 软件 |
| Windows 11，ARM 处理器 | RegionalVPN-arm64.exe | 使用 ARM64 版本，操作相同 |
| Android 11 及以上 | RegionalVPN-Android.apk | 在测试手机安装 APK，网络连接需要系统支持 IKEv2 |

默认内测包可以点「离线体验」查看示例地区、套餐、流量和记录。此模式不登录、不创建 VPN、不改变网络。Windows 在「我的订阅」退出体验，Android 在顶部退出。内测 EXE 未做代码签名，APK 仅有调试签名。只在受控测试设备使用，不要关闭系统保护。

Android 在登录页自动检查系统是否提供 IKEv2，订阅页显示系统 API 版本和检查结果。如果提示未检测到接口，仍可查看套餐和记录。检查通过后还需要系统授权和节点确认。

## 用测试账号连接

需要能访问会员服务的构建和有效订阅。默认内测包访问各设备自己的 127.0.0.1:8765，单独复制到另一台电脑或手机不会连到开发机。公网用户接口还未开放。请勿使用管理员密码或云主机密码。

1. 登录后，在「我的订阅」查看到期时间、设备上限和已开通地区。
2. 点「连接上海」或选择其他已开通地区。Windows 默认选中首个可用地区。客户端会创建专用连接，直接把本次临时凭据交给系统，无需打开系统设置或手填节点密码。Android 首次连接时需确认系统弹窗。
3. 等待系统和节点确认。Windows 的 HTTPS 版本默认开启「连接前后自动检测」，通过自己的后台对比公网 IP，可取消勾选。Android 可按需开启。本机调试通道无法验证公网出口。
4. 若 Windows 显示「用 IPIP 核验」，点一下即可独立验证。此时节点和检测服务共用地址，系统可能让访问该地址的流量走原网络。只有点击才会访问 myip.ipip.net，对方可见此次请求的公网 IP，客户端不会发送账号或令牌。跳过核验也可以正常使用连接。
5. 点「断开连接」。Windows 自动检测开启且有连接前读数时，会在正常断开后对比当前 IP。切换地区前请等待名额释放。若断开失败，可重试或检查系统 VPN 设置。「连接记录」显示最近 30 次申请，流量为采样数据。

检测结果只代表应用这次请求。其他 VPN、系统代理、浏览器设置或 IPv6 可能影响实际出口。切换公网 IP 不会更改 GPS 位置。

## 开发联调

内测账号由管理员在测试环境开通。仅在可信的开发设备和私有通道中使用短期账号。Windows 本机运行测试后端或使用已有的受控端口转发。Android 用 USB 联调时，在已授权的开发机上指定测试设备，运行 `adb -s <设备序列号> reverse tcp:8765 tcp:8765`，完成后用 `adb -s <设备序列号> reverse --remove tcp:8765` 移除。该端口只应转发测试环境的用户服务。普通用户版直接访问预设 HTTPS 地址，无需 USB 或命令行。

从仓库根目录构建两端，准备 Go 1.22 或更新版本、JDK 17、Android SDK Platform 35、Build Tools 35.0.0，并设置 JAVA_HOME、ANDROID_HOME。项目提供 Gradle Wrapper。Windows 图标和清单由 LLVM 的 llvm-rc、llvm-cvtres 生成。缺少两项工具时脚本会提示并使用默认图标。

```bash
./scripts/package-clients.sh
```

输出包 `output/RegionalVPN-Clients.zip` 含三个客户端、说明和 SHA-256 校验值。独立运行 `./scripts/build-windows.sh` 或 `./scripts/build-android.sh` 可单独打包。联调已部署的用户接口时，构建前指定 `VPN_PUBLIC_URL=https://vpn.example.org/vpn/client`，也可用不带路径的 HTTPS 源站。地址不可含账号、查询参数或末尾斜线。若带前缀，需要代理去掉前缀并保留公开 Host。Windows 和 Android 均不应接触管理接口。自有出口检测由认证后的 GET /v2/exit 提供，代理要求见 [HTTPS 联调边界](../macos/RegionalVPNClient/README.md#https-联调边界)。

## 可以重复执行的检查

Android 可在电脑上运行 `./scripts/test-android-compat.sh`，检查多个 Android API 级别和有无 IPsec 能力时的操作界面。详见[软件测试与厂商开发平台](android-compatibility.md)。此检查不使用真机，也不拨号。

在仓库根目录安装 `service/requirements.txt` 的依赖并准备好 Go 后，运行 `python -m pytest -q service/tests/test_windows_client.py`。测试会启动只监听回环地址的临时后端，创建一次性账号，用客户端实际代码验证错误密码、订阅、地区、无可用节点和退出后令牌失效。没有 Go 时该测试会标记为跳过。

在 Windows 的 `clients/windows` 目录运行 `go test -v .`，额外检查 Win32 控件、DPAPI 会话存储和 RAS 接口。单独运行 Go 时，上述跨语言用例会跳过，需要用 pytest 启动。两种命令都不会拨号或更改系统路由。

Windows Server 2022 x64 云机已完成 GUI 启动、单实例、退出及[成都到上海的实际连接和恢复测试](windows-cloud-test.md)。云端自动化使用系统会话中的隐藏窗口。Windows 10 / 11 普通用户桌面仍需验收缩放、交互、权限和真实拨号。

## 验收重点

- Windows 需要有可用域名且证书匹配的节点。仅有 IP 证书的节点不参与 Windows 分配。若所有域名节点已满，待有空位后刷新。已有 IP 节点不可直接以相同 IP 重复注册。详见 [strongSwan 的 Windows 证书要求](https://docs.strongswan.org/docs/latest/interop/windowsCertRequirements.html)。
- Android 11、12 结合系统 VPN 网络与节点回报判断连接，Android 13 起进一步使用本应用的 [系统连接状态](https://developer.android.com/reference/android/net/VpnManager)。应用登录密码不写入本地存储。HTTPS 版本的登录令牌通过 Windows 用户加密或 Android Keystore 保护，调试回环版仅保留在内存中。
- 真机至少验证授权取消、同地区多节点、设备名额已满、账户过期、系统手动断开、代理冲突、休眠唤醒、Wi-Fi 和移动网络切换、超过一小时的连接与断开后路由恢复。先验证独立设备在无本地后端时可用，再进行正式签名与发布。
