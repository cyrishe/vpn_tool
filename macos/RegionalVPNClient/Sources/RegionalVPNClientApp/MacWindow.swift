#if os(macOS)
import SwiftUI
import AppKit
#if SWIFT_PACKAGE
import RegionalVPNClientCore
#endif

private let ink = Color(red: 0.06, green: 0.16, blue: 0.19)
private let jade = Color(red: 0.0, green: 0.44, blue: 0.36)
private let glow = Color(red: 0.49, green: 0.94, blue: 0.78)

@main @MainActor
struct RegionalMacApp: App {
    private let model: MacSession

    init() {
        let api = MacService()
        #if SWIFT_PACKAGE || (DEBUG && REGIONAL_PRIVATE_TEST)
        var token: String?
        if CommandLine.arguments.contains("--session-stdin"), isatty(STDIN_FILENO) == 0 {
            let data = FileHandle.standardInput.readData(ofLength: 512)
            let raw = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            if raw.wholeMatch(of: /[A-Za-z0-9_-]{32,128}/) != nil { token = raw }
        }
        let vault = InMemoryCredentialStore(token: token)
        #else
        let vault = KeychainCredentialStore(service: "com.regionalvpn.mac." + api.base.absoluteString)
        #endif
        model = MacSession(api: api, tunnel: SystemTunnel(), vault: vault,
                           device: DeviceIdentityProvider().clientDeviceId())
        Task { [model] in
            await model.restore()
            var ticks = 0
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(4))
                ticks += 1
                guard model.hasLease || ticks >= 11 else { continue }
                ticks = 0
                await model.refresh(quiet: true)
            }
        }
    }

    var body: some Scene {
        Window("经纬", id: "main") {
            MacWindow(model: model)
                .frame(minWidth: 810, minHeight: 620)
                .preferredColorScheme(.light)
                .onAppear {
                    NSApp.setActivationPolicy(.regular)
                    NSApp.activate(ignoringOtherApps: true)
                }
        }
        .windowStyle(.hiddenTitleBar)
        .defaultSize(width: 852, height: 656)
        MenuBarExtra {
            QuickMenu(model: model)
        } label: {
            Image(systemName: model.confirmed ? "checkmark.shield.fill" : "globe")
                .accessibilityLabel("经纬 · " + model.title)
        }
    }
}

private struct QuickMenu: View {
    let model: MacSession
    @Environment(\.openWindow) private var show
    func open() {
        show(id: "main")
        NSApp.activate(ignoringOtherApps: true)
    }
    var body: some View {
        Button("打开经纬", action: open)
        if model.account != nil {
            Text(model.title + " · " + (model.chosen?.name ?? "未选地区"))
            if !model.manual {
                if model.canStop {
                    Button("断开连接") { Task { await model.disconnect() } }.disabled(model.busy)
                } else {
                    Button("连接所选地区") { open(); Task { await model.connect() } }.disabled(!model.available)
                }
            }
            Button("刷新状态") { Task { await model.refresh() } }.disabled(model.busy)
        }
        Divider()
        if model.canStop { Text("退出应用不会自动断开 VPN") }
        Button("退出经纬") { NSApp.terminate(nil) }.keyboardShortcut("q")
    }
}

private enum Page: String, CaseIterable {
    case network = "网络连接", history = "连接记录", account = "我的订阅"
    var icon: String {
        switch self {
        case .network: "point.3.connected.trianglepath.dotted"
        case .history: "clock.arrow.circlepath"
        case .account: "person.crop.circle"
        }
    }
}

private func dateText(_ date: Date?) -> String {
    guard let date else { return "—" }
    let formatter = DateFormatter()
    formatter.dateFormat = "yyyy.MM.dd  HH:mm"
    return formatter.string(from: date)
}

private func size(_ value: Int64) -> String {
    ByteCountFormatter.string(fromByteCount: value, countStyle: .file)
}

private extension View {
    func card() -> some View {
        padding(20).background(.white, in: RoundedRectangle(cornerRadius: 18))
            .overlay(RoundedRectangle(cornerRadius: 18).stroke(ink.opacity(0.07)))
    }
}

private struct MacWindow: View {
    @Bindable var model: MacSession
    @State private var page = Page.network
    @State private var email = ""
    @State private var password = ""
    @State private var manualDialog = false
    @State private var proxy = SystemTunnel.proxyEnabled

    var body: some View {
        HStack(spacing: 0) {
            sidebar
            VStack(alignment: .leading, spacing: 16) {
                if let user = model.account {
                    HStack {
                        Text(page.rawValue).font(.title2.bold())
                        Spacer()
                        Text(user.active ? "有效期至  " + dateText(user.endsAt) : "订阅未生效")
                            .foregroundStyle(.secondary).font(.callout)
                        Button {
                            proxy = SystemTunnel.proxyEnabled
                            Task { await model.refresh() }
                        } label: { Image(systemName: "arrow.clockwise") }
                        .help("刷新订阅和连接状态").disabled(model.busy).keyboardShortcut("r")
                    }
                    notice
                    ScrollView {
                        VStack(spacing: 16) {
                            switch page {
                            case .network: network(user)
                            case .account: subscription(user)
                            case .history: history(user)
                            }
                        }.padding(1)
                    }.scrollBounceBehavior(.basedOnSize)
                } else {
                    Spacer()
                    login
                    Spacer()
                }
            }.padding(28).frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Color(red: 0.955, green: 0.97, blue: 0.97))
        }
        .foregroundStyle(ink).tint(jade)
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            proxy = SystemTunnel.proxyEnabled
            if model.account != nil { Task { await model.refresh(quiet: true) } }
        }
        .alert("获取临时 VPN 配置？", isPresented: $manualDialog) {
            Button("取消", role: .cancel) {}
            Button("继续") { Task { await model.connect() } }
        } message: {
            Text("内测版会申请一个设备名额并打开含临时凭据的描述文件。请在系统设置中安装，再开启“经纬内测”。请勿分享该文件。")
        }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Image(systemName: "globe").font(.system(size: 30)).foregroundStyle(glow)
                Text("经纬").font(.system(size: 23, weight: .semibold)).tracking(3)
            }.padding(.leading, 10).padding(.bottom, 28)
            if let user = model.account {
                ForEach(Page.allCases, id: \.self) { item in
                    Button { page = item } label: {
                        HStack(spacing: 12) {
                            Image(systemName: item.icon).frame(width: 20)
                            Text(item.rawValue).font(.system(size: 14, weight: .medium))
                            Spacer()
                        }.padding(13).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .foregroundStyle(page == item ? glow : .white.opacity(0.8))
                    .background(page == item ? glow.opacity(0.12) : .clear, in: RoundedRectangle(cornerRadius: 11))
                }
                Spacer()
                VStack(alignment: .leading, spacing: 7) {
                    Label(MacService.privateTrial ? "本机内测" : "系统 VPN", systemImage: "desktopcomputer")
                        .foregroundStyle(glow)
                    Text(user.email).lineLimit(1).truncationMode(.middle).help(user.email)
                }.padding(10)
            } else {
                Spacer()
                Text("切换地区\n验证网络出口").font(.title3).lineSpacing(6).padding(10)
            }
        }.foregroundStyle(.white).padding(.horizontal, 16).padding(.top, 52).padding(.bottom, 22)
            .frame(width: 203).background(ink.ignoresSafeArea())
    }

    @ViewBuilder private var notice: some View {
        if let warning = model.warning {
            Label(warning, systemImage: "exclamationmark.triangle").foregroundStyle(.brown).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var login: some View {
        VStack(alignment: .leading, spacing: 17) {
            Text("登录经纬").font(.largeTitle.bold())
            Text(MacService.privateTrial ? "本机内测版需要本地服务或已建立的私有通道。" : "登录后即可查看订阅和已开通的地区。").foregroundStyle(.secondary)
            Group {
                TextField("邮箱", text: $email).textContentType(.username)
                SecureField("密码", text: $password).textContentType(.password)
            }.textFieldStyle(.roundedBorder).controlSize(.large)
            Text("经纬使用账号和随机设备标识核验订阅，记录连接时间、地区、节点和上下行流量，用于管理设备名额和统计用量。出口检测仅在你选择后进行。")
                .font(.callout).foregroundStyle(.secondary).lineSpacing(4).fixedSize(horizontal: false, vertical: true)
            notice
            HStack {
                Button(model.busy ? "正在读取…" : "登录") {
                    let secret = password
                    password = ""
                    page = .network
                    Task { await model.login(email, secret) }
                }.buttonStyle(.borderedProminent).controlSize(.large).keyboardShortcut(.defaultAction)
                    .disabled(model.busy || email.isEmpty || password.isEmpty)
                if model.stale {
                    Button("重试上次登录") { Task { await model.restore() } }.disabled(model.busy)
                }
            }
        }.frame(maxWidth: 348).card().frame(maxWidth: .infinity)
    }

    private func network(_ user: MacAccount) -> some View {
        Group {
            VStack(spacing: 14) {
                HStack(spacing: 28) {
                    Button(action: operate) {
                        ZStack {
                            Circle().fill(jade.opacity(0.06))
                            Circle().stroke(jade.opacity(0.2), lineWidth: 1).padding(9)
                            Circle().fill((model.canStop ? ink : jade).gradient).padding(19)
                            if model.busy { ProgressView().controlSize(.small).colorScheme(.dark) }
                            else { Image(systemName: "power").font(.system(size: 33, weight: .medium)).foregroundStyle(.white) }
                        }.frame(width: 134, height: 134)
                    }.buttonStyle(.plain).help(action).accessibilityLabel(action).disabled(disabled)
                    VStack(alignment: .leading, spacing: 11) {
                        Text(model.title).font(.system(size: 24, weight: .semibold))
                            .foregroundStyle(model.confirmed ? jade : ink)
                        HStack {
                            Image(systemName: "mappin.and.ellipse").foregroundStyle(jade)
                            Picker("出口地区", selection: Binding(get: { model.selection }, set: { model.select($0) })) {
                                if model.chosen == nil { Text(model.current?.province ?? "未开通地区").tag(model.selection) }
                                ForEach(user.regions) { r in
                                    Text(r.name + (r.available || r.id == model.current?.province ? "" : " · 暂不可用"))
                                        .tag(r.id).disabled(!r.available)
                                }
                            }.labelsHidden().frame(width: 165).disabled(model.canStop || model.busy)
                        }
                        Button(action, action: operate).controlSize(.large).buttonStyle(.borderedProminent).disabled(disabled)
                    }
                    Spacer(minLength: 0)
                }.padding(.leading, 10)
                if let c = model.current {
                    Divider()
                    HStack {
                        Text(c.address).monospacedDigit()
                        Spacer()
                        Text("↑ " + size(c.upload) + "   ↓ " + size(c.download))
                        Spacer()
                        if let start = c.connectedAt { Text(start, style: .timer).monospacedDigit() }
                    }.foregroundStyle(.secondary)
                }
                Text(hint(user)).font(.callout).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading)
                    .fixedSize(horizontal: false, vertical: true)
            }.card()
            verification
            if proxy {
                Label("已检测到系统代理，浏览器可能仍走原出口。建议连接后核对公网 IP。", systemImage: "info.circle")
                    .font(.callout).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    private func hint(_ user: MacAccount) -> String {
        if model.stale { return "上次读取失败，正在等待刷新。请同时检查系统 VPN 状态。" }
        if model.manual && model.confirmed { return "连接已由节点确认。请先在系统设置中关闭“经纬内测”，再在此释放名额。" }
        if model.manual && model.hasLease { return "请在系统设置中安装并开启“经纬内测”。结束时先关闭系统 VPN，再在此释放名额。" }
        if model.hasLease { return "系统连接状态与节点定期同步。切换地区前请先断开。" }
        if !user.active { return "订阅未生效，请联系管理员开通或续订。" }
        if user.connections.filter({ $0.closedAt == nil }).count >= user.maxDevices { return "设备名额已满，请先断开其他设备。" }
        if model.chosen?.available != true { return "当前没有可用节点，请稍后刷新或联系管理员。" }
        return model.manual ? "内测版需要在系统设置中安装并开启 VPN。获取配置会占用一个设备名额。" :
            "首次连接时，请允许经纬添加 VPN 配置。后续可从菜单栏连接或断开。"
    }

    private var action: String {
        if model.manual { return model.hasLease ? "释放名额" : "获取临时配置" }
        return model.canStop ? "断开连接" : "连接" + (model.chosen?.name ?? "")
    }
    private var disabled: Bool { model.busy || (!model.canStop && !model.available) }
    private func operate() {
        if model.canStop { Task { await model.disconnect() } }
        else if model.manual { manualDialog = true }
        else { Task { await model.connect() } }
    }

    private var verification: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("公网出口检测").font(.headline)
                Spacer()
                Button(model.checking ? "检测中…" : "立即检测") { Task { await model.measure() } }
                    .disabled(model.busy || model.checking || (model.hasLease && !model.confirmed))
            }
            HStack {
                reading("连接前", model.before)
                Image(systemName: "arrow.right").foregroundStyle(.tertiary)
                reading("连接后", model.after)
            }
            if let status = model.detectedError ?? model.result?.description {
                Text(status).foregroundStyle(model.result == .switched ? jade : .brown)
            }
            Divider()
            Toggle("连接前后自动检测", isOn: $model.autoCheck).disabled(model.hasLease || model.busy)
            Group {
                #if SWIFT_PACKAGE || (DEBUG && REGIONAL_PRIVATE_TEST)
                Text("检测时会访问 myip.ipip.net，该服务可见本次请求的公网 IP。")
                #else
                Text("仅核对本应用请求的出口 IP 与节点地址，浏览器的代理设置可能不同。")
                #endif
            }.font(.callout).foregroundStyle(.secondary)
        }.card()
    }

    private func reading(_ name: String, _ value: ExitReading?) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(name).foregroundStyle(.secondary)
            Text(value?.ip ?? "待检测").font(.system(size: 16, weight: .medium, design: .monospaced)).textSelection(.enabled)
            if let place = value?.place { Text(place).font(.caption).foregroundStyle(.secondary) }
        }.frame(maxWidth: .infinity, alignment: .leading).padding(12)
            .background(ink.opacity(0.035), in: RoundedRectangle(cornerRadius: 10))
    }

    private func subscription(_ u: MacAccount) -> some View {
        VStack(alignment: .leading, spacing: 18) {
            Text(u.plan ?? "暂无套餐").font(.title2.bold())
            LabeledContent("登录账号", value: u.email)
            LabeledContent("订阅开始", value: dateText(u.startsAt))
            LabeledContent("到期时间", value: dateText(u.endsAt))
            LabeledContent("同时在线设备上限", value: String(u.maxDevices))
            LabeledContent("累计上传 / 下载", value: size(u.upload) + " / " + size(u.download))
            Divider()
            Text("已开通地区").font(.headline)
            if u.regions.isEmpty { Text("暂无地区") }
            ForEach(u.regions) { r in
                LabeledContent(r.name, value: r.available ? "可用" : "暂不可用")
            }
            Divider()
            Button(model.canStop ? "结束本次授权并退出登录" : "退出登录") {
                Task { await model.logout(); page = .network }
            }.disabled(model.busy)
        }.card()
    }

    @ViewBuilder private func history(_ u: MacAccount) -> some View {
        if u.connections.isEmpty {
            ContentUnavailableView("暂无连接记录", systemImage: "clock")
        }
        ForEach(u.connections) { c in
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text(u.regions.first { $0.id == c.province }?.name ?? c.province).font(.headline)
                    Text(c.address).textSelection(.enabled)
                    Spacer()
                    Text(c.label).foregroundStyle(jade)
                }
                Text(dateText(c.connectedAt ?? c.requestedAt) + "  →  " + (c.closedAt == nil ? "尚未结束" : dateText(c.closedAt)))
                    .monospacedDigit()
                HStack {
                    Text(c.platform + "  ·  " + c.node)
                    Spacer()
                    Text("↑ " + size(c.upload) + "    ↓ " + size(c.download))
                }.foregroundStyle(.secondary)
            }.card()
        }
    }
}
#endif
