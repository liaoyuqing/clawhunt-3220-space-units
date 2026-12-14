"""End-to-end acceptance walk-through for AC1 / AC2 / AC3.

Runs the real FastAPI app against a database (DATABASE_URL, default a
throwaway SQLite file), seeds the documented sample data and prints one
machine-readable line per check:

    AC | check | expected=... | actual=... | PASS

Exit code 0 means every check matched its expected value.
"""
from __future__ import annotations

import os
import sys
import tempfile
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, delete, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import Base, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import SpaceUnit, SpaceUnitLease  # noqa: E402

ORG = uuid.UUID("0f1e2d3c-4b5a-6978-8695-a4b3c2d1e0f1")
SITE = uuid.UUID("1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f801")

UNITS_URL = "/api/space/units"

HEADERS = {
    "ops": {"X-Actor-Id": "emp-ops-01", "X-Actor-Org-Id": str(ORG), "X-Actor-Roles": "ops_supervisor"},
    "leasing": {"X-Actor-Id": "emp-leasing-01", "X-Actor-Org-Id": str(ORG), "X-Actor-Roles": "leasing_lead"},
    "employee": {"X-Actor-Id": "emp-staff-77", "X-Actor-Org-Id": str(ORG), "X-Actor-Roles": "employee"},
    "member": {"X-Actor-Id": "member-9001", "X-Actor-Org-Id": str(ORG), "X-Actor-Roles": "member"},
}

RESULTS: list[tuple[bool, str]] = []


def check(ac: str, name: str, expected, actual) -> None:
    ok = expected == actual
    RESULTS.append((ok, "{} {} {}".format(ac, name, actual)))
    print("{} | {} | expected={} | actual={} | {}".format(ac, name, expected, actual, "PASS" if ok else "FAIL"))


def add_unit(session, unit_no, floor_no, unit_type, status, capacity):
    unit = SpaceUnit(
        org_id=ORG,
        site_id=SITE,
        unit_no=unit_no,
        floor_no=floor_no,
        unit_type=unit_type,
        status=status,
        capacity_workstations=capacity,
        area_sqm=60,
        created_by="seed",
    )
    session.add(unit)
    session.flush()
    return unit


def add_lease(session, unit, seats, status="active", starts_on=date(2020, 1, 1), ends_on=date(2035, 12, 31)):
    lease = SpaceUnitLease(
        org_id=ORG,
        site_id=SITE,
        unit_id=unit.id,
        lease_no="L-" + uuid.uuid4().hex[:8].upper(),
        tenant_name="星河设计工作室",
        status=status,
        seats=seats,
        starts_on=starts_on,
        ends_on=ends_on,
        created_by="seed",
    )
    session.add(lease)
    session.flush()
    return lease


def main() -> int:
    url = os.environ.get("DATABASE_URL", "")
    temp_file = None
    if not url:
        handle, path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        temp_file = path
        url = "sqlite+pysqlite:///" + path

    engine = create_engine(url, future=True)
    Base.metadata.create_all(engine, checkfirst=True)
    session = Session(bind=engine, expire_on_commit=False)

    session.execute(delete(SpaceUnitLease))
    session.execute(delete(SpaceUnit))
    session.commit()

    units = {}
    for unit_no, floor_no, unit_type, status, capacity in (
        ("A01", 3, "office", "active", 12),
        ("A02", 3, "office", "active", 10),
        ("A03", 3, "meeting", "active", 4),
        ("B01", 5, "open_desk", "active", 20),
        ("B02", 5, "studio", "active", 6),
        ("B03", 5, "office", "inactive", 8),
    ):
        units[unit_no] = add_unit(session, unit_no, floor_no, unit_type, status, capacity)

    add_lease(session, units["A01"], 8)
    add_lease(session, units["A02"], 6, status="ended")
    add_lease(session, units["A03"], 2)
    add_lease(session, units["A03"], 2)
    add_lease(session, units["B01"], 5)
    add_lease(session, units["B02"], 6, ends_on=date(2020, 12, 31))
    session.commit()

    app = create_app()

    def _get_db():
        yield session

    app.dependency_overrides[get_db] = _get_db
    client = TestClient(app)

    # ---- AC1: an effective lease blocks deactivation -------------------
    response = client.post("{}/{}/deactivate".format(UNITS_URL, units["A01"].id), headers=HEADERS["ops"])
    check("AC1.1", "deactivate_with_effective_lease", 409, response.status_code)
    check("AC1.2", "error_code", "unit_has_active_lease", response.json()["error"]["code"])
    detail = client.get("{}/{}".format(UNITS_URL, units["A01"].id), headers=HEADERS["ops"]).json()
    check("AC1.3", "unit_status_after_409", "active", detail["status"])

    response = client.delete("{}/{}".format(UNITS_URL, units["A03"].id), headers=HEADERS["ops"])
    check("AC1.4", "delete_with_effective_lease", 409, response.status_code)

    response = client.patch(
        "{}/{}".format(UNITS_URL, units["A01"].id),
        json={"status": "inactive"},
        headers=HEADERS["ops"],
    )
    check("AC1.5", "patch_inactive_with_effective_lease", 409, response.status_code)

    response = client.post("{}/{}/deactivate".format(UNITS_URL, units["B02"].id), headers=HEADERS["ops"])
    check("AC1.6", "deactivate_expired_lease", 200, response.status_code)

    # ---- AC2: occupancy matches the sample data ------------------------
    listing = client.get(UNITS_URL, params={"page_size": 100}, headers=HEADERS["employee"])
    check("AC2.1", "list_http_status", 200, listing.status_code)
    body = listing.json()
    check("AC2.2", "list_total", 6, body["total"])
    expected = {"A01": (8, 4), "A02": (0, 10), "A03": (4, 0), "B01": (5, 15), "B02": (0, 6), "B03": (0, 8)}
    actual = {item["unit_no"]: (item["occupied_workstations"], item["vacant_workstations"]) for item in body["items"]}
    check("AC2.3", "occupancy_map", expected, actual)
    for item in body["items"]:
        print(
            "OCC | {} | capacity={} | occupied={} | vacant={} | overbooked={}".format(
                item["unit_no"], item["capacity_workstations"], item["occupied_workstations"],
                item["vacant_workstations"], item["overbooked"],
            )
        )

    b01_leases = session.scalars(
        select(SpaceUnitLease).where(SpaceUnitLease.unit_id == units["B01"].id)
    ).all()
    b01_leases[0].seats = 12
    session.commit()
    recomputed = client.get("{}/{}".format(UNITS_URL, units["B01"].id), headers=HEADERS["ops"]).json()
    check("AC2.4", "recomputed_after_lease_change", (12, 8), (recomputed["occupied_workstations"], recomputed["vacant_workstations"]))

    # Overbooked sample: add a second lease that pushes above capacity.
    extra = add_lease(session, units["B02"], 9)
    session.commit()
    over = client.get("{}/{}".format(UNITS_URL, units["B02"].id), headers=HEADERS["ops"]).json()
    check("AC2.5", "overbooked_vacant_clamped", (9, 0, True), (over["occupied_workstations"], over["vacant_workstations"], over["overbooked"]))

    # ---- AC3: permission matrix ----------------------------------------
    create_body = {"site_id": str(SITE), "unit_no": "Z01", "floor_no": 9, "unit_type": "office", "capacity_workstations": 6}
    response = client.post(UNITS_URL, json=create_body, headers=HEADERS["employee"])
    check("AC3.1", "employee_create", 403, response.status_code)
    check("AC3.2", "employee_create_code", "read_only_role", response.json()["error"]["code"])
    response = client.patch("{}/{}".format(UNITS_URL, units["A02"].id), json={"notes": "x"}, headers=HEADERS["employee"])
    check("AC3.3", "employee_patch", 403, response.status_code)
    response = client.post("{}/{}/deactivate".format(UNITS_URL, units["B02"].id), headers=HEADERS["employee"])
    check("AC3.4", "employee_deactivate", 403, response.status_code)
    response = client.get(UNITS_URL, headers=HEADERS["member"])
    check("AC3.5", "member_list", 403, response.status_code)
    check("AC3.6", "member_list_code", "member_portal_not_allowed", response.json()["error"]["code"])
    response = client.post(UNITS_URL, json=create_body, headers=HEADERS["ops"])
    check("AC3.7", "ops_create", 201, response.status_code)
    created_id = response.json()["id"]
    response = client.patch("{}/{}".format(UNITS_URL, created_id), json={"floor_no": 11}, headers=HEADERS["leasing"])
    check("AC3.8", "leasing_patch", 200, response.status_code)

    # ---- cleanup -------------------------------------------------------
    session.execute(delete(SpaceUnitLease))
    session.execute(delete(SpaceUnit))
    session.commit()
    session.close()
    engine.dispose()
    if temp_file:
        os.unlink(temp_file)

    failed = [name for ok, name in RESULTS if not ok]
    print("RESULT: {} checks, {} passed, {} failed".format(len(RESULTS), len(RESULTS) - len(failed), len(failed)))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
