import Foundation

public enum Console {
    public static let home: URL = {
        #if SWIFT_PACKAGE
        if Bundle.main.object(forInfoDictionaryKey: "ControlOrigin") == nil {
            return URL(string: "http://127.0.0.1:8765/")!
        }
        #endif
        let raw = Bundle.main.object(forInfoDictionaryKey: "ControlOrigin") as? String ?? ""
        guard let url = URL(string: raw), validOrigin(url) else {
            return URL(string: "https://unconfigured.invalid/")!
        }
        return url
    }()

    public static func validOrigin(_ url: URL) -> Bool {
        url.scheme == "https" && url.host != nil && url.user == nil && url.password == nil
            && ["", "/"].contains(url.path) && url.query == nil && url.fragment == nil
    }

    public static func allowed(_ url: URL) -> Bool {
        url.scheme == home.scheme && url.host == home.host && url.port == home.port
            && url.user == nil && url.password == nil
            && ["", "/", "/index.html", "/check.html"].contains(url.path)
    }
}

public struct TunnelMessage: Decodable, Sendable {
    public let action: String
    public let server: String?
    public let username: String?
    public let password: String?

    public init(action: String, server: String? = nil, username: String? = nil, password: String? = nil) {
        self.action = action
        self.server = server
        self.username = username
        self.password = password
    }

    public var valid: Bool {
        if action == "disconnect" { return true }
        guard action == "connect", let server, let username, let password else { return false }
        return server.range(of: "^[a-z0-9.-]{1,253}$", options: .regularExpression) != nil
            && username.range(of: "^rv[0-9a-f]{32}$", options: .regularExpression) != nil
            && password.range(of: "^[A-Za-z0-9_-]{32}$", options: .regularExpression) != nil
    }
}
