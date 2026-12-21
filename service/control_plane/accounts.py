from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import func, select

from .errors import APIError
from .locations import PROVINCES
from .models import (
    Connection,
    GatewayNode,
    LogicalRegion,
    ManagedHost,
    Plan,
    PlanRegion,
    Subscription,
    SubscriptionCharge,
    User,
    new_id,
)
from .query_service import active_subscription_query
from .security import hash_password
from .time_utils import utcnow


class Membership(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=240)
    password: SecretStr | None = Field(None, min_length=10, max_length=128)
    plan: str = Field(min_length=1, max_length=64)
    provinces: list[str] = Field(min_length=1, max_length=34)
    ends_at: datetime
    amount_fen: int = Field(ge=0, le=100000000)
    paid: bool
    max_devices: int = Field(default=3, ge=1, le=20)


def stamp(dt):
    return dt.replace(tzinfo=UTC).isoformat() if dt else None


def ensure_region(db, province):
    name, code = PROVINCES[province]
    region = db.scalar(select(LogicalRegion).where(LogicalRegion.code == code))
    if not region:
        region = LogicalRegion(code=code, name=name, province_code="CN-" + province)
        db.add(region)
        db.flush()
    return region


def save_membership(db, payload):
    now = utcnow()
    if not payload.ends_at.tzinfo or payload.ends_at <= now.replace(tzinfo=UTC):
        raise APIError(422, "invalid_date", "到期时间须包含时区且晚于当前时间。")
    if set(payload.provinces) - PROVINCES.keys() or (payload.amount_fen and not payload.paid):
        raise APIError(422, "invalid_order", "请检查地区，收费套餐须先确认收款。")
    email = payload.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        if not payload.password:
            raise APIError(422, "password_required", "新用户需要设置至少 10 位的初始密码。")
        user = User(email=email, password_hash=hash_password(payload.password.get_secret_value()))
        db.add(user)
    elif payload.password:
        raise APIError(409, "existing_user", "已有账号更新套餐请留空密码。")
    else:
        for previous in db.scalars(
            select(Subscription).where(
                Subscription.user_id == user.id, Subscription.status == "active"
            )
        ):
            previous.status = "cancelled" if previous.ends_at > now else "expired"
        for conn in db.scalars(open_connections().where(Connection.user_id == user.id)):
            conn.status = "closing"
    # A plan version is immutable. Changing one customer's regions never changes another's.
    plan = Plan(code=new_id(), name=payload.plan, max_devices=payload.max_devices)
    db.add(plan)
    db.flush()
    for code in sorted(set(payload.provinces)):
        db.add(PlanRegion(plan_id=plan.id, region_id=ensure_region(db, code).id))
    sub = Subscription(
        user_id=user.id,
        plan_id=plan.id,
        starts_at=now,
        ends_at=payload.ends_at.astimezone(UTC).replace(tzinfo=None),
    )
    db.add(sub)
    db.flush()
    db.add(
        SubscriptionCharge(subscription_id=sub.id, amount_fen=payload.amount_fen, paid=payload.paid)
    )
    db.commit()
    return {"id": user.id, "subscription_id": sub.id}


def current(db, user_id):
    return db.scalar(
        active_subscription_query(user_id)
        .join(Plan)
        .where(Plan.is_active.is_(True))
        .order_by(Subscription.starts_at.desc())
    )


def permitted(db, sub):
    if sub is None:
        return []
    return db.scalars(
        select(LogicalRegion)
        .join(PlanRegion)
        .where(PlanRegion.plan_id == sub.plan_id, LogicalRegion.is_enabled.is_(True))
        .order_by(LogicalRegion.code)
    ).all()


def open_connections():
    return select(Connection).where(Connection.closed_at.is_(None))


def observed_status(conn, node):
    if conn.status != "connected":
        return conn.status
    now = utcnow()
    if conn.ends_at <= now:
        return "closing"
    if (
        node.status not in ("ready", "draining")
        or not node.last_heartbeat_at
        or node.last_heartbeat_at < now - timedelta(seconds=90)
    ):
        return "unconfirmed"
    return conn.status


def history(db, user_id=None, limit=100):
    stmt = (
        select(Connection, GatewayNode, User.email, ManagedHost.address)
        .join(GatewayNode, Connection.gateway_id == GatewayNode.id)
        .join(User, User.id == Connection.user_id)
        .join(ManagedHost, ManagedHost.gateway_id == GatewayNode.id)
    )
    if user_id:
        stmt = stmt.where(Connection.user_id == user_id)
    return [
        {
            "id": c.id,
            "device": c.device,
            "platform": c.platform,
            "email": email,
            "node": node.name,
            "province": node.cloud_region,
            "address": address,
            "status": observed_status(c, node),
            "requested_at": stamp(c.requested_at),
            "connected_at": stamp(c.connected_at),
            "closed_at": stamp(c.closed_at),
            "ends_at": stamp(c.ends_at),
            "upload": c.upload,
            "download": c.download,
        }
        for c, node, email, address in db.execute(
            stmt.order_by(Connection.closed_at.is_not(None), Connection.requested_at.desc()).limit(
                limit
            )
        )
    ]


def membership(db, user, available):
    sub = current(db, user.id)
    latest = sub or db.scalar(
        select(Subscription)
        .where(Subscription.user_id == user.id)
        .order_by(Subscription.starts_at.desc())
    )
    charge = db.get(SubscriptionCharge, latest.id) if latest else None
    up, down = db.execute(
        select(func.sum(Connection.upload), func.sum(Connection.download)).where(
            Connection.user_id == user.id
        )
    ).one()
    return {
        "email": user.email,
        "active": bool(sub and user.status == "active"),
        "plan": db.get(Plan, latest.plan_id).name if latest else None,
        "max_devices": db.get(Plan, latest.plan_id).max_devices if latest else 0,
        "starts_at": stamp(latest.starts_at) if latest else None,
        "ends_at": stamp(latest.ends_at) if latest else None,
        "paid": charge.paid if charge else False,
        "amount_fen": charge.amount_fen if charge else 0,
        "upload": up or 0,
        "download": down or 0,
        "regions": [
            {
                "name": r.name,
                "province": r.province_code[3:],
                "available": bool(sub and r.id in available),
            }
            for r in permitted(db, latest)
        ],
    }
