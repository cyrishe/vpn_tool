import Foundation

public actor ConnectionCoordinator {
    private let api: any ControlPlaneAPI
    private let driver: any TunnelDriving

    public init(api: any ControlPlaneAPI, driver: any TunnelDriving) {
        self.api = api
        self.driver = driver
    }

    public func connect(token: String, deviceId: String, region: String) async throws {
        var operation = try await api.prepareSwitch(
            accessToken: token, deviceId: deviceId,
            targetRegionCode: region, idempotencyKey: UUID().uuidString
        )
        do {
            for _ in 0..<60 {
                if operation.profile != nil || operation.status != "prepared" { break }
                try await Task.sleep(for: .milliseconds(500))
                operation = try await api.switchStatus(accessToken: token, operationId: operation.operationId)
            }
            guard operation.status == "prepared", let profile = operation.profile else {
                throw TunnelDriverError.invalidProfile
            }
            try await driver.prepare(profile: profile)
            try await driver.activatePrepared()
        } catch {
            await driver.restorePrevious()
            _ = try? await api.confirmSwitch(
                accessToken: token, operationId: operation.operationId, success: false
            )
            throw error
        }
        let confirmed: SwitchOperation
        do {
            confirmed = try await api.confirmSwitch(
                accessToken: token, operationId: operation.operationId, success: true
            )
        } catch {
            // A transport error may have happened after the center committed.
            confirmed = try await api.switchStatus(accessToken: token, operationId: operation.operationId)
        }
        guard confirmed.operationId == operation.operationId, confirmed.deviceId == deviceId,
              confirmed.targetRegionCode == region, confirmed.status == "committed" else {
            await driver.restorePrevious()
            throw TunnelDriverError.activationFailed
        }
    }
}
