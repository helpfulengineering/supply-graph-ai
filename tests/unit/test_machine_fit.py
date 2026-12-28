"""Comparing a part with a machine: size only, the process is already settled."""

import pytest

from src.core.matching.machine_fit import PartSize, best_fit
from src.core.models.okw import Equipment


def _machine(process="3d_printing_resin", **fields):
    data = {"equipment_type": "x", "manufacturing_process": process, "name": "M"}
    return Equipment.from_dict({**data, **fields})


def _box(x=None, y=None, z=None, **fields):
    return _machine(x_travel=x, y_travel=y, z_travel=z, **fields)


def _fit(machine, *sizes, at_best="fits"):
    parsed = [PartSize.parse(size) for size in sizes]
    assert None not in parsed
    return best_fit([(machine, at_best, None)], parsed, "design")


FOOT = {"length": 12, "width": 12, "height": 1, "unit": "in"}


@pytest.mark.parametrize(
    "machine, size, outcome, unchecked",
    [
        (_box(305, 305, 305), FOOT, "fits", ()),
        (_box(300, 300, 300), FOOT, "does_not_fit", ()),
        # Exactly as large, after a conversion that does not come out even.
        (_box(304.8, 304.8, 25.4), FOOT, "fits", ()),
        # Any right-angle turn will do.
        (_box(100, 200, 300), {"x": 290, "y": 90, "z": 190}, "fits", ()),
        (_box(100, 200, 300), {"x": 290, "y": 110, "z": 190}, "does_not_fit", ()),
        (_box(100, 200, 300), {"x": 210, "y": 210, "z": 10}, "does_not_fit", ()),
        # Two dimensions only.
        (_box(305, 305, 305), {"x": 12, "y": 12, "unit": "in"}, "unverified", ("part_size",)),
        (_box(300, 300, 300), {"x": 12, "y": 12, "unit": "in"}, "does_not_fit", ()),
        # A machine axis nobody filled in could be any length, but only that one.
        (_box(305, 305), FOOT, "unverified", ("z_travel",)),
        (_box(100, 100), FOOT, "does_not_fit", ()),
        (_box(), FOOT, "unverified", ("x_travel", "y_travel", "z_travel")),
        # Never compared, however small.
        (_machine(bed_size=50), FOOT, "unverified", ("x_travel", "y_travel", "z_travel")),
        (_box(50, 50, 50), FOOT, "does_not_fit", ()),
        # A cylinder takes a square box.
        (_box(100, 60, 40), {"length": 90, "diameter": 50}, "does_not_fit", ()),
        (_box(100, 60, 50), {"length": 90, "diameter": 50}, "fits", ()),
    ],
)  # fmt: skip
def test_box(machine, size, outcome, unchecked):
    fit = _fit(machine, size)
    assert (fit.outcome, fit.unchecked) == (outcome, unchecked)


@pytest.mark.parametrize(
    "size, outcome, unchecked",
    [
        ({"x": 900, "y": 550, "thickness": 3}, "fits", ("thickness",)),
        ({"x": 550, "y": 900}, "fits", ("thickness",)),
        ({"x": 900, "y": 650, "thickness": 3}, "does_not_fit", ()),
        ({"x": 900}, "unverified", ("part_size", "thickness")),
    ],
)
def test_sheet_compares_the_two_largest(size, outcome, unchecked):
    fit = _fit(_box(1000, 600, process="laser_cutting"), size)
    assert (fit.outcome, fit.unchecked) == (outcome, unchecked)


@pytest.mark.parametrize(
    "size, outcome",
    [
        ({"length": 700, "diameter": 240}, "fits"),
        ({"length": 800, "diameter": 240}, "does_not_fit"),
        ({"length": 10, "diameter": 260}, "does_not_fit"),
        ({"diameter": 240}, "unverified"),
        # Cut from round bar: 200 × 200 needs 283 mm across, 150 × 150 needs 212.
        ({"length": 700, "width": 200, "height": 200}, "does_not_fit"),
        ({"length": 700, "width": 150, "height": 150}, "fits"),
        ({"length": 700, "width": 150}, "unverified"),
        ({"length": 700, "width": 260}, "does_not_fit"),
    ],
)
def test_turning(size, outcome):
    lathe = _machine("cnc_turning", turning_capacity=250, distance_between_centres=750)
    assert _fit(lathe, size).outcome == outcome


def test_size_plays_no_part_in_other_processes():
    fit = _fit(_machine("welding"), FOOT)
    assert (fit.outcome, fit.unchecked, fit.size_source) == ("fits", (), None)


@pytest.mark.parametrize(
    "data",
    [
        None,
        "300x200",
        {},
        {"unit": "mm"},
        {"length": 12, "width": 12, "unit": "furlong"},
        {"length": 12, "width": 12, "units": "in"},
        {"length": 0, "width": 12},
        {"length": -1, "width": 12},
        {"length": "12", "width": 12},
        {"length": True, "width": 12},
        {"length": float("nan"), "width": 12},
        {"length": 1, "width": 2, "height": 3, "thickness": 4},
    ],
)
def test_a_size_we_cannot_read_is_unknown(data):
    assert PartSize.parse(data) is None


def test_without_a_size_nothing_is_verified():
    fit = _fit(_box(300, 300, 300))
    assert (fit.outcome, fit.unchecked) == ("unverified", ("part_size",))
    assert fit.size_source is None


def test_each_size_needs_some_machine_and_the_weakest_result_counts():
    small, large = _box(100, 100, 100, name="S"), _box(300, 300, 300, name="L")
    flat, tall = {"x": 90, "y": 90, "z": 9}, {"x": 9, "y": 9, "z": 290}
    both = [(small, "fits", None), (large, "fits", None)]

    def fit(*sizes):
        return best_fit(both, [PartSize.parse(s) for s in sizes], "design")

    assert fit(flat).machine_name == "S"
    assert fit(flat, tall).outcome == "fits"
    assert fit(flat, tall, {"x": 400}).outcome == "does_not_fit"


def test_a_loosely_related_machine_is_unverified_at_best():
    assert _fit(_box(305, 305, 305), FOOT, at_best="unverified").outcome == "unverified"
    assert _fit(_box(1, 1, 1), FOOT, at_best="unverified").outcome == "does_not_fit"


def test_no_candidates_no_answer():
    assert best_fit([], [], None) is None
