#if os(macOS)
import Foundation
import Network

public struct MacRegion: Codable, Identifiable, Equatable, Sendable {
    public let name: String
    public let province: String
    public let available: Bool
    public var id: String { province }
}

public struct MacConnection: Decodable, Identifiable, Sendable {
    public let id, device, platform, province, node, address, status: String
    public let requestedAt, endsAt: Date
    public let connectedAt, closedAt: Date?
    public let upload, download: Int64
    public var label: String {
        switch status {
        case "pending": "等待连接"
        case "connected": "已连接"
        case "unconfirmed": "等待节点确认"
        case "closing": "正在回收授权"
        case "closed": "已断开"
        case "expired": "已到期"
        default: "未连通"
        }
    }
}

public struct MacAccount: Decodable, Sendable {
    public let email: String
    public let plan: String?
    public let active: Bool
    public let startsAt, endsAt: Date?
    public let upload, download: Int64
    public let maxDevices: Int
    public let regions: [MacRegion]
    public let connections: [MacConnection]

    public func current(device: String) -> MacConnection? {
        connections.first { $0.device == device && $0.closedAt == nil }
    }
    public func choice(previous: String) -> String {
        let current = regions.first { $0.province == previous && $0.available }
        return (current ?? regions.first(where: \.available) ?? regions.first)?.id ?? ""
    }
    public func canStart(region: String, device: String, now: Date = Date()) -> Bool {
        active && (endsAt ?? .distantPast) > now && current(device: device) == nil
            && connections.filter { $0.closedAt == nil }.count < maxDevices
            && regions.contains { $0.province == region && $0.available }
    }
}

public struct MacLease: Decodable, Sendable {
    public let id, address, server, username, password, province: String
    public let endsAt: Date
    public func validated(for region: String, now: Date = Date()) throws -> TunnelMessage {
        let command = TunnelMessage(action: "connect", server: server, username: username, password: password)
        guard command.valid, UUID(uuidString: id) != nil, IPv4Address(address) != nil,
              username == "rv" + id.replacingOccurrences(of: "-", with: "").lowercased(),
              province == region, endsAt > now, server == address || (
                server.contains(".") && IPv4Address(server) == nil &&
                server.split(separator: ".", omittingEmptySubsequences: false).allSatisfy {
                    !$0.isEmpty && $0.count <= 63 && $0.first != "-" && $0.last != "-"
                } && server.last?.isLetter == true
              ) else { throw MacIssue.invalid }
        return command
    }
}

public struct ExitReading: Sendable, Equatable, Decodable {
    public let ip: String
    public let place: String?
    public init(ip: String, place: String? = nil) { self.ip = ip; self.place = place }
    public static func parseLocal(_ content: String) throws -> Self {
        let words = content.split(whereSeparator: \.isWhitespace)
        guard content.hasPrefix("当前 IP："), content.contains("来自于："), words.count >= 3 else { throw MacIssue.invalid }
        let ip = String(words[1].dropFirst(3))
        guard IPv4Address(ip) != nil else { throw MacIssue.invalid }
        return Self(ip: ip, place: String(content.components(separatedBy: "来自于：").last?.trimmingCharacters(in: .whitespacesAndNewlines).prefix(50) ?? ""))
    }
}

public enum ExitResult: Equatable, Sendable {
    case awaiting, unmatched, unchanged, matched, switched, wrongRegion
    public static func check(before: ExitReading?, now: ExitReading, target: String, region: String, confirmed: Bool) -> Self {
        guard confirmed else { return .awaiting }
        guard now.ip == target else { return .unmatched }
        if let place = now.place, !place.isEmpty, !place.contains(region) { return .wrongRegion }
        guard let before else { return .matched }
        return before.ip == now.ip ? .unchanged : .switched
    }
    public var description: String {
        switch self {
        case .awaiting: "节点尚未确认本次连接。"
        case .unmatched: "实际出口与节点不符。请检查其他 VPN、代理或 IPv6。"
        case .unchanged: "出口与节点一致，但连接前后 IP 相同。"
        case .matched: "当前出口与节点一致，缺少连接前的读数。"
        case .switched: "公网 IP 已切换到所选节点。"
        case .wrongRegion: "IP 与节点一致，定位地区与选择不符。"
        }
    }
}

public enum MacIssue: LocalizedError, Sendable {
    case invalid, expired, server(String), unavailable, configuration
    public var errorDescription: String? {
        switch self {
        case .invalid: "服务返回的数据无效，请刷新后重试。"
        case .expired: "登录已过期，请重新登录。"
        case .unavailable: "无法连接服务，请检查网络和服务地址。"
        case .configuration: "尚未配置有效的 HTTPS 用户服务。"
        case .server(let message): message
        }
    }
}

public protocol MacAPI: Sendable {
    func login(email: String, password: String) async throws -> String
    func logout(_ token: String) async throws
    func account(_ token: String) async throws -> MacAccount
    func issue(_ token: String, region: String, device: String) async throws -> MacLease
    func revoke(_ token: String, id: String) async throws -> String
    func measure(_ token: String) async throws -> ExitReading
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

public struct MacService: MacAPI {
    public let base: URL
    private let session: URLSession
    #if SWIFT_PACKAGE || (DEBUG && REGIONAL_PRIVATE_TEST)
    public static let local = URL(string: "http://127.0.0.1:8765/")!
    #endif
    public static var privateTrial: Bool {
        #if SWIFT_PACKAGE || (DEBUG && REGIONAL_PRIVATE_TEST)
        true
        #else
        false
        #endif
    }
    public static var configured: URL {
        #if SWIFT_PACKAGE || (DEBUG && REGIONAL_PRIVATE_TEST)
        return local
        #else
        let value = Bundle.main.object(forInfoDictionaryKey: "ControlOrigin") as? String ?? ""
        return URL(string: value) ?? URL(fileURLWithPath: "/")
        #endif
    }
    public init(base: URL = Self.configured) {
        self.base = base
        session = Self.newSession()
    }
    private static func newSession() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.urlCredentialStorage = nil
        config.urlCache = nil
        config.timeoutIntervalForRequest = 25
        config.timeoutIntervalForResource = 40
        return URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
    }
    public static func validHTTPS(_ url: URL) -> Bool {
        url.scheme == "https" && url.host?.isEmpty == false && url.host != "unconfigured.invalid"
        && url.user == nil && url.password == nil && url.query == nil && url.fragment == nil
        && ["","/","/vpn/client","/vpn/client/"].contains(url.path)
    }
    public static func decode<T: Decodable>(_ type: T.Type, _ data: Data) throws -> T {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .custom { decoder in
            let raw = try decoder.singleValueContainer().decode(String.self)
            let formatter = ISO8601DateFormatter()
            formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            if let d = formatter.date(from: raw) { return d }
            formatter.formatOptions = [.withInternetDateTime]
            guard let d = formatter.date(from: raw) else { throw MacIssue.invalid }
            return d
        }
        return try decoder.decode(type, from: data)
    }
    private func call<T: Decodable>(_ path: String, _ token: String? = nil,
                                    body: [String:String]? = nil) async throws -> T {
        #if SWIFT_PACKAGE || (DEBUG && REGIONAL_PRIVATE_TEST)
        guard base == Self.local || Self.validHTTPS(base) else { throw MacIssue.configuration }
        #else
        guard Self.validHTTPS(base) else { throw MacIssue.configuration }
        #endif
        var url = base.appendingPathComponent("v2").appendingPathComponent(path)
        if path == "me" { url.append(queryItems: [.init(name: "platform", value: "macos")]) }
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        if let token { req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization") }
        if let body {
            req.httpMethod = "POST"
            req.httpBody = try JSONEncoder().encode(body)
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            var origin = URLComponents(url: base, resolvingAgainstBaseURL: false)
            origin?.path = ""
            req.setValue(origin?.string, forHTTPHeaderField: "Origin")
        }
        let data: Data, response: URLResponse
        // An existing keep-alive socket may still be routed through the previous interface.
        let transport = path == "exit" ? Self.newSession() : session
        defer { if path == "exit" { transport.finishTasksAndInvalidate() } }
        do { (data,response) = try await transport.data(for: req) }
        catch { throw MacIssue.unavailable }
        guard let http = response as? HTTPURLResponse, data.count < 1_000_000 else { throw MacIssue.invalid }
        guard http.statusCode == 200 else {
            switch http.statusCode {
            case 401 where path == "login": throw MacIssue.server("邮箱或密码不正确。")
            case 401: throw MacIssue.expired
            case 429: throw MacIssue.server("请求频繁，请稍后再试。")
            case 422: throw MacIssue.server("请检查邮箱和输入格式。")
            case 404 where path == "exit": throw MacIssue.server("当前服务器还未启用出口检测。")
            default:
                if let envelope = try? Self.decode(Failure.self, data) {
                    throw MacIssue.server(String(envelope.error.message.prefix(120)))
                }
                throw MacIssue.unavailable
            }
        }
        do { return try Self.decode(T.self, data) }
        catch { throw MacIssue.invalid }
    }
    private struct Failure: Decodable {
        struct Detail: Decodable { let message: String }
        let error: Detail
    }
    private struct Session: Decodable { let token: String }
    private struct Close: Decodable { let status: String }
    private struct Logout: Decodable { let ok: Bool }
    public func login(email: String, password: String) async throws -> String {
        let value: Session = try await call("login", body: ["email":email,"password":password])
        return value.token
    }
    public func logout(_ token: String) async throws {
        let _: Logout = try await call("logout",token,body: [:])
    }
    public func account(_ token: String) async throws -> MacAccount { try await call("me", token) }
    public func issue(_ token: String, region: String, device: String) async throws -> MacLease {
        try await call("connections", token, body:["province":region,"device":device,"platform":"macos"])
    }
    public func revoke(_ token: String, id: String) async throws -> String {
        guard UUID(uuidString: id) != nil else { throw MacIssue.invalid }
        let result: Close = try await call("connections/\(id)/close", token, body:[:])
        return result.status
    }
    public func measure(_ token: String) async throws -> ExitReading {
        #if SWIFT_PACKAGE || (DEBUG && REGIONAL_PRIVATE_TEST)
        if base == Self.local {
            var request = URLRequest(url:URL(string:"https://myip.ipip.net/")!)
            request.timeoutInterval = 7
            let fresh = Self.newSession()
            defer { fresh.finishTasksAndInvalidate() }
            let (data, response) = try await fresh.data(for:request)
            guard (response as? HTTPURLResponse)?.statusCode == 200, data.count < 1024 else {
                throw MacIssue.unavailable
            }
            return try ExitReading.parseLocal(String(decoding:data,as:UTF8.self))
        }
        #endif
        let reading: ExitReading = try await call("exit",token)
        guard IPv4Address(reading.ip) != nil || IPv6Address(reading.ip) != nil else { throw MacIssue.invalid }
        return reading
    }
}
#endif
