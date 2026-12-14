"""Shared pytest fixtures: engine, isolated session, API client, demo data.

Default run uses a throwaway in-memory SQLite database so the suite needs no
external service. Set TEST_DATABASE_URL to run the very same suite against
PostgreSQL 16; tables are created and dropped by the fixtures.
"""
from __future__ import annotations

import os
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import create_app
from app.models import SpaceUnit, SpaceUnitLease

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()

ORG_ID = uuid.UUID("0f1e2d3c-4b5a-6978-8695-a4b3c2d1e0f1")
OTHER_ORG_ID = uuid.UUID("3c4d5e6f-7081-92a3-b4c5-d6e7f8011223")
SITE_ID = uuid.UUID("1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f801")
SITE_ID_2 = uuid.UUID("2b3c4d5e-6f70-8192-a3b4-c5d6e7f80112")

#: Fictional tenant names only; no real person or company is referenced.
TENANT_NAMES = ("星河设计工作室", "云杉咨询", "澄海智造")

HEADERS = {
    "ops": {
        "X-Actor-Id": "emp-ops-01",
        "X-Actor-Org-Id": str(ORG_ID),
        "X-Actor-Roles": "ops_supervisor",
    },
    "leasing": {
        "X-Actor-Id": "emp-leasing-01",
        "X-Actor-Org-Id": str(ORG_ID),
        "X-Actor-Roles": "leasing_lead",
    },
    "employee": {
        "X-Actor-Id": "emp-staff-77",
        "X-Actor-Org-Id": str(ORG_ID),
        "X-Actor-Roles": "employee",
    },
    "member": {
        "X-Actor-Id": "member-9001",
        "X-Actor-Org-Id": str(ORG_ID),
        "X-Actor-Roles": "member",
    },
    "ops_site2": {
        "X-Actor-Id": "emp-ops-02",
        "X-Actor-Org-Id": str(ORG_ID),
        "X-Actor-Roles": "ops_supervisor",
        "X-Actor-Site-Ids": str(SITE_ID_2),
    },
}


def auth(kind: str) -> dict[str, str]:
    """Headers for one demo actor."""
    return dict(HEADERS[kind])


@pytest.fixture(scope="session")
def engine():
    """Engine for the whole session; schema created once and dropped at the end."""
    if TEST_DATABASE_URL:
        eng = create_engine(TEST_DATABASE_URL, future=True)
    else:
        eng = create_engine(
            "sqlite+pysqlite:///:memory:",
            future=True,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture()
def db(engine):
    """One session per test; every table is emptied afterwards."""
    session = Session(bind=engine, expire_on_commit=False)
    try:
        yield session
    finally:
        session.rollback()
        session.execute(delete(SpaceUnitLease))
        session.execute(delete(SpaceUnit))
        session.commit()
        session.close()


@pytest.fixture()
def client(db):
    """TestClient whose DB dependency yields the test session."""
    app = create_app()

    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def add_unit(
    db,
    *,
    unit_no="A01",
    floor_no=3,
    unit_type="office",
    status="active",
    capacity=12,
    site_id=SITE_ID,
    org_id=ORG_ID,
):
    """Insert one unit and return it (flushed, id available)."""
    unit = SpaceUnit(
        org_id=org_id,
        site_id=site_id,
        unit_no=unit_no,
        floor_no=floor_no,
        unit_type=unit_type,
        status=status,
        capacity_workstations=capacity,
        area_sqm=60,
        notes=None,
        created_by="seed",
    )
    db.add(unit)
    db.flush()
    return unit


def add_lease(
    db,
    unit,
    *,
    seats=8,
    status="active",
    starts_on=date(2020, 1, 1),
    ends_on=date(2035, 12, 31),
    tenant_index=0,
    deleted_at=None,
):
    """Insert one lease on *unit* and return it."""
    lease = SpaceUnitLease(
        org_id=unit.org_id,
        site_id=unit.site_id,
        unit_id=unit.id,
        lease_no="L-" + uuid.uuid4().hex[:8].upper(),
        tenant_name=TENANT_NAMES[tenant_index % len(TENANT_NAMES)],
        status=status,
        seats=seats,
        starts_on=starts_on,
        ends_on=ends_on,
        created_by="seed",
        deleted_at=deleted_at,
    )
    db.add(lease)
    db.flush()
    return lease


#: Sample dataset used by the acceptance tests. Keys are unit_no.
SAMPLE_UNITS = [
    # unit_no, floor, unit_type, status, capacity
    ("A01", 3, "office", "active", 12),
    ("A02", 3, "office", "active", 10),
    ("A03", 3, "meeting", "active", 4),
    ("B01", 5, "open_desk", "active", 20),
    ("B02", 5, "studio", "active", 6),
    ("B03", 5, "office", "inactive", 8),
]

#: unit_no -> (occupied, vacant, overbooked) expected from the leases below.
SAMPLE_EXPECTED = {
    "A01": (8, 4, False),
    "A02": (0, 10, False),
    "A03": (4, 0, False),
    "B01": (5, 15, False),
    "B02": (0, 6, False),
    "B03": (0, 8, False),
}


@pytest.fixture()
def demo(db):
    """Seed the sample dataset: 6 units, 6 leases (one ended, one out of period)."""
    units = {}
    for index, (unit_no, floor_no, unit_type, status, capacity) in enumerate(SAMPLE_UNITS):
        units[unit_no] = add_unit(
            db,
            unit_no=unit_no,
            floor_no=floor_no,
            unit_type=unit_type,
            status=status,
            capacity=capacity,
        )

    add_lease(db, units["A01"], seats=8, tenant_index=0)
    # A02: ended lease is not effective -> next tenant already moved in.
    add_lease(db, units["A02"], seats=6, status="ended", tenant_index=1)
    # A03: two effective leases share one meeting room.
    add_lease(db, units["A03"], seats=2, tenant_index=1)
    add_lease(db, units["A03"], seats=2, tenant_index=2)
    add_lease(db, units["B01"], seats=5, tenant_index=2)
    # B02: lease status is active but the period ended in 2020 -> not effective.
    add_lease(
        db,
        units["B02"],
        seats=6,
        starts_on=date(2020, 1, 1),
        ends_on=date(2020, 12, 31),
        tenant_index=0,
    )
    return units
