"""Updating a facility changes what was sent and keeps the rest.

``PUT /api/okw/{id}`` replaced the whole record with the request, so the web
form erased every field it does not show.
"""

import json
from uuid import uuid4

import pytest

pytestmark = pytest.mark.integration

_FACILITY = {
    "name": "Full Lab",
    "facility_status": "Active",
    "access_type": "Public",
    "domain": "manufacturing",
    "location": {
        "city": "Boston",
        "country": "US",
        "gps_coordinates": "42.3588, -71.0578",
        "address": {"city": "Boston", "country": "US", "street": "1 Main St"},
    },
    "owner": {"name": "Ana", "contact": {"email": "ana@example.org"}},
    "affiliations": [{"name": "Makers"}],
    "human_capacity": {"headcount": 4},
    "typical_products": ["brackets"],
    "loading_dock": True,
    "description": "Before",
    "equipment": [
        {
            "equipment_type": "laser_cutting",
            "manufacturing_process": "laser_cutting",
            "serial_number": "S-1",
            "bed_size": 600,
        }
    ],
}

#: What an edit must send at minimum.
_REQUIRED = {"name": "Renamed", "facility_status": "Active", "location": {}}


@pytest.fixture
def owner(client):
    resp = client.post("/api/identity/register", json={"display_name": "Owner"})
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['key']['token']}"}


@pytest.fixture
def facility_id(client, owner):
    record_id = str(uuid4())
    created = client.post(
        "/api/okw/create",
        json={"content": {**_FACILITY, "id": record_id}},
        headers=owner,
    )
    assert created.status_code == 201, created.text
    yield record_id
    client.delete(f"/api/okw/{record_id}", headers=owner)


def _stored(facility_id):
    from tests.integration.conftest import _STORAGE_DIR
    from pathlib import Path

    (path,) = Path(_STORAGE_DIR).rglob(f"okw/{facility_id}.json")
    return json.loads(path.read_text())


def _put(client, facility_id, owner, body):
    resp = client.put(
        f"/api/okw/{facility_id}", json={**_REQUIRED, **body}, headers=owner
    )
    assert resp.status_code == 200, resp.text


def test_fields_the_request_does_not_mention_are_kept(client, facility_id, owner):
    before = _stored(facility_id)

    _put(client, facility_id, owner, {})

    assert _stored(facility_id) == {**before, "name": "Renamed"}


def test_an_edited_address_keeps_the_rest_of_the_location(client, facility_id, owner):
    _put(
        client,
        facility_id,
        owner,
        {"location": {"address": {"city": "Salem", "street": None}}},
    )

    location = _stored(facility_id)["location"]
    assert location["gps_coordinates"] == "42.3588, -71.0578"
    assert location["address"] == {"city": "Salem", "country": "US"}


def test_an_explicit_empty_value_still_clears(client, facility_id, owner):
    _put(client, facility_id, owner, {"description": None, "equipment": []})

    after = _stored(facility_id)
    assert "description" not in after
    assert after["equipment"] == []


def test_whoever_uploads_a_facility_can_edit_it(client, owner):
    uploaded = client.post(
        "/api/okw/upload",
        files={
            "okw_file": ("lab.json", json.dumps(_FACILITY).encode(), "application/json")
        },
        headers=owner,
    )
    assert uploaded.status_code == 201, uploaded.text
    facility_id = uploaded.json()["okw"]["id"]

    _put(client, facility_id, owner, {})
    client.delete(f"/api/okw/{facility_id}", headers=owner)
