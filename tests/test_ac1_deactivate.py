"""AC1: a space unit with an effective lease cannot be deactivated (409)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from conftest import add_lease, add_unit, auth

from app.models import SpaceUnit

UNITS = "/api/space/units"


def _detail(client, unit_id):
    return client.get("{}/{}".format(UNITS, unit_id), headers=auth("ops"))


def test_deactivate_with_effective_lease_returns_409(client, db):
    """AC1: the 409 carries the blocking lease facts and changes nothing."""
    unit = add_unit(db, unit_no="C01", capacity=12)
    add_lease(db, unit, seats=8)

    response = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "unit_has_active_lease"
    assert error["details"]["effective_leases"] == 1
    assert error["details"]["occupied_workstations"] == 8
    assert _detail(client, unit.id).json()["status"] == "active"


def test_delete_with_effective_lease_returns_409(client, db):
    """DELETE obeys the same rule as deactivate (soft delete must not bypass AC1)."""
    unit = add_unit(db, unit_no="C02", capacity=6)
    add_lease(db, unit, seats=4)

    response = client.delete("{}/{}".format(UNITS, unit.id), headers=auth("leasing"))

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "unit_has_active_lease"
    assert _detail(client, unit.id).json()["deleted_at"] is None


def test_patch_status_inactive_with_effective_lease_returns_409(client, db):
    """PATCH status=inactive is a deactivation and must be blocked too."""
    unit = add_unit(db, unit_no="C03", capacity=10)
    add_lease(db, unit, seats=10)

    response = client.patch(
        "{}/{}".format(UNITS, unit.id),
        json={"status": "inactive"},
        headers=auth("ops"),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "unit_has_active_lease"


def test_deactivate_after_lease_period_ended_returns_200(client, db):
    """A lease whose end date has passed no longer blocks deactivation."""
    unit = add_unit(db, unit_no="C04", capacity=8)
    add_lease(
        db,
        unit,
        seats=8,
        starts_on=date(2020, 1, 1),
        ends_on=date(2020, 12, 31),
    )

    response = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "inactive"
    assert body["occupied_workstations"] == 0
    assert body["vacant_workstations"] == 8


def test_deactivate_when_lease_status_ended_returns_200(client, db):
    """status=ended leases are not effective even if the period looks open."""
    unit = add_unit(db, unit_no="C05", capacity=5)
    add_lease(db, unit, seats=5, status="ended")

    response = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))

    assert response.status_code == 200
    assert response.json()["status"] == "inactive"


def test_deactivate_when_lease_soft_deleted_returns_200(client, db):
    """A soft-deleted lease is ignored by the occupancy aggregate."""
    unit = add_unit(db, unit_no="C06", capacity=4)
    add_lease(db, unit, seats=4, deleted_at=datetime.now(timezone.utc))

    response = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))

    assert response.status_code == 200
    assert response.json()["status"] == "inactive"


def test_deactivate_without_any_lease_returns_200(client, db):
    unit = add_unit(db, unit_no="C07", capacity=3)

    response = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))

    assert response.status_code == 200
    assert response.json()["status"] == "inactive"


def test_deactivate_twice_returns_409(client, db):
    unit = add_unit(db, unit_no="C08", capacity=3)
    first = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))
    assert first.status_code == 200

    second = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "unit_already_inactive"


def test_lease_facts_are_read_from_the_database(client, db):
    """The 409 is produced by a live query, not by a cached flag."""
    unit = add_unit(db, unit_no="C09", capacity=20)
    lease = add_lease(db, unit, seats=5)
    assert client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops")).status_code == 409

    lease.status = "ended"
    db.commit()

    response = client.post("{}/{}/deactivate".format(UNITS, unit.id), headers=auth("ops"))
    assert response.status_code == 200
    assert db.get(SpaceUnit, unit.id).status == "inactive"
