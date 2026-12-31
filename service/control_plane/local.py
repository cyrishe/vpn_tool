"""Single backend instance behind a TLS proxy that preserves the public Host header."""

import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn

from .config import Settings
from .factory import create_app


def main():
    os.umask(0o077)
    directory = Path(os.getenv("VPN_DATA_DIR", Path.home() / ".regional-vpn" / "server"))
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    admin_only = os.getenv("VPN_ADMIN_ONLY") == "1"
    token = os.environ["VPN_ROOT_PASSWORD"] if admin_only else os.getenv("VPN_ADMIN_TOKEN")
    if admin_only and not token:
        raise ValueError("VPN_ROOT_PASSWORD is required")
    if not token:
        token = secrets.token_urlsafe(32)
        print("本次后台管理码", token, flush=True)
    origin = os.getenv("VPN_PUBLIC_URL", "").rstrip("/")
    url = urlsplit(origin)
    if (origin or admin_only) and (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError("VPN_PUBLIC_URL must be an HTTPS origin")
    settings = Settings(
        database_url=f"sqlite:///{directory / 'control.db'}",
        environment="server",
        token_ttl_hours=24,
        seed_demo_data=False,
        public_origin=origin,
        trusted_proxy=os.getenv("VPN_TRUSTED_PROXY", ""),
        admin_only=admin_only,
        acme_email=os.getenv("VPN_ACME_EMAIL", "")
        if os.getenv("VPN_ACCEPT_ACME_TOS") == "1"
        else "",
    )
    app = create_app(settings, operator=(token, directory / "keys"))
    if admin_only:
        # Only publish the container port on loopback, behind the TLS proxy.
        uvicorn.run(app, host=os.getenv("VPN_BIND", "127.0.0.1"), port=8765,
                    proxy_headers=False, access_log=False)
        return
    print(
        "后台 http://127.0.0.1:8765/admin.html    用户端",
        origin or "http://127.0.0.1:8765/",
        flush=True,
    )
    uvicorn.run(app, host="127.0.0.1", port=8765, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
