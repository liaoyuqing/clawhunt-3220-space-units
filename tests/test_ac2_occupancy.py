"""AC2: list responses carry occupied/vacant workstation counts that match the sample data."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from conftest import SAMPLE_EXPECTED, add_lease, add_unit, auth

UNITS = "/api/space/units"


def test_list_occupancy_matches_sample_data(client, demo):
    """AC2: every unit in the fixture returns the documented occupancy tuple."""
    response = client.get(UNITS, params={"page_size": 100}, headers=auth("employee"))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 6
    actual = {
        item["unit_no"]: (
            item["occupied_workstations"],
            item["vacant_workstations"],
            item["overbooked"],
        )
        for item in body["items"]
    }
    assert actual == SAMPLE_EXPECTED


def test_occupancy_is_recomputed_after_a_lease_changes(client, db):
    """No occupancy column exists: changing the lease changes the next response."""
    unit = add_unit(db, unit_no="D01", capacity=10)
    lease = add_lease(db, unit, seats=3)

    first = client.get("{}/{}".format(UNITS, unit.id), headers=auth("ops")).json()
    assert (first["occupied_workstations"], first["vacant_workstations"]) == (3, 7)

    lease.seats = 7
    db.commit()

    second = client.get("{}/{}".format(UNITS, unit.id), headers=auth("ops")).json()
    assert (second["occupied_workstations"], second["vacant_workstations"]) == (7, 3)


def test_overbooked_lease_clamps_vacant_to_zero(client, db):
    """Occupancy above capacity is reported as overbooked, never negative vacant."""
    unit = add_unit(db, unit_no="D02", capacity=4)
    add_lease(db, unit, seats=6)

    body = client.get("{}/{}".format(UNITS, unit.id), headers=auth("ops")).json()
    assert body["occupied_workstations"] == 6
    assert body["vacant_workstations"] == 0
    assert body["overbooked"] is True


def test_future_lease_is_not_counted(client, db):
    tomorrow = datetime.now(timezone.utc).date() + timedelta(days=1)
    unit = add_unit(db, unit_no="D03", capacity=6)
    add_lease(db, unit, seats=6, starts_on=tomorrow, ends_on=tomorrow + timedelta(days=300))

    body = client.get("{}/{}".format(UNITS, unit.id), headers=auth("ops")).json()
    assert body["occupied_workstations"] == 0
    assert body["vacant_workstations"] == 6


def test_soft_deleted_lease_is_not_counted(client, db):
    unit = add_unit(db, unit_no="D04", capacity=5)
    add_lease(db, unit, seats=5, deleted_at=datetime.now(timezone.utc))

    body = client.get("{}/{}".format(UNITS, unit.id), headers=auth("ops")).json()
    assert body["occupied_workstations"] == 0


def test_leases_of_other_units_are_not_attributed(client, db):
    unit_a = add_unit(db, unit_no="D05", capacity=8)
    unit_b = add_unit(db, unit_no="D06", capacity=8)
    add_lease(db, unit_a, seats=5)

    body = client.get("{}/{}".format(UNITS, unit_b.id), headers=auth("ops")).json()
    assert body["occupied_workstations"] == 0


def test_two_effective_leases_are_summed(client, db):
    unit = add_unit(db, unit_no="D07", floor_no=4, unit_type="meeting", capacity=6)
    add_lease(db, unit, seats=2)
    add_lease(db, unit, seats=3)

    body = client.get("{}/{}".format(UNITS, unit.id), headers=auth("ops")).json()
    assert (body["occupied_workstations"], body["vacant_workstations"]) == (5, 1)
