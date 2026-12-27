package com.regionalvpn.client;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.Ikev2VpnProfile;
import android.net.NetworkCapabilities;
import android.net.VpnManager;
import android.net.VpnProfileState;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import org.json.JSONArray;
import org.json.JSONObject;
import java.time.Instant;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;
import java.util.function.Consumer;

/** One foreground observer at a time. No worker owns a reference to an Activity. */
final class ClientModel {
    interface Screen {
        void render();
        void askConsent(Intent intent);
    }

    private static ClientModel instance;
    static ClientModel from(Context context) {
        if (instance == null) instance = new ClientModel(context.getApplicationContext());
        return instance;
    }

    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final UserApi api = new UserApi();
    private final SharedPreferences prefs;
    private final Vault vault;
    private final VpnManager vpn;
    private final ConnectivityManager networks;
    private final String device;
    private Screen screen;
    private String token = "", id = "", started = "", retryClose = "";
    private boolean pendingConsent, autoAfter, reading;
    private Instant consentExpiry;
    private int generation;
    private final Runnable poll = () -> refresh(true);

    String selection = "", message = "", action = "", before = "", after = "", checkMessage = "";
    boolean stale, demo, confirmed, autoCheck;
    final boolean supported;
    JSONObject account, current;

    private ClientModel(Context app) {
        prefs = app.getSharedPreferences("client", Context.MODE_PRIVATE);
        vault = new Vault(prefs);
        vpn = app.getSystemService(VpnManager.class);
        networks = app.getSystemService(ConnectivityManager.class);
        supported = vpn != null && app.getPackageManager().hasSystemFeature(PackageManager.FEATURE_IPSEC_TUNNELS);
        device = prefs.getString("device", UUID.randomUUID().toString());
        started = prefs.getString("profile", "");
        prefs.edit().putString("device", device).apply();
        run("正在读取会话", vault::restore, key -> {
            token = key;
            if (key.isEmpty()) {
                if (!started.isEmpty() && !stop()) message = "请在系统设置中断开经纬 VPN。";
                redraw();
            } else refresh(false);
        }, e -> redraw());
    }

    void attach(Screen next) {
        screen = next;
        redraw();
        if (!busy() && !token.isEmpty()) refresh(true);
    }

    void detach(Screen old) {
        if (old == screen) {
            screen = null;
            main.removeCallbacks(poll);
        }
    }

    boolean busy() { return !action.isEmpty(); }
    boolean occupied() { return !id.isEmpty() || !started.isEmpty(); }
    boolean signedIn() { return !token.isEmpty(); }
    boolean vpnActive() {
        if (networks == null) return false;
        NetworkCapabilities caps = networks.getNetworkCapabilities(networks.getActiveNetwork());
        return caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN);
    }

    private void redraw() {
        main.removeCallbacks(poll);
        if (screen == null) return;
        screen.render();
        if (!busy() && signedIn() && !reading) main.postDelayed(poll, occupied() ? 4000 : 45000);
    }

    // Interactive changes supersede pending read-only polls. Mutations are serialized.
    private <T> void run(String label, Callable<T> request, Consumer<T> done, Consumer<Exception> fail) {
        int epoch = ++generation;
        reading = label.isEmpty();
        action = label;
        if (!reading) redraw();
        executor.execute(() -> {
            try {
                T result = request.call();
                main.post(() -> {
                    if (epoch != generation) return;
                    reading = false;
                    action = "";
                    done.accept(result);
                });
            } catch (Exception error) {
                main.post(() -> {
                    if (epoch != generation) return;
                    reading = false;
                    action = "";
                    if (UserApi.expired(error)) clear(UserApi.reason(error));
                    else fail.accept(error);
                });
            }
        });
    }

    void login(String email, String password) {
        if (busy() || signedIn() || demo) return;
        message = "";
        run("正在登录", () -> {
            String key = api.login(email.trim(), password);
            return new String[] { key, vault.save(key) ? "" : "未能使用安全存储，本次登录仅在应用运行期间有效。" };
        }, result -> {
            token = result[0];
            message = result[1];
            refresh(false);
        }, e -> { message = UserApi.reason(e); redraw(); });
    }

    void refresh(boolean quiet) {
        if (busy() || !signedIn() || (reading && quiet)) return;
        String key = token;
        run(quiet ? "" : "正在同步", () -> api.account(key), data -> {
            try { sync(data); }
            catch (Exception e) { stale = true; confirmed = false; after = ""; message = "服务返回的数据不完整，请刷新。"; }
            redraw();
        }, e -> {
            stale = true;
            confirmed = false;
            after = "";
            message = UserApi.reason(e);
            redraw();
        });
    }

    private void sync(JSONObject data) throws Exception {
        JSONArray records = data.getJSONArray("connections");
        JSONArray regions = data.getJSONArray("regions");
        for (int i = 0; i < regions.length(); i++) {
            JSONObject region = regions.getJSONObject(i);
            if (!region.getString("province").matches("[A-Z]{2}")) throw new IllegalStateException();
            region.getString("name");
            region.getBoolean("available");
        }
        JSONObject own = null;
        for (int i = 0; i < records.length(); i++) {
            JSONObject c = records.getJSONObject(i);
            if (device.equals(c.getString("device")) && c.isNull("closed_at")) {
                if (!Rules.validId(c.getString("id"))) throw new IllegalStateException();
                own = c;
            }
        }
        Instant end = null;
        if (own != null) {
            own.getString("province");
            own.getString("status");
            end = Rules.timestamp(own.getString("ends_at"));
        }
        if (stale) message = "";
        stale = false;
        account = data;
        current = own;
        confirmed = false;
        if (own == null) {
            if (occupied()) {
                if (!stop()) message = "请在系统设置中确认经纬已断开。";
                else if (id.equals(retryClose) && !retryClose.isEmpty())
                    message = "已断开连接，设备名额已释放。";
                resetProbe();
            }
            id = retryClose = "";
            selectInitial();
            return;
        }
        id = own.getString("id");
        selection = own.getString("province");
        if (!id.equals(retryClose)) retryClose = "";
        if ("closing".equals(own.optString("status"))) {
            stop();
            resetProbe();
            return;
        }
        // An interrupted close is not an expired subscription or an active tunnel.
        if (id.equals(retryClose)) {
            disconnect("");
            return;
        }
        if (!id.equals(started) || !prefs.getBoolean("requested", false) || !end.isAfter(Instant.now())) {
            disconnect("上次连接未完成或已到期。");
            return;
        }
        boolean active = false;
        try {
            if (Build.VERSION.SDK_INT >= 33) {
                VpnProfileState state = vpn.getProvisionedVpnProfileState();
                if (state != null && state.getState() == VpnProfileState.STATE_FAILED) {
                    disconnect("系统无法连接，请检查网络后重试。");
                    return;
                }
                active = state != null && state.getState() == VpnProfileState.STATE_CONNECTED;
            } else {
                // Android 11/12 lack a per-app state API. Require a VPN transport and our gateway's confirmation.
                active = vpnActive();
            }
        } catch (RuntimeException ignored) { message = "系统暂时无法读取连接状态。"; }
        confirmed = Rules.confirmed(false, own.getString("status"), active, end);
        if (!confirmed) after = "";
        if (autoAfter && confirmed) {
            autoAfter = false;
            measure();
        }
    }

    private void selectInitial() {
        if (selection.isEmpty()) selection = prefs.getString("province", "");
        JSONArray regions = account.optJSONArray("regions");
        String first = "";
        for (int i = 0; i < regions.length(); i++) {
            JSONObject r = regions.optJSONObject(i);
            if (selection.equals(r.optString("province"))) return;
            if (!r.optBoolean("available")) continue;
            if (first.isEmpty()) first = r.optString("province");
        }
        selection = first.isEmpty() && regions.length() > 0 ? regions.optJSONObject(0).optString("province") : first;
    }

    String name(String code) {
        if (account == null) return "";
        JSONArray regions = account.optJSONArray("regions");
        for (int i = 0; i < regions.length(); i++) {
            JSONObject item = regions.optJSONObject(i);
            if (item.optString("province").equals(code)) return item.optString("name");
        }
        return code.isEmpty() ? "暂无地区" : code;
    }

    String blocked() {
        if (demo) return "离线体验仅展示示例数据，不会发起连接。";
        if (!supported) return "此设备缺少系统 IKEv2 支持，仍可查看订阅。";
        if (stale) return "请刷新后再连接。";
        if (account == null || !account.optBoolean("active")) return "订阅未生效，请联系管理员。";
        try {
            if (!Rules.timestamp(account.getString("ends_at")).isAfter(Instant.now())) return "订阅已到期，请联系管理员。";
        } catch (Exception ignored) { return "请刷新订阅信息。"; }
        JSONArray records = account.optJSONArray("connections");
        int used = 0;
        for (int i = 0; i < records.length(); i++) if (records.optJSONObject(i).isNull("closed_at")) used++;
        if (used >= account.optInt("max_devices")) return "已达到设备上限，请先断开其他设备。";
        JSONArray regions = account.optJSONArray("regions");
        for (int i = 0; i < regions.length(); i++) {
            JSONObject r = regions.optJSONObject(i);
            if (selection.equals(r.optString("province")) && r.optBoolean("available")) return "";
        }
        return "当前地区暂无可用节点，请稍后刷新。";
    }

    void connect() {
        if (busy() || occupied() || !blocked().isEmpty()) return;
        String key = token, region = selection;
        message = after = checkMessage = "";
        autoAfter = autoCheck && !UserApi.LOCAL;
        prefs.edit().putString("province", region).apply();
        if (autoAfter) {
            before = "";
            run("正在检测连接前出口", () -> api.exit(key), ip -> {
                before = ip;
                issue(key, region);
            }, e -> { checkMessage = UserApi.reason(e); issue(key, region); });
        } else issue(key, region);
    }

    private void issue(String key, String region) {
        if (screen == null) { autoAfter = false; return; }
        run("正在分配节点", () -> api.connect(key, region, device), data -> {
            id = data.optString("id");
            try {
                String user = data.getString("username"), password = data.getString("password");
                String server = data.getString("server");
                consentExpiry = Rules.timestamp(data.getString("ends_at"));
                Instant deadline = Instant.now().plusSeconds(150);
                if (consentExpiry.isAfter(deadline)) consentExpiry = deadline;
                if (screen == null || !Rules.lease(id, data.getString("address"), server, user, password,
                        data.getString("province"), region, consentExpiry, Instant.now())) {
                    disconnect("本次配置未生效，请重新连接。");
                    return;
                }
                Ikev2VpnProfile profile = new Ikev2VpnProfile.Builder(server, user)
                    .setAuthUsernamePassword(user, password, null).build();
                started = id;
                prefs.edit().putString("profile", id).putBoolean("requested", false).apply();
                Intent request = vpn.provisionVpnProfile(profile);
                if (request == null) start();
                else {
                    pendingConsent = true;
                    action = "等待系统授权";
                    redraw();
                    screen.askConsent(request);
                }
            } catch (Exception ignored) {
                pendingConsent = false;
                action = "";
                disconnect("无法添加 VPN，请检查设备策略与系统权限。");
            }
        }, e -> { message = UserApi.reason(e); refresh(false); });
    }

    void consent(boolean granted) {
        if (!pendingConsent) return;
        pendingConsent = false;
        action = "";
        if (granted && consentExpiry.isAfter(Instant.now())) start();
        else disconnect(granted ? "授权已超时，请再试一次。" : "已取消系统授权。");
    }

    @SuppressWarnings("deprecation")
    private void start() {
        try {
            if (Build.VERSION.SDK_INT >= 33) vpn.startProvisionedVpnProfileSession();
            else vpn.startProvisionedVpnProfile();
            prefs.edit().putBoolean("requested", true).apply();
            refresh(false);
        } catch (RuntimeException e) { disconnect("系统无法启动 VPN，请确认设备允许使用 VPN。"); }
    }

    private boolean stop() {
        if (started.isEmpty()) return true;
        try {
            vpn.stopProvisionedVpnProfile();
        } catch (RuntimeException ignored) { /* Deletion also tears down this package's VPN. */ }
        try {
            vpn.deleteProvisionedVpnProfile();
            prefs.edit().remove("profile").remove("requested").apply();
            started = "";
            return true;
        } catch (RuntimeException ignored) { return false; }
    }

    void disconnect(String reason) {
        if (busy() || demo) return;
        String key = token, lease = id;
        confirmed = false;
        message = stop() ? reason : "系统未确认断开，请检查 VPN 设置。";
        resetProbe();
        if (!Rules.validId(lease)) { refresh(false); return; }
        run("正在释放连接", () -> { api.close(key, lease); return true; }, ok -> refresh(false),
            e -> {
                retryClose = lease;
                stale = true;
                message = "暂时无法确认名额已释放，网络恢复后会自动重试。";
                redraw();
            });
    }

    void logout() {
        if (busy()) return;
        if (demo) { demo = false; account = null; selection = ""; redraw(); return; }
        String key = token, lease = id;
        stop();
        vault.clear();
        run("正在退出", () -> {
            boolean closed = true;
            if (Rules.validId(lease)) {
                try { api.close(key, lease); } catch (Exception ignored) { closed = false; }
            }
            api.logout(key);
            return closed;
        }, closed -> clear(closed ? "" : "已退出，请稍后核对连接是否释放。"),
            e -> clear("已退出本机，服务端会话未确认结束。"));
    }

    private void clear(String warning) {
        message = stop() ? warning : "请在系统设置中确认经纬已断开。";
        vault.clear();
        id = token = action = selection = retryClose = "";
        autoCheck = confirmed = stale = pendingConsent = false;
        account = current = null;
        resetProbe();
        redraw();
    }

    private void resetProbe() { before = after = checkMessage = ""; autoAfter = false; }

    void measure() {
        if (busy() || demo || !signedIn() || occupied() && !confirmed) return;
        String key = token;
        checkMessage = "";
        if (occupied()) after = ""; else before = "";
        run("正在核对公网 IP", () -> api.exit(key), ip -> {
            if (occupied()) after = ip; else before = ip;
            redraw();
        }, e -> { checkMessage = UserApi.reason(e); redraw(); });
    }

    void preview() {
        if (signedIn() || busy() || !BuildConfig.DEBUG || occupied()) return;
        try {
            account = Preview.example();
            demo = true;
            message = "";
            selection = "GD";
            redraw();
        } catch (Exception ignored) { throw new IllegalStateException(); }
    }
}
