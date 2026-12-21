"""Runs on the exit only. VICI stays on a local UNIX socket. No HTTP listener."""

from __future__ import annotations

import fcntl
import json
import os
import re
import sys
import time
from pathlib import Path

BASE = Path("/run/regional-vpn")
ID = re.compile(r"rv[a-f0-9]{32}")


def text(value):
    return value.decode() if isinstance(value, bytes) else str(value)


def snapshot(vici):
    # VICI omits remote-eap-id when it is identical to remote-id. Only count
    # established SAs from our EAP-only connection, never half-open IKE identities.
    for result in vici.list_sas({"ike": "regional"}):
        for name, sa in result.items():
            if name != "regional" or text(sa.get("state")) not in {
                "ESTABLISHED",
                "REKEYING",
                "REKEYED",
                "DELETING",
            }:
                continue
            owner = text(sa.get("remote-eap-id") or sa.get("remote-id"))
            samples = {}
            for child in sa.get("child-sas", {}).values():
                key = text(child["uniqueid"]) + "-" + text(child["spi-in"])
                samples[key] = (int(child.get("bytes-in", 0)), int(child.get("bytes-out", 0)))
            yield owner, text(sa["uniqueid"]), samples


def reconcile(api, ledger, command, now):
    # Secrets live only inside charon. Leases and counters in root-only tmpfs survive SSH exits.
    loaded = {text(k) for k in api.get_shared().get("keys", []) if ID.fullmatch(text(k))}
    if "grant" in command:
        identity = command["grant"]
        if not ID.fullmatch(identity) or not now < command["until"] <= now + 86460:
            raise ValueError("invalid lease")
        api.load_shared(
            {"id": identity, "owners": [identity], "type": "EAP", "data": command["secret"]}
        )
        ledger[identity] = {
            "until": command["until"],
            "upload": 0,
            "download": 0,
            "children": {},
            "seen": False,
        }
        loaded.add(identity)

    allowed = command.get("allowed")
    for identity in list(loaded):
        item = ledger.get(identity)
        if (
            not item
            or now >= item["until"]
            or identity == command.get("revoke")
            or (allowed is not None and identity not in allowed)
        ):
            api.unload_shared({"id": identity})
            loaded.remove(identity)

    active = {}
    for owner, ike, samples in list(snapshot(api)):
        item = ledger.get(owner)
        if item and samples:
            item.setdefault("first_seen", now)
            item["seen"] = True
            for key, (up, down) in samples.items():
                old_up, old_down = item["children"].get(key, (0, 0))
                item["upload"] += max(0, up - old_up)
                item["download"] += max(0, down - old_down)
                item["children"][key] = [up, down]
        if owner not in loaded:
            list(api.terminate({"ike-id": ike, "force": "yes", "timeout": "2000"}))
        elif samples:
            active[owner] = True

    for owner in list(ledger):
        item = ledger[owner]
        if owner not in loaded:
            item.setdefault("removed", now)
            if now - item["removed"] > 3600:
                del ledger[owner]
    return {
        owner: {
            "upload": item["upload"],
            "download": item["download"],
            "seen": item["seen"],
            "first_seen": item.get("first_seen"),
            "active": owner in active,
            "authorized": owner in loaded,
        }
        for owner, item in ledger.items()
    }


def main():
    import vici

    os.umask(0o077)
    BASE.mkdir(mode=0o700, exist_ok=True)
    command = {} if "--tick" in sys.argv else json.load(sys.stdin)
    with (BASE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = BASE / "leases.json"
        ledger = json.loads(state.read_text()) if state.exists() else {}
        api = vici.Session()
        report = reconcile(api, ledger, command, int(time.time()))
        tmp = BASE / "leases.new"
        tmp.write_text(json.dumps(ledger))
        tmp.replace(state)
        if "--tick" not in sys.argv:
            import subprocess

            healthy = any("regional" in row for row in api.list_conns())
            healthy = healthy and Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() == "1"
            healthy = (
                healthy
                and subprocess.run(
                    [
                        "openssl",
                        "x509",
                        "-in",
                        "/etc/swanctl/x509/regional.pem",
                        "-noout",
                        "-checkend",
                        "60",
                    ],
                    capture_output=True,
                    check=False,
                    timeout=4,
                ).returncode
                == 0
            )
            print(json.dumps({"healthy": healthy, "sessions": report}))


if __name__ == "__main__":
    main()
