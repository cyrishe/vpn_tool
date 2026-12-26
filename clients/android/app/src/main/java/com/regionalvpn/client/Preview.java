package com.regionalvpn.client;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import java.time.Instant;
import java.time.temporal.ChronoUnit;

/** Debug-only screen content. No tokens, routes, or simulated active sessions. */
final class Preview {
    static JSONObject example() throws JSONException {
        Instant now = Instant.now();
        JSONObject recent = new JSONObject()
            .put("province", "GD").put("status", "closed").put("platform", "android")
            .put("requested_at", now.minus(90, ChronoUnit.MINUTES).toString())
            .put("closed_at", now.minus(60, ChronoUnit.MINUTES).toString())
            .put("upload", 38645600).put("download", 355883221);
        return new JSONObject()
            .put("email", "demo@example.org").put("plan", "双地区月卡").put("max_devices", 2)
            .put("starts_at", now.minus(7, ChronoUnit.DAYS).toString())
            .put("ends_at", now.plus(23, ChronoUnit.DAYS).toString())
            .put("active", true).put("upload", 38645600).put("download", 355883221)
            .put("regions", new JSONArray()
                .put(new JSONObject().put("name", "广东").put("province", "GD").put("available", true))
                .put(new JSONObject().put("name", "上海").put("province", "SH").put("available", true)))
            .put("connections", new JSONArray().put(recent));
    }
}
