"""AC3: read-only roles get 403 on write endpoints; the member portal gets 403 everywhere."""
from __future__ import annotations

from conftest import ORG_ID, SITE_ID, SITE_ID_2, add_unit, auth

UNITS = "/api/space/units"

CREATE_BODY = {
    "site_id": str(SITE_ID),
    "unit_no": "Z01",
    "floor_no": 9,
    "unit_type": "office",
    "capacity_workstations": 6,
}


def test_employee_can_read_list_and_detail(client, demo):
    response = client.get(UNITS, headers=auth("employee"))
    assert response.status_code == 200
    unit_id = demo["A01"].id
    assert client.get("{}/{}".format(UNITS, unit_id), headers=auth("employee")).status_code == 200


def test_employee_create_returns_403(client, demo):
    """AC3: an ordinary employee may not create."""
    response = client.post(UNITS, json=CREATE_BODY, headers=auth("employee"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "read_only_role"


def test_employee_patch_returns_403(client, demo):
    unit_id = demo["A01"].id
    response = client.patch(
        "{}/{}".format(UNITS, unit_id), json={"notes": "x"}, headers=auth("employee")
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "read_only_role"


def test_employee_deactivate_returns_403(client, demo):
    unit_id = demo["A01"].id
    response = client.post(
        "{}/{}/deactivate".format(UNITS, unit_id), headers=auth("employee")
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "read_only_role"


def test_employee_delete_returns_403(client, demo):
    unit_id = demo["A01"].id
    response = client.delete("{}/{}".format(UNITS, unit_id), headers=auth("employee"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "read_only_role"


def test_member_portal_cannot_list(client):
    """会员端不可访问：even the read endpoint is 403 for member."""
    response = client.get(UNITS, headers=auth("member"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "member_portal_not_allowed"


def test_member_portal_cannot_write(client):
    response = client.post(UNITS, json=CREATE_BODY, headers=auth("member"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "member_portal_not_allowed"


def test_missing_credentials_return_401(client, demo):
    assert client.get(UNITS).status_code == 401
    assert client.get(UNITS, headers={"X-Actor-Id": "x"}).status_code == 401
    assert client.get(UNITS).json()["error"]["code"] == "unauthenticated"


def test_unknown_role_is_rejected(client, demo):
    headers = {
        "X-Actor-Id": "emp-1",
        "X-Actor-Org-Id": str(ORG_ID),
        "X-Actor-Roles": "visitor",
    }
    response = client.get(UNITS, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "role_not_permitted"


def test_invalid_org_header_returns_401(client):
    headers = {
        "X-Actor-Id": "emp-1",
        "X-Actor-Org-Id": "not-a-uuid",
        "X-Actor-Roles": "employee",
    }
    response = client.get(UNITS, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_actor_context"


def test_ops_supervisor_can_create(client):
    """AC3 positive control: 运营主管 may write."""
    response = client.post(UNITS, json=CREATE_BODY, headers=auth("ops"))
    assert response.status_code == 201
    body = response.json()
    assert body["unit_no"] == "Z01"
    assert body["created_by"] == "emp-ops-01"
    assert body["status"] == "active"


def test_leasing_lead_can_create_and_patch(client):
    """AC3 positive control: 招商负责人 may write."""
    created = client.post(
        UNITS, json=dict(CREATE_BODY, unit_no="Z02"), headers=auth("leasing")
    )
    assert created.status_code == 201
    unit_id = created.json()["id"]

    patched = client.patch(
        "{}/{}".format(UNITS, unit_id),
        json={"floor_no": 10, "notes": "renamed floor"},
        headers=auth("leasing"),
    )
    assert patched.status_code == 200
    assert patched.json()["floor_no"] == 10


def test_leasing_lead_can_delete_a_vacant_unit(client):
    created = client.post(
        UNITS, json=dict(CREATE_BODY, unit_no="Z03"), headers=auth("leasing")
    )
    unit_id = created.json()["id"]
    response = client.delete("{}/{}".format(UNITS, unit_id), headers=auth("leasing"))
    assert response.status_code == 200
    assert response.json()["deleted_at"] is not None


def test_site_scope_actor_only_sees_its_site(client, db, demo):
    add_unit(db, unit_no="E01", site_id=SITE_ID_2)
    response = client.get(UNITS, headers=auth("ops_site2"))
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["unit_no"] == "E01"

    hidden = client.get("{}/{}".format(UNITS, demo["A01"].id), headers=auth("ops_site2"))
    assert hidden.status_code == 404

    outside = client.post(
        UNITS, json=dict(CREATE_BODY, unit_no="E02"), headers=auth("ops_site2")
    )
    assert outside.status_code == 403
    assert outside.json()["error"]["code"] == "site_out_of_scope"
