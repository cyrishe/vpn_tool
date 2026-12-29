"""Exercise the archived backend from an empty home, without provisioning a server."""

import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

archive = Path(sys.argv[1]).resolve()
base = "http://127.0.0.1:8765"
admin = secrets.token_urlsafe(32)


def call(path, token=None, data=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = None if data is None else json.dumps(data).encode()
    with urlopen(Request(base + path, body, headers), timeout=4) as response:
        if path.startswith("/v2/"):
            return json.load(response)
        return response.read()


@contextmanager
def start(home, backend):
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(("127.0.0.1", 8765))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("VPN_", "PYTHON"))}
    env.update(HOME=str(home), VPN_ADMIN_TOKEN=admin, VPN_DATA_DIR=str(home / "data"))
    server = subprocess.Popen(["./Start.command"], cwd=backend, env=env)
    try:
        for _ in range(900):
            if server.poll() is not None:
                raise RuntimeError("server startup failed")
            try:
                status = call("/v2/admin/status", admin)
                break
            except URLError:
                time.sleep(0.2)
        else:
            raise TimeoutError("server not ready")
        yield status
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait(timeout=15)


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    subprocess.run(["unzip", "-q", archive, "-d", root], check=True)
    kit = root / "RegionalVPN-0.3"
    assert not any(
        p.suffix in {".key", ".pem", ".db", ".pyc", ".sqlite"} or "tailscale" in p.name.lower()
        for p in kit.rglob("*")
    )
    for name in ("RegionalVPN.exe", "RegionalVPN-arm64.exe"):
        assert (kit / "clients" / name).read_bytes()[:2] == b"MZ"
    for browser in ("chromium", "firefox"):
        package = kit / "clients" / f"RegionalVPN-{browser}.zip"
        checksum = package.with_suffix(".zip.sha256").read_text().split()[0]
        assert hashlib.sha256(package.read_bytes()).hexdigest() == checksum
        with ZipFile(package) as extension:
            assert extension.testzip() is None
            assert set(extension.namelist()) == {
                "manifest.json", "icon16.png", "icon32.png", "icon48.png", "icon128.png",
                "popup.html", "popup.js", "popup.css", "core.js", "worker.js", "defaults.js",
            }
            manifest = json.loads(extension.read("manifest.json"))
            assert set(manifest["permissions"]) == {"storage", "proxy"}
            assert manifest["host_permissions"] == ["https://myip.ipip.net/*"]
            assert extension.read("defaults.js").strip() == b"const DEFAULTS = [];"
    for guide in ("README.md", "clients.md", "release.md", "macos.md", "windows-cloud-test.md",
                  "android-compatibility.md", "browser.md",
                  "domains-and-ikev2.md", "domains-and-ikev2.html"):
        assert (kit / guide).is_file(), guide
    subprocess.run(
        ["codesign", "--verify", "--strict", kit / "clients/RegionalVPN-Preview.app"],
        check=True,
    )
    backend = kit / "backend"
    credentials = {"email": "smoke@example.org", "password": secrets.token_urlsafe(20)}
    with start(root, backend) as status:
        assert not status["users"] and not status["nodes"]
        for page in ("/", "/admin.html", "/app.js", "/check.html", "/ui.css"):
            assert call(page)
        call(
            "/v2/admin/memberships",
            admin,
            dict(
                **credentials,
                plan="trial",
                provinces=["GD", "SH"],
                paid=True,
                amount_fen=2000,
                ends_at=(datetime.now(UTC) + timedelta(days=2)).isoformat(),
            ),
        )
    with start(root, backend) as status:
        assert len(status["users"]) == 1
        token = call("/v2/login", data=credentials)["token"]
        member = call("/v2/me", token)
        assert member["active"] and member["amount_fen"] == 2000
        assert {r["province"] for r in member["regions"]} == {"GD", "SH"}
        assert not any(r["available"] for r in member["regions"])
        call("/v2/logout", token, {})
    print(
        "Kit verified: fresh install, blank database, admin, restart, login, membership and logout."
    )
