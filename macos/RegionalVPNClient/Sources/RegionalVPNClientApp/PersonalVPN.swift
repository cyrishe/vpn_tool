import Foundation
import NetworkExtension
import Security
#if SWIFT_PACKAGE
import RegionalVPNClientCore
#endif

@MainActor
enum PersonalVPN {
    enum Failure: Error { case invalid, keychain }

    private static var keyQuery: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "com.regionalvpn.ikev2",
         kSecAttrAccount as String: "temporary-session",
         kSecUseDataProtectionKeychain as String: true]
    }

    private static func store(_ password: String) throws -> Data {
        var item = keyQuery
        SecItemDelete(item as CFDictionary)
        item[kSecValueData as String] = Data(password.utf8)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        item[kSecReturnPersistentRef as String] = true
        var reference: CFTypeRef?
        guard SecItemAdd(item as CFDictionary, &reference) == errSecSuccess,
              let data = reference as? Data else { throw Failure.keychain }
        return data
    }

    static func apply(_ message: TunnelMessage) async throws {
        guard message.valid else { throw Failure.invalid }
        let manager = NEVPNManager.shared()
        try await manager.loadFromPreferences()
        if message.action == "disconnect" {
            manager.connection.stopVPNTunnel()
            SecItemDelete(keyQuery as CFDictionary)
            return
        }
        guard let password = message.password else { throw Failure.invalid }
        let ike = NEVPNProtocolIKEv2()
        ike.serverAddress = message.server
        ike.remoteIdentifier = message.server
        ike.localIdentifier = message.username
        ike.username = message.username
        ike.passwordReference = try store(password)
        ike.authenticationMethod = .none
        ike.useExtendedAuthentication = true
        ike.disconnectOnSleep = false
        ike.ikeSecurityAssociationParameters.encryptionAlgorithm = .algorithmAES256
        ike.ikeSecurityAssociationParameters.integrityAlgorithm = .SHA256
        ike.ikeSecurityAssociationParameters.diffieHellmanGroup = .group14
        ike.childSecurityAssociationParameters.encryptionAlgorithm = .algorithmAES256
        ike.childSecurityAssociationParameters.integrityAlgorithm = .SHA256
        manager.protocolConfiguration = ike
        manager.localizedDescription = "经纬"
        manager.isEnabled = true
        do {
            try await manager.saveToPreferences()
            try await manager.loadFromPreferences()
            try manager.connection.startVPNTunnel()
        } catch {
            SecItemDelete(keyQuery as CFDictionary)
            throw error
        }
    }
}
