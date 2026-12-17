from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .auth import DBSession, bearer_scheme
from .database import begin_write
from .errors import APIError
from .models import (Device, GatewayCredential, GatewayNode, LogicalRegion,
                     PeerAssignment, Plan, PlanRegion, Subscription, SwitchOperation, User)
from .security import hash_access_token, valid_public_key
from .time_utils import utcnow

LEASE_SECONDS = 30
PENDING_SECONDS = 120


def entitled(session, device, region_id):
    user = session.get(User, device.user_id)
    region = session.get(LogicalRegion, region_id)
    if not user or user.status != "active" or not region or not region.is_enabled:
        return None
    now = utcnow()
    return session.scalar(select(Subscription).join(Plan).join(
        PlanRegion, PlanRegion.plan_id == Plan.id
    ).where(
        Subscription.user_id == device.user_id, Subscription.status == "active",
        Subscription.starts_at <= now, Subscription.ends_at > now,
        Plan.is_active.is_(True), PlanRegion.region_id == region_id,
    ).order_by(Subscription.ends_at.desc()))


def release(session, assignment):
    if assignment.state == "released":
        return
    assignment.state = "released"
    assignment.released_at = utcnow()
    gateway = session.get(GatewayNode, assignment.gateway_id)
    gateway.current_peers = max(0, gateway.current_peers - 1)
    device = session.get(Device, assignment.device_id)
    if device.active_assignment_id == assignment.id:
        device.active_assignment_id = None
    for operation in session.scalars(select(SwitchOperation).where(
        SwitchOperation.candidate_assignment_id == assignment.id,
        SwitchOperation.status == "prepared",
    )).all():
        operation.status = "rolled_back"
        operation.completed_at = utcnow()


def release_device(session, device):
    for assignment in session.scalars(select(PeerAssignment).where(
        PeerAssignment.device_id == device.id, PeerAssignment.state != "released"
    )).all():
        release(session, assignment)
    device.active_assignment_id = None


def gateway_identity_in_use(session, endpoint, public_key):
    return session.scalar(select(GatewayNode.id).where(
        GatewayNode.status != "terminated",
        (GatewayNode.endpoint == endpoint) | (GatewayNode.server_public_key == public_key),
    )) is not None


def accepting_gateways():
    return (
        GatewayNode.status == "ready",
        GatewayNode.current_peers < GatewayNode.capacity,
        (GatewayNode.provider == "mock") |
        (GatewayNode.last_heartbeat_at > utcnow() - timedelta(seconds=LEASE_SECONDS)),
    )


def sweep(session, *, gateway_id=None, device_id=None, user_id=None):
    """Check only the affected scope while holding the SQLite writer lock."""
    now = utcnow()
    session.flush()
    expiry = (select(func.max(Subscription.ends_at)).join(Plan).join(PlanRegion)
              .where(Subscription.user_id == Device.user_id, Subscription.status == "active",
                     Subscription.starts_at <= now, Subscription.ends_at > now,
                     Plan.is_active.is_(True), PlanRegion.region_id == GatewayNode.region_id)
              .correlate(Device, GatewayNode).scalar_subquery())
    query = (select(PeerAssignment, GatewayNode, Device, LogicalRegion.is_enabled, User.status, expiry)
             .join(GatewayNode, PeerAssignment.gateway_id == GatewayNode.id)
             .join(Device, PeerAssignment.device_id == Device.id)
             .join(User, Device.user_id == User.id)
             .join(LogicalRegion, GatewayNode.region_id == LogicalRegion.id)
             .where(PeerAssignment.state != "released"))
    if gateway_id is not None:
        query = query.where(GatewayNode.id == gateway_id)
    if device_id is not None:
        query = query.where(Device.id == device_id)
    if user_id is not None:
        query = query.where(User.id == user_id)
    live = []
    for assignment, gateway, device, enabled, status, ends_at in session.execute(query).all():
        pending = assignment.state in ("pending", "ready")
        stale = (gateway.provider != "mock" and
                 gateway.last_heartbeat_at <= now - timedelta(seconds=LEASE_SECONDS))
        if pending and ends_at:
            ends_at = min(ends_at, assignment.created_at + timedelta(seconds=PENDING_SECONDS))
        if (gateway.status == "terminated" or not enabled or status != "active"
                or not ends_at or ends_at <= now or (pending and stale)):
            release(session, assignment)
        else:
            live.append((assignment, device, ends_at))
    session.flush()
    return live


def change_gateway_status(session, gateway, action):
    if gateway.status == "terminated":
        raise ValueError("Retired nodes must be enrolled again with a new identity.")
    if action == "online":
        if gateway.status not in ("verifying", "draining", "ready") or (
            gateway.provider != "mock" and gateway.last_heartbeat_at <= utcnow() - timedelta(seconds=LEASE_SECONDS)
        ):
            raise ValueError("Wait for a fresh heartbeat and verify the gateway first.")
        gateway.status = "ready"
    elif action == "drain":
        if gateway.status not in ("ready", "draining"):
            raise ValueError("Only an online gateway can be drained.")
        gateway.status = "draining"
    elif action == "retire":
        gateway.status = "terminated"
        sweep(session, gateway_id=gateway.id)
    else:
        raise ValueError("Unknown gateway action.")


class SyncIn(BaseModel):
    public_key: str = Field(max_length=64)
    applied_assignment_ids: list[str] = Field(default_factory=list, max_length=65534)


class PeerOut(BaseModel):
    assignment_id: str
    public_key: str
    address: str
    lease_seconds: int


class SyncOut(BaseModel):
    gateway_id: str
    region_code: str
    peers: list[PeerOut]


router = APIRouter(prefix="/v1/gateway", tags=["gateway-agent"])


@router.post("/sync", response_model=SyncOut)
def sync(payload: SyncIn, session: DBSession, credentials=Depends(bearer_scheme)):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise APIError(401, "gateway_auth_required", "Gateway credential required.")
    credential = session.scalar(select(GatewayCredential).where(
        GatewayCredential.token_hash == hash_access_token(credentials.credentials)
    ))
    if credential is None:
        raise APIError(401, "invalid_gateway_token", "Invalid gateway credential.")
    begin_write(session)
    gateway = session.get(GatewayNode, credential.gateway_id)
    if gateway.status == "terminated":
        raise APIError(403, "gateway_disabled", "Gateway disabled.")
    if not valid_public_key(payload.public_key) or payload.public_key != gateway.server_public_key:
        raise APIError(409, "gateway_key_mismatch", "Gateway key does not match enrollment.")
    live = sweep(session, gateway_id=gateway.id)
    gateway.last_heartbeat_at = utcnow()
    if gateway.status in ("provisioning", "unhealthy"):
        gateway.status = "verifying"
    region = session.get(LogicalRegion, gateway.region_id)
    peers = []
    applied = set(payload.applied_assignment_ids)
    # Older centers could reserve the same peer twice. Keep its active assignment.
    active = {a.device_id for a, _, _ in live if a.state == "active"}
    for assignment, device, ends_at in live:
        if assignment.state in ("pending", "ready"):
            if device.id in active:
                release(session, assignment)
                continue
            assignment.state = "ready" if assignment.id in applied else "pending"
        if assignment.state not in ("pending", "ready", "active"):
            continue
        ttl = min(LEASE_SECONDS, int((ends_at - utcnow()).total_seconds()))
        if ttl > 0:
            peers.append(PeerOut(assignment_id=assignment.id,
                public_key=device.tunnel_public_key, address=assignment.client_address,
                lease_seconds=ttl))
    session.commit()
    return SyncOut(gateway_id=gateway.id, region_code=region.code, peers=peers)
