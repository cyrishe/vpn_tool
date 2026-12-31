from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from control_plane import provision
from control_plane.app import create_app
from control_plane.config import Settings
from control_plane.errors import APIError
from control_plane.provision import Enrollment
from fastapi.testclient import TestClient
from gateway.agent import reconcile

ROOT = "/v2/admin"
TOKEN = "test" * 8
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PIN = "SHA256:" + "x" * 43
PAYLOAD = {
    "address": "8.8.8.8",
    "username": "root",
    "password": "never-store-this",
    "fingerprint": PIN,
    "province": "SH",
    "capacity": 2,
}


@pytest.fixture
def local(tmp_path, monkeypatch):
    db = tmp_path / "operator.db"
    app = create_app(
        Settings(
            database_url=f"sqlite:///{db}",
            seed_demo_data=False,
            acme_email="test@example.org",
            public_origin="https://vpn.example.org",
        ),
        operator=(TOKEN, tmp_path / "keys"),
    )
    app.state.leases = {}

    def exchange(host, province, key_dir, cmd):
        leases = app.state.leases.setdefault(host.gateway_id, {})
        if "grant" in cmd:
            leases[cmd["grant"]] = {
                "upload": 0,
                "download": 0,
                "active": False,
                "seen": False,
                "authorized": True,
            }
        for identity, data in leases.items():
            if "allowed" in cmd and identity not in cmd["allowed"]:
                data.update(authorized=False, active=False)
        return leases

    monkeypatch.setattr(provision, "deploy", lambda *args: None)
    monkeypatch.setattr(provision, "exchange", exchange)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 1234)) as client:
        yield client


def enroll(local, **overrides):
    return local.post(ROOT + "/nodes", headers=AUTH, json={**PAYLOAD, **overrides})


def nodes(local):
    return local.get(ROOT + "/status", headers=AUTH).json()["nodes"]


def test_admin_only_site(tmp_path):
    origin = "https://vpn.example.org"
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'admin.db'}",
        seed_demo_data=False,
        public_origin=origin,
        admin_only=True,
    )
    app = create_app(settings, operator=(TOKEN, tmp_path / "keys"))
    with TestClient(app, base_url=origin) as client:
        for path in ["/", "/admin.js", ROOT + "/status"]:
            assert client.get(path).status_code == 401
            assert client.get(path, headers=AUTH).status_code == 401
            assert client.get(path, auth=("root", "bad")).status_code == 401
        client.auth = ("root", TOKEN)
        assert "admin.js" in client.get("/").text
        assert client.get(ROOT + "/status").json()["users"] == []
        assert client.get("/v2/me").status_code == 404
        assert client.get("/.env").status_code == 404
        assert client.get("/", headers={"Host": "127.0.0.1"}).status_code == 403
        path = ROOT + "/memberships"
        assert client.post(path, json={}).status_code == 403
        assert client.post(path, headers={"Origin": "https://other.org"}, json={}).status_code == 403
        assert client.post(path, headers={"Origin": origin}, json={}).status_code == 422


def test_local_boundary_and_redaction(local, tmp_path, caplog):
    assert local.get("/").status_code == 200
    assert local.get("/").headers["cache-control"] == "no-store"
    assert local.get(ROOT + "/status").status_code == 401
    assert local.post(ROOT + "/nodes", json=PAYLOAD).status_code == 401
    for name, value in [("Origin", "https://example.org"), ("Host", "not-local.example")]:
        assert local.get(ROOT + "/status", headers={**AUTH, name: value}).status_code == 403
    assert local.get("/docs").status_code == 404
    assert local.post("/v1/auth/login", headers=AUTH, json={}).status_code == 405
    assert (
        local.post(ROOT + "/nodes", headers=AUTH, json={"password": "x" * 9000}).status_code == 413
    )
    invalid = enroll(local, username="foo;bar")
    assert invalid.status_code == 422
    ok = enroll(local)
    assert ok.status_code == 200
    assert enroll(local).status_code == 409
    assert enroll(local, province="BJ").status_code == 409
    output = invalid.text + ok.text + str(nodes(local)) + caplog.text + repr(Enrollment(**PAYLOAD))
    for secret in (PAYLOAD["password"],):
        assert secret not in output
        assert secret.encode() not in (tmp_path / "operator.db").read_bytes()


@pytest.mark.parametrize(
    "address",
    [
        "localhost",
        "127.0.0.1",
        "0.0.0.0",
        "10.0.0.1",
        "169.254.169.254",
        "224.0.0.1",
        "172.16.0.1",
        "100.64.0.1",
        "::1",
        "8.8.8.8:22",
        "8.8.8.8;true",
    ],
)
def test_invalid_targets_never_dial(local, address, monkeypatch):
    inspect = Mock()
    monkeypatch.setattr(provision, "inspect_host", inspect)
    assert local.post(ROOT + "/inspect", headers=AUTH, json={"address": address}).status_code == 422
    assert enroll(local, address=address).status_code == 422
    inspect.assert_not_called()


def test_retry_with_key_only_and_no_secret_errors(local, monkeypatch, caplog):
    real = provision.deploy
    monkeypatch.setattr(provision, "deploy", Mock(side_effect=RuntimeError(PAYLOAD["password"])))
    failed = enroll(local)
    assert failed.status_code == 502
    assert PAYLOAD["password"] not in failed.text + caplog.text
    assert nodes(local)[0]["state"] == "unhealthy"
    assert enroll(local, fingerprint="SHA256:" + "b" * 43).status_code == 409
    monkeypatch.setattr(provision, "deploy", real)
    assert enroll(local, password=None).is_success
    assert len(nodes(local)) == 1


def test_fingerprint_mismatch_stops_before_authentication(tmp_path, monkeypatch):
    sock = Mock()
    ssh = Mock()
    ssh.get_remote_server_key.return_value.fingerprint = "unexpected"
    from contextlib import nullcontext

    monkeypatch.setattr(provision.socket, "create_connection", lambda *a, **k: nullcontext(sock))
    monkeypatch.setattr(provision.paramiko, "Transport", lambda sock: nullcontext(ssh))
    with pytest.raises(APIError, match="指纹"):
        provision.deploy(Enrollment(**PAYLOAD), tmp_path / "keys", "id", "node")
    ssh.auth_password.assert_not_called()
    ssh.auth_publickey.assert_not_called()


def test_public_key_script_idempotent_preserves_existing(tmp_path):
    import subprocess

    directory = tmp_path / ".ssh"
    directory.mkdir()
    file = directory / "authorized_keys"
    file.write_text("existing-key")
    for _ in range(2):
        subprocess.run(
            ["bash", "-c", provision.INSTALL_KEY],
            check=True,
            env={"HOME": str(tmp_path)},
            input=b"restrict ssh-ed25519 test-key\n",
        )
    assert file.read_text().splitlines() == ["existing-key", "restrict ssh-ed25519 test-key"]
    assert file.stat().st_mode & 0o777 == 0o600


def test_real_ssh_negotiation_on_in_memory_sockets(tmp_path, monkeypatch):
    import socket
    import threading

    import paramiko

    host_key = provision.management_key(tmp_path / "host", "server")
    management = provision.management_key(tmp_path / "keys", "test")
    methods = []

    class LocalServer(paramiko.ServerInterface):
        def check_auth_password(self, username, password):
            assert username == "root" and password == PAYLOAD["password"]
            methods.append("password")
            return paramiko.AUTH_SUCCESSFUL

        def check_auth_publickey(self, username, key):
            assert username == "root" and key == management
            methods.append("key")
            return paramiko.AUTH_SUCCESSFUL

    payload = Enrollment(**{**PAYLOAD, "fingerprint": host_key.fingerprint})
    for method in ["password", "key"]:
        left, right = socket.socketpair()
        monkeypatch.setattr(
            provision.socket, "create_connection", lambda *args, sock=left, **kw: sock
        )
        with paramiko.Transport(right) as server:
            server.add_server_key(host_key)
            server.start_server(event=threading.Event(), server=LocalServer())
            with provision._ssh(payload) as (client, fingerprint):
                assert fingerprint == host_key.fingerprint
                if method == "password":
                    client.auth_password(
                        payload.username, payload.password.get_secret_value(), fallback=False
                    )
                else:
                    client.auth_publickey(payload.username, management)
                assert client.is_authenticated()
    assert methods == ["password", "key"]


def account(local, email="member@example.org", **fields):
    body = {
        "email": email,
        "password": "some-long-pass",
        "plan": "双地区月卡",
        "provinces": ["GD", "SH"],
        "amount_fen": 2900,
        "paid": True,
        "ends_at": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
    }
    return local.post(ROOT + "/memberships", headers=AUTH, json={**body, **fields})


def login(local, email="member@example.org"):
    response = local.post("/v2/login", json={"email": email, "password": "some-long-pass"})
    assert response.is_success, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


def issue(local, auth, province="SH", device="device-ios"):
    return local.post(
        "/v2/connections",
        json={"province": province, "device": device, "platform": "ios"},
        headers=auth,
    )


def me(local, auth):
    response = local.get("/v2/me", headers=auth)
    assert response.is_success, response.text
    return response.json()


def test_exit_ignores_spoofed_proxy_headers(local):
    assert account(local).is_success
    headers = {"Host": "vpn.example.org", "X-Real-IP": "8.8.8.8"}
    assert local.get("/v2/exit", headers=headers).status_code == 401
    headers.update(login(local))
    assert local.get("/v2/exit", headers=headers).status_code == 503
    object.__setattr__(local.app.state.settings, "trusted_proxy", "127.0.0.1")
    response = local.get("/v2/exit", headers=headers)
    assert response.is_success and response.json() == {"ip": "8.8.8.8"}
    assert response.headers["cache-control"] == "no-store"
    for value in ("", "8.8.8.8, 1.1.1.1", "10.0.0.1", "127.0.0.1", "ff02::1"):
        headers["X-Real-IP"] = value
        assert local.get("/v2/exit", headers=headers).status_code == 503
    headers.update({"Host": "127.0.0.1:8765", "X-Real-IP": "8.8.8.8"})
    assert local.get("/v2/exit", headers=headers).status_code == 503


def test_real_roles_and_usage(local, tmp_path):
    node = enroll(local).json()["id"]
    assert account(local).is_success
    auth = login(local)
    assert local.get(ROOT + "/status", headers=auth).status_code == 401
    assert (
        local.get(ROOT + "/status", headers={**AUTH, "Host": "vpn.example.org"}).status_code == 403
    )
    profile = me(local, auth)
    assert profile["active"] and profile["amount_fen"] == 2900 and profile["paid"]
    assert {r["province"]: r["available"] for r in profile["regions"]} == {"SH": True, "GD": False}
    assert issue(local, auth, "BJ").status_code == 403
    assert issue(local, auth, "GD").status_code == 503
    credential = issue(local, auth).json()
    assert credential["password"].encode() not in (tmp_path / "operator.db").read_bytes()
    assert issue(local, auth).status_code == 409
    assert me(local, auth)["connections"][0]["connected_at"] is None
    lease = local.app.state.leases[node][credential["username"]]
    lease.update(seen=True, active=True, upload=400, download=700)
    for _ in range(2):
        assert local.app.state.coordinator.refresh(node)
    current = me(local, auth)
    assert current["upload"] == 400 and current["download"] == 700
    assert current["connections"][0]["status"] == "connected"
    assert current["connections"][0]["connected_at"]
    assert "password" not in str(current)
    assert account(local, "other@example.org").is_success
    other = login(local, "other@example.org")
    url = f"/v2/connections/{credential['id']}/close"
    assert not me(local, other)["connections"]
    assert local.post(url, headers=other, json={}).status_code == 404
    for _ in range(2):
        assert local.post(url, headers=auth, json={}).json()["status"] == "closed"
    assert not lease["authorized"] and nodes(local)[0]["used"] == 0
    assert local.get(ROOT + "/status", headers=AUTH).json()["history"][0]["download"] == 700
    assert local.post("/v2/logout", headers=auth, json={}).is_success
    assert local.get("/v2/me", headers=auth).status_code == 401


def test_replacement_and_expiry(local):
    from control_plane.models import Subscription
    from control_plane.time_utils import utcnow

    node = enroll(local).json()["id"]
    assert account(local, paid=False).status_code == 422
    assert account(local).is_success
    auth = login(local)
    cred = issue(local, auth).json()
    revised = account(local, password=None, provinces=["BJ"], amount_fen=0, paid=False)
    assert revised.is_success
    local.app.state.coordinator.refresh(node)
    assert not local.app.state.leases[node][cred["username"]]["authorized"]
    assert issue(local, auth).status_code == 403
    with local.app.state.database.session_factory() as db:
        sub = db.get(Subscription, revised.json()["subscription_id"])
        sub.starts_at = utcnow() - timedelta(days=2)
        sub.ends_at = utcnow() - timedelta(days=1)
        db.commit()
    assert not me(local, auth)["active"]
    assert issue(local, auth, "BJ").status_code == 403


def test_pool_and_pause(local):
    small = enroll(local, capacity=1).json()["id"]
    large = enroll(local, address="1.1.1.1", capacity=3).json()["id"]
    account(local)
    auth = login(local)
    chosen = []
    for _ in range(8):
        cred = issue(local, auth).json()
        chosen.append(cred["address"])
        local.post("/v2/connections/" + cred["id"] + "/close", headers=auth, json={})
    assert chosen.count("8.8.8.8") == 2
    assert chosen.count("1.1.1.1") == 6
    assert local.post(f"{ROOT}/nodes/{large}/pause", headers=AUTH, json={"paused": True}).is_success
    assert issue(local, auth).json()["address"] == "8.8.8.8"
    assert issue(local, auth, device="another-device").status_code == 503
    assert local.app.state.coordinator.refresh(small)


def test_gateway_tracks_authenticated_identity_and_counter_rekey():
    api = Mock()
    user = "rv" + "a" * 32
    api.get_shared.return_value = {"keys": []}
    api.list_sas.return_value = []
    ledger = {}
    grant = {"grant": user, "secret": "ephemeral", "until": 150}
    reconcile(api, ledger, grant, 100)
    assert "ephemeral" not in str(ledger)
    api.get_shared.return_value = {"keys": [user.encode()]}
    sample = {"uniqueid": b"1", "spi-in": b"abc", "bytes-in": b"100", "bytes-out": b"230"}
    api.list_sas.return_value = [
        {
            "regional": {
                "uniqueid": b"1",
                "state": b"ESTABLISHED",
                "remote-id": b"fake",
                "remote-eap-id": user.encode(),
                "child-sas": {"regional": sample},
            }
        }
    ]
    for _ in range(2):
        row = reconcile(api, ledger, {}, 110)[user]
        assert row["upload"] == 100 and row["download"] == 230
    sample.update({"uniqueid": b"2", "bytes-in": b"35", "bytes-out": b"9"})
    assert reconcile(api, ledger, {}, 120)[user]["upload"] == 135
    api.terminate.return_value = []
    assert not reconcile(api, ledger, {}, 151)[user]["authorized"]
    api.unload_shared.assert_called_once_with({"id": user})
    api.terminate.assert_called_once()


def test_windows_requires_dns_and_full_pool_is_hidden(local):
    enroll(local)
    account(local)
    auth = login(local)
    result = local.get("/v2/me?platform=windows", headers=auth)
    assert not any(region["available"] for region in result.json()["regions"])
    reasons = {r["province"]: r.get("unavailable_reason") for r in result.json()["regions"]}
    assert reasons == {"SH": "domain_required", "GD": None}
    phone = local.get("/v2/me?platform=android", headers=auth).json()
    assert [r["province"] for r in phone["regions"] if r["available"]] == ["SH"]
    assert all("unavailable_reason" not in r for r in phone["regions"])
    payload = {"platform": "windows", "device": "test-win-desktop", "province": "SH"}
    denied = local.post("/v2/connections", json=payload, headers=auth)
    assert denied.status_code == 503 and denied.json()["error"]["code"] == "domain_required"
    enroll(local, address="1.1.1.1", domain="sh.example.org", capacity=1)
    ready = local.get("/v2/me?platform=windows", headers=auth).json()
    assert any(r["available"] and "unavailable_reason" not in r for r in ready["regions"])
    cred = local.post("/v2/connections", json=payload, headers=auth).json()
    assert cred["server"] == "sh.example.org"
    assert not any(
        region["available"]
        for region in local.get("/v2/me?platform=windows", headers=auth).json()["regions"]
    )


def test_same_eap_and_ike_identity_and_no_unauthenticated_accounting():
    from gateway.agent import snapshot

    sa = {"uniqueid": b"12", "remote-id": b"rvabc", "state": b"CONNECTING", "child-sas": {}}
    api = Mock()
    api.list_sas.return_value = [{"regional": sa}]
    assert list(snapshot(api)) == []
    sa["state"] = b"ESTABLISHED"
    assert list(snapshot(api)) == [("rvabc", "12", {})]


def test_deploy_switches_to_key_before_bootstrap(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from subprocess import run

    initial, management = Mock(), Mock()
    monkeypatch.setattr(
        provision,
        "_ssh",
        Mock(
            side_effect=[
                nullcontext((initial, PIN)),
                nullcontext((management, PIN)),
                nullcontext((management, PIN)),
            ]
        ),
    )
    commands = Mock(
        side_effect=["", "", '{"healthy":true,"sessions":{}}', "", '{"healthy":true,"sessions":{}}']
    )
    monkeypatch.setattr(provision, "_run", commands)
    payload = Enrollment(**PAYLOAD)
    for target in [payload, payload.model_copy(update={"password": None})]:
        provision.deploy(target, tmp_path / "keys", "node", "test@example.org")
    initial.auth_password.assert_called_once_with("root", PAYLOAD["password"], fallback=False)
    initial.auth_publickey.assert_not_called()
    management.auth_password.assert_not_called()
    assert management.auth_publickey.call_count == 2
    key = management.auth_publickey.call_args.args[1].get_base64()
    assert (tmp_path / "keys" / "node.key").stat().st_mode & 0o777 == 0o600
    install, bootstrap, *rest = commands.call_args_list
    assert install.args[0] is initial and key in install.args[2].decode()
    assert all(c.args[0] is management for c in [bootstrap, *rest])
    assert PAYLOAD["password"] not in str(commands.call_args_list)
    assert b"__AGENT_SOURCE__" not in bootstrap.args[2]
    run(["bash", "-n"], input=bootstrap.args[2], check=True)


def test_failed_grant_blocks_pool_until_reconciliation(local, monkeypatch):
    node = enroll(local, capacity=1).json()["id"]
    account(local)
    auth = login(local)
    with monkeypatch.context() as patch:
        patch.setattr(provision, "exchange", Mock(side_effect=TimeoutError()))
        assert issue(local, auth).status_code == 502
        assert nodes(local)[0]["state"] == "unhealthy"
        assert not any(r["available"] for r in me(local, auth)["regions"])
        assert me(local, auth)["connections"][0]["status"] == "closing"
    assert local.app.state.coordinator.refresh(node)
    assert nodes(local)[0]["used"] == 0
    assert issue(local, auth).is_success


def test_parallel_requests_cannot_overbook_last_slot(local):
    from concurrent.futures import ThreadPoolExecutor

    enroll(local, capacity=1)
    account(local)
    auth = login(local)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(
            pool.map(lambda i: issue(local, auth, device=f"test-device-{i}").status_code, range(3))
        )
    assert sorted(results) == [200, 503, 503]
    assert nodes(local)[0]["used"] == 1


def test_cohost_uses_local_ssh_keeps_public_endpoint(local, monkeypatch):
    from contextlib import nullcontext

    sock = Mock()
    ssh = Mock()
    ssh.get_remote_server_key.return_value.fingerprint = PIN
    connect = Mock(return_value=nullcontext(sock))
    monkeypatch.setattr(provision.socket, "create_connection", connect)
    monkeypatch.setattr(provision.paramiko, "Transport", lambda sock: nullcontext(ssh))
    address = PAYLOAD["address"]
    assert local.post(
        ROOT + "/inspect", headers=AUTH, json={"address": address, "cohost": True}
    ).is_success
    connect.assert_called_once_with(("127.0.0.1", 22), timeout=8)
    assert enroll(local, cohost=True).is_success
    assert nodes(local)[0]["cohost"]
    assert enroll(local, cohost=True, address="1.1.1.1").status_code == 409
    assert enroll(local, cohost=False).status_code == 409
    account(local)
    cred = issue(local, login(local)).json()
    assert cred["server"] == address
    assert cred["address"] == address
    assert "cohost" not in cred


def test_offline_gateway_never_claims_live_connection(local, monkeypatch):
    node = enroll(local).json()["id"]
    account(local)
    auth = login(local)
    cred = issue(local, auth).json()
    local.app.state.leases[node][cred["username"]].update(seen=True, active=True)
    coordinator = local.app.state.coordinator
    assert coordinator.refresh(node)
    assert me(local, auth)["connections"][0]["status"] == "connected"
    with monkeypatch.context() as patch:
        patch.setattr(provision, "exchange", Mock(side_effect=TimeoutError()))
        assert not coordinator.refresh(node)
        assert me(local, auth)["connections"][0]["status"] == "unconfirmed"
        assert issue(local, auth, device="another-device").status_code == 503
    assert coordinator.refresh(node)
    assert me(local, auth)["connections"][0]["status"] == "connected"


def test_subscription_change_during_grant_withholds_credentials(local, monkeypatch):
    node = enroll(local).json()["id"]
    account(local)
    auth = login(local)
    exchange = provision.exchange

    def delay(host, province, directory, cmd):
        result = exchange(host, province, directory, cmd)
        if "grant" in cmd:
            assert account(local, password=None, provinces=["BJ"]).is_success
        return result

    monkeypatch.setattr(provision, "exchange", delay)
    response = issue(local, auth)
    assert response.status_code == 409 and "password" not in response.text
    assert local.app.state.coordinator.refresh(node)
    assert nodes(local)[0]["used"] == 0
    assert not any(item["authorized"] for item in local.app.state.leases[node].values())
