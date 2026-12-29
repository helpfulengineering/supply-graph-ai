"""What a proposed machine is said to match, and how a misspelt process is met."""

import pytest

from src.core.models.machine_registry import MachineInput
from src.core.services.machine_registry import check_machine
from src.core.taxonomy import taxonomy


@pytest.mark.parametrize(
    "process, sizes, ending",
    [
        ("cnc_milling", {"x_travel": 400, "y_travel": 300, "z_travel": 250.5},
         "parts up to 400 × 300 × 250.5 mm."),
        ("laser_cutting", {"size": {"length": 2, "width": 1, "unit": "m"}},
         "parts up to 2000 × 1000 mm."),
        ("cnc_turning", {"turning_capacity": 250, "distance_between_centres": 750},
         "parts up to 250 mm across and 750 mm long."),
        ("cnc_milling", {"x_travel": 400}, "size not verified."),
        ("welding", {}, "Welding."),
    ],
)  # fmt: skip
def test_the_summary_states_the_size_that_counts(process, sizes, ending):
    check = check_machine(
        MachineInput(name="M", manufacturing_process=process, **sizes)
    )
    assert check.errors == []
    assert check.summary.startswith("Will match: ")
    assert check.summary.endswith(ending)


def test_the_summary_says_when_a_machine_will_not_match():
    down = MachineInput(name="M", manufacturing_process="welding", status="down")
    assert check_machine(down).summary.startswith("Will not match while down.")
    unknown = MachineInput(name="M", manufacturing_process="zzzzqqq")
    assert "not known" in check_machine(unknown).summary


def test_suggestions_are_close_and_at_most_five():
    assert "Laser Cutting" in taxonomy.suggest("lazer cuting")
    assert len(taxonomy.suggest("cutting")) <= 5
    assert taxonomy.suggest("zzzzqqq") == []
