# Android 兼容性与复测

经纬 APK 最低为 Android 11（API 30），编译和目标版本为 Android 15（API 35）。连接使用 [VpnManager](https://developer.android.com/reference/android/net/VpnManager) 和 [Ikev2VpnProfile](https://developer.android.com/reference/android/net/Ikev2VpnProfile.Builder)，无需另装 Tailscale 或 Google Play 服务。是否可用取决于手机系统实际提供的能力。

打开登录页即可检查。应用会读取系统 VPN 服务和 IPsec 隧道功能标记，订阅页同时显示 Android API 版本。未检测到接口时仍可查看订阅，不会申请连接名额。检测通过只说明有相关接口。系统授权、证书、网络和服务器都可能影响最终连接。

## 一套 APK 的适配原则

最低 API 级别决定能否安装，系统提供的能力决定能否申请 VPN，授权和隧道结果决定能否使用。按 [Android 设备兼容性说明](https://developer.android.com/guide/practices/compatibility) 和实际能力分支。小米、OPPO、vivo、能运行标准 Android 应用的华为设备共用代码与 APK。当前不引入厂商 SDK，不按品牌猜测接口能力。

- Android 11、12、12L 通过系统 VPN 网络状态和节点记录联合判断。Android 13 起增加本应用的 VPN 状态检查。
- 缺少系统 VPN 服务或 `FEATURE_IPSEC_TUNNELS` 时禁用连接，保留登录和订阅。清单中此功能为可选，以便缺少功能的设备仍能安装。系统不允许 VPN 时，即便版本达标也可能拒绝授权。
- 遇到差异先用同一 APK 复现，记录 API、系统版本、功能标记与现象。可通过标准接口兼容就修在公共代码中。仅对能稳定复现的系统差异考虑局部处理。

## 软件测试先行

1. 本地 JVM 运行规则检查和 [Robolectric](https://developer.android.com/training/testing/local-tests/robolectric) 界面测试。覆盖不同 Android API 和功能标记，不连接手机，不上传 APK。
2. 在 [Android Studio 虚拟设备](https://developer.android.com/studio/run/managing-avds)上运行同一个调试 APK，验证系统弹窗、取消和后台回收。优先覆盖最低版本、Android 13 状态接口分界及较新版本。更改虚拟设备屏幕外形不能还原厂商系统服务。
3. 仅在出现厂商相关差异或准备发布验收时考虑下列平台。云真机仍使用物理手机，自动化云测也可能使用真机。本轮未登录、上传 APK 或使用云设备。

| 官方平台 | 能验证什么 | 使用边界 |
| --- | --- | --- |
| [Android Studio Device Streaming](https://developer.android.com/studio/run/android-device-streaming) | 同一入口提供小米、OPPO、vivo 等合作实验室的远程设备 | 基于 Firebase，具体型号、系统地区版本、可用性和额度需另查 |
| 华为 [DevEco Studio](https://developer.huawei.com/consumer/cn/deveco-studio)、[云测试](https://developer.huawei.com/consumer/cn/agconnect/cloud-test)、[云调试](https://developer.huawei.com/consumer/cn/agconnect/cloud-adjust) | DevEco 模拟器面向鸿蒙应用。云平台另有 Android 自动化测试、虚拟设备及远程调试 | 选择 Android 环境才能验证本项目 APK，鸿蒙原生应用需要独立评估 |
| 小米 [TestIt](https://dev.mi.com/xiaomihyperos/documentation/detail?pId=1523) | 安装与启动、稳定性、内存、主线程耗时、远程操作 | 适合针对 MIUI、HyperOS 复现问题 |
| OPPO [自动化测试](https://open.oppomobile.com/bbs/forum.php?mod=viewthread&tid=6299)、[远程设备](https://open.oppomobile.com/cloudmachine/device/list-plus) | 应用兼容性测试、ColorOS 机型远程调试 | 需要核对可用机型和权限 |
| vivo [VCL 云测](https://developers.vivo.com/doc/d/0668af0141fb458ca254a80602da43e0) | 自动化遍历、崩溃、卡死、隐私自检、远程调试 | 适合针对 OriginOS 复现问题 |

官方介绍未保证能在云设备上切换系统 VPN、改变出口或维持调试连接。云测前应先核实平台限制，使用独立的测试环境和临时账号。回环调试版不会直接连到开发机，自动遍历通过也不能证明已换 IP。

## 在电脑上重复检查

2026 年 12 月 28 日复测结果如下。测试加载经纬的 Android 界面代码和资源，系统功能由框架模拟。结果不能代表任一厂商系统上的隧道连接和流量表现。

| Android 版本 | API 级别 | 有 IPsec 功能标记 | 无 IPsec 功能标记 |
| --- | --- | --- | --- |
| 11、12、12L | 30、31、32 | 3 项通过 | 3 项通过 |
| 13、14、15 | 33、34、35 | 3 项通过 | 3 项通过 |
| 16、17 | 36、37 | 2 项通过 | 2 项通过 |

合计 16 项通过，无失败或跳过。Android 12L 作为单独的 API 级别测试。每次模拟结束后释放工作线程和进程内的单例，避免不同设备之间沿用之前的功能检查结果。

准备 Android SDK Platform 35、Build Tools 35.0.0、Python 3 和 JDK 21。设置 `ANDROID_HOME` 和 `JAVA_HOME`。普通 APK 仍可用 JDK 17 构建。软件测试使用 [Robolectric 4.18.1](https://robolectric.org/compatibility_table/)，API 36 和 37 需要 JDK 21。首次执行会下载测试依赖和所选 Android 框架，八个框架合计约 1.3 GiB。后续复用本地缓存。

```bash
# 在仓库根目录执行，覆盖 API 30 到 37
./scripts/test-android-compat.sh

# 快速复测最低版本、状态接口分界和目标版本
./scripts/test-android-compat.sh 30,33,35
```

每个版本运行两次，分别设置存在和缺少 IPsec 隧道能力。均模拟有系统 VPN 服务。检查应用启动、登录页提示、离线体验禁止拨号、订阅页设备信息、已开通地区和连接按钮。用内存中的样例账号检查带时区的有效期及到期拦截。只检查按钮状态，不点击拨号，不申请凭据，不与 Android 设备或后端通信。

报告在 `clients/android/app/build/reports/tests/testDebugUnitTest/index.html`。脚本会检查执行数量与跳过项，防止遗漏某个版本时误判全部通过。普通构建无需启用这组依赖。

## 完整模拟器已测范围

| 环境 | 结果 | 未覆盖 |
| --- | --- | --- |
| Android 11，API 30，ARM64 原生模拟器，12 月 27 日 | 发现并修复到期时间解析问题。重装后登录、有效期、广东切换上海、系统弹窗、取消授权、后台关闭、记录和订阅页通过 | 允许授权后的隧道与公网验证 |
| Android 13，API 33，ARM64 原生模拟器，12 月 28 日 | 登录、订阅、选区、取消、中断后重登、离线允许授权、断开重试及名额回收通过 | 未连真实节点，未测跨省公网 IP |
| Android 15，API 35，前一版模拟器 | 登录、选区、取消授权和名额回收通过 | 本版复测、真实拨号 |
| Android 12、12L、14、16 及以后 | 待测 | 12 优先覆盖旧状态判断，13 及以上覆盖本应用连接状态和网络切换 |

**Android 11 回归**　同一测试账号登录成功，但原版无法解析后台带 `+00:00` 的到期时间，显示「—」，按钮禁用。订阅、记录及连接凭据现在统一解析带时区的时间，再转为本地时区。规则测试覆盖 Z、非零偏移、带微秒的 UTC 及缺少时区的输入。

## Android 13 完整模拟器实测

2026 年 12 月 28 日在 macOS 上使用 Android Emulator 37.3.10、API 33 ARM64 默认系统镜像和调试 APK。登录及订阅来自本机临时后台。核对 `android.software.ipsec_tunnels` 功能标记和系统授权弹窗。仅在模拟器没有默认网络、保留 ADB 回环转发的条件下允许授权。没有修改 Mac 的 VPN 或代理。

| 轮次 | 操作 | 观察结果 |
| --- | --- | --- |
| 1 | 从广东切到上海，弹窗选择取消 | 未连接，上海仍可选，后台关闭成功 |
| 2 | 授权窗口打开时停止测试应用，重启再登录 | 保留上海选择，识别未完成申请并关闭 |
| 3 | 模拟器断开外网，允许授权，撤掉后台转发后点断开，再恢复转发 | 无隧道时显示等待确认。后台恢复后名额已释放，但提示成上次连接未完成或到期 |
| 4 | 安装修正版，重复第 3 轮断开和恢复，复用系统授权 | 中断时显示待核实，恢复后按原连接 ID 自动重试，确认不再占用才显示已释放 |
| 5 | 再次申请，后台可用时正常断开 | 回到未连接，可以再次申请 |

后台日志中 5 次申请和 5 个不同连接的关闭请求均返回 HTTP 200。这里验证客户端生命周期、状态显示与名额回收。节点操作由测试程序模拟，零流量和「等待确认」符合预期。实际 IKEv2 握手、流量统计和出口变化仍待验证。

## 模拟器复现

1. 准备独立的临时 Android 虚拟设备，本轮使用 Android 13。运行 `./scripts/build-android.sh` 构建默认调试包。用 `adb -s <模拟器序列号> install -r output/RegionalVPN-Android.apk` 安装。
2. 在仓库根目录执行 `PYTHONPATH=service .venv/bin/python scripts/android-fixture.py`。只监听开发机回环地址，使用临时数据库、虚拟节点和随机测试密码，退出即清理。先确认设备的 8765 端口没有其他转发。
3. 用 `adb -s <模拟器序列号> reverse --no-rebind tcp:8765 tcp:18766` 转发。输入终端显示的测试账号，检查有效期与广东、上海两个已开通地区。
4. 选择上海，点连接，在系统弹窗取消。检查申请和关闭请求均返回 200，界面显示「未连接」，记录有结束时间、未连通和零流量。这里的网关响应由测试程序模拟，不能用于实际连接。
5. 复测异常退出时，在授权弹窗停留，在测试设备执行 `adb -s <模拟器序列号> shell am force-stop com.regionalvpn.client.debug`，重新打开并登录。检查旧申请是否关闭。
6. 仅在一次性虚拟设备中测试允许授权。先在模拟器内关闭 Wi-Fi 和移动数据，核实没有默认网络，保留 ADB 转发。授权后应显示等待确认。仅移除本次反向转发，点断开，确认出现待核实提示，再恢复第 3 步的转发。应用在前台轮询，确认原申请关闭后应允许再次连接。
7. 移除本次转发 `adb -s <模拟器序列号> reverse --remove tcp:8765`，停止测试程序。普通用户无需这套开发流程。

## 后续验收备忘（当前阶段不执行）

- **小米 MIUI / HyperOS**　保留默认省电策略，先测锁屏 15 分钟、唤醒、切后台、返回前台和状态同步。[小米说明](https://www.mi.com/global/support/faq/details/KA-538010/)提及后台网络限制。若订阅刷新延迟，分开检查应用联网、系统 VPN 状态和节点记录，无需预先关闭全局省电。
- **华为 EMUI 或能运行 APK 的鸿蒙设备**　检查安装、Android API 等级、系统 IKEv2 能力及首次授权弹窗。不能只凭手机型号或鸿蒙版本号推断。
- **HarmonyOS 5 及以上**　[华为说明](https://consumer.huawei.com/cn/support/content/zh-cn16061787/)涉及卓易通安装部分应用。兼容环境能打开 APK 也不能证明可以控制宿主系统 VPN。当前不列入已支持范围。
- **每台真机**　记录型号、系统完整版本、API、应用版本、接入网络和故障步骤。使用独立的 HTTPS 会员服务与真实节点，核对授权、连接前后 IPv4、地区、流量、锁屏、Wi-Fi 与蜂窝切换、系统手动断开、到期回收及原出口恢复。手机如已有其他 VPN，先在单独的测试机验证。日志不记录密码、令牌或临时凭据。
