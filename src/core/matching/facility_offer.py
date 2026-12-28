"""What a facility can do now, from its machines and what it declares.

The only place that combines the two. A machine answers for its own process and
every broader one, working or not: a broken resin printer must not be hidden
behind a declared "3D printing". A retired machine answers for nothing.
"""

from dataclasses import dataclass

from ..models.okw import (
    Equipment,
    FacilityStatus,
    MachineStatus,
    ManufacturingFacility,
)
from ..taxonomy import canonical_processes, taxonomy


@dataclass(frozen=True)
class FacilityOffer:
    #: Working machines whose process is in the taxonomy.
    machines: tuple[Equipment, ...]
    #: Declared processes that no machine answers for, as written.
    declared: tuple[str, ...]
    #: Processes of working machines that the taxonomy does not know.
    loose: tuple[str, ...]


def is_open(facility: object) -> bool:
    """Whether the facility can take on work at all. A closed one never matches."""
    return getattr(facility, "facility_status", None) != FacilityStatus.CLOSED


def _with_broader(process: str) -> list[str]:
    """The canonical process, then every broader one. Empty when unknown."""
    canonical = taxonomy.normalize(process)
    return [canonical, *taxonomy.get_ancestors(canonical)] if canonical else []


def facility_offer(facility: ManufacturingFacility) -> FacilityOffer:
    machines: list[Equipment] = []
    loose: list[str] = []
    answered: set[str] = set()
    for machine in facility.equipment:
        if machine.status == MachineStatus.RETIRED:
            continue
        processes = _with_broader(machine.manufacturing_process)
        answered.update(processes)
        if machine.status in (None, MachineStatus.OPERATIONAL):
            if processes:
                machines.append(machine)
            elif machine.manufacturing_process:
                loose.append(machine.manufacturing_process)
    return FacilityOffer(
        machines=tuple(machines),
        declared=tuple(
            process
            for process in facility.manufacturing_processes
            if taxonomy.normalize(process) not in answered
        ),
        loose=tuple(loose),
    )


def effective_processes(facility: ManufacturingFacility) -> list[str]:
    """Canonical ids of what the facility can do now.

    Includes the broader processes a machine covers, so a facility with an FDM
    printer is still found under "3D printing".
    """
    offer = facility_offer(facility)
    return canonical_processes(
        [
            *offer.declared,
            *(
                process
                for machine in offer.machines
                for process in _with_broader(machine.manufacturing_process)
            ),
        ]
    )
