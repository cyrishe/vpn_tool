# 经纬 iOS 和 macOS 客户端

两个目标共用 SwiftUI、WKWebView 与 NEVPNManager。只允许预设控制站点的主框架发送连接指令。设备标识为本机生成的随机 UUID。VPN 临时密码经钥匙串引用交给系统。

在此目录执行 `swift test` 和 `swift run RegionalVPNClient` 可在 Mac 上联调 127.0.0.1:8765。SwiftPM 版本只显示预览与手动配置。

正式目标需用 XcodeGen 从 [project.yml](project.yml) 生成工程。选择 RegionalVPNPhone 或 RegionalVPNMac，设置签名团队、Bundle ID、CONTROL_ORIGIN 和 Personal VPN 能力。详见[发布检查](../../docs/release.md)。此前的 v1 模拟控制模块只用于保留原型的测试代码，原生目标仅编译 Console.swift 和 RegionalVPNClientApp。
