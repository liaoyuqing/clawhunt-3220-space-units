"""Create, update, soft delete and validation rules for space units."""
from __future__ import annotations

import uuid

from conftest import SITE_ID, add_lease, add_unit, auth

from app.models import SpaceUnit

UNITS = "/api/space/units"

CREATE_BODY = {
    "site_id": str(SITE_ID),
    "unit_no": "H01",
    "floor_no": 7,
    "unit_type": "open_desk",
    "capacity_workstations": 24,
    "area_sqm": 120,
    "notes": "corner area",
}


def test_create_returns_201_with_defaults(client):
    response = client.post(UNITS, json=CREATE_BODY, headers=auth("ops"))
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "active"
    assert body["occupied_workstations"] == 0
    assert body["vacant_workstations"] == 24
    assert body["overbooked"] is False
    assert body["area_sqm"] == 120
    assert body["created_by"] == "emp-ops-01"
    uuid.UUID(body["id"])
    assert body["deleted_at"] is None


def test_create_duplicate_unit_no_returns_409(client, demo):
    response = client.post(
        UNITS, json=dict(CREATE_BODY, unit_no="A01"), headers=auth("ops")
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "unit_no_conflict"


def test_unit_no_can_be_reused_after_soft_delete(client, db):
    unit = add_unit(db, unit_no="H02")
    assert client.delete("{}/{}".format(UNITS, unit.id), headers=auth("ops")).status_code == 200

    response = client.post(
        UNITS, json=dict(CREATE_BODY, unit_no="H02"), headers=auth("leasing")
    )
    assert response.status_code == 201


def test_patch_is_partial(client, demo):
    unit_id = demo["A02"].id
    response = client.patch(
        "{}/{}".format(UNITS, unit_id),
        json={"notes": "window side"},
        headers=auth("leasing"),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["notes"] == "window side"
    assert body["unit_no"] == "A02"
    assert body["capacity_workstations"] == 10
    assert body["floor_no"] == 3


def test_patch_capacity_below_occupied_returns_409(client, demo):
    unit_id = demo["A01"].id  # 8 occupied of 12
    response = client.patch(
        "{}/{}".format(UNITS, unit_id),
        json={"capacity_workstations": 5},
        headers=auth("ops"),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "capacity_below_occupied"
    assert response.json()["error"]["details"]["occupied_workstations"] == 8


def test_patch_unknown_unit_returns_404(client):
    response = client.patch(
        "{}/{}".format(UNITS, uuid.uuid4()), json={"notes": "x"}, headers=auth("ops")
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unit_not_found"


def test_delete_soft_deletes_the_row(client, db, demo):
    unit = add_unit(db, unit_no="H03")
    response = client.delete("{}/{}".format(UNITS, unit.id), headers=auth("ops"))
    assert response.status_code == 200
    assert response.json()["deleted_at"] is not None

    db.expire_all()
    row = db.get(SpaceUnit, unit.id)
    assert row is not None, "soft delete must not remove the row"
    assert row.deleted_at is not None


def test_create_validation_errors(client):
    bad_number = dict(CREATE_BODY, unit_no="A")
    assert client.post(UNITS, json=bad_number, headers=auth("ops")).status_code == 422

    bad_capacity = dict(CREATE_BODY, capacity_workstations=-1)
    assert client.post(UNITS, json=bad_capacity, headers=auth("ops")).status_code == 422

    bad_type = dict(CREATE_BODY, unit_type="warehouse")
    assert client.post(UNITS, json=bad_type, headers=auth("ops")).status_code == 422

    extra_field = dict(CREATE_BODY, org_id=str(uuid.uuid4()))
    assert client.post(UNITS, json=extra_field, headers=auth("ops")).status_code == 422


def test_patch_validation_errors(client, demo):
    unit_id = demo["A01"].id
    assert client.patch(
        "{}/{}".format(UNITS, unit_id), json={"floor_no": 500}, headers=auth("ops")
    ).status_code == 422
    assert client.patch(
        "{}/{}".format(UNITS, unit_id), json={"status": "deleted"}, headers=auth("ops")
    ).status_code == 422


def test_openapi_contract(client):
    """The interface document is generated from the implementation itself."""
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    assert "/api/space/units" in paths
    assert "get" in paths["/api/space/units"]
    assert "post" in paths["/api/space/units"]
    assert "/api/space/units/{unit_id}" in paths
    assert "patch" in paths["/api/space/units/{unit_id}"]
    assert "delete" in paths["/api/space/units/{unit_id}"]
    assert "/api/space/units/{unit_id}/deactivate" in paths
