"""A facility copied from a peer says how old its machines' status is.

Copies are never updated (#711), so a match on their machines must say as of when.
"""

import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from click.testing import CliRunner

from src.cli.main import cli
from src.core.api.dependencies import attribute_existing
from src.core.federation.catalog import manifest_content_hash
from src.core.federation.identity import generate_identity
from src.core.federation.okw_catalog import (
    OkwCatalogRecord,
    SignedOkwRecord,
    _sign_okw_record,
)
from src.core.federation.okw_ingest import verify_and_store_okw
from src.core.federation.store import FederationStore
from src.core.services.okw_service import OKWService
from tests.record_fixtures import okh_manifest_dict, okw_facility_dict

pytestmark = pytest.mark.integration

RESIN = {
    "equipment_type": "3d_printing_resin",
    "manufacturing_process": "3d_printing_resin",
    "name": "Resin printer",
}
DESIGN = {
    **okh_manifest_dict(),
    "manufacturing_processes": ["3d_printing_resin"],
    "parts": [{"name": "case", "tsdc": ["3d_printing_resin"]}],
}


@pytest.fixture
def headers(client):
    resp = client.post("/api/identity/register", json={"display_name": "Member"})
    return {"Authorization": f"Bearer {resp.json()['key']['token']}"}


@pytest.fixture
def pull(client, tmp_path):
    """Copy a facility from a peer that built the copy on 1 December."""
    peer = generate_identity("Peer")
    store = FederationStore(tmp_path)
    store.set_followed(peer.did, True)
    ids = []

    def _pull(**fields):
        facility = {**okw_facility_dict(), "id": str(uuid4()), **fields}
        entry = OkwCatalogRecord(
            facility_id=facility["id"],
            content_hash=manifest_content_hash(facility),
            name=facility["name"],
            updated_at=datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc),
            publisher_did=peer.did,
            visibility="public",
            signature="",
        )
        record = SignedOkwRecord(
            catalog_record=_sign_okw_record(peer, entry),
            facility=facility,
            facility_signature=peer.sign_json(facility).hex(),
        )

        async def ingest():
            return await verify_and_store_okw(
                record,
                publisher_did=peer.did,
                store=store,
                okw_service=await OKWService.get_instance(),
                local_content_hashes=set(),
            )

        assert client.portal.call(ingest).action == "stored"
        ids.append(facility["id"])
        return facility

    yield _pull

    async def clean_up():
        for facility_id in ids:
            await (await OKWService.get_instance()).delete(facility_id)

    client.portal.call(clean_up)


@pytest.fixture
def match(client, headers, monkeypatch):
    # Not the live Maps of Making network.
    monkeypatch.setenv("OKW_SOURCE", "storage")

    def _match(**request):
        body = {"okh_manifest": DESIGN, **request}
        resp = client.post("/api/match", json=body, headers=headers)
        assert resp.status_code == 200, resp.text
        return resp.json()["data"]

    return _match


@pytest.mark.parametrize("options", [{}, {"allow_facility_combinations": True}])
def test_a_match_on_a_synced_machine_is_dated(pull, match, options):
    facility = pull(equipment=[RESIN], manufacturing_processes=[])

    (solution,) = match(okw_ids=[facility["id"]], **options)["solutions"]

    assert solution["status_as_of"] == "2026-12-01"


def test_a_nested_match_is_dated(pull, match):
    facility = pull(equipment=[RESIN], manufacturing_processes=[])

    data = match(okw_ids=[facility["id"]], max_depth=1)

    assert data["solution"]["status_as_of"] == "2026-12-01"


def test_changing_the_organisation_keeps_the_date(client, pull, match):
    """It rebuilds the provenance, which must not make the copy look current."""
    facility = pull(equipment=[RESIN], manufacturing_processes=[])

    async def attribute():
        service = await OKWService.get_instance()
        facility_id = UUID(facility["id"])
        before = await service.get_provenance(facility_id)
        await service.save_provenance(
            facility_id, await attribute_existing(None, before, None)
        )

    client.portal.call(attribute)

    (solution,) = match(okw_ids=[facility["id"]])["solutions"]
    assert solution["status_as_of"] == "2026-12-01"


def test_an_uploaded_design_is_dated(client, headers, pull):
    facility = pull(equipment=[RESIN], manufacturing_processes=[])

    resp = client.post(
        "/api/match/upload",
        files={
            "okh_file": ("d.json", json.dumps({**DESIGN, "id": str(uuid4())})),
        },
        headers=headers,
    )

    dates = {
        s["tree"]["okw_reference"]: s["status_as_of"]
        for s in resp.json()["data"]["solutions"]
    }
    assert dates[facility["id"]] == "2026-12-01"


def test_no_date_without_a_machine(pull, match):
    facility = pull(equipment=[], manufacturing_processes=["3d_printing_resin"])

    (solution,) = match(okw_ids=[facility["id"]])["solutions"]

    assert solution["status_as_of"] is None


def test_no_date_for_this_nodes_own_facility(client, headers, match):
    facility_id = str(uuid4())
    own = {**okw_facility_dict(), "id": facility_id, "equipment": [RESIN]}
    resp = client.post("/api/okw/create", json={"content": own}, headers=headers)
    assert resp.status_code == 201, resp.text

    (solution,) = match(okw_ids=[facility_id])["solutions"]

    assert solution["status_as_of"] is None
    client.delete(f"/api/okw/{facility_id}", headers=headers)


def test_no_date_for_a_facility_the_caller_sent(pull, match):
    """Its ID may be that of a copy the caller cannot see."""
    facility = pull(equipment=[RESIN], manufacturing_processes=[])

    (solution,) = match(okw_facilities=[facility])["solutions"]

    assert solution["status_as_of"] is None


def test_the_command_line_shows_the_date(pull, tmp_path, monkeypatch):
    """Without a server, `ohm match` reads the copy's date from storage itself."""
    facility = pull(equipment=[RESIN], manufacturing_processes=[])
    monkeypatch.setenv("OKW_SOURCE", "storage")
    monkeypatch.setenv("OHM_SERVER_URL", "http://127.0.0.1:9")
    design = tmp_path / "design.json"
    design.write_text(json.dumps(DESIGN))

    result = CliRunner().invoke(cli, ["match", "requirements", str(design)])

    assert result.exit_code == 0, result.output
    shown = result.output.split(facility["name"], 1)[1]
    assert "Machine status as of 2026-12-01" in shown
