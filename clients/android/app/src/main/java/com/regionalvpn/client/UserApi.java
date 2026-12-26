package com.regionalvpn.client;

import android.net.InetAddresses;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

final class UserApi {
    static final String ORIGIN = BuildConfig.CONTROL_ORIGIN;
    static final boolean LOCAL = Rules.LOOPBACK.equals(ORIGIN);

    static final class Problem extends Exception {
        final boolean expired;
        Problem(String reason) { this(reason, false); }
        Problem(String reason, boolean expired) {
            super(reason);
            this.expired = expired;
        }
    }

    static String reason(Exception e) {
        if (e instanceof Problem) return e.getMessage();
        return LOCAL ? "连接不到本机测试服务，请确认调试通道已开启。" : "服务暂时不可用，请检查网络后重试。";
    }

    static boolean expired(Exception e) { return e instanceof Problem && ((Problem) e).expired; }

    private JSONObject call(String path, String token, JSONObject body) throws Exception {
        if (!(BuildConfig.DEBUG && LOCAL)
                && !ORIGIN.matches("https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/vpn/client)?")) {
            throw new Problem("客户端未配置可信服务地址。");
        }
        URL url = new URL(ORIGIN + "/v2/" + path);
        HttpURLConnection conn = (HttpURLConnection) url.openConnection();
        try {
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(path.equals("connections") ? 40000 : 12000);
            conn.setRequestProperty("Accept", "application/json");
            // Don't reuse a connection that predates the active VPN route.
            conn.setRequestProperty("Connection", "close");
            if (!token.isEmpty()) conn.setRequestProperty("Authorization", "Bearer " + token);
            if (body != null) {
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setRequestProperty("Origin", url.getProtocol() + "://" + url.getAuthority());
                conn.setDoOutput(true);
                byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                conn.setFixedLengthStreamingMode(bytes.length);
                try (OutputStream out = conn.getOutputStream()) { out.write(bytes); }
            }
            int code = conn.getResponseCode();
            if (code == 401) {
                if (path.equals("login")) throw new Problem("请检查邮箱和密码。");
                throw new Problem("登录已过期，请重新登录。", true);
            }
            if (code == 429) throw new Problem("操作过于频繁，请稍后重试。");
            if (path.equals("exit") && code != 200) throw new Problem("服务未能确认这次请求的公网 IP。");
            if (code == 409) throw new Problem("已有连接或设备名额已满，请先断开已有连接。");
            if (code == 503) throw new Problem("暂时没有空闲节点，请稍后刷新。");
            if (code == 403) throw new Problem("暂时无权使用此服务，请核对订阅。");
            if (code != 200) throw new Problem("服务请求失败，请稍后重试。");
            try (InputStream in = conn.getInputStream()) {
                ByteArrayOutputStream result = new ByteArrayOutputStream();
                byte[] buffer = new byte[8192];
                int n;
                while ((n = in.read(buffer)) != -1) {
                    if (result.size() + n > 1024 * 1024) throw new Problem("服务响应过大。");
                    result.write(buffer, 0, n);
                }
                return new JSONObject(result.toString("UTF-8"));
            }
        } finally { conn.disconnect(); }
    }

    String login(String email, String password) throws Exception {
        String token = call("login", "", new JSONObject().put("email", email).put("password", password))
            .getString("token");
        if (!token.matches("[a-zA-Z0-9_-]{32,128}")) throw new Problem("登录响应无效。");
        return token;
    }
    void logout(String token) throws Exception { call("logout", token, new JSONObject()); }
    JSONObject account(String token) throws Exception { return call("me?platform=android", token, null); }

    JSONObject connect(String token, String region, String device) throws Exception {
        return call("connections", token, new JSONObject().put("platform", "android")
            .put("province", region).put("device", device));
    }

    void close(String token, String id) throws Exception {
        if (!Rules.validId(id)) throw new Problem("无法确认本次授权。");
        call("connections/" + id + "/close", token, new JSONObject());
    }

    String exit(String token) throws Exception {
        if (LOCAL) throw new Problem("本机调试通道无法反映实际公网出口。");
        String ip = call("exit", token, null).getString("ip");
        if (!InetAddresses.isNumericAddress(ip)) throw new Problem("无法确认公网 IP。");
        return ip;
    }
}
