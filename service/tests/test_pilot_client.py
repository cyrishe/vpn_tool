"""Run the Mac pilot lifecycle without requesting OS privileges or changing routes."""
import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from vpn_client import cli


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    client = cli.Client(SimpleNamespace(state_dir=tmp_path / "test", region="shanghai", gui=True))
    client.token = "session"
    key = base64.b64encode(bytes([3]) * 32).decode()
    cli.save(client.state / "private.key", key)
    client.device = Mock(return_value={"id": "device", "active_region_code": "shanghai"})
    monkeypatch.setattr(cli.shutil, "which", lambda tool: "/bin/" + tool)
    monkeypatch.setattr(cli, "local_tunnel", Mock(return_value=True))
    monkeypatch.setattr(cli, "tunnel_command", Mock(return_value=SimpleNamespace(returncode=0)))
    monkeypatch.setattr(cli, "public_ip", Mock(side_effect=["192.0.2.1", "198.51.100.10"]))
    profile = {"region_code": "shanghai", "endpoint": "198.51.100.10:51820",
               "client_address": "10.77.1.10/32", "server_public_key": key, "dns_servers": ["223.5.5.5"]}
    def request(path, *_):
        if path == "/v1/regions":
            return [{"code": "shanghai", "availability": "available"}]
        if path == "/v1/devices/device/switches":
            return {"operation_id": "op", "device_id": "device", "status": "prepared", "profile": profile}
        if path == "/v1/switches/op/confirm":
            raise TimeoutError("response lost")
        if path == "/v1/switches/op":
            return {"status": "committed"}
        if path == "/v1/devices/device/disconnect":
            return {}
        raise AssertionError(path)
    client.request = Mock(side_effect=request)
    return client


def test_lost_confirm_recheck_and_offline_release_retry(pilot):
    assert pilot.connect()["egress_verified"]
    assert pilot.request.call_args_list[0].args[0].endswith("/disconnect")
    assert pilot.request.call_args.args[0] == "/v1/switches/op"
    config = pilot.state / "regionvpn.conf"
    assert config.stat().st_mode & 0o777 == 0o600
    assert "fd77:7265:6769::2/128" in config.read_text()
    cli.public_ip.side_effect = ["198.51.100.10", "192.0.2.1", RuntimeError("offline")]
    assert pilot.status(verify=True)["egress_verified"]
    mismatch = pilot.status(verify=True)
    assert not mismatch["egress_verified"] and mismatch["observed_ip"] == "192.0.2.1"
    failed = pilot.status(verify=True)
    assert not failed["egress_verified"] and failed["needs_stop"] and "observed_ip" not in failed
    pilot.request.side_effect = TimeoutError()
    assert "warning" in pilot.disconnect()
    assert not pilot.status()["needs_stop"]
    pilot.request.side_effect = None
    assert not pilot.disconnect()["connected"]
    assert not pilot.disconnect()["connected"]
    assert [call.args[0] for call in cli.tunnel_command.call_args_list] == ["up", "down"]


def test_mismatch_and_cancelled_cleanup_allow_retry(pilot):
    cli.public_ip.side_effect = ["192.0.2.1", "192.0.2.1"]
    cli.tunnel_command.side_effect = [SimpleNamespace(returncode=0), SimpleNamespace(returncode=1),
                                      SimpleNamespace(returncode=0)]
    with pytest.raises(RuntimeError, match="未能关闭"):
        pilot.connect()
    assert pilot.status()["needs_stop"]
    assert pilot.request.call_args.args[0].endswith("/disconnect")
    assert not pilot.disconnect()["connected"]
    assert not pilot.status()["needs_stop"]


def test_cancelled_up_and_lost_local_interface(pilot):
    cli.local_tunnel.return_value = False
    cli.tunnel_command.side_effect = subprocess.CalledProcessError(1, "osascript", stderr="(-128)")
    with pytest.raises(subprocess.CalledProcessError):
        pilot.connect()
    assert not pilot.status()["needs_stop"]
    assert pilot.request.call_args.args[0].endswith("/disconnect")
    pilot.disconnect()
    cli.tunnel_command.assert_called_once()


def test_can_stop_locally_without_center_certificate(pilot):
    pilot.connect()
    pilot.args.ca_cert = "/nonexistent/regional-test-cert.pem"
    restarted = cli.Client(pilot.args)
    restarted.token = "expired"
    result = restarted.disconnect()
    assert not result["connected"] and "warning" in result
    assert [c.args[0] for c in cli.tunnel_command.call_args_list] == ["up", "down"]
    assert not restarted.status()["needs_stop"]


def test_previous_version_record_does_not_show_a_cached_ip(pilot):
    cli.save(pilot.state / "connection.json", json.dumps({"connected": True, "after_ip": "198.51.100.10"}))
    cli.save(pilot.state / "regionvpn.conf", "[Interface]\nAddress = 10.77.1.10/32\n")
    cli.local_tunnel.return_value = False
    result = pilot.status(verify=True)
    cli.local_tunnel.assert_called_once_with("10.77.1.10/32")
    assert not result["needs_stop"] and not result["egress_verified"]
    cli.public_ip.assert_not_called()


def test_public_ip_skips_unusable_response(monkeypatch):
    run = Mock(side_effect=[SimpleNamespace(returncode=0, stdout="<html>"),
                            SimpleNamespace(returncode=0, stdout="198.51.100.10\n")])
    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli.public_ip() == "198.51.100.10"
    assert run.call_count == 2


def test_local_tunnel_requires_matching_utun(monkeypatch):
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    result = SimpleNamespace(stdout="lo0: flags\n\tinet 127.0.0.1 netmask\nen0: flags\n\tinet 10.77.1.10 netmask\n")
    monkeypatch.setattr(cli.subprocess, "run", Mock(return_value=result))
    assert cli.local_tunnel("10.77.1.10/32") is False
    result.stdout += "utun5: flags\n\tinet 10.77.1.10 --> 10.77.1.10 netmask\n"
    assert cli.local_tunnel("10.77.1.10/32") is True
    assert cli.local_tunnel("10.77.1.1/32") is False
