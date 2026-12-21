from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .errors import APIError
from .models import (
    Device,
    GatewayNode,
    LogicalRegion,
    PeerAssignment,
    PlanRegion,
    Subscription,
    SwitchOperation,
    User,
)
from .query_service import active_subscription_query
from .schemas import SwitchOperationOut, TunnelProfileOut
from .time_utils import utcnow


def _client_address(region: LogicalRegion, device: Device) -> str:
    region_octet = max(1, min(region.sort_order // 10, 254))
    device_octet = (int(device.id.replace("-", "")[:8], 16) % 250) + 2
    return f"10.77.{region_octet}.{device_octet}/32"


def _serialize_operation(session: Session, operation: SwitchOperation) -> SwitchOperationOut:
    region = session.get(LogicalRegion, operation.target_region_id)
    assignment = session.get(PeerAssignment, operation.candidate_assignment_id)
    gateway = session.get(GatewayNode, assignment.gateway_id) if assignment else None

    profile = None
    if (
        operation.status == "prepared"
        and region is not None
        and assignment is not None
        and gateway is not None
    ):
        profile = TunnelProfileOut(
            profile_id=assignment.id,
            config_version=assignment.config_version,
            region_code=region.code,
            gateway_id=gateway.id,
            endpoint=gateway.endpoint,
            server_public_key=gateway.server_public_key,
            client_address=assignment.client_address,
            dns_servers=["223.5.5.5", "119.29.29.29"],
            allowed_ips=["0.0.0.0/0", "::/0"],
        )
    return SwitchOperationOut(
        operation_id=operation.id,
        status=operation.status,
        device_id=operation.device_id,
        target_region_code=region.code if region else "unknown",
        profile=profile,
    )


def _serialize_writes(session: Session, user: User) -> None:
    if session.get_bind().dialect.name == "sqlite":
        session.execute(text("BEGIN IMMEDIATE"))
    else:
        session.get(User, user.id, with_for_update=True)


def _release(session: Session, assignment: PeerAssignment) -> None:
    gateway = session.get(GatewayNode, assignment.gateway_id, with_for_update=True)
    if gateway is not None:
        gateway.current_peers = max(0, gateway.current_peers - 1)
    assignment.state = "released"
    assignment.released_at = utcnow()


def _expire_candidates(session: Session) -> None:
    now = utcnow()
    expired = session.scalars(
        select(SwitchOperation)
        .where(
            SwitchOperation.status == "prepared",
            SwitchOperation.created_at < now - timedelta(minutes=5),
        )
        .with_for_update()
    ).all()
    for operation in expired:
        candidate = session.get(PeerAssignment, operation.candidate_assignment_id)
        if candidate and candidate.state == "ready":
            _release(session, candidate)
            session.flush()
        operation.status = "rolled_back"
        operation.completed_at = now
    session.flush()


def prepare_switch(
    session: Session,
    user: User,
    device_id: str,
    target_region_code: str,
    idempotency_key: str,
) -> SwitchOperationOut:
    _serialize_writes(session, user)
    _expire_candidates(session)
    existing = session.scalar(
        select(SwitchOperation).where(
            SwitchOperation.user_id == user.id,
            SwitchOperation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        target = session.get(LogicalRegion, existing.target_region_id)
        if existing.device_id != device_id or target is None or target.code != target_region_code:
            raise APIError(
                409,
                "idempotency_conflict",
                "This idempotency key was used for another request.",
            )
        session.commit()
        return _serialize_operation(session, existing)

    device = session.get(Device, device_id)
    if device is None or device.user_id != user.id:
        raise APIError(404, "device_not_found", "The device was not found.")

    region = session.scalar(select(LogicalRegion).where(LogicalRegion.code == target_region_code))
    if region is None or not region.is_enabled:
        raise APIError(404, "region_not_found", "The target region is unavailable.")

    subscription = session.scalar(
        active_subscription_query(user.id).order_by(Subscription.ends_at.desc())
    )
    if subscription is None:
        raise APIError(403, "subscription_required", "An active subscription is required.")
    allowed = session.get(PlanRegion, (subscription.plan_id, region.id))
    if allowed is None:
        raise APIError(
            403,
            "region_not_in_plan",
            "The active subscription does not include this region.",
        )

    pending = session.scalar(
        select(SwitchOperation).where(
            SwitchOperation.device_id == device.id, SwitchOperation.status == "prepared"
        )
    )
    if pending:
        raise APIError(409, "switch_pending", "Another switch is waiting for confirmation.")

    gateway = session.scalar(
        select(GatewayNode)
        .where(
            GatewayNode.region_id == region.id,
            GatewayNode.status == "ready",
            GatewayNode.provider == "mock",
            GatewayNode.current_peers < GatewayNode.capacity,
        )
        .order_by(GatewayNode.current_peers / GatewayNode.capacity, GatewayNode.name)
        .limit(1)
        .with_for_update()
    )
    if gateway is None:
        raise APIError(503, "region_capacity_unavailable", "No healthy gateway is available.")

    last_version = session.scalar(
        select(func.max(PeerAssignment.config_version)).where(PeerAssignment.device_id == device.id)
    )
    next_version = max(last_version or 0, device.config_version) + 1
    assignment = PeerAssignment(
        device_id=device.id,
        gateway_id=gateway.id,
        state="ready",
        config_version=next_version,
        client_address=_client_address(region, device),
    )
    session.add(assignment)
    session.flush()

    operation = SwitchOperation(
        user_id=user.id,
        device_id=device.id,
        target_region_id=region.id,
        previous_assignment_id=device.active_assignment_id,
        candidate_assignment_id=assignment.id,
        idempotency_key=idempotency_key,
        status="prepared",
    )
    gateway.current_peers += 1
    session.add(operation)
    session.commit()
    return _serialize_operation(session, operation)


def confirm_switch(
    session: Session, user: User, operation_id: str, success: bool
) -> SwitchOperationOut:
    _serialize_writes(session, user)
    _expire_candidates(session)
    operation = session.get(SwitchOperation, operation_id)
    if operation is None or operation.user_id != user.id:
        raise APIError(404, "switch_operation_not_found", "The switch operation was not found.")
    if operation.status != "prepared":
        session.commit()
        return _serialize_operation(session, operation)

    device = session.get(Device, operation.device_id)
    candidate = session.get(PeerAssignment, operation.candidate_assignment_id)
    if device is None or candidate is None:
        raise APIError(409, "switch_state_invalid", "The switch operation is incomplete.")

    now = utcnow()
    if success:
        previous = (
            session.get(PeerAssignment, operation.previous_assignment_id)
            if operation.previous_assignment_id
            else None
        )
        if previous is not None and previous.state == "active":
            _release(session, previous)

        candidate.state = "active"
        candidate.activated_at = now
        device.active_assignment_id = candidate.id
        device.config_version = candidate.config_version
        device.last_seen_at = now
        operation.status = "committed"
    else:
        _release(session, candidate)
        operation.status = "rolled_back"

    operation.completed_at = now
    session.commit()
    return _serialize_operation(session, operation)
