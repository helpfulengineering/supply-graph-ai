"""A machine's process shows on the map while the machine works."""

from uuid import uuid4

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def owner(client):
    resp = client.post("/api/identity/register", json={"display_name": "Owner"})
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['key']['token']}"}


@pytest.fixture
def facility(client, owner):
    """A facility that declares nothing and has one resin printer."""
    body = {
        "id": str(uuid4()),
        "name": "Resin Lab",
        "facility_status": "Active",
        "access_type": "Public",
        "domain": "manufacturing",
        "location": {"gps_coordinates": "42.3588, -71.0578"},
        "equipment": [
            {"equipment_type": "printer", "manufacturing_process": "Resin printing"}
        ],
    }
    created = client.post("/api/okw/create", json={"content": body}, headers=owner)
    assert created.status_code == 201, created.text
    yield body
    client.delete(f"/api/okw/{body['id']}", headers=owner)


def _on_map(client, owner, facility, process):
    resp = client.get(
        "/api/okw/spaces",
        params={"process": process, "source": "local", "include_mom": False},
        headers=owner,
    )
    assert resp.status_code == 200, resp.text
    return facility["id"] in resp.text


def _get(client, owner, facility):
    resp = client.get(f"/api/okw/{facility['id']}", headers=owner)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_a_process_from_a_machine_is_on_the_map_until_the_machine_breaks(
    client, owner, facility
):
    record = _get(client, owner, facility)
    assert record["manufacturing_processes"] == []
    assert record["effective_processes"] == ["3d_printing_resin", "3d_printing"]
    assert _on_map(client, owner, facility, "3d_printing_resin")
    assert _on_map(client, owner, facility, "3d_printing")

    [machine] = record["equipment"]
    resp = client.put(
        f"/api/okw/{facility['id']}",
        json={
            "name": "Resin Lab",
            "facility_status": "Active",
            "location": {},
            "equipment": [{**machine, "status": "broken"}],
        },
        headers=owner,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["effective_processes"] == []

    after = _get(client, owner, facility)
    assert after["effective_processes"] == []
    assert after["equipment"][0]["id"] == machine["id"]
    assert not _on_map(client, owner, facility, "3d_printing_resin")
