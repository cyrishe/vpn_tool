"""Separate administrator and subscriber routes. Only administrators may initiate SSH."""

from __future__ import annotations

import base64
import secrets
import threading
from ipaddress import ip_address
from pathlib import Path
from time import monotonic

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import select

from . import provision
from .accounts import (
    Membership,
    ensure_region,
    history,
    membership,
    save_membership,
    stamp,
)
from .auth import CurrentUser, DBSession, authenticate
from .connections import Connect, Coordinator, candidates
from .errors import APIError
from .locations import PROVINCES
from .models import AccessToken, GatewayNode, ManagedHost, User, new_id
from .schemas import LoginRequest
from .security import hash_access_token
from .time_utils import utcnow

WEB = Path(__file__).parent / "web"
ADMIN_FILES = {"/admin.js", "/shared.js", "/probe.js", "/ui.css", "/mark.svg",
               "/orbit.svg", "/check.html", "/check.js"}


class Pause(BaseModel):
    paused: bool


def reserve(db, payload):
    host = db.scalar(select(ManagedHost).where(ManagedHost.address == payload.address))
    if host:
        node = db.get(GatewayNode, host.gateway_id)
        if node.provider != "ikev2" or (
            host.username,
            host.fingerprint,
            node.cloud_region,
            host.cohost,
        ) != (
            payload.username,
            payload.fingerprint,
            payload.province,
            payload.cohost,
        ):
            raise APIError(409, "host_conflict", "该 IP 已绑定其他主机指纹、账号、地区或同机设置。")
        if node.endpoint:
            raise APIError(409, "already_registered", "此节点已注册。")
        node.status = "provisioning"
        node.capacity = payload.capacity
    else:
        if payload.cohost and db.scalar(select(ManagedHost).where(ManagedHost.cohost.is_(True))):
            raise APIError(409, "cohost_exists", "后端所在主机已登记，请检查现有节点。")
        if not payload.password:
            raise APIError(422, "password_required", "首次接入需要一次性 SSH 密码。")
        region = ensure_region(db, payload.province)
        node = GatewayNode(
            id=new_id(),
            name=f"rv-{region.code}-{new_id()[:8]}",
            region_id=region.id,
            provider="ikev2",
            cloud_region=payload.province,
            status="provisioning",
            endpoint="",
            server_public_key="",
            capacity=payload.capacity,
        )
        db.add(node)
        db.flush()
        db.add(
            ManagedHost(
                gateway_id=node.id,
                address=payload.address,
                cohost=payload.cohost,
                username=payload.username,
                fingerprint=payload.fingerprint,
            )
        )
    db.commit()
    return node


def mount_operator(app: FastAPI, token: str, key_dir: Path):
    if len(token) < 32 or not token.isascii():
        raise ValueError("Admin token must be at least 32 ASCII characters")
    coordinator = Coordinator(app.state.database.session_factory, key_dir)
    app.state.coordinator = coordinator
    settings = app.state.settings
    if settings.admin_only:
        if not settings.public_origin.startswith("https://"):
            raise ValueError("An HTTPS origin is required for the admin site")
        basic = b"Basic " + base64.b64encode(f"root:{token}".encode())

        @app.get("/")
        def admin_home():
            return FileResponse(WEB / "admin.html")

    provisioning = threading.Lock()
    login_lock = threading.Lock()
    attempts = {}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        path = request.scope["path"]
        local = (
            request.client
            and request.client.host == "127.0.0.1"
            and request.url.hostname in {"127.0.0.1", "localhost"}
            and "@" not in host
        )
        if settings.admin_only:
            # Dedicated HTTPS admin deployment. Never accept the local Host shortcut.
            if ("https://" + host != settings.public_origin
                    or (origin is not None and origin != settings.public_origin)
                    or (request.method == "POST" and origin != settings.public_origin)):
                return JSONResponse({"error": {"message": "访问来源无效。"}}, 403)
            if not secrets.compare_digest(request.headers.get("authorization", "").encode(), basic):
                return JSONResponse(
                    {"error": {"message": "请登录管理后台。"}}, 401,
                    headers={"WWW-Authenticate": 'Basic realm="Regional VPN"', "Cache-Control": "no-store"},
                )
            if path != "/" and path not in ADMIN_FILES and not path.startswith("/v2/admin/"):
                return JSONResponse({"error": {"message": "找不到相应页面。"}}, 404)
        elif (
            not local
            and (not settings.public_origin or "https://" + host != settings.public_origin)
            or origin
            and origin != ("http://" + host if local else settings.public_origin)
        ):
            return JSONResponse({"error": {"message": "请从配置的服务地址访问。"}}, 403)
        elif path.startswith("/v2/admin") or path in {"/admin.html", "/admin.js"}:
            if not local:
                return JSONResponse({"error": {"message": "管理接口仅限后端本机访问。"}}, 403)
            if path.startswith("/v2/") and not secrets.compare_digest(
                request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()
            ):
                return JSONResponse({"error": {"message": "后台管理码无效。"}}, 401)
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 5 or int(length) > 8192:
                return JSONResponse({"error": {"message": "请求长度无效。"}}, 413)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; connect-src 'self' https://ipapi.co; "
                "frame-ancestors 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
            }
        )
        return response

    router = APIRouter(prefix="/v2")

    @router.post("/login")
    def login(payload: LoginRequest, session: DBSession):
        key = payload.email.strip().lower()
        with login_lock:
            now = monotonic()
            if len(attempts) > 4096:
                attempts.clear()
            recent = [t for t in attempts.get(key, []) if now - t < 60]
            if len(recent) >= 8:
                raise APIError(429, "limit", "尝试过于频繁，请稍后重试。")
            attempts[key] = recent + [now]
        raw, access, _ = authenticate(session, key, payload.password, settings)
        with login_lock:
            attempts.pop(key, None)
        return {"token": raw, "expires_at": stamp(access.expires_at)}

    @router.post("/logout")
    def logout(request: Request, user: CurrentUser, session: DBSession):
        digest = hash_access_token(request.headers["authorization"].split(" ", 1)[1])
        access = session.scalar(select(AccessToken).where(AccessToken.token_hash == digest))
        access.revoked_at = utcnow()
        session.commit()
        return {"ok": True}

    @router.get("/me")
    def me(user: CurrentUser, session: DBSession, platform: str = "browser"):
        result = membership(
            session, user, {n.region_id for n in session.scalars(candidates(platform))}
        )
        if platform == "windows" and result["active"]:
            # Do not report a certificate problem for a region with no free healthy nodes.
            ip_only = set(session.scalars(
                candidates().where(GatewayNode.endpoint == ManagedHost.address)
                .with_only_columns(GatewayNode.cloud_region)
            ))
            for region in result["regions"]:
                if not region["available"] and region["province"] in ip_only:
                    region["unavailable_reason"] = "domain_required"
        result["connections"] = history(session, user.id, 30)
        return result

    @router.get("/exit")
    def exit_ip(request: Request, user: CurrentUser):
        """Report only this authenticated request's public peer, without a GeoIP lookup."""
        peer = request.client.host if request.client else ""
        if settings.trusted_proxy and peer == settings.trusted_proxy:
            # The configured TLS proxy must overwrite this header, never append to it.
            values = request.headers.getlist("x-real-ip")
            public = "https://" + request.headers.get("host", "") == settings.public_origin
            peer = values[0] if public and len(values) == 1 else ""
        try:
            addr = ip_address(peer)
            if addr.is_global and not addr.is_multicast and not addr.is_reserved and "%" not in peer:
                return {"ip": str(addr)}
        except ValueError:
            pass
        raise APIError(503, "exit_unknown", "当前请求无法确认公网出口。")

    @router.post("/connections")
    def connect(payload: Connect, user: CurrentUser, session: DBSession):
        return coordinator.connect(session, user, payload)

    @router.post("/connections/{connection_id}/close")
    def close(connection_id: str, user: CurrentUser, session: DBSession):
        return coordinator.close(session, user.id, connection_id)

    @router.get("/admin/status")
    def summary(session: DBSession):
        nodes = session.execute(
            select(GatewayNode, ManagedHost)
            .join(ManagedHost)
            .where(GatewayNode.provider == "ikev2")
            .order_by(GatewayNode.name)
        )
        available = {n.id for n in session.scalars(candidates())}
        return {
            "provinces": {k: v[0] for k, v in PROVINCES.items()},
            "acme": bool(settings.acme_email),
            "nodes": [
                {
                    "id": n.id,
                    "name": n.name,
                    "address": h.address,
                    "cohost": h.cohost,
                    "province": n.cloud_region,
                    "username": h.username,
                    "fingerprint": h.fingerprint,
                    "endpoint": n.endpoint,
                    "capacity": n.capacity,
                    "used": n.current_peers,
                    "state": n.status,
                    "available": n.id in available,
                    "heartbeat": stamp(n.last_heartbeat_at) if n.endpoint else None,
                }
                for n, h in nodes
            ],
            "users": [
                membership(session, u, set())
                for u in session.scalars(select(User).order_by(User.created_at.desc()).limit(100))
            ],
            "history": history(session),
        }

    @router.post("/admin/memberships")
    def save(payload: Membership, session: DBSession):
        if not provisioning.acquire(blocking=False):
            raise APIError(409, "busy", "后台正在更新，请稍后重试。")
        try:
            return save_membership(session, payload)
        finally:
            provisioning.release()

    @router.post("/admin/inspect")
    def inspect(payload: provision.Target):
        return {"fingerprint": provision.inspect_host(payload)}

    @router.post("/admin/nodes")
    def enroll(payload: provision.Enrollment, session: DBSession):
        if not settings.acme_email:
            raise APIError(503, "no_acme", "请先在后端配置 ACME 联系邮箱并确认服务条款。")
        if not provisioning.acquire(blocking=False):
            raise APIError(409, "busy", "正在部署另一台主机。")
        try:
            node = reserve(session, payload)
            try:
                provision.deploy(payload, key_dir, node.id, settings.acme_email)
            except Exception as exc:
                node.status = "unhealthy"
                session.commit()
                if isinstance(exc, APIError):
                    raise
                raise APIError(
                    502, "deploy_error", "部署失败，请检查主机、证书签发及密钥权限。"
                ) from None
            node.endpoint = payload.domain or payload.address
            node.status = "ready"
            node.last_heartbeat_at = utcnow()
            session.commit()
            return {"id": node.id}
        finally:
            provisioning.release()

    @router.post("/admin/nodes/{node_id}/pause")
    def pause(node_id: str, payload: Pause, session: DBSession):
        node = session.get(GatewayNode, node_id)
        if not node or not node.endpoint or node.provider != "ikev2":
            raise APIError(404, "node_missing", "找不到该节点。")
        node.status = "draining" if payload.paused else "verifying"
        session.commit()
        if not payload.paused:
            coordinator.refresh(node_id)
        return {"ok": True}

    app.include_router(router)
    app.mount("/", StaticFiles(directory=WEB, html=True))
