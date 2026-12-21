package com.regionalvpn.client;

import android.app.Activity;
import android.content.Intent;
import android.net.Ikev2VpnProfile;
import android.net.Uri;
import android.net.VpnManager;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowInsets;
import android.webkit.WebMessage;
import android.webkit.WebMessagePort;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import org.json.JSONObject;

public final class ClientActivity extends Activity {
    private static final int CONSENT = 301;
    private static final String ORIGIN = BuildConfig.CONTROL_ORIGIN;
    private WebMessagePort port;
    private VpnManager vpn;
    private WebView web;
    private boolean pending;

    private static boolean allowed(String url) {
        return url.equals(ORIGIN + "/") || url.equals(ORIGIN + "/index.html") ||
                url.equals(ORIGIN + "/check.html");
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        vpn = getSystemService(VpnManager.class);
        web = new WebView(this);
        web.setOnApplyWindowInsetsListener((v, win) -> {
            android.graphics.Insets i = win.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            return win;
        });
        WebSettings settings = web.getSettings();
        settings.setAllowContentAccess(false);
        settings.setAllowFileAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setDomStorageEnabled(true);
        settings.setJavaScriptEnabled(true);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return !r.isForMainFrame() || !allowed(r.getUrl().toString());
            }
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap icon) {
                if (port != null) port.close();
                port = null;
                pending = false;
            }
            @Override public void onPageFinished(WebView v, String url) {
                if (port != null || !allowed(url) || !url.equals(v.getUrl())) return;
                WebMessagePort[] channel = v.createWebMessageChannel();
                port = channel[0];
                port.setWebMessageCallback(new WebMessagePort.WebMessageCallback() {
                    @Override public void onMessage(WebMessagePort sender, WebMessage msg) {
                        if (sender == port && !pending) handle(msg.getData());
                    }
                });
                v.postWebMessage(new WebMessage("regional-port", new WebMessagePort[]{channel[1]}),
                        Uri.parse(ORIGIN));
            }
        });
        setContentView(web);
        web.loadUrl(ORIGIN + "/");
    }

    private void respond(boolean ok) {
        pending = false;
        if (port != null) port.postMessage(new WebMessage(ok ? "ok" : "failed"));
    }

    private void handle(String payload) {
        try {
            JSONObject data = new JSONObject(payload);
            if ("disconnect".equals(data.getString("action"))) {
                vpn.stopProvisionedVpnProfile();
                vpn.deleteProvisionedVpnProfile();
                respond(true);
                return;
            }
            String server = data.getString("server");
            String user = data.getString("username");
            String password = data.getString("password");
            if (!"connect".equals(data.getString("action")) || !server.matches("[a-z0-9.-]{1,253}")
                    || !user.matches("rv[a-f0-9]{32}") || !password.matches("[A-Za-z0-9_-]{32}")) {
                respond(false);
                return;
            }
            Ikev2VpnProfile profile = new Ikev2VpnProfile.Builder(server, user)
                    .setAuthUsernamePassword(user, password, null).build();
            Intent consent = vpn.provisionVpnProfile(profile);
            if (consent != null) {
                pending = true;
                startActivityForResult(consent, CONSENT);
            } else start();
        } catch (Exception failure) { respond(false); }
    }

    private void start() {
        try {
            if (Build.VERSION.SDK_INT >= 33) vpn.startProvisionedVpnProfileSession();
            else vpn.startProvisionedVpnProfile();
            respond(true);
        } catch (RuntimeException failure) { respond(false); }
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code != CONSENT || !pending) return;
        if (result == RESULT_OK) start();
        else respond(false);
    }

    @Override protected void onDestroy() {
        if (port != null) port.close();
        web.destroy();
        super.onDestroy();
    }
}
