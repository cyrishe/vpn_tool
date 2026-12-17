import argparse
import base64
import ipaddress
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path


def valid_public_key(value):
    try:
        raw = base64.b64decode(value, validate=True)
        return len(raw) == 32 and any(raw) and base64.b64encode(raw).decode() == value
    except (TypeError, ValueError):
        return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def save(path, value):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(value)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def public_ip():
    for url in ("https://ifconfig.co/ip", "https://api.ipify.org"):
        result = subprocess.run(["curl", "-q", "--noproxy", "*", "-4", "-fsS", "--max-time", "8", url],
                                capture_output=True, text=True)
        if result.returncode == 0:
            try:
                return str(ipaddress.IPv4Address(result.stdout.strip()))
            except ValueError:
                continue
    raise RuntimeError("暂时无法查询公网 IPv4，请检查网络后重试。")


def local_tunnel(address):
    """Return None if the OS cannot confirm this pilot's tunnel without elevation."""
    if sys.platform != "darwin" or not address:
        return None
    try:
        result = subprocess.run(["/sbin/ifconfig", "-a", "inet"], capture_output=True,
                                text=True, timeout=3, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    ip = str(ipaddress.IPv4Interface(address).ip)
    interface = ""
    for line in result.stdout.splitlines():
        if line and not line[0].isspace():
            interface = line.partition(":")[0]
        elif line.split()[:2] == ["inet", ip] and re.fullmatch(r"utun[0-9]+", interface):
            return True
    return False if "inet 127.0.0.1 " in result.stdout else None


def tunnel_command(action, config, check=True, gui=False):
    quick = shutil.which("wg-quick")
    bash = shutil.which("bash")
    if not quick or not bash:
        raise ValueError("wg-quick and bash 4+ required")
    if gui:
        script = '''on run argv
do shell script ((quoted form of item 1 of argv) & " " & (quoted form of item 2 of argv) & " " & (quoted form of item 3 of argv) & " " & (quoted form of item 4 of argv)) with administrator privileges
end run'''
        return subprocess.run(["/usr/bin/osascript", "-e", script, bash, quick, action, str(config)],
                              check=check, capture_output=True, text=True)
    return subprocess.run(["sudo", bash, quick, action, str(config)], check=check)


class Client:
    def __init__(self, args):
        self.args = args
        self.state = Path(args.state_dir).resolve()
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.state.stat().st_mode & 0o077:
            raise ValueError("Client state directory requires chmod 700")
        self.token = None
        self.opener = None

    def request(self, path, body=None, headers=None):
        # Local status and teardown must work even if the center certificate is missing.
        if self.opener is None:
            context = ssl.create_default_context(cafile=getattr(self.args, "ca_cert", None))
            self.opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}),
                                                     urllib.request.HTTPSHandler(context=context))
        req = urllib.request.Request(self.args.control_url.rstrip("/") + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     **({"Authorization": "Bearer " + self.token} if self.token else {}),
                     **(headers or {})})
        with self.opener.open(req, timeout=15) as response:
            return json.load(response)

    def login(self):
        path = Path(self.args.credentials)
        if path.stat().st_mode & 0o077:
            raise ValueError("Credentials require chmod 600")
        login = json.loads(path.read_text())
        self.token = self.request("/v1/auth/login", login)["access_token"]

    def device(self):
        keyfile = self.state / "private.key"
        if not keyfile.exists():
            key = subprocess.run(["wg", "genkey"], check=True, capture_output=True, text=True).stdout.strip()
            save(keyfile, key + "\n")
        key = keyfile.read_text().strip()
        public = subprocess.run(["wg", "pubkey"], input=key + "\n", check=True,
                                capture_output=True, text=True).stdout.strip()
        identity = self.state / "device-id"
        if not identity.exists(): save(identity, str(uuid.uuid4()))
        return self.request("/v1/devices", {"client_device_id": identity.read_text(),
            "name": "Mac command-line PoC", "platform": "macos", "tunnel_public_key": public})

    def connection(self):
        path = self.state / "connection.json"
        if not path.exists():
            return {}
        info = json.loads(path.read_text())
        if info.get("connected") and not info.get("address"):
            # Older pilot versions kept the tunnel address only in the config.
            config = self.state / "regionvpn.conf"
            if config.exists():
                match = re.search(r"^Address = (10\.77\.\d+\.\d+/32)$", config.read_text(), re.M)
                if match:
                    info["address"] = match.group(1)
        return info

    def status(self, verify=False):
        info = self.connection()
        if not (info.get("connected") or info.get("starting")):
            return {"needs_stop": False, "egress_verified": False}
        active = local_tunnel(info.get("address"))
        result = {"needs_stop": active is not False, "region": info.get("region", ""),
                  "egress_verified": False}
        if active is False:
            return {**result, "warning": "本机隧道已停止，请重新连接。"}
        if active is None:
            return {**result, "warning": "无法确认本机隧道状态，请检查后断开。"}
        if not verify:
            return result
        try:
            observed = public_ip()
        except (RuntimeError, OSError):
            return {**result, "warning": "公网 IP 查询失败，请重试或断开。"}
        result["observed_ip"] = observed
        if observed != info.get("expected_ip", info.get("after_ip")):
            return {**result, "warning": "实际出口与所选节点不符，请断开后重连。"}
        if info.get("starting"):
            return {**result, "warning": "上次连接未完成，请断开后重连。"}
        result["egress_verified"] = True
        return result

    def connect(self):
        wg_quick = shutil.which("wg-quick")
        if not wg_quick or not shutil.which("wg"):
            raise ValueError("Install wireguard-tools and wireguard-go first")
        if self.status()["needs_stop"]:
            raise ValueError("请先断开已有的系统隧道。")
        gui = getattr(self.args, "gui", False)
        if not self.token:
            self.login()
        device = self.device()
        if device.get("active_region_code"):
            self.request(f"/v1/devices/{device['id']}/disconnect", {})
        available = self.request("/v1/regions")
        if not any(r["code"] == self.args.region and r["availability"] == "available" for r in available):
            raise ValueError("该地域尚未开通或暂无可用节点。")
        baseline = public_ip()
        if not gui:
            subprocess.run(["sudo", "-v"], check=True)
        operation = self.request(f"/v1/devices/{device['id']}/switches",
            {"target_region_code": self.args.region}, {"Idempotency-Key": str(uuid.uuid4())})
        config = self.state / "regionvpn.conf"
        info = None
        up = False
        try:
            for _ in range(60):
                if operation["profile"] or operation["status"] != "prepared": break
                time.sleep(.5)
                operation = self.request(f"/v1/switches/{operation['operation_id']}")
            profile = operation["profile"]
            if not profile or operation["status"] != "prepared":
                raise ValueError("节点没有确认连接配置，请刷新地域后重试。")
            if profile["region_code"] != self.args.region or operation["device_id"] != device["id"]:
                raise ValueError("连接配置与所选地域或设备不一致。")
            if not valid_public_key(profile["server_public_key"]): raise ValueError("Invalid server key")
            host, _, port = profile["endpoint"].rpartition(":")
            expected = str(ipaddress.IPv4Address(host))
            if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
                raise ValueError("Invalid endpoint")
            address = ipaddress.IPv4Interface(profile["client_address"])
            if address.network.prefixlen != 32 or address.ip not in ipaddress.IPv4Network("10.77.0.0/16"):
                raise ValueError("无效的隧道地址。")
            if not 1 <= len(profile["dns_servers"]) <= 4:
                raise ValueError("无效的 DNS 配置。")
            dns = ", ".join(str(ipaddress.IPv4Address(value)) for value in profile["dns_servers"])
            private = (self.state / "private.key").read_text().strip()
            if not valid_public_key(private): raise ValueError("Invalid local tunnel key")
            save(config, f"[Interface]\nPrivateKey = {private}\n"
                f"Address = {address}, fd77:7265:6769::2/128\nDNS = {dns}\n\n[Peer]\nPublicKey = {profile['server_public_key']}\n"
                f"Endpoint = {profile['endpoint']}\nAllowedIPs = 0.0.0.0/0, ::/0\nPersistentKeepalive = 25\n")
            info = {"device_id": device["id"], "before_ip": baseline, "address": str(address),
                    "region": self.args.region, "expected_ip": expected}
            save(self.state / "connection.json", json.dumps({**info, "starting": True}))
            # wg-quick owns route/DNS restoration; never implement that logic here.
            tunnel_command("up", config, gui=gui)
            up = True
            if local_tunnel(str(address)) is False:
                raise ValueError("没有找到本次连接的系统隧道，请检查 WireGuard。")
            observed = public_ip()
            if observed != expected:
                raise ValueError(f"公网出口不符，预期 {expected}，实际 {observed}。")
            op_url = f"/v1/switches/{operation['operation_id']}"
            try:
                result = self.request(op_url + "/confirm", {"success": True})
            except (OSError, ValueError):
                # A dropped confirmation response may have committed successfully.
                result = self.request(op_url)
            if result["status"] != "committed":
                raise ValueError("中心未确认连接，请刷新地域后重试。")
            save(self.state / "connection.json", json.dumps({**info, "after_ip": observed, "connected": True}))
            return {"region": self.args.region, "before_ip": baseline, "after_ip": observed, "egress_verified": True}
        except BaseException:
            cleanup_failed = False
            if up:
                try:
                    cleanup_failed = tunnel_command("down", config, check=False, gui=gui).returncode != 0
                except (OSError, ValueError, subprocess.SubprocessError):
                    cleanup_failed = True
            try: self.request(f"/v1/devices/{device['id']}/disconnect", {})
            except Exception: pass
            if cleanup_failed:
                raise RuntimeError("连接失败且未能关闭系统隧道，请再次点击断开。") from None
            if info and (up or local_tunnel(info["address"]) is False):
                save(self.state / "connection.json", json.dumps({"connected": False}))
            raise

    def disconnect(self):
        path = self.state / "regionvpn.conf"
        connection = self.connection()
        if not connection:
            return {"connected": False}
        if connection.get("connected") or connection.get("starting"):
            if local_tunnel(connection.get("address")) is not False:
                tunnel_command("down", path, gui=getattr(self.args, "gui", False))
        elif not connection.get("release_pending"):
            return {"connected": False}
        connection.pop("starting", None)
        connection["connected"] = False
        connection["release_pending"] = True
        save(self.state / "connection.json", json.dumps(connection))
        try:
            if not self.token:
                self.login()
            self.request(f"/v1/devices/{connection['device_id']}/disconnect", {})
        except (OSError, ValueError):
            return {"connected": False, "warning": "本机已断开，中心暂未确认释放。"}
        connection.pop("release_pending")
        save(self.state / "connection.json", json.dumps(connection))
        return {"connected": False, "before_ip": connection["before_ip"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["connect", "disconnect", "regions", "status"])
    parser.add_argument("--control-url", default="http://127.0.0.1:8018")
    parser.add_argument("--credentials", required=True)
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--region", default="shanghai")
    parser.add_argument("--ca-cert")
    args = parser.parse_args()
    from urllib.parse import urlsplit
    url = urlsplit(args.control_url)
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")):
        parser.error("HTTPS required except loopback")
    client = Client(args)
    if args.action == "connect": print(json.dumps(client.connect(), ensure_ascii=False))
    elif args.action == "disconnect": print(json.dumps(client.disconnect(), ensure_ascii=False))
    elif args.action == "status": print(json.dumps(client.status(verify=True), ensure_ascii=False))
    else:
        client.login()
        print(json.dumps(client.request("/v1/regions"), ensure_ascii=False))


if __name__ == "__main__":
    main()
