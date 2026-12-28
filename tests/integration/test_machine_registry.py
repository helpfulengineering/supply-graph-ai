"""Registering and managing the machines of a facility, over the API."""

import asyncio
import json
from uuid import uuid4

import pytest
from click.testing import CliRunner

from src.cli.main import cli
from src.core.models.machine_registry import MachineInput
from src.core.models.visibility import ViewerScope
from src.core.services.machine_registry import register
from tests.record_fixtures import okh_manifest_dict, okw_facility_dict

pytestmark = pytest.mark.integration

FORM = {
    "name": "Form 3L by the window",
    "manufacturing_process": "resin printing",
    "make": "Formlabs",
    "model": "Form 3L",
    "size": {"length": 12, "width": 200 / 25.4, "height": 300 / 25.4, "unit": "in"},
    "serial_number": "SN-1",
}
MILL = {"name": "Mill", "manufacturing_process": "CNC Milling"}


def _register_account(client, name):
    resp = client.post("/api/identity/register", json={"display_name": name})
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['key']['token']}"}


@pytest.fixture
def creator(client):
    return _register_account(client, "Creator")


@pytest.fixture
def member(client):
    return _register_account(client, "Member")


@pytest.fixture
def make(client, creator):
    ids = []

    def _make(**fields):
        facility_id = str(uuid4())
        content = {**okw_facility_dict(), "equipment": [], "id": facility_id, **fields}
        resp = client.post(
            "/api/okw/create", json={"content": content}, headers=creator
        )
        assert resp.status_code == 201, resp.text
        ids.append(facility_id)
        return facility_id

    yield _make
    for facility_id in ids:
        client.delete(f"/api/okw/{facility_id}", headers=creator)


@pytest.fixture
def api(client, creator):
    """call(method, path, body, status) as the creator."""

    def _call(method, path, body=None, status=200, headers=creator):
        resp = client.request(method, f"/api/okw/{path}", json=body, headers=headers)
        assert resp.status_code == status, resp.text
        return resp.json()

    return _call


def _machines(api, facility_id, **kwargs):
    path = f"{facility_id}/machines?include_retired=true"
    return [view["machine"] for view in api("GET", path, **kwargs)["machines"]]


def _add(api, facility_id, *machines):
    body = {"machines": list(machines)}
    return api("POST", f"{facility_id}/machines", body, 201)


def _error_fields(response):
    return [e["field"] for e in response["detail"]["errors"]]


def test_registering_a_shop(client, api, make):
    facility_id = make(manufacturing_processes=["3D Printing", "Laser cutting"])
    result = _add(api, facility_id, FORM, {**MILL, "count": 3, "status": "broken"})

    assert len(result["machines"]) == 4
    assert result["narrowed_processes"] == ["3D Printing"]
    form = result["machines"][0]["machine"]
    assert form["manufacturing_process"] == "3d_printing_resin"
    assert form["x_travel"] == 304.8
    assert form["y_travel"] == 200
    assert form["source"] == {"kind": "api"}
    assert len({m["id"] for m in _machines(api, facility_id)}) == 4

    record = api("GET", facility_id)
    assert record["revision"] == result["revision"]
    assert "cnc_milling" not in record["effective_processes"]
    assert "3d_printing_resin" in record["effective_processes"]


def test_one_bad_machine_registers_none(api, make):
    facility_id = make()
    refused = api(
        "POST",
        f"{facility_id}/machines",
        {
            "machines": [
                FORM,
                {"name": "?", "manufacturing_process": "zzzzqqq"},
                {"manufacturing_process": "CNC Milling", "make": "Haas"},
            ]
        },
        422,
    )
    assert _error_fields(refused) == [
        "machines[1].manufacturing_process",
        "machines[2].name",
    ]
    assert _machines(api, facility_id) == []


@pytest.mark.parametrize(
    "wrong",
    [
        {**MILL, "bed_sise": 300},
        {**MILL, "size": {"lenght": 300}},
        {**MILL, "x_travel": -1},
        {**MILL, "status": "retired"},
        {**MILL, "id": "mine"},
        {**MILL, "count": 51},
        {**MILL, "source": {"kind": "manual", "url": "javascript:alert(1)"}},
    ],
)
def test_a_field_that_cannot_be_stored_is_refused(api, make, wrong):
    facility_id = make()
    api("POST", f"{facility_id}/machines", {"machines": [wrong]}, 422)
    api("POST", f"{facility_id}/machines/draft", wrong, 422)
    assert _machines(api, facility_id) == []


@pytest.mark.parametrize(
    "wrong,field",
    [
        ({"name": "Mill"}, "manufacturing_process"),
        ({**MILL, "name": " "}, "name"),
        ({**MILL, "serial_number": "S", "count": 2}, "serial_number"),
        ({**MILL, "expected_return": "2027-01-10"}, "expected_return"),
        ({**MILL, "size": {"length": 5}, "x_travel": 6}, "size.length"),
        (
            {**MILL, "manufacturing_process": "CNC turning", "size": {"length": 5}},
            "size",
        ),
        ({**MILL, "location": {"strete": "x"}}, "location"),
        ({**MILL, "owner": {"website": "x"}}, "owner"),
    ],
)
def test_a_draft_reports_what_registering_refuses(api, make, wrong, field):
    facility_id = make()
    draft = api("POST", f"{facility_id}/machines/draft", wrong)
    assert [e["field"] for e in draft["errors"]] == [field]
    refused = api("POST", f"{facility_id}/machines", {"machines": [wrong]}, 422)
    assert _error_fields(refused) == [f"machines[0].{field}"]


def test_a_draft_says_what_would_happen_and_stores_nothing(api, make):
    facility_id = make(manufacturing_processes=["3D Printing"])
    before = api("GET", facility_id)["revision"]
    draft = api("POST", f"{facility_id}/machines/draft", FORM)
    assert draft["errors"] == draft["warnings"] == []
    assert draft["missing"] == ["materials_worked"]
    assert "304.8 × 200 × 300 mm" in draft["summary"]
    assert draft["narrowed_processes"] == ["3D Printing"]

    vague = api("POST", f"{facility_id}/machines/draft", MILL)
    assert [w["field"] for w in vague["warnings"]] == ["size"]
    assert "x_travel" in vague["missing"]

    unknown = {"name": "?", "manufacturing_process": "lazer cuting"}
    [error] = api("POST", f"{facility_id}/machines/draft", unknown)["errors"]
    assert "Laser" in error["message"]
    assert api("GET", facility_id)["revision"] == before


def test_at_most_a_hundred_at_once(api, make):
    facility_id = make()
    body = {"machines": [{**MILL, "count": 50}] * 3}
    assert _error_fields(api("POST", f"{facility_id}/machines", body, 422)) == [
        "machines"
    ]


def test_updating_changes_only_what_was_sent(api, make):
    facility_id = make()
    [view] = _add(api, facility_id, {**FORM, "notes": "Belt slips"})["machines"]
    path = f"{facility_id}/machines/{view['machine']['id']}"

    [changed] = api("PATCH", path, {"notes": None, "z_travel": 250})["machines"]
    expected = {**view["machine"], "z_travel": 250}
    del expected["notes"]
    assert changed["machine"] == expected
    assert changed["revision"] != view["revision"]
    assert api("GET", path) == changed

    refused = api("PATCH", path, {"manufacturing_process": None}, 422)
    assert _error_fields(refused) == ["manufacturing_process"]
    api("PATCH", path, {"status": "broken"}, 422)
    # A change that alters nothing still answers with the machine.
    unchanged = api("PATCH", path, {"equipment_type": None})
    assert [m["machine"]["id"] for m in unchanged["machines"]] == [path.split("/")[-1]]
    # Clearing the kind falls back to the process, as when registering.
    api("PATCH", path, {"equipment_type": "printer"})
    [changed] = api("PATCH", path, {"equipment_type": None})["machines"]
    assert changed["machine"]["equipment_type"] == "3d_printing_resin"


def test_an_old_entry_without_a_name_can_still_be_edited(api, make):
    old = {"equipment_type": "saw", "manufacturing_process": "sawing", "x": "kept"}
    facility_id = make(equipment=[old])
    [machine] = _machines(api, facility_id)
    path = f"{facility_id}/machines/{machine['id']}"
    [changed] = api("PATCH", path, {"notes": "Loud"})["machines"]
    assert changed["machine"] == {**machine, "notes": "Loud"}


def test_status_changes(api, make):
    facility_id = make(manufacturing_processes=["3D Printing"])
    result = _add(api, facility_id, FORM, MILL)
    form, mill = (v["machine"]["id"] for v in result["machines"])
    path = f"{facility_id}/machines/{form}"

    down = {"status": "down", "expected_return": "2027-01-10"}
    [first] = api("PUT", f"{path}/status", down)["machines"]
    assert first["machine"]["expected_return"] == "2027-01-10"
    later = {"status": "down", "expected_return": "2027-02-10"}
    [second] = api("PUT", f"{path}/status", later)["machines"]
    # Still down since the first time.
    stamp = "status_changed_at"
    assert second["machine"][stamp] == first["machine"][stamp]

    retired = {"status": "retired", "retired_reason": "sold", "replaced_by": mill}
    result = api("PUT", f"{path}/status", retired)
    assert result["leftover_declarations"] == ["3D Printing"]
    [view] = result["machines"]
    assert "expected_return" not in view["machine"]
    assert view["machine"]["replaced_by"] == mill
    listed = api("GET", f"{facility_id}/machines")["machines"]
    assert [v["machine"]["id"] for v in listed] == [mill]

    back = api("PUT", f"{path}/status", {"status": "operational"})
    assert back["narrowed_processes"] == ["3D Printing"]
    assert not {"retired_reason", "replaced_by"} & back["machines"][0]["machine"].keys()

    for body, field in (
        ({"status": "broken", "expected_return": "2027-01-10"}, "expected_return"),
        ({"status": "down", "retired_reason": "sold"}, "retired_reason"),
        ({"status": "retired", "replaced_by": form}, "replaced_by"),
        ({"status": "retired", "replaced_by": "nobody"}, "replaced_by"),
    ):
        assert _error_fields(api("PUT", f"{path}/status", body, 422)) == [field]


def test_replacing_and_removing(api, make):
    facility_id = make()
    [old] = _add(api, facility_id, FORM)["machines"]
    path = f"{facility_id}/machines/{old['machine']['id']}"

    bad = {"machine": {"name": "?"}}
    refused = api("POST", f"{path}/replace", bad, 422)
    assert _error_fields(refused) == ["machine.manufacturing_process"]
    assert _machines(api, facility_id) == [old["machine"]]

    api("POST", f"{path}/replace", {"machine": {**MILL, "count": 2}}, 422)
    api("POST", f"{path}/replace", {"machine": MILL}, 201)
    retired, new = _machines(api, facility_id)
    assert retired["status"] == "retired"
    assert retired["retired_reason"] == "replaced"
    assert retired["replaced_by"] == new["id"]

    # Removing the successor clears the link to it.
    api("DELETE", f"{facility_id}/machines/{new['id']}")
    [left] = _machines(api, facility_id)
    assert "replaced_by" not in left
    api("DELETE", f"{facility_id}/machines/{new['id']}", status=404)


def test_splitting_a_group(api, make):
    group = {
        "equipment_type": "printer",
        "manufacturing_process": "3D Printing",
        "make": "Prusa",
        "quantity": 3,
        "serial_number": "S",
        "odd": "kept",
    }
    facility_id = make(equipment=[group])
    [machine] = _machines(api, facility_id)
    path = f"{facility_id}/machines/{machine['id']}"
    result = api("POST", f"{path}/split", {})
    machines = _machines(api, facility_id)
    assert [v["machine"] for v in result["machines"]] == machines
    assert len({m["id"] for m in machines} | {machine["id"]}) == 4
    for one in machines:
        assert "quantity" not in one and "serial_number" not in one
        assert one["make"] == "Prusa" and one["odd"] == "kept"
    api("POST", f"{facility_id}/machines/{machines[0]['id']}/split", {}, 422)


def test_removing_leftover_declarations(api, make):
    facility_id = make(manufacturing_processes=["3D Printing", "Laser cutting"])
    path = f"{facility_id}/declared-processes/remove"
    api("POST", path, {"processes": ["3D Printing"]})
    assert api("GET", facility_id)["manufacturing_processes"] == ["Laser cutting"]
    api("POST", path, {"processes": ["3D Printing"]}, 422)


def test_a_change_based_on_an_old_read_is_refused(api, make):
    facility_id = make()
    shop = api("GET", facility_id)["revision"]
    [view] = _add(api, facility_id, FORM)["machines"]
    path = f"{facility_id}/machines/{view['machine']['id']}"
    stale = {"expected_revision": view["revision"]}
    api("PATCH", path, {"notes": "New", **stale})
    now = _machines(api, facility_id)

    api("PATCH", path, {"notes": "Old", **stale}, 412)
    api("PUT", f"{path}/status", {"status": "broken", **stale}, 412)
    api("POST", f"{path}/replace", {"machine": MILL, **stale}, 412)
    api("POST", f"{path}/split", stale, 412)
    api("DELETE", f"{path}?expected_revision={view['revision']}", status=412)
    old_shop = {"expected_revision": shop}
    api("POST", f"{facility_id}/machines", {"machines": [MILL], **old_shop}, 412)
    removal = {"processes": ["x"], **old_shop}
    api("POST", f"{facility_id}/declared-processes/remove", removal, 412)
    edit = {"name": "N", "facility_status": "Active", "location": {}}
    api("PUT", facility_id, {**edit, **old_shop}, 412)
    assert _machines(api, facility_id) == now

    current = api("GET", facility_id)["revision"]
    api("PUT", facility_id, {**edit, "expected_revision": current})
    assert "expected_revision" not in json.dumps(api("GET", facility_id))
    assert _machines(api, facility_id) == now


WRITES = [
    ("POST", "machines/draft", FORM),
    ("POST", "machines", {"machines": [FORM]}),
    ("PATCH", "machines/{m}", {"notes": "x"}),
    ("PUT", "machines/{m}/status", {"status": "broken"}),
    ("POST", "machines/{m}/replace", {"machine": MILL}),
    ("POST", "machines/{m}/split", {}),
    ("DELETE", "machines/{m}", None),
    ("POST", "declared-processes/remove", {"processes": ["x"]}),
]


def test_only_the_creator_may_change_machines(api, make, member):
    facility_id = make()
    [view] = _add(api, facility_id, FORM)["machines"]
    api("PUT", f"{facility_id}/visibility", {"visibility": "public"})
    for visibility, status in (("public", 403), ("private", 404)):
        api("PUT", f"{facility_id}/visibility", {"visibility": visibility})
        for method, path, body in WRITES:
            path = f"{facility_id}/{path.format(m=view['machine']['id'])}"
            api(method, path, body, status, headers=member)
    assert _machines(api, facility_id) == [view["machine"]]


def test_who_sees_machines_and_revisions(api, make, member):
    facility_id = make()
    [view] = _add(api, facility_id, FORM)["machines"]
    path = f"{facility_id}/machines"
    one = f"{path}/{view['machine']['id']}"
    api("PUT", f"{facility_id}/visibility", {"visibility": "public"})

    shown = api("GET", one, headers=member)
    assert shown["revision"] is None
    assert shown["machine"]["name"] == FORM["name"]
    assert "serial_number" not in shown["machine"]
    assert api("GET", path, headers=member)["revision"] is None
    assert api("GET", facility_id, headers=member)["revision"] is None

    hidden = api("GET", path, headers={})
    assert hidden == {"machines": [], "inventory_hidden": True, "revision": None}
    api("GET", one, status=404, headers={})

    api("PUT", f"{facility_id}/visibility", {"visibility": "private"})
    api("GET", path, status=404, headers=member)


def test_the_creator_and_unrelated_fields_survive(api, make, member):
    facility_id = make(description="Kept", typical_products=["brackets"])
    _add(api, facility_id, FORM)
    record = api("GET", facility_id)
    assert record["description"] == "Kept"
    # Still theirs, so still theirs to change.
    _add(api, facility_id, MILL)


@pytest.fixture
def stored_service():
    """An OKWService over one stored record, with storage that yields on each call."""
    from src.core.services.okw_service import OKWService

    def _make(record):
        store = {"okw/f.json": json.dumps(record).encode()}

        class Manager:
            async def get_object(self, key):
                await asyncio.sleep(0)
                return store[key]

            async def put_object(self, key, data):
                await asyncio.sleep(0)
                store[key] = data

        async def ready():
            pass

        async def find(_):
            return "okw/f.json"

        service = OKWService.__new__(OKWService)
        service.storage = type("Storage", (), {"manager": Manager()})()
        service.ensure_initialized = ready
        service._find_key_for_id = find
        return service, lambda: json.loads(store["okw/f.json"])

    return _make


ME = ViewerScope(account_id="me")


def _add_mill(facility):
    return register(facility, [MachineInput(**MILL)])


@pytest.mark.asyncio
async def test_edits_at_the_same_time_all_land(stored_service):
    """Without the lock, each reads the same record and the last save wins."""
    facility_id = uuid4()
    record = {**okw_facility_dict(), "id": str(facility_id), "equipment": []}
    service, stored = stored_service({**record, "ohm_created_by": "me"})
    await asyncio.gather(*(service.edit(facility_id, ME, _add_mill) for _ in range(8)))
    assert len(stored()["equipment"]) == 8
    assert stored()["ohm_created_by"] == "me"


@pytest.mark.asyncio
async def test_a_kitchen_is_not_edited_as_a_workshop(stored_service):
    """It is stored in the same place, and parsing it as a facility loses fields."""
    facility_id = uuid4()
    kitchen = {
        "id": str(facility_id),
        "name": "Kitchen",
        "domain": "cooking",
        "appliances": ["oven"],
        "ohm_created_by": "me",
    }
    service, stored = stored_service(kitchen)
    with pytest.raises(LookupError):
        await service.edit(facility_id, ME, _add_mill)
    assert stored() == kitchen


@pytest.fixture
def ohm(client, creator, monkeypatch):
    """Run an ``ohm`` command against this app instead of a server."""

    async def request(self, method, endpoint, json_data=None, params=None):
        resp = client.request(
            method, endpoint, json=json_data, params=params, headers=creator
        )
        assert resp.status_code < 400, resp.text
        return resp.json()

    monkeypatch.setattr("src.cli.base.APIClient.request", request)
    return lambda *args, **kwargs: CliRunner().invoke(cli, ["okw", *args], **kwargs)


def test_a_whole_shop_from_one_file(api, make, ohm, tmp_path):
    shop = tmp_path / "shop.yaml"
    shop.write_text("""
- name: Form 3L
  manufacturing_process: resin printing
  size: {length: 335, width: 200, height: 300}
- make: Haas
  model: Mini Mill
  manufacturing_process: CNC milling
  count: 2
  status: down
  expected_return: 2027-01-10
""")
    facility_id = make()
    add = ("machine", "add", facility_id, "--file", str(shop))

    asked = ohm(*add, input="n\n")
    assert asked.exit_code != 0
    assert "parts up to 335 × 200 × 300 mm" in asked.output
    assert "Haas Mini Mill × 2" in asked.output
    assert _machines(api, facility_id) == []

    done = ohm(*add, "--yes")
    assert done.exit_code == 0, done.output
    machines = _machines(api, facility_id)
    assert len(machines) == 3
    assert machines[0]["source"] == {"kind": "import"}
    assert machines[1]["expected_return"] == "2027-01-10"

    shop.write_text('[{"name": "?", "manufacturing_process": "zzzzqqq"}]')
    refused = ohm(*add, "--yes")
    assert refused.exit_code != 0
    assert "Nothing was registered" in refused.output
    assert len(_machines(api, facility_id)) == 3


def test_every_machine_command(api, make, ohm):
    facility_id = make(manufacturing_processes=["Laser cutting"])

    def run(*args):
        result = ohm(*args)
        assert result.exit_code == 0, result.output
        return result.output

    details = ("--set", "manufacturing_process=resin printing", "--set", "name=0042")
    assert "Will match" in run("machine", "draft", facility_id, *details)
    run("machine", "add", facility_id, *details, "--size", "12x12in", "--yes")
    [machine] = _machines(api, facility_id)
    assert machine["name"] == "0042"
    assert machine["x_travel"] == 304.8 and "z_travel" not in machine
    assert machine["source"] == {"kind": "manual"}

    target = (facility_id, machine["id"])
    assert machine["id"] in run("machine", "list", facility_id)
    assert machine["id"] in run("machine", "show", *target)
    run("machine", "update", *target, "--set", "z_travel=300", "--set", "make=Acme")
    run("machine", "update", *target, "--set", "make=")
    [machine] = _machines(api, facility_id)
    assert machine["z_travel"] == 300 and "make" not in machine
    run("machine", "status", *target, "down", "--expected-return", "2027-01-10")
    run("machine", "replace", *target, *details)
    old, new = _machines(api, facility_id)
    assert old["replaced_by"] == new["id"]
    assert ohm("machine", "remove", facility_id, new["id"], input="n\n").exit_code != 0
    run("machine", "remove", facility_id, new["id"], "--yes")
    assert len(_machines(api, facility_id)) == 1
    run("declared", "remove", facility_id, "Laser cutting")
    assert api("GET", facility_id)["manufacturing_processes"] == []

    group = {"equipment_type": "x", "manufacturing_process": "3D Printing"}
    grouped = make(equipment=[{**group, "quantity": 2}])
    [machine] = _machines(api, grouped)
    run("machine", "split", grouped, machine["id"])
    assert len(_machines(api, grouped)) == 2


FOOT = {"length": 12, "width": 12, "unit": "in"}


@pytest.fixture
def fit(client, creator, monkeypatch):
    """fit(facility_id, **request): None without a match, else its machine_fit."""
    # Not the live Maps of Making network.
    monkeypatch.setenv("OKW_SOURCE", "storage")

    def _fit(facility_id, **request):
        design = {
            **okh_manifest_dict(),
            "manufacturing_processes": ["resin printing"],
            "parts": [{"name": "case", "tsdc": ["resin printing"]}],
        }
        resp = client.post(
            "/api/match",
            json={"okh_manifest": design, "okw_ids": [facility_id], **request},
            headers=creator,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        nested = "max_depth" in request
        found = data["solution"]["all_trees"] if nested else data["solutions"]
        return next((match["machine_fit"] for match in found), None)

    return _fit


def test_registering_a_machine_changes_who_matches(api, make, fit):
    """The case this release is for: a resin printer that takes 12 x 12 inches."""
    facility_id = make(manufacturing_processes=["3D Printing"])
    size = {"length": 305, "width": 305, "height": 305}
    result = _add(api, facility_id, {**FORM, "size": size})
    machine_id = result["machines"][0]["machine"]["id"]

    assert fit(facility_id, largest_part={**FOOT, "height": 12}) == "verified"
    assert fit(facility_id, largest_part=FOOT) == "unverified"
    assert fit(facility_id, largest_part={**FOOT, "width": 13}) is None
    assert fit(facility_id, largest_part=FOOT, max_depth=1) == "unverified"
    assert fit(facility_id, largest_part={**FOOT, "width": 13}, max_depth=1) is None

    combined = {"allow_facility_combinations": True}
    assert fit(facility_id, largest_part=FOOT, **combined) == "unverified"
    assert fit(facility_id, largest_part={**FOOT, "width": 13}, **combined) is None

    path = f"{facility_id}/machines/{machine_id}/status"
    api("PUT", path, {"status": "broken"})
    assert fit(facility_id) is None
    api("PUT", path, {"status": "operational"})
    assert fit(facility_id) == "unverified"


def test_a_largest_part_needs_two_dimensions(client, creator):
    design = okh_manifest_dict()
    for bad in ({"length": 12}, {"length": 12, "width": 0}, {**FOOT, "unit": "ft"}):
        request = {"okh_manifest": design, "largest_part": bad}
        assert client.post("/api/match", json=request).status_code == 422, bad

        design_id = str(uuid4())
        resp = client.post(
            "/api/match/upload",
            files={"okh_file": ("d.json", json.dumps({**design, "id": design_id}))},
            data={"largest_part": json.dumps(bad)},
            headers=creator,
        )
        assert resp.status_code == 422, resp.text
        stored = client.get(f"/api/okh/{design_id}", headers=creator)
        assert stored.status_code == 404, "a refused upload must store nothing"
