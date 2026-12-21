#if SWIFT_PACKAGE
import RegionalVPNClientCore
#endif
import SwiftUI
import WebKit

@main
struct RegionalVPNApp: App {
    var body: some Scene {
        #if os(macOS)
        Window("经纬 · Regional VPN", id: "control") {
            ClientWindow()
                .frame(minWidth: 460, minHeight: 550)
                .onAppear {
                    NSApp.setActivationPolicy(.regular)
                    NSApp.activate(ignoringOtherApps: true)
                }
        }.defaultSize(width: 1000, height: 840)
        #else
        WindowGroup { ClientWindow() }
        #endif
    }
}

private struct ClientWindow: View {
    @State private var failed = false
    var body: some View {
        if failed {
            ContentUnavailableView {
                Label("无法连接服务", systemImage: "network.slash")
            } description: {
                Text("请检查网络和服务器地址。")
            } actions: {
                Button("重新连接") { failed = false }
            }
        } else {
            ClientView { failed = true }
        }
    }
}

#if os(macOS)
private typealias PlatformView = NSViewRepresentable
#else
private typealias PlatformView = UIViewRepresentable
#endif

private struct ClientView: PlatformView {
    let onFailure: () -> Void

    func makeCoordinator() -> Navigation { Navigation(onFailure: onFailure) }
    #if os(macOS)
    func makeNSView(context: Context) -> WKWebView { create(context) }
    func updateNSView(_ view: WKWebView, context: Context) {}
    #else
    func makeUIView(context: Context) -> WKWebView { create(context) }
    func updateUIView(_ view: WKWebView, context: Context) {}
    #endif

    private func create(_ context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let key = "regionalDevice"
        let device = UserDefaults.standard.string(forKey: key).flatMap(UUID.init(uuidString:)) ?? UUID()
        UserDefaults.standard.set(device.uuidString, forKey: key)
        config.userContentController.addUserScript(WKUserScript(
            source: "window.regionalDevice = '\(device.uuidString)'",
            injectionTime: .atDocumentStart, forMainFrameOnly: true
        ))
        #if !SWIFT_PACKAGE
        if Console.validOrigin(Console.home) {
            config.userContentController.add(context.coordinator, name: "regional")
        }
        #endif
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.load(URLRequest(url: Console.home))
        return view
    }

    @MainActor
    final class Navigation: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        let onFailure: () -> Void
        private var busy = false
        init(onFailure: @escaping () -> Void) { self.onFailure = onFailure }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async
            -> WKNavigationActionPolicy {
            guard let url = action.request.url, Console.allowed(url) else { return .cancel }
            return .allow
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { onFailure() }
        }

        func userContentController(_ controller: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard !busy, message.frameInfo.isMainFrame,
                  let url = message.frameInfo.request.url, Console.allowed(url),
                  let view = message.webView, let raw = message.body as? String,
                  let command = try? JSONDecoder().decode(TunnelMessage.self, from: Data(raw.utf8))
            else { return }
            busy = true
            Task {
                defer { busy = false }
                do {
                    try await PersonalVPN.apply(command)
                    _ = try? await view.evaluateJavaScript("window.regionalResponse?.('ok')")
                } catch {
                    _ = try? await view.evaluateJavaScript("window.regionalResponse?.('failed')")
                }
            }
        }
    }
}
