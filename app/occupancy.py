"""Real-time workstation occupancy derived from effective leases.

No occupancy column exists on space_unit. Every list/detail response runs one
aggregate query over space_unit_lease, so a lease that starts, ends or is
soft-deleted is reflected immediately. A lease is effective when it is not
soft-deleted, status is active and its period covers the service date.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.sql.selectable import Subquery

from app.models import SpaceUnitLease


def today_utc() -> date:
    """Service date in UTC, so a request cannot flip day by server locale."""
    return datetime.now(timezone.utc).date()


def effective_lease_clause(day: date):
    """SQL predicate selecting leases that are effective on *day*."""
    return and_(
        SpaceUnitLease.deleted_at.is_(None),
        SpaceUnitLease.status == "active",
        SpaceUnitLease.starts_on <= day,
        SpaceUnitLease.ends_on >= day,
    )


def occupied_units_subquery(day: date) -> Subquery:
    """unit_id -> sum(seats) over effective leases."""
    return (
        select(
            SpaceUnitLease.unit_id.label("unit_id"),
            func.coalesce(func.sum(SpaceUnitLease.seats), 0).label("occupied"),
        )
        .where(effective_lease_clause(day))
        .group_by(SpaceUnitLease.unit_id)
        .subquery("occupancy")
    )


def split_counts(capacity: int, occupied: int) -> tuple[int, int, bool]:
    """Return (occupied, vacant, overbooked); vacant never goes negative."""
    vacant = max(0, capacity - occupied)
    return occupied, vacant, occupied > capacity
