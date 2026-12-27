package com.regionalvpn.client;

import java.time.Instant;

public final class RulesTest {
    private static final String id = "6012ff00-f0a4-4805-a065-1683e1890390";
    private static final String address = "192.0.2.18";
    private static final String user = "rv" + id.replace("-", "");
    private static final String secret = "0123456789abcde_0123456789abcde-";
    private static final Instant now = Instant.parse("2026-01-01T00:00:00Z");

    private static boolean valid(String endpoint) {
        return Rules.lease(id, address, endpoint, user, secret, "GD", "GD", now.plusSeconds(1), now);
    }

    public static void main(String[] args) {
        assert now.equals(Rules.timestamp("2026-01-01T00:00:00Z"));
        assert now.equals(Rules.timestamp("2026-01-01T08:00:00+08:00"));
        assert now.plusNanos(123456000).equals(Rules.timestamp("2026-01-01T00:00:00.123456+00:00"));
        try {
            Rules.timestamp("2026-01-01T00:00:00");
            throw new AssertionError("missing zone");
        } catch (java.time.format.DateTimeParseException expected) { }
        assert valid("gd.example.org");
        assert valid(address);
        for (String bad : new String[]{"192.0.2.19", "localhost", "a..example", "-a.example",
                "https://gd.example.org", "a.example:443", "a.example#x", "a.example\nsite"}) {
            assert !valid(bad) : bad;
        }
        assert !Rules.ipv4("192.00.2.18");
        assert !Rules.ipv4("192.0.2.256");
        assert !Rules.validId(id + "/close");
        assert !Rules.lease(id, address, address, user, secret, "GD", "SH", now.plusSeconds(1), now);
        assert !Rules.lease(id, address, address, user, secret, "GD", "GD", now, now);
        assert !Rules.lease(id, address, address, user + "a", secret, "GD", "GD", now.plusSeconds(1), now);
        assert !Rules.lease(id, address, address, user, "bad", "GD", "GD", now.plusSeconds(1), now);
        assert Rules.confirmed(false, "connected", true, Instant.MAX);
        assert !Rules.confirmed(false, "connected", false, Instant.MAX);
        assert !Rules.confirmed(false, "pending", true, Instant.MAX);
        assert !Rules.confirmed(false, "unconfirmed", true, Instant.MAX);
        assert !Rules.confirmed(false, "connected", true, Instant.MIN);
        assert !Rules.confirmed(true, "connected", true, Instant.MAX);
        assert Rules.compare("192.0.2.17", address, address, true).contains("已切换");
        assert Rules.compare("", address, address, true).contains("缺少");
        assert Rules.compare(address, address, address, true).contains("未改变");
        assert Rules.compare("192.0.2.17", "192.0.2.17", address, true).contains("不符");
        assert Rules.compare("192.0.2.17", address, address, false).contains("确认后");
        System.out.println("Android RulesTest passed");
    }
}
