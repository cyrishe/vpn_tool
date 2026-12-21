from __future__ import annotations

from fastapi.testclient import TestClient


def register_device(client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    response = client.post(
        "/v1/devices",
        headers=auth_headers,
        json={
            "client_device_id": "macbook-air-test-device",
            "name": "Test MacBook",
            "platform": "macos",
            "tunnel_public_key": "mock-client-public-key-test",
        },
    )
    assert response.status_code == 200
    return response.json()


def prepare_switch(
    client: TestClient,
    auth_headers: dict[str, str],
    device_id: str,
    region_code: str,
    idempotency_key: str,
):
    return client.post(
        f"/v1/devices/{device_id}/switches",
        headers={**auth_headers, "Idempotency-Key": idempotency_key},
        json={"target_region_code": region_code},
    )


def test_login_and_authorized_regions(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/v1/regions", headers=auth_headers)
    assert response.status_code == 200
    assert [region["code"] for region in response.json()] == [
        "shanghai",
        "beijing",
        "guangdong",
    ]
    assert all(region["availability"] == "available" for region in response.json())


def test_invalid_login_uses_stable_error_contract(client: TestClient) -> None:
    response = client.post(
        "/v1/auth/login",
        json={"email": "demo@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"
    assert response.headers["X-Request-ID"]


def test_device_registration_is_idempotent_but_key_rotation_is_explicit(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    first = register_device(client, auth_headers)
    second = register_device(client, auth_headers)
    assert second["id"] == first["id"]

    response = client.post(
        "/v1/devices",
        headers=auth_headers,
        json={
            "client_device_id": "macbook-air-test-device",
            "name": "Test MacBook",
            "platform": "macos",
            "tunnel_public_key": "different-public-key-test",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "device_key_mismatch"


def test_two_phase_switch_rolls_back_to_last_good_region(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    device = register_device(client, auth_headers)
    device_id = str(device["id"])

    shanghai = prepare_switch(
        client,
        auth_headers,
        device_id,
        "shanghai",
        "switch-shanghai-first",
    )
    assert shanghai.status_code == 200
    assert shanghai.json()["status"] == "prepared"
    confirm = client.post(
        f"/v1/switches/{shanghai.json()['operation_id']}/confirm",
        headers=auth_headers,
        json={"success": True},
    )
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "committed"

    beijing = prepare_switch(
        client,
        auth_headers,
        device_id,
        "beijing",
        "switch-beijing-failure",
    )
    assert beijing.status_code == 200
    repeated = prepare_switch(
        client,
        auth_headers,
        device_id,
        "beijing",
        "switch-beijing-failure",
    )
    assert repeated.json()["operation_id"] == beijing.json()["operation_id"]

    rollback = client.post(
        f"/v1/switches/{beijing.json()['operation_id']}/confirm",
        headers=auth_headers,
        json={"success": False},
    )
    assert rollback.status_code == 200
    assert rollback.json()["status"] == "rolled_back"

    devices = client.get("/v1/devices", headers=auth_headers).json()
    assert devices[0]["active_region_code"] == "shanghai"
    assert devices[0]["config_version"] == 1


def test_switch_rejects_unavailable_region(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    device = register_device(client, auth_headers)
    response = prepare_switch(
        client,
        auth_headers,
        str(device["id"]),
        "zhejiang",
        "switch-disabled-region",
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "region_not_found"


def test_authentication_and_device_ownership_are_server_side(
    client: TestClient,
) -> None:
    response = client.get("/v1/devices")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_required"


def test_retry_after_rollback_and_conflicting_key(client, auth_headers):
    device = register_device(client, auth_headers)["id"]
    first = prepare_switch(client, auth_headers, device, "shanghai", "first-prepare").json()
    assert (
        prepare_switch(client, auth_headers, device, "beijing", "first-prepare").status_code == 409
    )
    assert (
        prepare_switch(client, auth_headers, device, "beijing", "other-prepare").status_code == 409
    )
    url = f"/v1/switches/{first['operation_id']}/confirm"
    assert (
        client.post(url, headers=auth_headers, json={"success": False}).json()["status"]
        == "rolled_back"
    )
    assert (
        client.post(url, headers=auth_headers, json={"success": True}).json()["status"]
        == "rolled_back"
    )
    retry = prepare_switch(client, auth_headers, device, "beijing", "retry-prepare")
    assert retry.json()["profile"]["config_version"] == 2


def test_candidate_expiry_releases_capacity(client, auth_headers):
    from datetime import timedelta

    from control_plane.models import GatewayNode, SwitchOperation
    from control_plane.time_utils import utcnow

    device = register_device(client, auth_headers)["id"]
    first = prepare_switch(client, auth_headers, device, "beijing", "first-expired").json()
    with client.app.state.database.session_factory() as db:
        db.get(SwitchOperation, first["operation_id"]).created_at = utcnow() - timedelta(minutes=6)
        db.commit()
    retry = prepare_switch(client, auth_headers, device, "shanghai", "retry-expired")
    assert retry.status_code == 200
    with client.app.state.database.session_factory() as db:
        assert db.get(GatewayNode, first["profile"]["gateway_id"]).current_peers == 0
    url = f"/v1/switches/{first['operation_id']}/confirm"
    assert (
        client.post(url, headers=auth_headers, json={"success": True}).json()["status"]
        == "rolled_back"
    )


def test_parallel_last_slot_and_idempotency(client, auth_headers):
    from concurrent.futures import ThreadPoolExecutor

    from control_plane.models import GatewayNode
    from sqlalchemy import select

    devices = [register_device(client, auth_headers)["id"]]
    devices.append(
        client.post(
            "/v1/devices",
            headers=auth_headers,
            json={
                "client_device_id": "second-device",
                "name": "test",
                "platform": "ios",
                "tunnel_public_key": "second-device-pub",
            },
        ).json()["id"]
    )
    with client.app.state.database.session_factory() as db:
        gateway = db.scalar(select(GatewayNode).where(GatewayNode.name == "mock-shanghai-01"))
        gateway.capacity = 1
        db.commit()

    def connect(index):
        return prepare_switch(
            client, auth_headers, devices[index], "shanghai", f"last-slot-{index}"
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(connect, (0, 1)))
    assert sorted(r.status_code for r in results) == [200, 503]
    winner = next(i for i, r in enumerate(results) if r.status_code == 200)
    assert connect(winner).json() == results[winner].json()
    with client.app.state.database.session_factory() as db:
        assert db.get(GatewayNode, gateway.id).current_peers == 1


def test_schedule_by_ratio_excludes_real_nodes(client, auth_headers):
    from control_plane.models import GatewayNode
    from sqlalchemy import select

    device = register_device(client, auth_headers)["id"]
    with client.app.state.database.session_factory() as db:
        small = db.scalar(select(GatewayNode).where(GatewayNode.name == "mock-shanghai-01"))
        small.capacity = 2
        small.current_peers = 1
        for provider, count in [("mock", 3), ("tailscale", 0)]:
            db.add(
                GatewayNode(
                    region_id=small.region_id,
                    name=provider,
                    provider=provider,
                    cloud_region="SH",
                    endpoint=provider,
                    server_public_key="pub",
                    status="ready",
                    capacity=10,
                    current_peers=count,
                )
            )
        db.commit()
    result = prepare_switch(client, auth_headers, device, "shanghai", "load-ratio")
    assert result.json()["profile"]["endpoint"] == "mock"
