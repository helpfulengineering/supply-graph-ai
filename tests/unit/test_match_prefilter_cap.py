"""Which facilities reach heavy matching when there are more than the cap.

The cap must hold on every path: a network of thousands once reached matching
whole when no facility offered a required process. And it must cut the least
likely facilities: the overlap used to be read from a key facilities do not have,
so the first 200 were taken whatever they did, and number 201 could never match.
"""

from __future__ import annotations

import pytest

from src.core.api.routes.match import _prefilter_facilities_by_required_processes
from src.core.models.okw import (
    Equipment,
    FacilityStatus,
    MachineStatus,
    ManufacturingFacility,
)
from tests.record_fixtures import okw_facility_dict


def facility(*processes, machines=(), status=FacilityStatus.ACTIVE):
    made = ManufacturingFacility.from_dict({**okw_facility_dict(), "equipment": []})
    made.manufacturing_processes = list(processes)
    made.equipment = list(machines)
    made.facility_status = status
    return made


def machine(process, status=MachineStatus.OPERATIONAL):
    return Equipment(
        equipment_type="machine", manufacturing_process=process, status=status
    )


def prefilter(facilities, required, cap):
    return _prefilter_facilities_by_required_processes(facilities, required, "r", cap)


@pytest.mark.parametrize("offered", ["knitting", "3d printing"])
@pytest.mark.parametrize("cap, kept", [(25, 25), (None, 60)])
def test_the_cap_holds_with_and_without_overlap(offered, cap, kept):
    facilities = [facility(offered) for _ in range(60)]
    assert len(prefilter(facilities, ["3d printing"], cap)) == kept


def test_an_empty_pool_stays_empty():
    assert prefilter([], ["soldering"], 10) == []


@pytest.mark.parametrize(
    "suitable",
    [
        facility("3D Printing"),
        facility(machines=[machine("3d_printing_resin")]),
    ],
    ids=["declared", "machine"],
)
def test_the_only_suitable_facility_is_found_at_position_201(suitable):
    facilities = [facility("knitting") for _ in range(200)] + [suitable]
    kept = prefilter(facilities, ["3d_printing"], 200)
    assert len(kept) == 200
    assert kept[0] is suitable


def test_a_process_the_taxonomy_lacks_still_counts():
    others = [facility("CNC Milling") for _ in range(2)]
    declared = facility("Zzqx Weaving")
    loose = facility(machines=[machine("zzqx weaving")])
    kept = prefilter([*others, declared, loose], ["zzqx weaving"], 2)
    assert [id(f) for f in kept] == [id(declared), id(loose)]


def test_most_overlap_first_then_the_order_given():
    none, one, other, both = (
        facility("knitting"),
        facility("CNC Milling"),
        facility("Laser cutting"),
        facility("Laser cutting", "CNC Milling"),
    )
    kept = prefilter([none, one, other, both], ["cnc_milling", "laser_cutting"], None)
    assert [id(f) for f in kept] == [id(f) for f in (both, one, other, none)]


def test_a_broken_machine_does_not_count():
    broken = facility(
        "3D Printing", machines=[machine("3d_printing_resin", MachineStatus.BROKEN)]
    )
    working = facility(machines=[machine("3d_printing_resin")])
    assert prefilter([broken, working], ["3d_printing_resin"], 1)[0] is working


def test_a_closed_facility_takes_no_place():
    closed = facility("3D Printing", status=FacilityStatus.CLOSED)
    open_ = facility("knitting")
    kept = prefilter([closed, open_], ["3d_printing"], 1)
    assert len(kept) == 1 and kept[0] is open_
