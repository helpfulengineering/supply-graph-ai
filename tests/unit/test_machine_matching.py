"""How a facility's machines and declarations decide a match."""

import copy
from uuid import uuid4

import pytest
import pytest_asyncio

from src.core.matching.machine_fit import PartSize
from src.core.models.okh import OKHManifest
from src.core.models.okw import ManufacturingFacility
from src.core.services.matching_service import MatchingService
from tests.record_fixtures import (
    okh_manifest_dict,
    okh_nested_assembly_dict,
    okw_facility_dict,
)

FOOT = {"length": 12, "width": 12, "height": 12, "unit": "in"}


@pytest_asyncio.fixture
async def service():
    service = MatchingService()
    await service.initialize()
    return service


def shop(*machines, declared=(), **fields):
    """A facility. A machine is a process, or a dict of its fields."""
    return ManufacturingFacility.from_dict(
        {
            **okw_facility_dict(),
            "id": str(uuid4()),
            "manufacturing_processes": list(declared),
            "equipment": [
                {
                    "equipment_type": "x",
                    **({"manufacturing_process": m} if isinstance(m, str) else m),
                }
                for m in machines
            ],
            **fields,
        }
    )


def machine(process, size=None, **fields):
    axes = {f"{axis}_travel": size for axis in "xyz"} if size else {}
    return {"manufacturing_process": process, **axes, **fields}


def design(*processes, parts=()):
    """Parts are ``(process, outer_dimensions)``."""
    return OKHManifest.from_dict(
        {
            **okh_manifest_dict(),
            "manufacturing_processes": list(processes),
            "parts": [
                {"name": f"part {i}", "tsdc": [process], "outer_dimensions": size}
                for i, (process, size) in enumerate(parts)
            ],
        }
    )


async def verdict(service, facility, manifest):
    """None without a match, else its ``machine_fit``."""
    found = await service.find_matches_with_manifest(manifest, [facility])
    return next(iter(found)).machine_fit if found else None


@pytest.mark.parametrize(
    "process, offered, expected",
    [
        ("3d_printing_sla", "3d_printing_sla", "unverified"),
        ("3d_printing_sla", "3d_printing_fdm", None),
        ("resin", "3d_printing_fdm", None),
        ("resin", "3d_printing_sla", "unverified"),
        ("3d_printing", "3d_printing_fdm", "unverified"),
        ("3d_printing_sla", "3d_printing", "unverified"),
        ("cnc_milling", "cnc_turning", None),
        ("welding", "welding", "not_applicable"),
        # A capability rule allows it, though the taxonomy does not relate them.
        ("post-processing", "deburring", "not_applicable"),
    ],
)
@pytest.mark.asyncio
async def test_a_machine_is_held_to_the_taxonomy(service, process, offered, expected):
    assert await verdict(service, shop(offered), design(process)) == expected


@pytest.mark.asyncio
async def test_the_rule_that_allowed_a_machine_is_cited(service):
    explanation = await service.get_match_explanation(
        design("post-processing"), shop("deburring")
    )
    [detail] = explanation.requirement_matches
    assert detail.machine_fit.rule_id == detail.rule_id == "deburring_capability"


@pytest.mark.asyncio
async def test_a_process_nobody_knows_is_compared_as_before_and_unverified(service):
    manifest = design("Laser engraving of slate")
    assert await verdict(service, shop("laser_cutting"), manifest) == "unverified"
    assert await verdict(service, shop("welding"), manifest) is None


@pytest.mark.parametrize("status", [None, "operational", "down", "broken", "retired"])
@pytest.mark.asyncio
async def test_only_a_working_machine_matches(service, status):
    fields = {"status": status} if status else {}
    facility = shop(machine("3d_printing_sla", **fields))
    found = await verdict(service, facility, design("resin"))
    assert (found is not None) == (status in (None, "operational"))


@pytest.mark.parametrize("declared", ["3d_printing_sla", "3D printing"])
@pytest.mark.asyncio
async def test_a_broken_machine_is_not_hidden_behind_a_declaration(service, declared):
    def facility(status):
        return shop(machine("3d_printing_sla", status=status), declared=[declared])

    assert await verdict(service, facility("broken"), design("resin")) is None
    # A machine that is gone answers for nothing, so the declaration counts again.
    assert await verdict(service, facility("retired"), design("resin"))


@pytest.mark.asyncio
async def test_a_closed_facility_never_matches(service):
    manifest = design("resin")
    for status, matches in (
        ("Active", True),
        ("Temporary Closure", True),
        ("Closed", False),
    ):
        facility = shop("3d_printing_sla", facility_status=status)
        assert bool(await verdict(service, facility, manifest)) is matches, status
        composite = await service.find_composite_matches_with_manifest(
            manifest, [facility]
        )
        assert bool(composite) is matches, status
        nested = await service.match_with_nested_components(
            OKHManifest.from_dict(okh_nested_assembly_dict()), [facility], max_depth=2
        )
        assert bool(next(iter(nested)).all_trees) is matches, status


@pytest.mark.parametrize(
    "size, expected", [(305, "verified"), (300, None), (None, "unverified")]
)
@pytest.mark.asyncio
async def test_a_part_must_fit_the_machine(service, size, expected):
    facility = shop(machine("3d_printing_sla", size))
    manifest = design("resin", parts=[("resin", FOOT)])
    assert await verdict(service, facility, manifest) == expected


@pytest.mark.asyncio
async def test_the_assembled_size_is_not_a_part(service):
    manifest = design("resin")
    record = manifest.to_dict()
    record["manufacturing_specs"] = {"outer_dimensions": {"length": 5000}}
    facility = shop(machine("3d_printing_sla", 100))
    assert await verdict(service, facility, OKHManifest.from_dict(record))


@pytest.mark.asyncio
async def test_a_part_without_a_size_does_not_borrow_one(service):
    manifest = design("resin", parts=[("resin", FOOT), ("resin", None)])
    explanation = await service.get_match_explanation(
        manifest, shop(machine("3d_printing_sla", 305))
    )
    found = {
        d.requirement_part_name: d.machine_fit.outcome
        for d in explanation.requirement_matches
    }
    assert found == {None: "fits", "part 0": "fits", "part 1": "unverified"}


@pytest.mark.asyncio
async def test_a_known_size_that_is_only_declared_is_unverified(service):
    declared = shop(declared=["resin"])
    sized = design("resin", parts=[("resin", FOOT)])
    assert await verdict(service, declared, sized) == "unverified"
    assert await verdict(service, declared, design("resin")) == "not_applicable"


@pytest.mark.asyncio
async def test_a_partial_match_shows_every_unmet_requirement(service):
    """Three of five is enough to match, and the other two are named."""
    manifest = design(
        "welding",
        "assembly",
        "painting",
        "laser_cutting",
        "resin",
        parts=[],
    )
    facility = shop(
        "welding", "assembly", "painting", machine("3d_printing_sla", status="down")
    )
    assert await verdict(service, facility, manifest) == "not_applicable"
    explanation = await service.get_match_explanation(manifest, facility)
    assert explanation.missing_capabilities == ["laser_cutting", "resin"]


@pytest.mark.asyncio
async def test_the_explanation_says_a_machine_is_too_small(service):
    facility = shop(machine("3d_printing_sla", 300, name="Form 3L"))
    manifest = design("resin", parts=[("resin", FOOT)])
    explanation = await service.get_match_explanation(manifest, facility)
    assert "Form 3L is too small" in explanation.to_human_readable()

    explanation.hide_machines()
    text = f"{explanation.to_dict()}{explanation.to_human_readable()}"
    assert "No machine at this facility fits." in text
    assert "Form 3L" not in text and facility.equipment[0].id not in text


@pytest.mark.asyncio
async def test_composite_matching_uses_machines(service):
    printer, laser = shop(machine("3d_printing_sla", 305)), shop("laser_cutting")
    small = shop(machine("3d_printing_sla", 300))
    manifest = design("resin", "laser_cutting", parts=[("resin", FOOT)])
    found = await service.find_composite_matches_with_manifest(
        manifest, [small, printer, laser]
    )
    best = max(found, key=lambda s: s.metadata["coverage_ratio"])
    assert best.metadata["coverage_complete"]
    assert {t.okw_reference for t in best.all_trees} == {str(printer.id), str(laser.id)}


@pytest.mark.asyncio
async def test_a_component_is_compared_by_its_own_size(service):
    manifest = design(
        "resin", parts=[("resin", FOOT), ("resin", {"x": 10, "y": 10, "z": 10})]
    )
    small = shop(machine("3d_printing_sla", 300))
    [nested] = await service.match_with_nested_components(
        manifest, [small], max_depth=1
    )
    scores = {t.component_name: t.confidence_score for t in nested.all_trees}
    assert scores == {"part 0": 0.0, "part 1": 1.0}


@pytest.mark.asyncio
async def test_reverse_matching_uses_machines(service):
    big = design("resin", parts=[("resin", FOOT)])
    small = copy.deepcopy(big)
    small.id, small.parts[0].outer_dimensions = uuid4(), {"x": 9, "y": 9, "z": 9}
    found = await service.find_designs_for_facility(
        shop(machine("3d_printing_sla", 300)), [big, small]
    )
    assert [d["okh_id"] for d in found] == [str(small.id)]


@pytest.mark.asyncio
async def test_at_equal_scores_an_unverified_size_ranks_last(service):
    manifest = design("resin", parts=[("resin", FOOT)])
    unknown, known = shop("3d_printing_sla"), shop(machine("3d_printing_sla", 305))
    found = await service.find_matches_with_manifest(manifest, [unknown, known])
    ranked = sorted(found, key=lambda s: s.rank_key, reverse=True)
    assert ranked[0].score == ranked[1].score
    assert [s.machine_fit for s in ranked] == ["verified", "unverified"]


FOOT_PART = PartSize.parse({"length": 12, "width": 12, "unit": "in"})


@pytest.mark.parametrize(
    "size, design_size, expected",
    [
        (305, None, "unverified"),  # The height was not given.
        (300, None, None),
        (300, {"x": 9, "y": 9, "z": 9}, "verified"),  # The design knows better.
        (305, {"x": 400, "y": 9, "z": 9}, None),
    ],
)
@pytest.mark.asyncio
async def test_a_largest_part_stands_in_for_a_missing_size(
    service, size, design_size, expected
):
    facility = shop(machine("3d_printing_sla", size))
    manifest = design("resin", parts=[("resin", design_size)] if design_size else [])
    for found in (
        await service.find_matches_with_manifest(
            manifest, [facility], largest_part=FOOT_PART
        ),
        await service.find_composite_matches_with_manifest(
            manifest, [facility], largest_part=FOOT_PART
        ),
    ):
        assert [s.machine_fit for s in found] == ([expected] if expected else [])

    explanation = await service.get_match_explanation(
        manifest, facility, largest_part=FOOT_PART
    )
    sources = {d.machine_fit.size_source for d in explanation.requirement_matches}
    assert sources == {"design" if design_size else "request"}


@pytest.mark.asyncio
async def test_a_largest_part_applies_to_components(service):
    manifest = design("resin", parts=[("resin", None)])
    small = shop(machine("3d_printing_sla", 300))
    scores = []
    for largest_part in (None, FOOT_PART):
        [nested] = await service.match_with_nested_components(
            manifest, [small], max_depth=1, largest_part=largest_part
        )
        scores.append([t.confidence_score for t in nested.all_trees])
    assert scores == [[1.0], [0.0]]
