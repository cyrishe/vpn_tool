#if os(macOS)
import Foundation
import Testing
@testable import RegionalVPNClientCore

private let testID = "a17a6a36-ec3e-4299-87ec-bac0eb1afb18"
private let testAddress = "203.0.113.10"
private let testDevice = "test-mac-1"

private func lease(region: String = "GD", server: String = testAddress) -> MacLease {
    MacLease(id: testID, address: testAddress, server: server,
             username: "rv" + testID.replacingOccurrences(of: "-", with: ""),
             password: String(repeating: "X", count: 32), province: region, endsAt: .distantFuture)
}

@Test func checkMacPayload() throws {
    let data = Data(#"""
    {"email":"demo@example.org","active":true,"plan":"广东","max_devices":1,
     "starts_at":"2026-12-01T00:00:01.000001Z","ends_at":"2030-12-01T00:00:01Z",
     "regions":[{"province":"SH","available":false,"name":"上海"},
                {"province":"GD","available":true,"name":"广东"}],
     "connections":[],"upload":4294967296,"download":50}
    """#.utf8)
    let account = try MacService.decode(MacAccount.self, data)
    #expect(account.choice(previous: "SH") == "GD")
    #expect(account.upload == 4_294_967_296)
    #expect(!account.canStart(region: "SH", device: testDevice, now: .distantPast))
    #expect(!account.canStart(region: "GD", device: testDevice, now: .distantFuture))
    #expect(try lease().validated(for: "GD").valid)
    #expect(try lease(server: "gd.example.org").validated(for: "GD").valid)
    #expect(throws: MacIssue.self) { try lease(server: "203.0.113.11").validated(for: "GD") }
    #expect(throws: MacIssue.self) { try lease().validated(for: "SH") }
    #expect(throws: MacIssue.self) { try lease().validated(for: "GD", now: .distantFuture) }
}

@Test func controlAddressCannotPointAtAdmin() {
    #expect(MacService.validHTTPS(URL(string:"https://vpn.example.org/vpn/client/")!))
    for raw in ["http://vpn.example.org", "https://user@vpn.example.org", "https://vpn.example.org/vpn/",
                "https://vpn.example.org#id", "https://unconfigured.invalid", "https://vpn.example.org?a=b"] {
        #expect(!MacService.validHTTPS(URL(string:raw)!))
    }
}

@Test func verifyExitRequiresNodeAndPublicAddress() throws {
    let old = try ExitReading.parseLocal("当前 IP：198.51.100.1  来自于：中国 上海 上海 联通\n")
    #expect(old.ip == "198.51.100.1")
    #expect(throws: MacIssue.self) { try ExitReading.parseLocal("当前 IP：invalid 来自于：未知") }
    let new = ExitReading(ip: testAddress, place: "中国 广东 广州")
    #expect(ExitResult.check(before: old, now: new, target: testAddress, region: "广东", confirmed: false) == .awaiting)
    #expect(ExitResult.check(before: old, now: old, target: testAddress, region: "广东", confirmed: true) == .unmatched)
    #expect(ExitResult.check(before: old, now: new, target: testAddress, region: "上海", confirmed: true) == .wrongRegion)
    #expect(ExitResult.check(before: new, now: new, target: testAddress, region: "广东", confirmed: true) == .unchanged)
    #expect(ExitResult.check(before: nil, now: new, target: testAddress, region: "广东", confirmed: true) == .matched)
    #expect(ExitResult.check(before: old, now: new, target: testAddress, region: "广东", confirmed: true) == .switched)
}

private actor StubAPI: MacAPI {
    var active: String?
    var expired = false
    var revocations = 0
    var measurements = 0
    func expire() { expired = true }
    func status(_ value: String?) { active = value }
    func login(email: String, password: String) async throws -> String { "session" }
    func logout(_ token: String) async throws {}
    func account(_ token: String) async throws -> MacAccount {
        if expired { throw MacIssue.expired }
        let connections = active.map {
            [MacConnection(id: testID, device: testDevice, platform: "macos", province: "GD", node: "test",
                           address: testAddress, status: $0, requestedAt: .now, endsAt: .distantFuture,
                           connectedAt: nil, closedAt: nil, upload: 4, download: 5)]
        } ?? []
        return MacAccount(email: "demo@example.org", plan: "会员", active: true, startsAt: .distantPast,
                          endsAt: .distantFuture, upload: 4, download: 5, maxDevices: 1,
                          regions: [.init(name: "广东", province: "GD", available: true)], connections: connections)
    }
    func issue(_ token: String, region: String, device: String) async throws -> MacLease {
        active = "pending"
        return lease(region: region)
    }
    func revoke(_ token: String, id: String) async throws -> String {
        revocations += 1
        active = nil
        return "closed"
    }
    func measure(_ token: String) async throws -> ExitReading {
        measurements += 1
        if measurements > 2 { throw MacIssue.unavailable }
        return ExitReading(ip: active == nil ? "198.51.100.1" : testAddress)
    }
}

@MainActor private final class StubVPN: MacTunnel {
    var manual = false
    var link = LinkState.disconnected
    var rejected = false
    var stopFails = false
    func start(_ message: TunnelMessage) async throws {
        if rejected { throw MacIssue.server("取消授权") }
        link = .starting
    }
    func stop() async throws {
        if stopFails { throw MacIssue.unavailable }
        link = .disconnected
    }
    func state() async -> LinkState { link }
    func cleanup() {}
}

@MainActor private struct MacFlowTests {
    let vpn = StubVPN()
    let api = StubAPI()
    let vault = InMemoryCredentialStore(token: "session")
    var sut: MacSession { MacSession(api: api, tunnel: vpn, vault: vault, device: testDevice) }

    @Test func waitForBothSignals() async {
        let model = sut
        await model.login("demo@example.org", "password")
        model.autoCheck = true
        await model.connect()
        #expect(!model.available && !model.confirmed)
        #expect(model.account?.canStart(region: "GD", device: "other-mac") == false)
        await api.status("connected")
        await model.refresh()
        #expect(!model.confirmed)
        #expect(await api.measurements == 1)
        vpn.link = .connected
        await model.refresh()
        #expect(model.confirmed && model.result == .switched)
        await model.measure()
        #expect(model.after == nil && model.result == nil && model.detectedError != nil)
        await api.status(nil)
        await model.refresh()
        #expect(model.available && vpn.link == .disconnected)
    }

    @Test func cancelAuthorizationReleasesDevice() async {
        let model = sut
        await model.restore()
        vpn.rejected = true
        await model.connect()
        #expect(await api.revocations == 1)
        #expect(await api.measurements == 0)
        #expect(!model.hasLease && model.warning == "取消授权")
    }

    @Test func stopFailureStillRevokes() async {
        let model = sut
        await model.restore()
        await model.connect()
        vpn.stopFails = true
        await model.disconnect()
        #expect(await api.revocations == 1)
        #expect(model.warning != nil && !model.available)
    }

    @Test func expiryAndLogoutClearPrivateData() async {
        let model = sut
        await model.restore()
        await model.connect()
        await api.expire()
        await model.refresh()
        #expect(vault.loadAccessToken() == nil)
        #expect(model.account == nil && !model.hasLease && vpn.link == .disconnected)
        #expect(model.warning != nil)
    }

    @Test func manualSessionUsesOnlyBackendSignal() async {
        let model = sut
        vpn.manual = true
        await model.restore()
        await model.connect()
        await api.status("connected")
        await model.refresh()
        #expect(model.confirmed)
        await model.logout()
        #expect(await api.revocations == 1)
        #expect(vault.loadAccessToken() == nil && model.account == nil)
    }
}
#endif
