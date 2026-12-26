"""Run the Windows client's Go code against a temporary real HTTP service."""

import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import uvicorn
from control_plane.accounts import Membership, save_membership
from control_plane.config import Settings
from control_plane.factory import create_app


def test_windows_subscriber_api(tmp_path):
    go = shutil.which("go")
    if not go:
        pytest.skip("Go is required for the Windows subscriber integration test")
    password = secrets.token_urlsafe(24)
    app = create_app(
        Settings(
            environment="test",
            database_url=f"sqlite:///{tmp_path / 'integration.db'}",
            seed_demo_data=False,
        ),
        operator=(secrets.token_urlsafe(32), tmp_path / "keys"),
    )
    config = uvicorn.Config(app, access_log=False, log_config=None, proxy_headers=False)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(config)
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert worker.is_alive() and time.monotonic() < deadline, "API startup failed"
                time.sleep(0.02)
            with app.state.database.session_factory() as session:
                save_membership(
                    session,
                    Membership(
                        email="fixture@example.invalid",
                        password=password,
                        plan="QA",
                        provinces=["SH", "GD"],
                        ends_at=datetime.now(UTC) + timedelta(hours=1),
                        max_devices=1,
                        amount_fen=0,
                        paid=False,
                    ),
                )
            subprocess.run(
                [go, "test", "-count=1", "-run", "^TestSubscriberService$", "."],
                cwd=Path(__file__).resolve().parents[2] / "clients" / "windows",
                env=dict(
                    os.environ,
                    JW_TEST_LOGIN=password,
                    JW_TEST_LOOPBACK_PORT=str(listener.getsockname()[1]),
                ),
                check=True,
                timeout=180,
            )
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            assert not worker.is_alive()
