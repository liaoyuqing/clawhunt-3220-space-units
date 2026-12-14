"""Prove the storage layer enforces the space-unit rules on PostgreSQL.

Exercises raw SQL, bypassing the ORM and the API:

1. CHECK constraint rejects an unknown unit_type.
2. Partial unique index rejects a second live unit_no for the same site.
3. The same unit_no is accepted once the first row is soft-deleted.

Requires DATABASE_URL (PostgreSQL 16). Prints one line per check.
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

ORG = uuid.uuid4()
SITE = uuid.uuid4()
RESULTS = []


def report(name: str, expected: str, actual: str) -> None:
    ok = expected == actual
    RESULTS.append(ok)
    print("{} | expected={} | actual={} | {}".format(name, expected, actual, "PASS" if ok else "FAIL"))


def insert_unit(engine, name: str, unit_no: str, unit_type: str = "office") -> str:
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO space_unit (id, org_id, site_id, unit_no, floor_no, unit_type, status, capacity_workstations, created_by) "
                    "VALUES (:id, :org, :site, :unit_no, 3, :unit_type, 'active', 8, 'verify')"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": str(ORG),
                    "site": str(SITE),
                    "unit_no": unit_no,
                    "unit_type": unit_type,
                },
            )
        return "accepted"
    except IntegrityError as exc:
        print("DRIVER | {} | {}".format(name, type(exc.orig).__name__))
        return "rejected"


def main() -> int:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        print("SKIP: DATABASE_URL must point at PostgreSQL")
        return 0

    engine = create_engine(url, future=True)

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM space_unit WHERE created_by = 'verify'"))

    report("CHECK_unit_type_rejects_warehouse", "rejected", insert_unit(engine, "CHECK_unit_type", "V01", "warehouse"))
    report("first_unit_no_accepted", "accepted", insert_unit(engine, "first_unit_no", "V02"))
    report("duplicate_live_unit_no_rejected", "rejected", insert_unit(engine, "duplicate_live_unit_no", "V02"))

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE space_unit SET deleted_at = now() WHERE unit_no = 'V02' AND created_by = 'verify'")
        )
    report("unit_no_reusable_after_soft_delete", "accepted", insert_unit(engine, "after_soft_delete", "V02", "studio"))

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM space_unit WHERE created_by = 'verify'"))
    engine.dispose()

    print("RESULT: {} checks, {} passed".format(len(RESULTS), sum(1 for ok in RESULTS if ok)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
