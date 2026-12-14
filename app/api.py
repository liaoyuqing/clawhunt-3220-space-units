"""HTTP layer: /api/space/units endpoints (list, detail, create, patch, deactivate, delete)."""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import service
from app.db import get_db
from app.iam import Actor, require_reader, require_writer
from app.schemas import UnitCreate, UnitOut, UnitPage, UnitStatus, UnitType, UnitUpdate

router = APIRouter(prefix="/api/space/units", tags=["space-units"])


@router.get("", response_model=UnitPage, summary="List space units (filter + paginate)")
def list_space_units(
    floor: Optional[int] = Query(default=None, ge=-5, le=200, description="楼层筛选"),
    unit_type: Optional[UnitType] = Query(default=None, description="类型筛选"),
    status: Optional[UnitStatus] = Query(default=None, description="状态筛选"),
    page: int = Query(default=1, ge=1, description="页码，从 1 开始"),
    page_size: int = Query(default=20, ge=1, le=100, description="每页条数，最大 100"),
    actor: Actor = Depends(require_reader),
    db: Session = Depends(get_db),
) -> UnitPage:
    """GET /api/space/units — filtered, paginated, with real-time occupancy."""
    rows, total = service.list_units(
        db,
        actor,
        floor_no=floor,
        unit_type=unit_type.value if unit_type else None,
        status=status.value if status else None,
        page=page,
        page_size=page_size,
    )
    items = [UnitOut.from_unit(unit, occupied) for unit, occupied in rows]
    return UnitPage.build(items=items, page=page, page_size=page_size, total=total)


@router.post("", response_model=UnitOut, status_code=201, summary="Create a space unit")
def create_space_unit(
    payload: UnitCreate,
    actor: Actor = Depends(require_writer),
    db: Session = Depends(get_db),
) -> UnitOut:
    """POST /api/space/units — 201; 403 for read-only roles."""
    unit, occupied = service.create_unit(db, actor, payload)
    return UnitOut.from_unit(unit, occupied)


@router.get("/{unit_id}", response_model=UnitOut, summary="Get one space unit")
def get_space_unit(
    unit_id: uuid.UUID,
    actor: Actor = Depends(require_reader),
    db: Session = Depends(get_db),
) -> UnitOut:
    unit = service.get_unit_or_404(db, actor, unit_id)
    return UnitOut.from_unit(unit, service.occupied_count(db, unit.id))


@router.patch("/{unit_id}", response_model=UnitOut, summary="Update a space unit")
def update_space_unit(
    unit_id: uuid.UUID,
    payload: UnitUpdate,
    actor: Actor = Depends(require_writer),
    db: Session = Depends(get_db),
) -> UnitOut:
    """PATCH /api/space/units/{unit_id} — partial update, AC1 applies to status=inactive."""
    unit, occupied = service.update_unit(db, actor, unit_id, payload)
    return UnitOut.from_unit(unit, occupied)


@router.post("/{unit_id}/deactivate", response_model=UnitOut, summary="Deactivate a space unit")
def deactivate_space_unit(
    unit_id: uuid.UUID,
    actor: Actor = Depends(require_writer),
    db: Session = Depends(get_db),
) -> UnitOut:
    """Deactivate a unit. AC1: an effective lease returns 409."""
    unit, occupied = service.deactivate_unit(db, actor, unit_id)
    return UnitOut.from_unit(unit, occupied)


@router.delete("/{unit_id}", response_model=UnitOut, summary="Soft delete a space unit")
def delete_space_unit(
    unit_id: uuid.UUID,
    actor: Actor = Depends(require_writer),
    db: Session = Depends(get_db),
) -> UnitOut:
    """Soft delete (deleted_at). AC1: an effective lease returns 409."""
    unit, occupied = service.soft_delete_unit(db, actor, unit_id)
    return UnitOut.from_unit(unit, occupied)
