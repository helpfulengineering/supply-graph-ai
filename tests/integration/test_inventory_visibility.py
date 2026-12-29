"""Who sees a facility's machines, on every route that returns them.

The machines still match for everyone. Only their details are withheld.
"""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from tests.record_fixtures import okh_manifest_dict, okw_facility_dict

pytestmark = pytest.mark.integration

SERIAL = "SN-8841-PRIVATE"
SHOP_NAME = "Big Bertha"

#: Never shown to anyone but the creator, whatever the level.
CREATOR_ONLY = [SERIAL, "Upstairs cupboard", "Belt slips", "Olga Owner", "AT-77"]

VIEWERS = ("creator", "member", "anonymous")
#: (facility visibility, inventory visibility, who sees the machines)
MATRIX = [
    ("public", None, {"creator", "member"}),
    ("public", "private", {"creator"}),
    ("public", "members", {"creator", "member"}),
    ("public", "followers", {"creator", "member", "anonymous"}),
    ("public", "public", {"creator", "member", "anonymous"}),
    ("followers", None, {"creator", "member"}),
    ("members", "public", {"creator", "member"}),
]


def _register(client, name):
    resp = client.post("/api/identity/register", json={"display_name": name})
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['key']['token']}"}


@pytest.fixture
def viewers(client):
    return {
        "creator": _register(client, "Creator"),
        "member": _register(client, "Member"),
        "anonymous": {},
    }


@pytest.fixture
def make(client, viewers, monkeypatch):
    """Create a facility whose only process comes from one named machine."""
    monkeypatch.setenv("OKW_SOURCE", "storage")
    ids = []

    def _make(visibility, inventory=None):
        facility_id = str(uuid4())
        content = {
            **okw_facility_dict(),
            "id": facility_id,
            "name": f"Lab {facility_id[:8]}",
            "manufacturing_processes": [],
            "equipment": [
                {
                    "equipment_type": "printer",
                    "manufacturing_process": "3D Printing",
                    "name": SHOP_NAME,
                    "x_travel": 256.5,
                    "serial_number": SERIAL,
                    "location": {"directions": "Upstairs cupboard"},
                    "notes": "Belt slips",
                    "owner": {"name": "Olga Owner"},
                    "asset_tag": "AT-77",
                }
            ],
        }
        auth = viewers["creator"]
        resp = client.post("/api/okw/create", json={"content": content}, headers=auth)
        assert resp.status_code == 201, resp.text
        ids.append(facility_id)
        _put(client, facility_id, "visibility", {"visibility": visibility}, auth)
        if inventory:
            _put(
                client,
                facility_id,
                "inventory-visibility",
                {"inventory_visibility": inventory},
                auth,
            )
        return facility_id

    yield _make
    for facility_id in ids:
        client.delete(f"/api/okw/{facility_id}", headers=viewers["creator"])


def _put(client, facility_id, what, body, auth):
    resp = client.put(f"/api/okw/{facility_id}/{what}", json=body, headers=auth)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _match_design(client, auth, **options):
    manifest = {**okh_manifest_dict(), "manufacturing_processes": ["3D Printing"]}
    resp = client.post(
        "/api/match",
        json={
            "okh_manifest": manifest,
            "min_confidence": 0.0,
            "max_results": 100,
            **options,
        },
        headers=auth,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _records(client, facility_id, auth):
    """The facility as each route returns it: {route: record}."""
    listed = client.get("/api/okw?page_size=100", headers=auth).json()["items"]
    found = client.get("/api/okw/search?page_size=100", headers=auth).json()["results"]
    matched = [
        s["facility"]
        for s in _match_design(client, auth, include_explanation=True)["solutions"]
    ]
    one = client.get(f"/api/okw/{facility_id}", headers=auth)
    pools = {"list": listed, "search": found, "match": matched}
    if one.status_code == 200:
        pools["get"] = [one.json()]
    return {
        route: record
        for route, rows in pools.items()
        for record in rows
        if str(record["id"]) == facility_id
    }


@pytest.mark.parametrize("visibility,inventory,allowed", MATRIX)
def test_who_sees_the_machines(client, viewers, make, visibility, inventory, allowed):
    facility_id = make(visibility, inventory)
    for viewer in VIEWERS:
        records = _records(client, facility_id, viewers[viewer])
        if visibility == "members" and viewer == "anonymous":
            assert records == {}
            continue
        assert set(records) == {"list", "search", "match", "get"}, viewer
        for route, record in records.items():
            text = json.dumps(record)
            where = f"{route} as {viewer}"
            if viewer in allowed:
                assert record["inventory_hidden"] is False, where
                [machine] = record["equipment"]
                assert machine["name"] == SHOP_NAME, where
                assert machine["x_travel"] == 256.5, where
            else:
                assert record["inventory_hidden"] is True, where
                assert record["equipment"] == [], where
                assert SHOP_NAME not in text, where
            for secret in CREATOR_ONLY:
                assert (secret in text) == (viewer == "creator"), (where, secret)


def test_a_hidden_machine_matches_without_its_details(client, viewers, make):
    facility_id = make("public", "private")
    data = _match_design(client, {}, include_explanation=True)
    [solution] = [s for s in data["solutions"] if s["facility_id"] == facility_id]
    text = json.dumps(solution)
    for detail in (SHOP_NAME, "256.5", "equipment_count", *CREATOR_ONLY):
        assert detail not in text
    [found] = [
        m["machine_fit"]
        for m in solution["explanation"]["requirement_matches"]
        if m["requirement_source"] == "manufacturing_processes"
    ]
    assert found["outcome"] == solution["machine_fit"] == "unverified"
    assert found["machine_id"] is None
    assert found["reason"].startswith("A machine at this facility may fit.")

    [mine] = [
        s
        for s in _match_design(client, viewers["creator"], include_explanation=True)[
            "solutions"
        ]
        if s["facility_id"] == facility_id
    ]
    assert SHOP_NAME in mine["explanation_human"]


def test_a_composite_match_hides_machines_too(client, viewers, make):
    """Two facilities, each with half of what the design needs."""
    printer, mill = make("public", "private"), make("public", "private")
    record = client.get(f"/api/okw/{mill}", headers=viewers["creator"]).json()
    machine = {**record["equipment"][0], "manufacturing_process": "CNC Milling"}
    resp = client.put(
        f"/api/okw/{mill}",
        json={
            "name": record["name"],
            "facility_status": "Active",
            "location": record["location"],
            "equipment": [machine],
        },
        headers=viewers["creator"],
    )
    assert resp.status_code == 200, resp.text

    manifest = {
        **okh_manifest_dict(),
        "manufacturing_processes": ["3D Printing", "CNC Milling"],
    }
    data = _match_design(
        client,
        {},
        okh_manifest=manifest,
        okw_ids=[printer, mill],
        allow_facility_combinations=True,
    )
    composites = [s for s in data["solutions"] if s.get("is_composite")]
    assert composites, "expected a combined solution"
    for detail in composites[0]["facility_details"]:
        assert detail["facility"]["inventory_hidden"] is True
    assert SERIAL not in json.dumps(data)
    assert SHOP_NAME not in json.dumps(data)


def test_a_facility_sent_with_the_request_comes_back_whole(client):
    facility = {
        **okw_facility_dict(),
        "id": str(uuid4()),
        "equipment": [
            {
                "equipment_type": "printer",
                "manufacturing_process": "3D Printing",
                "serial_number": SERIAL,
            }
        ],
    }
    data = _match_design(client, {}, okw_facilities=[facility])
    assert data["solutions"][0]["facility"]["equipment"][0]["serial_number"] == SERIAL


def test_sending_a_facility_does_not_reveal_stored_ones(client, viewers, make):
    """``network_filter`` ignores what the caller sent and matches the node's own."""
    facility_id = make("public", "private")
    data = _match_design(
        client, {}, okw_facilities=[], network_filter={"include_mom": False}
    )
    assert facility_id in json.dumps(data)
    assert SERIAL not in json.dumps(data)


def test_searching_by_capability_finds_what_a_machine_does(client, make):
    facility_id = make("public", "private")
    for capability, found in (("3D Printing", True), (SHOP_NAME, False)):
        resp = client.get("/api/okw/search", params={"capabilities": capability})
        assert resp.status_code == 200, resp.text
        assert (facility_id in resp.text) is found


@pytest.fixture
def uploaded_design():
    """A design to upload. The route stores it, unowned, so no one can delete it
    over the API, and later tests share the store."""
    design_id = str(uuid4())
    yield {
        **okh_manifest_dict(),
        "id": design_id,
        "manufacturing_processes": ["3D Printing"],
    }
    stored = [
        path
        for path in Path(os.environ["LOCAL_STORAGE_PATH"]).rglob("*")
        if path.is_file() and design_id.encode() in path.read_bytes()
    ]
    assert stored, "the upload is not where this looks, so nothing was cleaned up"
    for path in stored:
        path.unlink()


def test_the_upload_match_does_not_use_a_private_facility(
    client, viewers, make, uploaded_design
):
    facility_id = make("private")
    design = json.dumps(uploaded_design)
    seen = {}
    for viewer in ("creator", "member"):
        resp = client.post(
            "/api/match/upload",
            files={"okh_file": ("d.json", design, "application/json")},
            headers=viewers[viewer],
        )
        assert resp.status_code == 200, resp.text
        seen[viewer] = facility_id in resp.text
    assert seen == {"creator": True, "member": False}


def test_the_preview_does_not_show_what_the_record_hides(client, viewers, make):
    facility_id = make("public", "private")
    auth = viewers["creator"]
    _put(
        client,
        facility_id,
        "disclosure",
        {"public": {"groups": ["identity", "equipment", "operations"]}},
        auth,
    )
    url = f"/api/okw/{facility_id}/disclosure/preview?audience=public"
    preview = client.get(url, headers=auth).json()["facility"]
    assert "equipment" not in preview
    assert "3d_printing" in preview["manufacturing_processes"]

    _put(
        client,
        facility_id,
        "inventory-visibility",
        {"inventory_visibility": "public"},
        auth,
    )
    text = client.get(url, headers=auth).text
    assert SHOP_NAME in text
    assert SERIAL not in text


def test_a_stranger_cannot_preview_or_read_a_private_facility(client, viewers, make):
    facility_id = make("private")
    for path in ("disclosure", "disclosure/preview", "inventory-visibility"):
        url = f"/api/okw/{facility_id}/{path}"
        assert client.get(url).status_code == 404, path
        assert client.get(url, headers=viewers["member"]).status_code == 404, path
        assert client.get(url, headers=viewers["creator"]).status_code == 200, path


def test_a_stranger_does_not_see_hidden_machines_in_the_preview(client, viewers, make):
    """The preview answers for an audience the machines are not shown to yet."""
    facility_id = make("members", "public")
    url = f"/api/okw/{facility_id}/disclosure/preview?audience=public"
    assert SHOP_NAME in client.get(url, headers=viewers["creator"]).text

    _put(
        client,
        facility_id,
        "inventory-visibility",
        {"inventory_visibility": "private"},
        viewers["creator"],
    )
    assert SHOP_NAME not in client.get(url, headers=viewers["member"]).text


def test_the_setting(client, viewers, make):
    facility_id = make("public")
    url = f"/api/okw/{facility_id}/inventory-visibility"
    assert client.get(url).json() == {
        "id": facility_id,
        "inventory_visibility": None,
        "effective": "members",
    }

    body = {"inventory_visibility": "public"}
    assert client.put(url, json=body, headers=viewers["member"]).status_code == 403
    assert client.put(url, json=body, headers=viewers["creator"]).json() == {
        "id": facility_id,
        **body,
        "effective": "public",
    }

    # Narrower than the facility wins, and changing disclosure keeps the setting.
    creator = viewers["creator"]
    _put(client, facility_id, "visibility", {"visibility": "members"}, creator)
    _put(client, facility_id, "disclosure", {"public": {"groups": []}}, creator)
    after = client.get(url, headers=creator).json()
    assert after["inventory_visibility"] == "public"
    assert after["effective"] == "members"
