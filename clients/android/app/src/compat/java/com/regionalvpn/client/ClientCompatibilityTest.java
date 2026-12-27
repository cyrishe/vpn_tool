package com.regionalvpn.client;

import static org.junit.Assert.*;

import android.app.Application;
import android.content.pm.PackageManager;
import android.net.VpnManager;
import android.os.Build;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import java.lang.reflect.Field;
import java.util.concurrent.ExecutorService;
import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.shadows.ShadowLooper;
import org.robolectric.shadows.ShadowPackageManager;

/** Android framework simulation only. Never logs in, requests credentials or starts a VPN. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = {30, 31, 32, 33, 34, 35, 36, 37})
public class ClientCompatibilityTest {
    // Robolectric reuses the SDK sandbox. Do not let one simulated device
    // inherit the previous device's process-wide model or executor.
    @After public void endProcess() throws Exception {
        Field instance = ClientModel.class.getDeclaredField("instance");
        instance.setAccessible(true);
        Object current = instance.get(null);
        if (current != null) {
            Field executor = ClientModel.class.getDeclaredField("executor");
            executor.setAccessible(true);
            ((ExecutorService) executor.get(current)).shutdownNow();
            instance.set(null, null);
        }
    }

    @Test public void systemFeaturePresent() throws Exception { check(true); }
    @Test public void missingSystemFeature() throws Exception { check(false); }

    private void check(boolean available) throws Exception {
        Application app = RuntimeEnvironment.getApplication();
        ShadowPackageManager pm = Shadow.extract(app.getPackageManager());
        pm.setSystemFeature(PackageManager.FEATURE_IPSEC_TUNNELS, available);
        assertEquals(available, app.getPackageManager().hasSystemFeature(PackageManager.FEATURE_IPSEC_TUNNELS));
        assertNotNull("Test requires a simulated VPN manager", app.getSystemService(VpnManager.class));
        try (ActivityController<ClientActivity> controller = Robolectric.buildActivity(ClientActivity.class).setup()) {
            ClientActivity activity = controller.get();
            ClientModel model = ClientModel.from(app);
            ShadowLooper main = Shadow.extract(Looper.getMainLooper());
            long timeout = System.nanoTime() + 5_000_000_000L;
            while (model.busy() && System.nanoTime() < timeout) {
                Thread.sleep(10);
                main.idle();
            }
            assertFalse(model.busy());
            assertEquals(available, model.supported);
            View root = activity.getWindow().getDecorView();
            text(root, available ? "设备检查通过" : "未检测到系统 IKEv2");
            assertTrue(text(root, "离线体验").performClick());
            assertFalse(text(root, "体验模式 · 仅供浏览").isEnabled());
            assertTrue(((View) text(root, "订阅").getParent()).performClick());
            text(root, "Android API " + Build.VERSION.SDK_INT);
            text(root, available ? "可用，连接需授权" : "未检测到");
            text(root, "上海");
            text(root, "广东");

            // Keep sample data entirely in memory and exercise the real eligibility checks.
            model.demo = false;
            model.account.put("ends_at", "2099-12-31T00:00:00.123456+00:00");
            assertEquals(available ? "" : "此设备缺少系统 IKEv2 支持，仍可查看订阅。", model.blocked());
            model.selection = "SH";
            assertTrue(((View) text(root, "连接").getParent()).performClick());
            assertEquals(available, text(root, "连接上海").isEnabled());
            if (available) {
                model.account.put("ends_at", "2000-01-01T00:00:00Z");
                activity.render();
                assertFalse(text(root, "连接上海").isEnabled());
                text(root, "订阅已到期");
            }
            assertFalse(model.occupied());
            assertFalse(model.signedIn());
        }
    }

    private static TextView text(View root, String prefix) {
        TextView match = find(root, prefix);
        assertNotNull("Missing UI text: " + prefix, match);
        return match;
    }

    private static TextView find(View v, String prefix) {
        if (v instanceof TextView && ((TextView) v).getText().toString().startsWith(prefix))
            return (TextView) v;
        if (v instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) v;
            for (int i = 0; i < group.getChildCount(); i++) {
                TextView match = find(group.getChildAt(i), prefix);
                if (match != null) return match;
            }
        }
        return null;
    }
}
