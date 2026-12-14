"""Pydantic v2 request/response models for the space-unit API."""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models import SpaceUnit

UNIT_NO_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{1,31}$"


class UnitType(str, Enum):
    """空间单元类型。"""

    office = "office"
    meeting = "meeting"
    open_desk = "open_desk"
    studio = "studio"


class UnitStatus(str, Enum):
    """空间单元状态：在用 / 停用。"""

    active = "active"
    inactive = "inactive"


class UnitCreate(BaseModel):
    """POST /api/space/units body."""

    model_config = ConfigDict(extra="forbid")

    site_id: uuid.UUID
    unit_no: str = Field(min_length=2, max_length=32, pattern=UNIT_NO_PATTERN)
    floor_no: int = Field(ge=-5, le=200)
    unit_type: UnitType
    capacity_workstations: int = Field(ge=0, le=10000)
    area_sqm: Optional[int] = Field(default=None, ge=0, le=1000000)
    notes: Optional[str] = Field(default=None, max_length=200)


class UnitUpdate(BaseModel):
    """PATCH /api/space/units/{unit_id} body: every field is optional."""

    model_config = ConfigDict(extra="forbid")

    unit_no: Optional[str] = Field(
        default=None, min_length=2, max_length=32, pattern=UNIT_NO_PATTERN
    )
    floor_no: Optional[int] = Field(default=None, ge=-5, le=200)
    unit_type: Optional[UnitType] = None
    status: Optional[UnitStatus] = None
    capacity_workstations: Optional[int] = Field(default=None, ge=0, le=10000)
    area_sqm: Optional[int] = Field(default=None, ge=0, le=1000000)
    notes: Optional[str] = Field(default=None, max_length=200)


class UnitOut(BaseModel):
    """A space unit plus its real-time workstation occupancy."""

    id: uuid.UUID
    org_id: uuid.UUID
    site_id: uuid.UUID
    unit_no: str
    floor_no: int
    unit_type: str
    status: str
    capacity_workstations: int
    occupied_workstations: int
    vacant_workstations: int
    overbooked: bool
    area_sqm: Optional[int]
    notes: Optional[str]
    created_at: datetime
    created_by: str
    updated_at: datetime
    deleted_at: Optional[datetime]

    @classmethod
    def from_unit(cls, unit: SpaceUnit, occupied: int) -> "UnitOut":
        vacant = max(0, unit.capacity_workstations - occupied)
        return cls(
            id=unit.id,
            org_id=unit.org_id,
            site_id=unit.site_id,
            unit_no=unit.unit_no,
            floor_no=unit.floor_no,
            unit_type=unit.unit_type,
            status=unit.status,
            capacity_workstations=unit.capacity_workstations,
            occupied_workstations=occupied,
            vacant_workstations=vacant,
            overbooked=occupied > unit.capacity_workstations,
            area_sqm=unit.area_sqm,
            notes=unit.notes,
            created_at=unit.created_at,
            created_by=unit.created_by,
            updated_at=unit.updated_at,
            deleted_at=unit.deleted_at,
        )


class UnitPage(BaseModel):
    """One page of space units."""

    items: list[UnitOut]
    page: int
    page_size: int
    total: int
    total_pages: int

    @classmethod
    def build(cls, items: list[UnitOut], page: int, page_size: int, total: int) -> "UnitPage":
        total_pages = (total + page_size - 1) // page_size if page_size else 0
        return cls(
            items=items,
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        )
