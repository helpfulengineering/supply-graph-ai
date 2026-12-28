"""Whether a machine can make a part: process already settled, this compares size.

No I/O and no service state. Everything is in millimetres. Nothing is guessed: a
value we do not have never rejects a machine, it makes the result unverified.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal, Optional

from ..models.okw import Equipment
from ..taxonomy import taxonomy
from ..taxonomy.process_taxonomy import SizeCheck

Outcome = Literal["fits", "unverified", "does_not_fit"]
SizeSource = Literal["design", "request"]

MM_PER_UNIT = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}
_LENGTHS = ("length", "width", "height", "depth", "thickness", "x", "y", "z")
#: Allows for floating-point error only.
_TOLERANCE_MM = 1e-6
_BEST_FIRST: tuple[Outcome, ...] = ("fits", "unverified", "does_not_fit")


@dataclass(frozen=True)
class PartSize:
    """What is known of a part's outer size, in mm."""

    #: At most three, largest first.
    lengths: tuple[float, ...]
    diameter: Optional[float] = None

    @classmethod
    def parse(cls, data: Any) -> Optional["PartSize"]:
        """Read a design's or a request's dimensions. None when no size is known."""
        if not isinstance(data, dict):
            return None
        stated = {str(key).lower(): value for key, value in data.items()}
        factor = MM_PER_UNIT.get(str(stated.get("unit") or "mm").strip().lower())
        values = {
            key: stated[key]
            for key in (*_LENGTHS, "diameter")
            if stated.get(key) is not None
        }
        # More than three lengths cannot be told apart, "units" is not our key, and
        # one value we cannot read makes the others doubtful.
        if (
            factor is None
            or "units" in stated
            or not all(_is_length(value) for value in values.values())
        ):
            return None
        diameter = values.pop("diameter", None)
        if len(values) > 3 or not (values or diameter):
            return None
        return cls(
            lengths=tuple(sorted((v * factor for v in values.values()), reverse=True)),
            diameter=diameter and diameter * factor,
        )

    def box(self) -> tuple[float, ...]:
        """The sides of the box around the part, as far as they are known."""
        if self.diameter and len(self.lengths) < 2:
            sides = (*self.lengths, self.diameter, self.diameter)
            return tuple(sorted(sides, reverse=True))
        return self.lengths


@dataclass(frozen=True)
class MachineFit:
    """How well one machine suits one requirement."""

    outcome: Outcome
    machine_id: Optional[str]
    machine_name: Optional[str]
    #: What could not be compared: machine fields, "part_size" or "thickness".
    unchecked: tuple[str, ...]
    #: Where the part's size came from. None when size plays no part.
    size_source: Optional[SizeSource]
    rule_id: Optional[str]
    reason: str

    def without_machine(self) -> "MachineFit":
        """For someone who may not see the facility's machines."""
        return replace(
            self,
            machine_id=None,
            machine_name=None,
            unchecked=(),
            reason={
                "fits": "A machine at this facility fits. Its details are not shared.",
                "unverified": "A machine at this facility may fit. Its size could not "
                "be verified.",
                "does_not_fit": "No machine at this facility fits.",
            }[self.outcome],
        )

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "unchecked": list(self.unchecked)}


def _is_length(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def machine_name(machine: Equipment) -> str:
    made_by = " ".join(filter(None, (machine.make, machine.model)))
    return machine.name or made_by or machine.equipment_type


def compare_size(
    machine: Equipment, size: Optional[PartSize], check: SizeCheck
) -> tuple[Outcome, tuple[str, ...]]:
    """Whether the machine is large enough, and what could not be checked.

    An unknown side counts as zero and an unknown limit as endless, so a part that
    still does not fit never will.
    """
    if check == "none":
        return "fits", ()
    if check == "turning":
        limits = [
            ("distance_between_centres", machine.distance_between_centres),
            ("turning_capacity", machine.turning_capacity),
        ]
        sides, complete = _on_a_lathe(size)
    else:
        axes = ("x_travel", "y_travel", "z_travel")[: 2 if check == "sheet" else 3]
        # Longest side on the longest axis: if that fails, so does any orientation.
        limits = sorted(
            ((axis, getattr(machine, axis)) for axis in axes),
            key=lambda limit: math.inf if limit[1] is None else limit[1],
            reverse=True,
        )
        sides = size.box() if size else ()
        complete = len(sides) >= len(axes)

    if any(
        limit is not None and side > limit + _TOLERANCE_MM
        for side, (_, limit) in zip(sides, limits)
    ):
        return "does_not_fit", ()
    unchecked = [field for field, limit in limits if limit is None]
    if not complete:
        unchecked.append("part_size")
    outcome: Outcome = "unverified" if unchecked else "fits"
    if check == "sheet":
        unchecked.append("thickness")
    return outcome, tuple(unchecked)


def _on_a_lathe(size: Optional[PartSize]) -> tuple[tuple[float, ...], bool]:
    """A part's length and diameter, and whether both are fully known."""
    if size is None:
        return (), False
    if size.diameter:
        length = size.lengths[0] if size.lengths else 0.0
        return (length, size.diameter), bool(size.lengths)
    length, *others = size.lengths
    # Without a diameter, the round bar the part is cut from must span its corners.
    return (length, math.hypot(*others)), len(others) == 2


def best_fit(
    candidates: Iterable[tuple[Equipment, Outcome, Optional[str]]],
    sizes: Iterable[PartSize],
    source: Optional[SizeSource],
) -> Optional[MachineFit]:
    """The weakest result over ``sizes``, each made on the machine that suits it best.

    A candidate is a machine whose process will do, the best its result can be, and
    the capability rule that allowed it, if any. None without candidates.
    """
    candidates = list(candidates)
    if not candidates:
        return None

    def rank(fit: MachineFit) -> int:
        return _BEST_FIRST.index(fit.outcome)

    return max(
        (
            min((_fit(*candidate, size, source) for candidate in candidates), key=rank)
            for size in (list(sizes) or [None])
        ),
        key=rank,
    )


def _fit(
    machine: Equipment,
    at_best: Outcome,
    rule_id: Optional[str],
    size: Optional[PartSize],
    source: Optional[SizeSource],
) -> MachineFit:
    check = taxonomy.get_size_check(
        taxonomy.normalize(machine.manufacturing_process) or ""
    )
    outcome, unchecked = compare_size(machine, size, check)
    name = machine_name(machine)
    if outcome == "does_not_fit":
        reason = f"{name} is too small for this part."
    elif outcome == "fits" and at_best == "unverified":
        outcome = "unverified"
        reason = f"{name} may do this: the processes could not be compared exactly."
    elif outcome == "unverified":
        reason = f"{name} may fit: size could not be verified."
    elif check != "none":
        reason = f"{name} is large enough."
    else:
        reason = f"{name} does this process."
    return MachineFit(
        outcome=outcome,
        machine_id=machine.id,
        machine_name=name,
        unchecked=unchecked,
        size_source=source if size and check != "none" else None,
        rule_id=rule_id,
        reason=reason,
    )
