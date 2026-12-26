"""Single control-plane instance. Use per-node locks for SSH and short DB reservations."""

from __future__ import annotations

import logging
import secrets
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from . import provision
from .accounts import current, open_connections, permitted, stamp
from .errors import APIError
from .models import Connection, GatewayNode, ManagedHost, Plan, Subscription, User
from .time_utils import utcnow

logger = logging.getLogger(__name__)


class Connect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    platform: Literal["android", "ios", "macos", "windows", "browser"]
    province: str = Field(pattern=r"^[A-Z]{2}$")


def candidates(platform=None):
    pool = (
        select(GatewayNode)
        .join(ManagedHost)
        .where(
            GatewayNode.provider == "ikev2",
            GatewayNode.status == "ready",
            GatewayNode.last_heartbeat_at >= utcnow() - timedelta(seconds=90),
            GatewayNode.current_peers < GatewayNode.capacity,
        )
    )
    # Windows requires a dNSName SAN. IP-only ACME certificates have an iPAddress SAN.
    return (
        pool.where(GatewayNode.endpoint != ManagedHost.address) if platform == "windows" else pool
    )


def finish(row, node, state):
    if row.closed_at is None:
        row.closed_at = utcnow()
        row.status = state
        node.current_peers = max(0, node.current_peers - 1)


def record(row, report):
    if not report:
        return
    # Only monotonic totals for this lease are trusted. Replaying an SSH response is harmless.
    for key in ("upload", "download"):
        value = report[key]
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError("invalid traffic counter")
        setattr(row, key, max(getattr(row, key), value))
    if report["seen"] and row.connected_at is None:
        row.connected_at = utcnow()
        if report.get("first_seen"):
            observed = datetime.fromtimestamp(report["first_seen"], UTC).replace(tzinfo=None)
            row.connected_at = max(row.requested_at, min(row.connected_at, observed))
        if row.status == "pending":
            row.status = "connected"


class Coordinator:
    def __init__(self, factory, key_dir):
        self.factory = factory
        self.key_dir = key_dir
        self.locks = defaultdict(threading.Lock)
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            while not self.stop.is_set():
                with self.factory() as db:
                    nodes = db.scalars(
                        select(GatewayNode.id).where(
                            GatewayNode.provider == "ikev2",
                            GatewayNode.endpoint != "",
                            GatewayNode.status.in_(("ready", "draining", "unhealthy", "verifying")),
                        )
                    ).all()
                list(pool.map(self.refresh, nodes))
                self.stop.wait(10)

    def exchange(self, db, node, data):
        host = db.get(ManagedHost, node.id)
        return provision.exchange(host, node.cloud_region, self.key_dir, data)

    def refresh(self, gateway_id):
        with self.locks[gateway_id], self.factory() as db:
            node = db.get(GatewayNode, gateway_id)
            now = utcnow()
            rows = db.scalars(open_connections().where(Connection.gateway_id == node.id)).all()
            allowed = []
            for row in rows:
                if (
                    row.status != "closing"
                    and row.ends_at > now
                    and (row.status != "pending" or row.requested_at > now - timedelta(minutes=3))
                    and db.get(Subscription, row.subscription_id).status == "active"
                    and db.get(User, row.user_id).status == "active"
                ):
                    allowed.append(row.identity)
            try:
                reports = self.exchange(db, node, {"allowed": allowed})
                if db.get_bind().dialect.name == "sqlite":
                    db.execute(text("BEGIN IMMEDIATE"))
                db.refresh(node, with_for_update=True)
                for row in rows:
                    db.refresh(row)
                    if row.closed_at:
                        continue
                    report = reports.get(row.identity)
                    record(row, report)
                    if not report or not report["authorized"]:
                        if row.status == "pending" and row.identity in allowed and not report:
                            continue  # the SSH grant may still be queued
                        finish(
                            row,
                            node,
                            "expired"
                            if row.ends_at <= now
                            else "closed"
                            if row.connected_at
                            else "failed",
                        )
                    elif row.status == "connected" and not report["active"]:
                        row.status = "closing"
                node.last_heartbeat_at = utcnow()
                if node.status not in ("draining", "terminated"):
                    node.status = "ready"
                db.commit()
                return True
            except Exception as exc:  # noqa: BLE001 - Isolate a failed node without leaking SSH data.
                # Never log command data, the exception text, or remote output.
                logger.warning(
                    "Gateway %s failed health check (%s)", gateway_id, type(exc).__name__
                )
                db.rollback()
                if node.status != "draining":
                    node.status = "unhealthy"
                db.commit()
                return False

    def connect(self, db, user, payload):
        # SQLite SELECT doesn't take a write lock. Reserve the slot before any network I/O.
        if db.get_bind().dialect.name == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))
        else:
            db.get(User, user.id, with_for_update=True)
        sub = current(db, user.id)
        if not sub:
            raise APIError(403, "inactive", "订阅未生效或已到期。")
        region = next(
            (r for r in permitted(db, sub) if r.province_code == "CN-" + payload.province), None
        )
        if not region:
            raise APIError(403, "forbidden_region", "当前套餐未开通此地区。")
        sessions = db.scalars(open_connections().where(Connection.user_id == user.id)).all()
        if any(c.device == payload.device for c in sessions):
            raise APIError(409, "device_busy", "此设备已有连接，请先断开或刷新。")
        if len(sessions) >= db.get(Plan, sub.plan_id).max_devices:
            raise APIError(409, "limit", "已达到套餐并发连接上限。")
        node = db.scalar(
            candidates(payload.platform)
            .where(GatewayNode.region_id == region.id)
            .order_by(
                GatewayNode.current_peers / GatewayNode.capacity,
                ManagedHost.selections / GatewayNode.capacity,
                ManagedHost.last_selected_at.asc().nulls_first(),
                GatewayNode.name,
            )
            .limit(1)
            .with_for_update()
        )
        if not node:
            if payload.platform == "windows" and db.scalar(
                candidates().where(
                    GatewayNode.region_id == region.id,
                    GatewayNode.endpoint == ManagedHost.address,
                ).limit(1)
            ):
                raise APIError(
                    503, "domain_required",
                    "当前空闲节点仅支持 IP 证书，Windows 需要带域名证书的节点。请稍后再试或选择其他地区。",
                )
            raise APIError(503, "no_capacity", "暂无健康且有空位的节点。")
        host = db.get(ManagedHost, node.id)
        node.current_peers += 1
        host.last_selected_at = utcnow()
        host.selections += 1
        row = Connection(
            device=payload.device,
            platform=payload.platform,
            user_id=user.id,
            subscription_id=sub.id,
            gateway_id=node.id,
            ends_at=min(sub.ends_at, utcnow() + timedelta(hours=24)),
        )
        db.add(row)
        db.commit()
        password = secrets.token_urlsafe(24)
        with self.locks[node.id]:
            db.refresh(row)
            db.refresh(node)
            if row.status != "pending" or node.status != "ready":
                finish(row, node, "failed")
                db.commit()
                raise APIError(409, "cancelled", "授权已变化，请刷新。")
            try:
                reports = self.exchange(
                    db,
                    node,
                    {
                        "grant": row.identity,
                        "secret": password,
                        "until": int(row.ends_at.replace(tzinfo=UTC).timestamp()),
                    },
                )
                if not reports[row.identity]["authorized"]:
                    raise ValueError("no lease")
            except Exception as exc:  # noqa: BLE001 - Any ambiguous delivery requires revocation.
                logger.warning("Gateway %s failed grant (%s)", node.id, type(exc).__name__)
                # Delivery can be ambiguous. Keep the slot until the agent confirms revocation.
                row.status = "closing"
                db.refresh(node)
                if node.status != "draining":
                    node.status = "unhealthy"
                db.commit()
                raise APIError(
                    502, "grant_failed", "节点未确认授权，已安排回收，请重试。"
                ) from None
            # Admin changes can commit while the SSH grant is in flight. Don't
            # release a working credential after the old subscription is cancelled.
            db.refresh(row)
            db.refresh(node)
            if row.status != "pending" or node.status != "ready" or row.ends_at <= utcnow():
                if row.closed_at is None:
                    row.status = "closing"
                    db.commit()
                raise APIError(409, "cancelled", "授权已变化，请刷新。")
            return {
                "id": row.id,
                "address": host.address,
                "server": node.endpoint,
                "province": node.cloud_region,
                "username": row.identity,
                "password": password,
                "ends_at": stamp(row.ends_at),
            }

    def close(self, db, user_id, connection_id):
        row = db.get(Connection, connection_id)
        if not row or row.user_id != user_id:
            raise APIError(404, "no_connection", "找不到连接。")
        if not row.closed_at:
            row.status = "closing"
            db.commit()
            self.refresh(row.gateway_id)
            db.refresh(row)
        return {"status": row.status}
