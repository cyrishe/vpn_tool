#if os(macOS)
import Foundation
import Observation

@MainActor public protocol MacTunnel {
    var manual: Bool { get }
    func start(_ message: TunnelMessage) async throws
    func stop() async throws
    func state() async -> LinkState
    func cleanup()
}

public enum LinkState: Sendable { case unknown, starting, connected, stopping, disconnected }

@MainActor @Observable public final class MacSession {
    public private(set) var account: MacAccount?
    public private(set) var busy = false
    public private(set) var warning: String?
    public private(set) var link = LinkState.unknown
    public private(set) var stale = false
    public private(set) var before: ExitReading?
    public private(set) var after: ExitReading?
    public private(set) var result: ExitResult?
    public private(set) var checking = false
    public private(set) var detectedError: String?
    public private(set) var reservedID: String?
    public private(set) var selection = ""
    public var autoCheck = false
    public var manual: Bool { tunnel.manual }
    public var current: MacConnection? { account?.current(device: device) }
    public var hasLease: Bool { current != nil || reservedID != nil }
    public var confirmed: Bool {
        !stale && current?.status == "connected" && (manual || link == .connected)
    }
    public var canStop: Bool {
        hasLease || link == .connected || link == .starting || link == .stopping
    }
    public var available: Bool {
        !busy && !checking && !canStop && !stale && account?.canStart(region: selection, device: device) == true
    }
    public var chosen: MacRegion? {
        account?.regions.first { $0.id == (current?.province ?? selection) }
    }
    public var title: String {
        if stale { return "状态待核实" }
        if let current {
            if current.status == "connected" && !confirmed { return "正在核实系统连接" }
            if current.status == "pending" { return manual ? "等待系统连接" : "正在连接" }
            return current.label
        }
        if hasLease { return "正在确认授权" }
        if link == .connected || link == .starting { return "系统 VPN 仍在运行" }
        if link == .stopping { return "正在断开" }
        return "未连接"
    }

    private let api: any MacAPI
    private let tunnel: any MacTunnel
    private let vault: any CredentialStoring
    private let device: String
    private var token = ""
    private var pollInFlight = false
    private var checkingID = UUID()
    private var autoPending = false

    public init(api: any MacAPI, tunnel: any MacTunnel, vault: any CredentialStoring, device: String) {
        self.api = api
        self.tunnel = tunnel
        self.vault = vault
        self.device = device
    }

    public func select(_ region: String) {
        if !hasLease && !busy && account?.regions.contains(where: { $0.id == region && $0.available }) == true {
            selection = region
        }
    }

    public func restore() async {
        guard !busy, account == nil, let saved = vault.loadAccessToken() else { return }
        token = saved
        await refresh()
    }

    public func login(_ email: String, _ password: String) async {
        guard account == nil, await begin() else { return }
        defer { busy = false }
        warning = nil
        do {
            let key = try await api.login(email: email.trimmingCharacters(in: .whitespacesAndNewlines), password: password)
            token = key
            do { try vault.saveAccessToken(key) }
            catch { warning = "钥匙串不可用，本次登录仅保留到退出应用。" }
            try await sync()
        } catch { stale = !token.isEmpty; await handle(error) }
    }

    private func sync() async throws {
        let old = current
        let priorID = reservedID
        let key = token
        let snapshot = try await api.account(key)
        guard key == token, !token.isEmpty else {return}
        account = snapshot
        stale = false
        selection = current?.province ?? snapshot.choice(previous: selection)
        reservedID = current?.id
        link = await tunnel.state()
        if current?.status != "pending" { tunnel.cleanup() }
        if current == nil && (old != nil || priorID != nil || canStop) {
            invalidateCheck()
            if !manual && (old != nil || priorID != nil || link == .connected || link == .starting) {
                try await tunnel.stop()
                link = await tunnel.state()
            }
        }
        if !confirmed {
            result = nil
            after = nil
        }
    }

    private func handle(_ error: Error) async {
        if case MacIssue.expired = error {
            try? vault.clearAccessToken()
            if !manual { try? await tunnel.stop() }
            link = await tunnel.state()
            reservedID = nil
            autoCheck = false
            stale = false
            account = nil
            token = ""
            invalidateCheck()
            tunnel.cleanup()
        }
        warning = error.localizedDescription
    }

    public func refresh(quiet: Bool = false) async {
        guard !busy, !pollInFlight, !token.isEmpty else { return }
        pollInFlight = true
        if !quiet { busy = true; warning = nil }
        defer { pollInFlight = false; if !quiet {busy = false} }
        do {
            let wasStale = stale
            try await sync()
            if wasStale { warning = nil }
        } catch {
            stale = true
            result = nil
            await handle(error)
            return
        }
        await checkIfReady()
    }

    private func checkIfReady() async {
        if autoPending && confirmed {
            autoPending = false
            await measure()
        }
    }

    // UI operations wait for an in-flight read to avoid applying stale server state.
    private func begin() async -> Bool {
        guard !busy else { return false }
        busy = true
        while pollInFlight {
            do { try await Task.sleep(for: .milliseconds(40)) }
            catch { busy = false; return false }
        }
        warning = nil
        return true
    }

    public func connect() async {
        let intended = selection
        guard available, await begin() else { return }
        defer { busy = false }
        guard intended == selection else {
            warning = "可用地区已变化，请确认后重新连接。"
            return
        }
        guard !canStop, !stale, account?.canStart(region: selection, device: device) == true else { return }
        invalidateCheck(clearBefore: false)
        if autoCheck { await measure() }
        guard !token.isEmpty else { return }
        let region = selection
        do {
            let lease = try await api.issue(token, region: region, device: device)
            reservedID = lease.id
            do {
                try await tunnel.start(lease.validated(for: region))
                link = .starting
                autoPending = autoCheck
            } catch {
                tunnel.cleanup()
                let closed = try? await api.revoke(token, id: lease.id)
                if closed != nil && closed != "closing" { reservedID = nil }
                await handle(error)
                do { try await sync() }
                catch { stale = true; await handle(error) }
                return
            }
            try await sync()
            await checkIfReady()
        } catch {
            await handle(error)
            if !token.isEmpty {
                do { try await sync() }
                catch { stale = true; await handle(error) }
            }
        }
    }

    public func disconnect() async {
        guard await begin() else { return }
        defer { busy = false }
        await close()
    }

    private func close() async {
        let id = current?.id ?? reservedID
        invalidateCheck()
        var localFailure = false
        do { try await tunnel.stop() } catch { localFailure = true }
        tunnel.cleanup()
        link = await tunnel.state()
        if let id, !token.isEmpty {
            do {
                if try await api.revoke(token, id: id) == "closing" { warning = "节点正在回收授权，请稍后刷新。" }
                try await sync()
            } catch { stale = true; await handle(error) }
        }
        if localFailure { warning = "系统未确认断开，请检查系统 VPN 开关。" }
    }

    public func logout() async {
        guard await begin() else { return }
        defer { busy = false }
        if hasLease || link == .connected || link == .starting { await close() }
        var failed = hasLease || link == .connected || link == .starting
        if !token.isEmpty {
            do { try await api.logout(token) } catch { failed = true }
        }
        do { try vault.clearAccessToken() } catch { failed = true }
        token = ""
        account = nil
        reservedID = nil
        selection = ""
        autoCheck = false
        stale = false
        invalidateCheck()
        tunnel.cleanup()
        warning = failed ? "已退出当前界面，请检查网络、钥匙串和系统 VPN 状态。" : nil
    }

    private func invalidateCheck(clearBefore: Bool = true) {
        checkingID = UUID()
        checking = false
        autoPending = false
        if clearBefore { before = nil }
        after = nil
        result = nil
        detectedError = nil
    }

    public func measure() async {
        guard !checking, !token.isEmpty else {return}
        let id = current?.id
        let nonce = UUID()
        checkingID = nonce
        checking = true
        detectedError = nil
        result = nil
        if id == nil { before = nil } else { after = nil }
        defer { if nonce == checkingID {checking = false} }
        do {
            let reading = try await api.measure(token)
            guard nonce == checkingID, id == current?.id else {return}
            if let c = current {
                after = reading
                result = .check(before: before, now: reading, target: c.address,
                                region: chosen?.name ?? c.province, confirmed: confirmed)
            } else {
                before = reading
            }
        } catch {
            if nonce == checkingID {
                if case MacIssue.expired = error { await handle(error) }
                else { detectedError = "检测失败，请稍后重试。尚未验证实际出口。" }
            }
        }
    }
}
#endif
