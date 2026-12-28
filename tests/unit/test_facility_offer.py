"""What a facility can do, from its machines and what it declares."""

import json

import pytest

from src.core.matching.facility_offer import effective_processes, facility_offer
from src.core.models.okw import Equipment, ManufacturingFacility
from src.core.services.okw_service import _local_facility_to_space

pytestmark = pytest.mark.unit


def _facility(declared=(), machines=()):
    """Machines are ``(process, status)`` pairs; status None means not recorded."""
    return ManufacturingFacility.from_dict(
        {
            "id": "33333333-3333-4333-8333-333333333333",
            "name": "Lab",
            "location": {"gps_coordinates": "44.8, -0.5"},
            "manufacturing_processes": list(declared),
            "equipment": [
                {"manufacturing_process": process, "status": status}
                for process, status in machines
            ],
        }
    )


def test_a_facility_without_machines_offers_what_it_declares():
    facility = _facility(["Laser cutting", "sla", "utter nonsense"])

    assert facility_offer(facility).declared == (
        "Laser cutting",
        "sla",
        "utter nonsense",
    )
    assert effective_processes(facility) == ["laser_cutting", "3d_printing_sla"]


@pytest.mark.parametrize("status", [None, "operational"])
def test_a_working_machine_adds_its_process_and_the_broader_ones(status):
    facility = _facility(machines=[("resin printing", status)])

    assert len(facility_offer(facility).machines) == 1
    assert effective_processes(facility) == ["3d_printing_resin", "3d_printing"]


def test_a_machine_does_not_answer_for_more_specific_processes():
    facility = _facility(["sla"], [("3d_printing", "broken")])

    assert effective_processes(facility) == ["3d_printing_sla"]


@pytest.mark.parametrize("status", ["down", "broken"])
@pytest.mark.parametrize("declared", ["SLA 3D Printing", "resin", "3D printing"])
def test_a_machine_that_is_not_working_silences_the_declaration(status, declared):
    facility = _facility([declared], [("sla", status)])

    assert facility_offer(facility).declared == ()
    assert effective_processes(facility) == []


def test_a_retired_machine_lets_the_declaration_count_again():
    facility = _facility(["sla"], [("sla", "retired")])

    assert facility_offer(facility).machines == ()
    assert effective_processes(facility) == ["3d_printing_sla"]


def test_one_broken_machine_does_not_hide_a_working_one():
    facility = _facility(["3d_printing"], [("sla", "broken"), ("fdm", None)])

    assert effective_processes(facility) == ["3d_printing_fdm", "3d_printing"]


def test_an_unknown_process_is_kept_apart_and_only_while_the_machine_works():
    facility = _facility(
        machines=[("glass blowing", None), ("basket weaving", "broken"), ("", None)]
    )

    offer = facility_offer(facility)
    assert offer.machines == ()
    assert offer.loose == ("glass blowing",)
    assert effective_processes(facility) == []


def test_the_map_and_maps_of_making_follow_the_machine():
    working = _facility(["Laser cutting"], [("sla", None)])
    broken = _facility(["Laser cutting"], [("sla", "broken")])

    assert "3d_printing_sla" in _local_facility_to_space(working)["processes"]
    assert _local_facility_to_space(broken)["processes"] == ["laser_cutting"]

    assert working.to_spaceapi_json()["knowsAbout"] == [
        "laser-cutting",
        "3d-printing-sla",
        "3d-printing-resin",
        "3d-printing",
    ]
    document = broken.to_spaceapi_json()
    assert document["knowsAbout"] == ["laser-cutting"]
    assert document["ext_fablab"] == {"capabilities": ["Laser cutting"]}


def _machine_ids(entries, facility_id="33333333-3333-4333-8333-333333333333"):
    facility = ManufacturingFacility.from_dict(
        {"id": facility_id, "equipment": entries}
    )
    return [m.id for m in facility.equipment]


def test_a_machine_without_an_id_always_gets_the_same_one():
    printer = {"make": "Prusa", "model": "MK4"}
    ids = _machine_ids([printer, printer, {"make": "Epilog"}])

    assert len(set(ids)) == 3
    assert _machine_ids([printer, printer, {"make": "Epilog"}]) == ids
    assert _machine_ids([{"model": "MK4", "make": "Prusa", "id": None}]) == ids[:1]
    # Another facility's identical printer is another machine.
    assert _machine_ids([printer], "44444444-4444-4444-8444-444444444444") != ids[:1]


def test_an_assigned_id_survives_a_save_and_an_edit():
    facility = ManufacturingFacility.from_dict({"equipment": [{"make": "Prusa"}]})
    saved = json.loads(json.dumps(facility.to_dict()))
    saved["equipment"][0]["make"] = "Prusa Research"

    [machine] = ManufacturingFacility.from_dict(saved).equipment
    assert machine.id == facility.equipment[0].id


def test_sizes_keep_fractions_and_write_whole_numbers_as_integers():
    machine = Equipment.from_dict(
        {"x_travel": 304.8, "y_travel": 305.0, "z_travel": "12"}
    )

    saved = json.dumps(machine.to_dict())
    assert '"x_travel": 304.8' in saved
    assert '"y_travel": 305,' in saved
    assert '"z_travel": 12' in saved


@pytest.mark.parametrize(
    "key,value",
    [
        ("status", "needs love"),
        ("x_travel", "about a foot"),
        ("x_travel", "nan"),
        ("expected_return", "soon"),
        ("source", "the internet"),
        ("source", {"kind": "rumour"}),
    ],
)
def test_a_value_we_cannot_read_is_kept_and_does_not_block_loading(key, value):
    """Older records may already use these names for something else."""
    machine = Equipment.from_dict({key: value})

    assert getattr(machine, key) is None
    assert machine.to_dict()[key] == value


def test_setting_a_field_replaces_the_value_we_could_not_read():
    machine = Equipment.from_dict({"x_travel": "about a foot"})
    machine.x_travel = 305

    assert machine.to_dict()["x_travel"] == 305
