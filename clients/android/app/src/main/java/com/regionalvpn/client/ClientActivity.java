package com.regionalvpn.client;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.inputmethod.EditorInfo;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.Locale;

public final class ClientActivity extends Activity implements ClientModel.Screen {
    private static final int CONSENT = 301;
    private static final int INK = 0xff103b37, GREEN = 0xff006d59, MINT = 0xff94f4cd;
    private static final int HINT = 0xff566e6a, PALE = 0xffe1f4ec, BG = 0xfff2f7f6, WHITE = 0xffffffff;
    private static final int MATCH = -1, WRAP = -2;
    private static final DateTimeFormatter DATE = DateTimeFormatter.ofPattern("yyyy.MM.dd  HH:mm");
    private ClientModel model;
    private int tab;
    private LinearLayout root, content;
    private ScrollView scroller;
    private String email = "";
    private EditText emailField;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        model = ClientModel.from(this);
        if (state != null) {
            tab = state.getInt("tab");
            email = state.getString("email", "");
        }
        getWindow().setDecorFitsSystemWindows(false);
        FrameLayout surface = new FrameLayout(this);
        surface.setBackgroundColor(BG);
        surface.setOnApplyWindowInsetsListener((v, win) -> {
            android.graphics.Insets i = win.getInsets(WindowInsets.Type.systemBars()
                | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            return win;
        });
        root = column();
        surface.addView(root, new FrameLayout.LayoutParams(
            Math.min(getResources().getDisplayMetrics().widthPixels, dp(560)), MATCH, Gravity.CENTER));
        setContentView(surface);
    }
    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putInt("tab", tab);
        state.putString("email", emailField == null ? email : emailField.getText().toString());
    }
    @Override protected void onResume() { super.onResume(); model.attach(this); }
    @Override protected void onPause() { model.detach(this); super.onPause(); }
    @Override public void askConsent(Intent request) { startActivityForResult(request, CONSENT); }
    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code == CONSENT) model.consent(result == RESULT_OK);
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private LinearLayout column() {
        LinearLayout v = new LinearLayout(this);
        v.setOrientation(LinearLayout.VERTICAL);
        return v;
    }
    private LinearLayout row() {
        LinearLayout v = new LinearLayout(this);
        v.setGravity(Gravity.CENTER_VERTICAL);
        return v;
    }
    private void add(LinearLayout parent, View v, int top) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(MATCH, WRAP);
        p.topMargin = dp(top);
        parent.addView(v, p);
    }
    private void flex(LinearLayout line, View v) {
        line.addView(v, new LinearLayout.LayoutParams(0, WRAP, 1));
    }
    private void inset(View v, int x, int y) { v.setPadding(dp(x),dp(y),dp(x),dp(y)); }
    private GradientDrawable box(int color, int radius) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(color);
        bg.setCornerRadius(dp(radius));
        return bg;
    }
    private TextView text(String copy, int size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(copy);
        t.setTextSize(size);
        t.setTextColor(color);
        t.setLineSpacing(dp(2), 1f);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }
    private TextView button(String label, boolean enabled, int bg, int fg, Runnable task) {
        TextView b = text(label, 15, enabled ? fg : HINT, true);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(49));
        inset(b, 14, 8);
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33007a63),
                box(enabled ? bg : 0xffdee7e4, 15), null));
        b.setOnClickListener(v -> task.run());
        b.setEnabled(enabled);
        b.setFocusable(true);
        b.setAccessibilityDelegate(new View.AccessibilityDelegate() {
            @Override public void onInitializeAccessibilityNodeInfo(View v,
                    android.view.accessibility.AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(v, info);
                info.setClassName("android.widget.Button");
            }
        });
        return b;
    }
    private LinearLayout card() {
        LinearLayout panel = column();
        panel.setBackground(box(WHITE, 22));
        inset(panel, 19, 16);
        add(content, panel, 14);
        return panel;
    }
    private LinearLayout hero() {
        FrameLayout frame = new FrameLayout(this);
        GradientDrawable bg = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{INK, 0xff005a4e});
        bg.setCornerRadius(dp(26));
        frame.setBackground(bg);
        frame.setClipToOutline(true);
        FrameLayout.LayoutParams art = new FrameLayout.LayoutParams(dp(220), dp(220), Gravity.END | Gravity.TOP);
        art.rightMargin = -dp(61);
        art.topMargin = -dp(64);
        frame.addView(new Art(this, Art.EARTH, 0x4094f4cd), art);
        LinearLayout inner = column();
        inset(inner, 22, 23);
        frame.addView(inner, MATCH, WRAP);
        add(content, frame, 12);
        return inner;
    }
    private void pair(LinearLayout parent, String key, String val) {
        LinearLayout line = row();
        line.addView(text(key + "   ", 14, HINT, false));
        TextView value = text(val, 14, INK, true);
        value.setGravity(Gravity.END);
        flex(line, value);
        add(parent, line, 11);
    }

    @Override public void render() {
        // Returning from an autofill prompt must not rebuild the login form.
        if (emailField != null && !model.busy() && !model.signedIn() && !model.demo) return;
        emailField = null;
        int offset = scroller == null ? 0 : scroller.getScrollY();
        root.removeAllViews();
        scroller = new ScrollView(this);
        scroller.setVerticalScrollBarEnabled(false);
        root.addView(scroller, new LinearLayout.LayoutParams(MATCH, 0, 1));
        content = column();
        inset(content, 19, 16);
        scroller.addView(content);
        LinearLayout head = row();
        ImageView icon = new ImageView(this);
        icon.setImageResource(R.drawable.globe);
        head.addView(icon, dp(36), dp(36));
        flex(head, text("  经纬", 23, INK, true));
        if (model.demo) head.addView(button("退出体验", true, PALE, GREEN, model::logout));
        else if (model.account != null)
            head.addView(button(model.busy() ? "同步中" : "刷新", !model.busy(), BG, GREEN, () -> model.refresh(false)));
        else head.addView(text(UserApi.LOCAL ? "本机内测" : "Android", 13, HINT, false));
        add(content, head, 0);
        if (model.demo) add(content, text("离线体验  ·  以下均为示例数据", 13, GREEN, true), 8);
        if (!model.message.isEmpty()) {
            TextView warning = text(model.message, 14, 0xff844913, false);
            warning.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            warning.setBackground(box(0xfffff1dc, 14));
            inset(warning, 13, 12);
            add(content, warning, 10);
        }
        if (model.account == null) {
            tab = 0;
            login();
        } else {
            if (tab == 0) home();
            else if (tab == 1) history();
            else subscription();
            navigation();
        }
        ScrollView target = scroller;
        target.post(() -> target.scrollTo(0, offset));
    }

    private void navigation() {
        LinearLayout bar = row();
        bar.setBackgroundColor(WHITE);
        inset(bar, 12, 6);
        String[] names = {"连接", "记录", "订阅"};
        for (int i = 0; i < names.length; i++) {
            final int index = i;
            LinearLayout item = column();
            item.setGravity(Gravity.CENTER);
            int tint = i == tab ? GREEN : HINT;
            item.addView(new Art(this, i, tint), dp(23), dp(23));
            TextView label = text(names[i], 12, tint, i == tab);
            label.setGravity(Gravity.CENTER);
            item.addView(label);
            item.setFocusable(true);
            item.setSelected(i == tab);
            item.setContentDescription(names[i]);
            if (i == tab) item.setBackground(box(PALE, 16));
            inset(item, 0, 6);
            item.setOnClickListener(v -> { tab = index; scroller = null; render(); });
            flex(bar, item);
        }
        add(root, bar, 0);
    }

    private EditText field(boolean secret) {
        EditText input = new EditText(this);
        input.setSingleLine();
        input.setHint(secret ? "登录密码" : "邮箱地址");
        input.setTextSize(16);
        input.setTextColor(INK);
        input.setHintTextColor(HINT);
        input.setInputType(InputType.TYPE_CLASS_TEXT | (secret ? InputType.TYPE_TEXT_VARIATION_PASSWORD :
                InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS));
        input.setAutofillHints(secret ? View.AUTOFILL_HINT_PASSWORD : View.AUTOFILL_HINT_USERNAME);
        input.setImeOptions(secret ? EditorInfo.IME_ACTION_DONE : EditorInfo.IME_ACTION_NEXT);
        input.setSaveEnabled(false);
        input.setBackground(box(BG, 12));
        inset(input, 14, 14);
        return input;
    }
    private void login() {
        if (model.busy() || model.signedIn()) {
            add(content, text(model.busy() ? model.action + "…" : "无法读取订阅", 22, INK, true), 64);
            if (!model.busy()) {
                add(content, button("重试", true, GREEN, WHITE, () -> model.refresh(false)), 16);
                add(content, button("退出登录", true, WHITE, GREEN, model::logout), 12);
            }
            return;
        }
        LinearLayout heading = hero();
        add(heading, text("选择地区，轻松连接", 23, WHITE, true), 14);
        add(heading, text("系统 VPN  ·  支持出口 IP 核对", 14, MINT, false), 10);
        LinearLayout panel = card();
        add(panel, text("登录经纬", 21, INK, true), 3);
        EditText user = field(false), pass = field(true);
        emailField = user;
        user.setText(email);
        add(panel, user, 16);
        add(panel, pass, 12);
        Runnable submit = () -> {
            email = user.getText().toString().trim();
            if (email.indexOf('@') < 1) { user.setError("请填写邮箱"); user.requestFocus(); return; }
            if (pass.length() < 8) { pass.setError("密码至少 8 位"); pass.requestFocus(); return; }
            String password = pass.getText().toString();
            pass.getText().clear();
            model.login(email, password);
        };
        pass.setOnEditorActionListener((v, id, event) -> {
            if (id != EditorInfo.IME_ACTION_DONE) return false;
            submit.run(); return true;
        });
        add(panel, text("经纬用账号和设备标识核验订阅，记录连接时间、地区、节点和流量，用于管理设备和统计用量。", 12, HINT, false), 14);
        add(panel, button("登录", true, GREEN, WHITE, submit), 16);
        if (BuildConfig.DEBUG && !model.occupied())
            add(panel, button("离线体验", true, PALE, GREEN, model::preview), 10);
        add(content, text(model.supported ? "设备检查通过 · 系统提供 IKEv2 接口" :
                "未检测到系统 IKEv2 接口，可查看订阅，暂不能连接。", 13, HINT, false), 14);
        if (UserApi.LOCAL) add(content, text("内测包需连接本机调试通道。请只使用测试账号。", 13, HINT, false), 16);
    }

    private void home() {
        JSONObject user = model.account;
        boolean occupied = model.occupied();
        LinearLayout panel = hero();
        String state = model.stale ? "待核实" : model.confirmed ? "已连接" : occupied ? "等待确认" : "未连接";
        if (model.current != null && "closing".equals(model.current.optString("status"))) state = "回收中";
        LinearLayout line = row();
        LinearLayout details = column();
        add(details, text("●  " + state, 14, MINT, true), 0);
        add(details, text(model.name(model.selection), 34, WHITE, true), 6);
        flex(line, details);
        Art power = new Art(this, Art.POWER, INK);
        power.setBackground(box(MINT, 50));
        inset(power, 19, 19);
        power.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        line.addView(power, dp(78), dp(78));
        add(panel, line, 0);
        if (model.current != null) add(panel, text(traffic(model.current), 13, WHITE, false), 10);
        else add(panel, text(user.optBoolean("active") ? "有效期至 " + date(user, "ends_at") : "订阅未生效", 13, WHITE, false), 10);
        String block = occupied ? "" : model.blocked();
        boolean enabled = !model.busy() && block.isEmpty();
        Runnable operation = occupied ? () -> model.disconnect("") : this::connect;
        if (enabled) power.setOnClickListener(v -> operation.run());
        String label = model.busy() ? model.action + "…" : occupied ? "断开连接" :
            model.demo ? "体验模式 · 仅供浏览" : "连接" + model.name(model.selection);
        add(panel, button(label, enabled, MINT, INK, operation), 18);
        if (!block.isEmpty() && !model.demo) add(panel, text(block, 13, WHITE, false), 9);
        LinearLayout choose = card();
        LinearLayout choice = row();
        flex(choice, text("出口地区", 16, INK, true));
        choice.addView(button(model.name(model.selection) + (occupied ? "" : "   ›"),
            !occupied && !model.busy() && user.optJSONArray("regions").length() > 0,
            PALE, GREEN, this::regions));
        add(choose, choice, 0);
        if (occupied) add(choose, text("切换地区前请先断开。", 13, HINT, false), 8);
        verification();
    }

    private void verification() {
        LinearLayout panel = card();
        LinearLayout line = row();
        flex(line, text("出口检测", 16, INK, true));
        boolean available = !model.demo && !UserApi.LOCAL;
        if (available) line.addView(button(model.busy() ? "请稍候" : "立即检测",
            !model.busy() && (!model.occupied() || model.confirmed), PALE, GREEN, model::measure));
        add(panel, line, 0);
        pair(panel, "连接前", model.before.isEmpty() ? "待检测" : model.before);
        pair(panel, "连接后", model.after.isEmpty() ? "待检测" : model.after);
        if (!model.after.isEmpty() && model.current != null) {
            String expected = model.current.optString("address");
            int color = model.confirmed && expected.equals(model.after) ? GREEN : 0xff844913;
            add(panel, text(Rules.compare(model.before, model.after, expected, model.confirmed),
                    14, color, true), 12);
        }
        if (!model.checkMessage.isEmpty()) add(panel, text(model.checkMessage, 13, HINT, false), 9);
        if (available) {
            CheckBox auto = new CheckBox(this);
            auto.setText("连接前后自动检测");
            auto.setTextColor(INK);
            auto.setChecked(model.autoCheck);
            auto.setEnabled(!model.busy() && !model.occupied());
            auto.setOnCheckedChangeListener((v, value) -> model.autoCheck = value);
            add(panel, auto, 8);
        }
        add(panel, text(available ? "仅核对本应用访问服务时的公网 IP。浏览器和其他应用可能使用不同代理。"
            : model.demo ? "离线体验不发起网络请求。" : "本机调试通道无法反映实际公网出口。", 13, HINT, false), 12);
    }

    private void connect() {
        if (!model.vpnActive()) { model.connect(); return; }
        new AlertDialog.Builder(this).setTitle("已检测到其他 VPN")
            .setMessage("连接经纬可能中断现有 VPN，影响其他应用的网络。")
            .setNegativeButton("取消", null).setPositiveButton("继续连接", (dialog, which) -> model.connect()).show();
    }

    private void regions() {
        JSONArray regions = model.account.optJSONArray("regions");
        String[] names = new String[regions.length()];
        for (int i = 0; i < names.length; i++) {
            JSONObject r = regions.optJSONObject(i);
            names[i] = r.optString("name") + (r.optBoolean("available") ? "" : " · 暂不可用");
        }
        new AlertDialog.Builder(this).setTitle("选择出口地区").setItems(names, (dialog, i) -> {
            JSONObject r = regions.optJSONObject(i);
            if (!model.occupied() && !model.busy() && r.optBoolean("available")) {
                model.selection = r.optString("province");
                render();
            }
        }).setNegativeButton("取消", null).show();
    }

    private void history() {
        JSONArray records = model.account.optJSONArray("connections");
        add(content, text("连接记录", 24, INK, true), 16);
        add(content, text(records.length() == 0 ? "暂无连接记录" : "显示最近 30 次连接，流量以节点采样为准。", 13, HINT, false), 7);
        for (int i = 0; i < records.length(); i++) {
            JSONObject c = records.optJSONObject(i);
            LinearLayout item = card();
            add(item, text(model.name(c.optString("province")) + "   ·   " + c.optString("platform"), 16, INK, true), 0);
            pair(item, "状态", Rules.status(c.optString("status")));
            pair(item, "申请", date(c, "requested_at"));
            if (!c.isNull("connected_at")) pair(item, "连通", date(c, "connected_at"));
            pair(item, "结束", c.isNull("closed_at") ? "尚未结束" : date(c, "closed_at"));
            pair(item, "上传 / 下载", traffic(c));
            if (!c.optString("node").isEmpty()) pair(item, "节点", c.optString("node"));
        }
    }
    private void subscription() {
        JSONObject user = model.account;
        LinearLayout heading = hero();
        add(heading, text(user.isNull("plan") ? "暂无套餐" : user.optString("plan"), 23, WHITE, true), 3);
        add(heading, text(user.optString("email"), 14, MINT, false), 9);
        LinearLayout plan = card();
        add(plan, text("我的订阅", 17, INK, true), 0);
        pair(plan, "状态", user.optBoolean("active") ? "有效" : "未生效");
        pair(plan, "订阅开始", date(user, "starts_at"));
        pair(plan, "到期时间", date(user, "ends_at"));
        pair(plan, "同时在线上限", user.optInt("max_devices") + " 台");
        pair(plan, "累计流量", traffic(user));
        pair(plan, "设备系统", "Android API " + Build.VERSION.SDK_INT);
        pair(plan, "系统 IKEv2", model.supported ? "可用，连接需授权" : "未检测到");
        LinearLayout regions = card();
        add(regions, text("已开通地区", 17, INK, true), 0);
        JSONArray list = user.optJSONArray("regions");
        if (list.length() == 0) add(regions, text("暂无地区", 14, HINT, false), 8);
        for (int i = 0; i < list.length(); i++) {
            JSONObject r = list.optJSONObject(i);
            pair(regions, r.optString("name"), r.optBoolean("available") ? "可用" : "暂无空位");
        }
        if (!model.demo) add(content, button(model.occupied() ? "断开并退出登录" : "退出登录",
                !model.busy(), WHITE, GREEN, model::logout), 14);
    }

    private static String date(JSONObject obj, String key) {
        try { return DATE.format(Rules.timestamp(obj.getString(key)).atZone(ZoneId.systemDefault())); }
        catch (Exception ignored) { return "—"; }
    }
    private static String traffic(JSONObject obj) {
        return "↑ " + size(obj.optLong("upload")) + "   ↓ " + size(obj.optLong("download"));
    }
    private static String size(long amount) {
        if (amount < 1024) return amount + " B";
        String[] units = {"KB", "MB", "GB", "TB"};
        double value = amount / 1024.0;
        int unit = 0;
        while (value >= 1024 && unit < 3) { value /= 1024; unit++; }
        return String.format(Locale.ROOT, "%.1f %s", value, units[unit]);
    }
}
