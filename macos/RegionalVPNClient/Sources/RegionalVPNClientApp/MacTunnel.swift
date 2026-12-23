#if os(macOS)
import AppKit
import NetworkExtension
import SystemConfiguration
#if SWIFT_PACKAGE
import RegionalVPNClientCore
#endif

@MainActor final class SystemTunnel: MacTunnel {
    #if SWIFT_PACKAGE
    // A development-only path. Distribution builds never generate configuration files.
    let manual = true
    private var directory: URL?
    private var removal: Task<Void, Never>?
    private var termination: NSObjectProtocol?

    func start(_ message: TunnelMessage) async throws {
        guard message.valid, let server = message.server, let user = message.username,
              let password = message.password else { throw MacIssue.invalid }
        cleanup()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        directory = folder
        let url = folder.appendingPathComponent("RegionalVPN.mobileconfig")
        let sa: [String:Any] = ["EncryptionAlgorithm":"AES-256","IntegrityAlgorithm":"SHA2-256",
                                "DiffieHellmanGroup":14]
        let ike: [String:Any] = [
            "RemoteAddress":server, "RemoteIdentifier":server, "LocalIdentifier":user,
            "AuthenticationMethod":"None", "ExtendedAuthEnabled":1, "AuthName":user,
            "AuthPassword":password, "EnablePFS":0, "IKESecurityAssociationParameters":sa,
            "ChildSecurityAssociationParameters":sa
        ]
        let payload: [String:Any] = [
            "PayloadType":"com.apple.vpn.managed", "PayloadIdentifier":"com.regionalvpn.preview.vpn",
            "PayloadUUID":"2F19AE2B-8FEB-4C37-BCA7-CAB4C435EB5F", "PayloadVersion":1,
            "PayloadDisplayName":"经纬内测", "UserDefinedName":"经纬内测",
            "VPNType":"IKEv2", "IKEv2":ike, "IPv4":["OverridePrimary":1]
        ]
        let profile: [String:Any] = [
            "PayloadType":"Configuration", "PayloadIdentifier":"com.regionalvpn.preview",
            "PayloadUUID":"C35BC392-7847-46FF-9746-EFA4EC9BEC1D", "PayloadVersion":1,
            "PayloadDisplayName":"经纬内测", "PayloadScope":"User", "DurationUntilRemoval":86400,
            "PayloadDescription":"仅供本机临时连接 \(server)，授权到期后失效。", "PayloadContent":[payload]
        ]
        let bytes = try PropertyListSerialization.data(fromPropertyList: profile, format: .xml, options: 0)
        guard FileManager.default.createFile(atPath: url.path, contents: bytes, attributes: [.posixPermissions:0o600]),
              NSWorkspace.shared.open(url) else {
            cleanup()
            throw MacIssue.server("系统没有打开配置文件，已申请回收授权。")
        }
        termination = NotificationCenter.default.addObserver(
            forName: NSApplication.willTerminateNotification, object: nil, queue: .main
        ) { _ in try? FileManager.default.removeItem(at: folder) }
        removal = Task { [weak self] in
            do { try await Task.sleep(for: .seconds(180)) } catch { return }
            self?.cleanup()
        }
    }
    func stop() async throws { cleanup() }
    func state() async -> LinkState { .unknown }
    func cleanup() {
        if let termination { NotificationCenter.default.removeObserver(termination) }
        termination = nil
        removal?.cancel()
        removal = nil
        if let directory { try? FileManager.default.removeItem(at:directory) }
        directory = nil
    }
    #else
    let manual = false
    func start(_ message: TunnelMessage) async throws {
        do { try await PersonalVPN.apply(message) }
        catch { throw MacIssue.server("macOS 未启动连接，请确认已允许经纬添加 VPN 配置。") }
    }
    func stop() async throws { try await PersonalVPN.apply(TunnelMessage(action:"disconnect")) }
    func state() async -> LinkState {
        let manager = NEVPNManager.shared()
        do { try await manager.loadFromPreferences() } catch { return .unknown }
        switch manager.connection.status {
        case .connected: return .connected
        case .connecting, .reasserting: return .starting
        case .disconnecting: return .stopping
        case .invalid, .disconnected: return .disconnected
        @unknown default: return .unknown
        }
    }
    func cleanup() {}
    #endif

    static var proxyEnabled: Bool {
        guard let config = SCDynamicStoreCopyProxies(nil) as? [String:Any] else { return false }
        return ["HTTPEnable","HTTPSEnable","SOCKSEnable","ProxyAutoConfigEnable"].contains {
            (config[$0] as? NSNumber)?.boolValue == true
        }
    }
}
#endif
