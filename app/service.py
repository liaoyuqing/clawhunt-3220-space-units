"""Business rules for space units: filtering, CRUD, deactivation and leases."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import occupancy
from app.errors import ApiError
from app.iam import Actor
from app.models import SpaceUnit, SpaceUnitLease
from app.schemas import UnitCreate, UnitUpdate


def _visible_clauses(actor: Actor) -> list:
    """Tenant isolation plus optional site data scope from S2-IAM."""
    clauses = [SpaceUnit.org_id == actor.org_id, SpaceUnit.deleted_at.is_(None)]
    if actor.site_ids:
        clauses.append(SpaceUnit.site_id.in_(list(actor.site_ids)))
    return clauses


def get_unit_or_404(db: Session, actor: Actor, unit_id: uuid.UUID) -> SpaceUnit:
    """Fetch one live unit inside the actor tenant and site scope."""
    stmt = select(SpaceUnit).where(SpaceUnit.id == unit_id, *_visible_clauses(actor))
    unit = db.scalars(stmt).first()
    if unit is None:
        raise ApiError(404, "unit_not_found", "space unit not found")
    return unit


def occupied_count(db: Session, unit_id: uuid.UUID, day: Optional[object] = None) -> int:
    """Occupied workstations of one unit, computed from effective leases."""
    day = day or occupancy.today_utc()
    total = db.scalar(
        select(func.coalesce(func.sum(SpaceUnitLease.seats), 0)).where(
            SpaceUnitLease.unit_id == unit_id,
            occupancy.effective_lease_clause(day),
        )
    )
    return int(total or 0)


def effective_lease_stats(db: Session, unit: SpaceUnit):
    """(lease count, seats) of the leases blocking a deactivation."""
    day = occupancy.today_utc()
    row = db.execute(
        select(
            func.count(SpaceUnitLease.id),
            func.coalesce(func.sum(SpaceUnitLease.seats), 0),
        ).where(
            SpaceUnitLease.unit_id == unit.id,
            SpaceUnitLease.org_id == unit.org_id,
            occupancy.effective_lease_clause(day),
        )
    ).one()
    return int(row[0]), int(row[1] or 0)


def ensure_no_effective_lease(db: Session, unit: SpaceUnit) -> None:
    """AC1: a unit with an effective lease cannot be deactivated or deleted."""
    lease_count, seats = effective_lease_stats(db, unit)
    if lease_count:
        raise ApiError(
            409,
            "unit_has_active_lease",
            "space unit has an effective lease and cannot be deactivated",
            details={
                "unit_id": str(unit.id),
                "effective_leases": lease_count,
                "occupied_workstations": seats,
            },
        )


def list_units(
    db: Session,
    actor: Actor,
    *,
    floor_no: Optional[int] = None,
    unit_type: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
):
    """Return (rows of (unit, occupied), total) for one page."""
    day = occupancy.today_utc()
    occ = occupancy.occupied_units_subquery(day)

    clauses = _visible_clauses(actor)
    if floor_no is not None:
        clauses.append(SpaceUnit.floor_no == floor_no)
    if unit_type is not None:
        clauses.append(SpaceUnit.unit_type == unit_type)
    if status is not None:
        clauses.append(SpaceUnit.status == status)

    total = db.scalar(select(func.count()).select_from(SpaceUnit).where(*clauses)) or 0

    stmt = (
        select(SpaceUnit, occ.c.occupied)
        .outerjoin(occ, occ.c.unit_id == SpaceUnit.id)
        .where(*clauses)
        .order_by(SpaceUnit.floor_no, SpaceUnit.unit_no, SpaceUnit.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = [(row[0], int(row[1] or 0)) for row in db.execute(stmt).all()]
    return rows, int(total)


def _assert_unit_no_free(db: Session, actor: Actor, site_id, unit_no: str, exclude_id=None) -> None:
    stmt = select(SpaceUnit.id).where(
        SpaceUnit.org_id == actor.org_id,
        SpaceUnit.site_id == site_id,
        SpaceUnit.unit_no == unit_no,
        SpaceUnit.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(SpaceUnit.id != exclude_id)
    if db.scalars(stmt).first() is not None:
        raise ApiError(
            409,
            "unit_no_conflict",
            "unit_no already exists for this site",
            details={"unit_no": unit_no},
        )


def create_unit(db: Session, actor: Actor, payload: UnitCreate) -> tuple[SpaceUnit, int]:
    """POST: create an active unit inside the actor tenant."""
    if actor.site_ids and payload.site_id not in actor.site_ids:
        raise ApiError(403, "site_out_of_scope", "site is outside the actor site scope")
    _assert_unit_no_free(db, actor, payload.site_id, payload.unit_no)

    unit = SpaceUnit(
        org_id=actor.org_id,
        site_id=payload.site_id,
        unit_no=payload.unit_no,
        floor_no=payload.floor_no,
        unit_type=payload.unit_type.value,
        status="active",
        capacity_workstations=payload.capacity_workstations,
        area_sqm=payload.area_sqm,
        notes=payload.notes,
        created_by=actor.subject_id,
    )
    db.add(unit)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "unit_no_conflict", "unit_no already exists for this site")
    db.refresh(unit)
    return unit, 0


def update_unit(
    db: Session, actor: Actor, unit_id: uuid.UUID, payload: UnitUpdate
) -> tuple[SpaceUnit, int]:
    """PATCH: partial update; status change is deactivation and obeys AC1."""
    unit = get_unit_or_404(db, actor, unit_id)
    data = payload.model_dump(exclude_unset=True)

    if "unit_no" in data and data["unit_no"] != unit.unit_no:
        _assert_unit_no_free(db, actor, unit.site_id, data["unit_no"], exclude_id=unit.id)

    occupied = occupied_count(db, unit.id)
    if "capacity_workstations" in data and data["capacity_workstations"] < occupied:
        raise ApiError(
            409,
            "capacity_below_occupied",
            "capacity cannot drop below the occupied workstation count",
            details={"occupied_workstations": occupied},
        )

    if data.get("status") == "inactive" and unit.status != "inactive":
        ensure_no_effective_lease(db, unit)

    for field, value in data.items():
        if isinstance(value, Enum):
            value = value.value
        setattr(unit, field, value)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "unit_no_conflict", "unit_no already exists for this site")
    db.refresh(unit)
    return unit, occupied_count(db, unit.id)


def deactivate_unit(db: Session, actor: Actor, unit_id: uuid.UUID) -> tuple[SpaceUnit, int]:
    """POST /{id}/deactivate: AC1 rule enforced before the status flips."""
    unit = get_unit_or_404(db, actor, unit_id)
    if unit.status == "inactive":
        raise ApiError(
            409,
            "unit_already_inactive",
            "space unit is already inactive",
            details={"unit_id": str(unit.id)},
        )
    ensure_no_effective_lease(db, unit)
    unit.status = "inactive"
    db.commit()
    db.refresh(unit)
    return unit, occupied_count(db, unit.id)


def soft_delete_unit(db: Session, actor: Actor, unit_id: uuid.UUID) -> tuple[SpaceUnit, int]:
    """DELETE: soft delete; a unit with an effective lease returns 409."""
    unit = get_unit_or_404(db, actor, unit_id)
    ensure_no_effective_lease(db, unit)
    unit.deleted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(unit)
    return unit, occupied_count(db, unit.id)
