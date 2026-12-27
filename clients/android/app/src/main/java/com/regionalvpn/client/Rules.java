package com.regionalvpn.client;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.regex.Pattern;

final class Rules {
    static final String LOOPBACK = "http://127.0.0.1:8765";
    private static final Pattern DOMAIN = Pattern.compile(
        "(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}");

    // The service serializes UTC as +00:00. Older Android Instant parsers
    // may accept only Z. Require an explicit offset for every service time.
    static Instant timestamp(String value) {
        return OffsetDateTime.parse(value).toInstant();
    }

    static boolean validId(String id) {
        return id.matches("[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}");
    }

    static boolean ipv4(String ip) {
        String[] octets = ip.split("\\.", -1);
        if (octets.length != 4) return false;
        for (String value : octets) {
            if (!value.matches("0|[1-9][0-9]{0,2}") || Integer.parseInt(value) > 255) return false;
        }
        return true;
    }

    static boolean lease(String id, String address, String server, String user, String password,
                         String province, String selection, Instant expiry, Instant now) {
        return validId(id) && ipv4(address) && expiry.isAfter(now)
            && (server.equals(address) || server.length() <= 253 && DOMAIN.matcher(server).matches())
            && user.equals("rv" + id.replace("-", "")) && password.matches("[A-Za-z0-9_-]{32}")
            && selection.matches("[A-Z]{2}") && province.equals(selection);
    }

    static boolean confirmed(boolean stale, String status, boolean systemConfirmed, Instant until) {
        return !stale && "connected".equals(status) && systemConfirmed && until.isAfter(Instant.now());
    }

    static String status(String value) {
        switch (value) {
            case "pending": return "等待连接";
            case "connected": return "节点已确认";
            case "unconfirmed": return "待核实";
            case "closing": return "正在回收";
            case "closed": return "已断开";
            case "expired": return "已到期";
            default: return "未连通";
        }
    }

    static String compare(String before, String after, String target, boolean confirmed) {
        if (after.isEmpty() || !confirmed) return "请在连接确认后检测";
        if (!after.equals(target)) return "出口与节点不符，请检查代理、其他 VPN 或 IPv6";
        if (before.isEmpty()) return "出口与节点一致，缺少连接前读数";
        if (before.equals(after)) return "出口与节点一致，但 IP 未改变";
        return "公网 IP 已切换到所选节点";
    }
}
