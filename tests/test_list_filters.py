"""GET /api/space/units: filtering, pagination, ordering and tenant isolation."""
from __future__ import annotations

import uuid

from conftest import ORG_ID, add_unit, auth

UNITS = "/api/space/units"


def _unit_nos(body):
    return [item["unit_no"] for item in body["items"]]


def test_default_pagination(client, demo):
    body = client.get(UNITS, headers=auth("employee")).json()
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert body["total"] == 6
    assert body["total_pages"] == 1
    assert len(body["items"]) == 6


def test_pagination_slices(client, demo):
    page2 = client.get(UNITS, params={"page": 2, "page_size": 2}, headers=auth("employee")).json()
    assert page2["total"] == 6
    assert page2["total_pages"] == 3
    assert _unit_nos(page2) == ["A03", "B01"]

    page4 = client.get(UNITS, params={"page": 4, "page_size": 2}, headers=auth("employee")).json()
    assert page4["items"] == []
    assert page4["total"] == 6


def test_filter_by_floor(client, demo):
    body = client.get(UNITS, params={"floor": 3}, headers=auth("employee")).json()
    assert body["total"] == 3
    assert _unit_nos(body) == ["A01", "A02", "A03"]


def test_filter_by_unit_type(client, demo):
    body = client.get(UNITS, params={"unit_type": "office"}, headers=auth("employee")).json()
    assert _unit_nos(body) == ["A01", "A02", "B03"]


def test_filter_by_status(client, demo):
    body = client.get(UNITS, params={"status": "inactive"}, headers=auth("employee")).json()
    assert _unit_nos(body) == ["B03"]


def test_filters_combine(client, demo):
    body = client.get(
        UNITS,
        params={"floor": 5, "unit_type": "studio", "status": "active"},
        headers=auth("employee"),
    ).json()
    assert _unit_nos(body) == ["B02"]


def test_ordering_is_floor_then_unit_no(client, demo):
    body = client.get(UNITS, params={"page_size": 100}, headers=auth("employee")).json()
    assert _unit_nos(body) == ["A01", "A02", "A03", "B01", "B02", "B03"]


def test_invalid_filters_return_422(client, demo):
    assert client.get(UNITS, params={"status": "deleted"}, headers=auth("employee")).status_code == 422
    assert client.get(UNITS, params={"unit_type": "warehouse"}, headers=auth("employee")).status_code == 422
    assert client.get(UNITS, params={"page": 0}, headers=auth("employee")).status_code == 422
    assert client.get(UNITS, params={"page_size": 101}, headers=auth("employee")).status_code == 422
    assert client.get(UNITS, params={"floor": "x"}, headers=auth("employee")).status_code == 422


def test_soft_deleted_unit_leaves_list_and_detail(client, db, demo):
    unit = add_unit(db, unit_no="F02")
    assert client.delete("{}/{}".format(UNITS, unit.id), headers=auth("ops")).status_code == 200

    body = client.get(UNITS, params={"page_size": 100}, headers=auth("employee")).json()
    assert body["total"] == 6
    assert "F02" not in _unit_nos(body)
    assert client.get("{}/{}".format(UNITS, unit.id), headers=auth("employee")).status_code == 404


def test_other_org_units_are_invisible(client, db, demo):
    add_unit(db, unit_no="G01", org_id=uuid.UUID("9f9e9d9c-9b9a-9998-9796-959493929190"))
    body = client.get(UNITS, headers=auth("employee")).json()
    assert body["total"] == 6
    assert "G01" not in _unit_nos(body)
