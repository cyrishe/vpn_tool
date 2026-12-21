import Foundation
import Testing
@testable import RegionalVPNClientCore

@Test func consoleOriginIsFixed() throws {
    #expect(Console.allowed(Console.home))
    #expect(Console.allowed(Console.home.appendingPathComponent("check.html")))
    for address in ["http://127.0.0.1:8766/", "https://example.org/", "http://127.0.0.1:8765/admin.html",
                    "http://user@127.0.0.1:8765/", "http://127.0.0.1:8765@evil.example/"] {
        #expect(!Console.allowed(try #require(URL(string: address))))
    }
}

@Test func onlyHTTPSOriginsCanEnableVPN() throws {
    #expect(Console.validOrigin(try #require(URL(string: "https://vpn.example.org"))))
    for address in ["https://vpn.example.org/admin", "http://vpn.example.org",
                    "https://x@vpn.example.org", "file:///etc/hosts"] {
        #expect(!Console.validOrigin(try #require(URL(string: address))))
    }
}

@Test func malformedCommandsAreRejected() throws {
    let invalid = Data(#"{"action":"connect","server":"https://bad"}"#.utf8)
    #expect(try !JSONDecoder().decode(TunnelMessage.self, from: invalid).valid)
    let disconnect = Data(#"{"action":"disconnect"}"#.utf8)
    #expect(try JSONDecoder().decode(TunnelMessage.self, from: disconnect).valid)
}
