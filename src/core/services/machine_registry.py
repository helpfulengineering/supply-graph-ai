"""Changing the machines of a facility: the rules, without storage.

Each change takes a facility and returns a new one. ``OKWService.edit`` loads it,
applies the change and saves it.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ..matching.facility_offer import facility_offer
from ..matching.machine_fit import MM_PER_UNIT
from ..models.machine_registry import (
    MachineDetails,
    MachineInput,
    MachineIssue,
    MachineStatusBody,
    ReplaceMachineBody,
    UpdateMachineBody,
)
from ..models.okw import (
    Agent,
    Equipment,
    Location,
    MachineStatus,
    ManufacturingFacility,
    RetiredReason,
)
from ..taxonomy import taxonomy

_SIZE_AXES = {"length": "x_travel", "width": "y_travel", "height": "z_travel"}
#: Which fields hold the size that matters, by the process's size check.
_SIZE_FIELDS = {
    "box": ("x_travel", "y_travel", "z_travel"),
    "sheet": ("x_travel", "y_travel"),
    "turning": ("turning_capacity", "distance_between_centres"),
    "none": (),
}
#: A stored group larger than this is a mistake, not a room full of machines.
_MAX_SPLIT = 100
#: Not OKW fields: they say how to register, not what the machine is.
_NOT_STORED = {"size", "count", "expected_revision"}


class MachineErrors(ValueError):
    """The request cannot be carried out as sent."""

    def __init__(self, *errors: MachineIssue) -> None:
        super().__init__("; ".join(f"{e.field}: {e.message}" for e in errors))
        self.errors = list(errors)


class RevisionConflict(Exception):
    """The record changed since the caller read it."""


@dataclass(frozen=True)
class MachineCheck:
    """One proposed machine, and what is wrong with it."""

    machine: Equipment
    errors: list[MachineIssue]
    warnings: list[MachineIssue]
    missing: list[str]
    summary: str


# --- Checking -----------------------------------------------------------------


def _stored_values(
    details: MachineDetails,
) -> tuple[dict[str, Any], list[MachineIssue]]:
    """The OKW fields that were sent, as they are stored, and what is wrong."""
    errors: list[MachineIssue] = []

    def wrong(field: str, message: str) -> None:
        errors.append(MachineIssue(field=field, message=message))

    values = details.model_dump(mode="json", exclude_unset=True, exclude=_NOT_STORED)

    for name in ("name", "make", "model", "serial_number"):
        if isinstance(values.get(name), str):
            values[name] = values[name].strip() or None

    process = values.get("manufacturing_process")
    if process:
        canonical = taxonomy.normalize(process)
        if canonical:
            values["manufacturing_process"] = canonical
        else:
            close = ", ".join(taxonomy.suggest(process))
            wrong(
                "manufacturing_process",
                f"'{process}' is not a known process."
                + (f" Did you mean: {close}?" if close else ""),
            )

    for name, kind in (("location", Location), ("owner", Agent)):
        unknown = set(values.get(name) or {}) - {f.name for f in fields(kind)}
        if unknown:
            wrong(name, f"Unknown fields: {', '.join(sorted(unknown))}")
    if values.get("owner") and not values["owner"].get("name"):
        wrong("owner", "An owner needs a name.")

    if details.size:
        for axis, field in _SIZE_AXES.items():
            length = getattr(details.size, axis)
            if length is None:
                continue
            if values.get(field) is not None:
                wrong(f"size.{axis}", f"Give either this or {field}, not both.")
            values[field] = round(length * MM_PER_UNIT[details.size.unit], 6)
    return values, errors


def _build(values: dict[str, Any]) -> Equipment:
    process = values.get("manufacturing_process") or ""
    return Equipment.from_dict(
        {
            **values,
            "manufacturing_process": process,
            "equipment_type": values.get("equipment_type") or process,
        }
    )


def _identity_error(machine: Equipment) -> list[MachineIssue]:
    if machine.name or (machine.make and machine.model):
        return []
    message = "Give the machine a name, or both a make and a model."
    return [MachineIssue(field="name", message=message)]


def _size_check(machine: Equipment) -> str:
    return taxonomy.get_size_check(machine.manufacturing_process)


def _turning_size_error(
    details: MachineDetails, machine: Equipment
) -> list[MachineIssue]:
    if details.size and _size_check(machine) == "turning":
        message = "Turning uses turning_capacity and distance_between_centres instead."
        return [MachineIssue(field="size", message=message)]
    return []


def _summary(machine: Equipment) -> str:
    process = taxonomy.get_display_name(machine.manufacturing_process)
    sizes = [getattr(machine, field) for field in _SIZE_FIELDS[_size_check(machine)]]
    text = process
    if sizes and None in sizes:
        text += ", size not verified"
    elif _size_check(machine) == "turning":
        text += f", parts up to {sizes[0]:g} mm across and {sizes[1]:g} mm long"
    elif sizes:
        text += f", parts up to {' × '.join(f'{size:g}' for size in sizes)} mm"
    if machine.status in (None, MachineStatus.OPERATIONAL):
        return f"Will match: {text}."
    return f"Will not match while {machine.status.value}. Then: {text}."


def check_machine(details: MachineInput) -> MachineCheck:
    """What this machine would be stored as, and whether it may be."""
    values, errors = _stored_values(details)
    values.setdefault("source", {"kind": "api"})
    known = taxonomy.get_definition(values.get("manufacturing_process") or "")
    machine = _build(values)
    if not details.manufacturing_process:
        errors.append(
            MachineIssue(
                field="manufacturing_process", message="Say what the machine does."
            )
        )
    errors += _identity_error(machine) + _turning_size_error(details, machine)
    if details.expected_return and details.status != "down":
        errors.append(
            MachineIssue(field="expected_return", message="Only goes with down.")
        )
    if details.serial_number and details.count > 1:
        errors.append(
            MachineIssue(
                field="serial_number",
                message="Several machines cannot share one. Register them one by one.",
            )
        )

    no_size = [f for f in _SIZE_FIELDS[_size_check(machine)] if not getattr(machine, f)]
    warnings = []
    if no_size:
        message = (
            f"Without {', '.join(no_size)}, matches are marked 'size not verified'."
        )
        warnings.append(MachineIssue(field="size", message=message))
    useful = ("make", "model", "materials_worked")
    return MachineCheck(
        machine=machine,
        errors=errors,
        warnings=warnings,
        missing=[*no_size, *(f for f in useful if not getattr(machine, f))],
        summary=(
            _summary(machine) if known else "Will not match: the process is not known."
        ),
    )


# --- Finding ------------------------------------------------------------------


def expect_revision(record: Any, expected: str | None) -> None:
    if expected is not None and expected != record.revision():
        raise RevisionConflict("It changed since you read it. Read it again.")


def _to_change(
    facility: ManufacturingFacility, machine_id: str, expected_revision: str | None
) -> Equipment:
    for machine in facility.equipment:
        if machine.id == machine_id:
            expect_revision(machine, expected_revision)
            return machine
    raise LookupError(f"No machine {machine_id} in this facility")


# --- Changing -----------------------------------------------------------------


def _swap(
    facility: ManufacturingFacility, old: Equipment, *new: Equipment
) -> ManufacturingFacility:
    """The facility with ``new`` where ``old`` was. Links to a gone ID are cleared."""
    machines = [
        m for entry in facility.equipment for m in (new if entry is old else (entry,))
    ]
    ids = {m.id for m in machines}
    return replace(
        facility,
        equipment=[
            (
                replace(m, replaced_by=None)
                if m.replaced_by and m.replaced_by not in ids
                else m
            )
            for m in machines
        ],
    )


def _new_machine(details: MachineInput, prefix: str = "") -> Equipment:
    check = check_machine(details)
    if check.errors:
        raise MachineErrors(
            *(
                MachineIssue(field=prefix + e.field, message=e.message)
                for e in check.errors
            )
        )
    return check.machine


def _entered(machine: Equipment) -> Equipment:
    return replace(machine, id=str(uuid4()), status_changed_at=_now())


def _now() -> datetime:
    return datetime.now(timezone.utc)


def register(
    facility: ManufacturingFacility, proposed: list[MachineInput]
) -> ManufacturingFacility:
    """All of them, or none."""
    errors: list[MachineIssue] = []
    added: list[Equipment] = []
    for i, details in enumerate(proposed):
        try:
            machine = _new_machine(details, f"machines[{i}].")
        except MachineErrors as e:
            errors += e.errors
        else:
            added += [_entered(machine) for _ in range(details.count)]
    total = sum(details.count for details in proposed)
    if total > 100:
        message = f"At most 100 machines at a time, and this is {total}."
        errors.append(MachineIssue(field="machines", message=message))
    if errors:
        raise MachineErrors(*errors)
    return replace(facility, equipment=[*facility.equipment, *added])


def update(
    facility: ManufacturingFacility, machine_id: str, body: UpdateMachineBody
) -> ManufacturingFacility:
    old = _to_change(facility, machine_id, body.expected_revision)
    values, errors = _stored_values(body)
    if "manufacturing_process" in values and not values["manufacturing_process"]:
        message = "A machine needs a process."
        errors.append(MachineIssue(field="manufacturing_process", message=message))
    new = _build({**old.to_dict(), **values})
    # Only what was sent is judged: older entries may have no name to begin with.
    if values.keys() & {"name", "make", "model"}:
        errors += _identity_error(new)
    errors += _turning_size_error(body, new)
    if errors:
        raise MachineErrors(*errors)
    return _swap(facility, old, new)


def _with_status(old: Equipment, status: MachineStatus, **details: Any) -> Equipment:
    changed = status != (old.status or MachineStatus.OPERATIONAL)
    return replace(
        old,
        status=status,
        status_changed_at=_now() if changed else old.status_changed_at,
        **{
            "expected_return": None,
            "retired_reason": None,
            "replaced_by": None,
            **details,
        },
    )


def change_status(
    facility: ManufacturingFacility, machine_id: str, body: MachineStatusBody
) -> ManufacturingFacility:
    old = _to_change(facility, machine_id, body.expected_revision)
    errors = [
        MachineIssue(field=name, message=f"Only goes with {status.value}.")
        for name, status in (
            ("expected_return", MachineStatus.DOWN),
            ("retired_reason", MachineStatus.RETIRED),
            ("replaced_by", MachineStatus.RETIRED),
        )
        if getattr(body, name) is not None and body.status != status
    ]
    others = {m.id for m in facility.equipment} - {machine_id}
    if body.replaced_by is not None and body.replaced_by not in others:
        message = "Must be another machine in this facility."
        errors.append(MachineIssue(field="replaced_by", message=message))
    if errors:
        raise MachineErrors(*errors)
    new = _with_status(
        old,
        body.status,
        expected_return=body.expected_return,
        retired_reason=body.retired_reason,
        replaced_by=body.replaced_by,
    )
    return _swap(facility, old, new)


def replace_machine(
    facility: ManufacturingFacility, machine_id: str, body: ReplaceMachineBody
) -> ManufacturingFacility:
    """Retire one machine and register its successor, in one save."""
    old = _to_change(facility, machine_id, body.expected_revision)
    if body.machine.count != 1:
        message = "One machine replaces one machine."
        raise MachineErrors(MachineIssue(field="machine.count", message=message))
    new = _entered(_new_machine(body.machine, "machine."))
    retired = _with_status(
        old,
        MachineStatus.RETIRED,
        retired_reason=RetiredReason.REPLACED,
        replaced_by=new.id,
    )
    return _swap(facility, old, retired, new)


def split(
    facility: ManufacturingFacility, machine_id: str, expected_revision: str | None
) -> ManufacturingFacility:
    """One entry per machine, for a group recorded with a quantity."""
    old = _to_change(facility, machine_id, expected_revision)
    if not isinstance(old.quantity, int) or not 1 < old.quantity <= _MAX_SPLIT:
        message = f"Only a group of 2 to {_MAX_SPLIT} can be split."
        raise MachineErrors(MachineIssue(field="quantity", message=message))
    single = replace(old, quantity=None, serial_number=None)
    new = [replace(single, id=str(uuid4())) for _ in range(old.quantity)]
    return _swap(facility, old, *new)


def deregister(
    facility: ManufacturingFacility, machine_id: str, expected_revision: str | None
) -> ManufacturingFacility:
    return _swap(facility, _to_change(facility, machine_id, expected_revision))


def remove_declared(
    facility: ManufacturingFacility, processes: list[str]
) -> ManufacturingFacility:
    unknown = set(processes) - set(facility.manufacturing_processes)
    if unknown:
        message = f"Not declared by this facility: {', '.join(sorted(unknown))}"
        raise MachineErrors(MachineIssue(field="processes", message=message))
    kept = [p for p in facility.manufacturing_processes if p not in processes]
    return replace(facility, manufacturing_processes=kept)


# --- Side effects to report ---------------------------------------------------


def answered_only_in(
    facility: ManufacturingFacility, other: ManufacturingFacility
) -> list[str]:
    """Processes both declare, and that a machine answers for in ``facility`` alone."""
    counted = facility_offer(facility).declared
    return [
        process
        for process in facility_offer(other).declared
        if process not in counted and process in facility.manufacturing_processes
    ]
