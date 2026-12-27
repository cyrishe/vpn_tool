"""Loopback-only Android test fixture. Never use it for real VPN traffic."""
import secrets
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import uvicorn

from control_plane import provision
from control_plane.accounts import Membership, ensure_region, save_membership
from control_plane.config import Settings
from control_plane.factory import create_app
from control_plane.models import GatewayNode, ManagedHost
from control_plane.time_utils import utcnow


def fake_exchange(host, province, key_dir, cmd):
    return {cmd["grant"]: {"authorized": True}} if "grant" in cmd else {}


def main():
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        app = create_app(
            Settings(database_url=f"sqlite:///{folder}/test.db", environment="server", seed_demo_data=False),
            operator=(secrets.token_urlsafe(32), folder / "keys"),
        )
        app.state.database.create_schema()
        # This separate test process never contacts a real gateway.
        provision.exchange = fake_exchange
        password = secrets.token_hex(8)
        with app.state.database.session_factory() as db:
            save_membership(db, Membership(
                email="test@example.org", password=password, plan="联调体验 · 双地区",
                provinces=["SH", "GD"], paid=False, amount_fen=0, ends_at=datetime.now(timezone.utc)+timedelta(days=5),
            ))
            for i, province in enumerate(("GD", "SH")):
                ip = f"192.0.2.{i+10}"
                node = GatewayNode(
                    region_id=ensure_region(db, province).id, name="demo-"+province, provider="ikev2",
                    cloud_region=province, endpoint="test.example.org" if i else ip,
                    server_public_key="", status="ready", last_heartbeat_at=utcnow()+timedelta(hours=1),
                )
                db.add(node)
                db.flush()
                db.add(ManagedHost(gateway_id=node.id, address=ip, username="test", fingerprint="fake"))
            db.commit()
        print("仅供隔离模拟器测试。虚拟节点无法拨号，允许授权前须断开模拟器外网。", flush=True)
        print("test@example.org", password, flush=True)
        uvicorn.run(app, host="127.0.0.1", port=18766, proxy_headers=False)


if __name__ == "__main__":
    main()
