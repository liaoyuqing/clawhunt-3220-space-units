"""SQLAlchemy 2.0 models for space units (空间单元) and their leases (租约).

Every business table carries the shared audit columns required by the
platform convention: id (UUID), org_id, site_id, created_at, created_by,
updated_at, deleted_at (soft delete). Nothing is physically deleted.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

UNIT_TYPES = ("office", "meeting", "open_desk", "studio")
UNIT_STATUSES = ("active", "inactive")
LEASE_STATUSES = ("active", "ended")


class AuditMixin:
    """Columns every business row must carry (platform convention)."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )


class SpaceUnit(AuditMixin, Base):
    """A leasable space unit: an office, meeting room, open desk area or studio."""

    __tablename__ = "space_unit"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)

    unit_no: Mapped[str] = mapped_column(String(32), nullable=False)
    floor_no: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active"
    )
    capacity_workstations: Mapped[int] = mapped_column(Integer, nullable=False)
    area_sqm: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "unit_type IN ('office','meeting','open_desk','studio')",
            name="unit_type_enum",
        ),
        CheckConstraint(
            "status IN ('active','inactive')",
            name="status_enum",
        ),
        CheckConstraint(
            "capacity_workstations >= 0", name="capacity_non_negative"
        ),
        # Only live rows are unique: a soft-deleted unit frees its number.
        Index(
            "uq_space_unit_live_no",
            "org_id",
            "site_id",
            "unit_no",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    def __repr__(self) -> str:
        return "<SpaceUnit {} {}>".format(self.unit_no, self.status)


class SpaceUnitLease(AuditMixin, Base):
    """A lease held on one space unit.

    A lease is *effective* (有效租约) when it is not soft-deleted, its status
    is active and its period covers the day the request is served. The
    occupied-workstation count is derived from effective leases in real time,
    so no occupancy column is stored or cached.
    """

    __tablename__ = "space_unit_lease"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    unit_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)

    lease_no: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active"
    )
    seats: Mapped[int] = mapped_column(Integer, nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('active','ended')",
            name="status_enum",
        ),
        CheckConstraint("seats >= 0", name="seats_non_negative"),
        CheckConstraint(
            "ends_on >= starts_on", name="period_ordered"
        ),
    )

    def __repr__(self) -> str:
        return "<SpaceUnitLease {} {}>".format(self.lease_no, self.status)
