"""One pinned SSH host per request. Never log SSH output or authentication data."""

from __future__ import annotations

import io
import ipaddress
import json
import os
import shlex
import socket
import time
from contextlib import contextmanager
from pathlib import Path

import paramiko
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    field_validator,
)

from .errors import APIError
from .locations import PROVINCES

GATEWAY = Path(__file__).resolve().parents[1] / "gateway"


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address: str = Field(max_length=15)
    cohost: StrictBool = False

    @field_validator("address")
    @classmethod
    def public_address(cls, value: str) -> str:
        ip = ipaddress.IPv4Address(value)
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("Public IPv4 required")
        return str(ip)


class Enrollment(Target):
    province: str
    username: str = Field(pattern=r"^[a-z_][a-z0-9_-]{0,31}$")
    fingerprint: str = Field(pattern=r"^SHA256:[A-Za-z0-9+/]{43}$")
    password: SecretStr | None = Field(default=None, min_length=1, max_length=512)
    domain: str | None = Field(
        default=None, max_length=253, pattern=r"^([a-z0-9][a-z0-9-]{0,61}[a-z0-9]?\.)+[a-z]{2,63}$"
    )
    capacity: int = Field(default=10, ge=1, le=4000)

    @field_validator("province")
    @classmethod
    def valid_province(cls, value: str) -> str:
        if value not in PROVINCES:
            raise ValueError("Invalid province")
        return value


@contextmanager
def _ssh(target: Target):
    try:
        with (
            socket.create_connection(
                ("127.0.0.1" if target.cohost else target.address, 22), timeout=8
            ) as sock,
            paramiko.Transport(sock) as ssh,
        ):
            ssh.banner_timeout = ssh.auth_timeout = 12
            ssh.start_client(timeout=12)
            fingerprint = ssh.get_remote_server_key().fingerprint
            if isinstance(target, Enrollment) and fingerprint != target.fingerprint:
                raise APIError(409, "host_changed", "主机指纹不匹配，已停止，未发送凭据。")
            yield ssh, fingerprint
    except paramiko.AuthenticationException:
        raise APIError(
            403, "ssh_auth", "SSH 登录未通过。请检查用户名、密码或已安装的公钥。"
        ) from None
    except (OSError, EOFError, paramiko.SSHException):
        raise APIError(
            502, "ssh_failed", "SSH 连接失败或超时。请检查公网 IP 和 22 端口。"
        ) from None


def inspect_host(target: Target) -> str:
    with _ssh(target) as (_, fingerprint):
        return fingerprint


def management_key(directory: Path, host_id: str) -> paramiko.Ed25519Key:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if directory.is_symlink() or directory.stat().st_mode & 0o077:
        raise APIError(500, "key_permissions", "请将管理密钥目录权限设为 0700。")
    path = directory / f"{host_id}.key"
    if not path.exists():
        data = Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        )
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(data)
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise APIError(500, "key_permissions", "管理私钥权限不正确，请检查文件。")
    return paramiko.Ed25519Key.from_private_key(io.StringIO(path.read_text()))


def _run(ssh, command: str, data: bytes = b"", timeout: int = 30) -> str:
    deadline = time.monotonic() + timeout
    with ssh.open_session(timeout=10) as channel:
        channel.settimeout(10)
        channel.set_combine_stderr(True)
        channel.exec_command(command)
        if data:
            channel.sendall(data)
        channel.shutdown_write()
        output = bytearray()
        while time.monotonic() < deadline:
            if channel.recv_ready():
                output.extend(channel.recv(16384))
                if len(output) > 1024 * 1024:
                    break
            elif channel.exit_status_ready():
                if channel.recv_exit_status() == 0:
                    return output.decode(errors="replace")
                break
            else:
                time.sleep(0.05)
    raise APIError(502, "remote_failed", "远端执行失败。请检查 Linux、免密 sudo、转发和安装源。")


# Run as the login account, preserving existing authorized keys and their options.
INSTALL_KEY = r"""
set -eu
umask 077
IFS= read -r key
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
file="$HOME/.ssh/authorized_keys"
test ! -L "$file"
touch "$file"
chmod 600 "$file"
grep -qxF -- "$key" "$file" || printf '\n%s\n' "$key" >>"$file"
"""


@contextmanager
def management_session(payload: Enrollment, directory: Path, host_id: str):
    key = management_key(directory, host_id)
    if payload.password is not None:
        with _ssh(payload) as (ssh, _):
            ssh.auth_password(payload.username, payload.password.get_secret_value(), fallback=False)
            if not ssh.is_authenticated():
                raise APIError(403, "ssh_auth", "服务器需要额外的 SSH 认证步骤。")
            line = f"restrict ssh-ed25519 {key.get_base64()} regional-vpn-{host_id}\n"
            _run(ssh, INSTALL_KEY, line.encode())

    # A fresh connection proves future management works without the password.
    with _ssh(payload) as (ssh, _):
        ssh.auth_publickey(payload.username, key)
        if not ssh.is_authenticated():
            raise APIError(403, "key_auth", "公钥登录失败，未部署。")
        root = "" if payload.username == "root" else "sudo -n "
        yield ssh, root


def remote(ssh, root: str, command: dict) -> dict:
    data = json.dumps(command).encode()
    raw = _run(ssh, root + "/opt/regional-vpn/venv/bin/python /opt/regional-vpn/agent.py", data)
    try:
        report = json.loads(raw)
        if report["healthy"] is True and isinstance(report["sessions"], dict):
            return report["sessions"]
    except (TypeError, KeyError, ValueError):
        pass
    raise APIError(502, "invalid_report", "节点未通过 IKEv2 健康检查。")


def deploy(payload: Enrollment, directory: Path, host_id: str, email: str) -> None:
    if not email:
        raise APIError(503, "acme_missing", "请先在后端配置证书联系邮箱并确认同意 ACME 条款。")
    if payload.domain:
        try:
            ips = {
                record[4][0] for record in socket.getaddrinfo(payload.domain, None, socket.AF_INET)
            }
        except OSError:
            ips = set()
        if ips != {payload.address}:
            raise APIError(422, "dns_mismatch", "请确认节点域名仅解析至该服务器的公网 IP。")
    script = (
        (GATEWAY / "bootstrap.sh")
        .read_text()
        .replace("__AGENT_SOURCE__", (GATEWAY / "agent.py").read_text())
    )
    with management_session(payload, directory, host_id) as (ssh, root):
        args = shlex.join(
            [payload.domain or payload.address, email, "shared" if payload.cohost else "dedicated"]
        )
        _run(ssh, root + "bash -s -- " + args, script.encode(), timeout=480)
        remote(ssh, root, {})


def exchange(host, province: str, directory: Path, command: dict) -> dict:
    target = Enrollment(
        address=host.address,
        cohost=host.cohost,
        username=host.username,
        province=province,
        fingerprint=host.fingerprint,
    )
    with management_session(target, directory, host.gateway_id) as (ssh, root):
        return remote(ssh, root, command)
