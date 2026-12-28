"""What clients send and receive when they manage a facility's machines.

The published API description is the contract for importers, so every field here
says what it means and in which unit.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .okw import MachineSourceKind, MachineStatus, RetiredReason

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class _Strict(BaseModel):
    """Refuses unknown keys, so a misspelt size is not lost without a word."""

    model_config = ConfigDict(extra="forbid")


class MachineSize(_Strict):
    """The largest part the machine takes, in the unit of your choice."""

    length: Positive | None = Field(default=None, description="Along X")
    width: Positive | None = Field(default=None, description="Along Y")
    height: Positive | None = Field(default=None, description="Along Z")
    unit: Literal["mm", "cm", "m", "in"] = "mm"


class MachineMaterial(_Strict):
    material_type: str
    manufacturer: str | None = None
    brand: str | None = None
    supplier_location: dict[str, Any] | None = None


class MachineSourceInput(_Strict):
    """Where these details came from. The URL is shown, never fetched."""

    kind: MachineSourceKind
    url: str | None = Field(default=None, pattern=r"^https?://\S+$")


class MachineDetails(_Strict):
    """What can be said about one machine, under its OKW names."""

    name: str | None = Field(
        default=None,
        description="What people at the facility call it. Needed unless both make "
        "and model are given.",
    )
    manufacturing_process: str | None = Field(
        default=None,
        description="What it does. Any name GET /api/taxonomy knows; stored as the "
        "canonical ID. Required to register.",
    )
    equipment_type: str | None = Field(
        default=None, description="Kind of equipment. Defaults to the process."
    )
    make: str | None = None
    model: str | None = None
    serial_number: str | None = Field(
        default=None, description="Shown only to the facility's creator"
    )
    location: dict[str, Any] | None = Field(
        default=None,
        description="Where it stands, as an OKW location. Shown only to the "
        "facility's creator.",
    )
    owner: dict[str, Any] | None = Field(
        default=None,
        description="Who owns it, as an OKW agent. Shown only to the facility's "
        "creator.",
    )
    notes: str | None = Field(
        default=None, description="Shown only to the facility's creator"
    )
    condition: str | None = Field(
        default=None, description="Free text. Never affects matching."
    )
    size: MachineSize | None = Field(
        default=None,
        description="Shorthand for x_travel, y_travel and z_travel. Not for turning, "
        "which uses turning_capacity and distance_between_centres.",
    )
    x_travel: Positive | None = Field(default=None, description="mm")
    y_travel: Positive | None = Field(default=None, description="mm")
    z_travel: Positive | None = Field(default=None, description="mm")
    turning_capacity: Positive | None = Field(
        default=None, description="Largest diameter a lathe takes (swing), mm"
    )
    distance_between_centres: Positive | None = Field(
        default=None, description="Longest part a lathe takes, mm"
    )
    bed_size: Positive | None = Field(
        default=None, description="mm. Shown, never compared with a part."
    )
    build_volume: Positive | None = Field(
        default=None, description="mm³. Shown, never compared with a part."
    )
    working_surface: Positive | None = Field(
        default=None, description="mm. Shown, never compared with a part."
    )
    axes: int | None = Field(default=None, gt=0)
    laser_power: Positive | None = Field(default=None, description="W")
    power_rating: int | None = Field(default=None, gt=0, description="W")
    nozzle_size: Positive | None = Field(default=None, description="mm")
    materials_worked: list[MachineMaterial] | None = None
    throughput: str | None = None
    tolerance_class: str | None = Field(default=None, description="ISO 2768")
    maintenance_schedule: str | None = None
    usage_levels: str | None = None
    current_firmware: str | None = None
    computer_controlled: bool | None = None
    extraction_system: bool | None = None
    uninterrupted_power_supply: bool | None = None
    source: MachineSourceInput | None = None


class MachineInput(MachineDetails):
    """One machine to register, or several identical ones."""

    status: Literal["operational", "down", "broken"] = Field(
        default="operational",
        description="Only an operational machine counts towards what the facility "
        "can do",
    )
    expected_return: date | None = Field(default=None, description="Only with down")
    count: int = Field(
        default=1,
        ge=1,
        le=50,
        description="Register this many identical machines, each its own entry",
    )


_REVISION = (
    "Refuse with 412 unless the {} still has this revision. Leave it out to skip "
    "the check."
)
FacilityRevision = Annotated[
    str | None, Field(default=None, description=_REVISION.format("facility"))
]
MachineRevision = Annotated[
    str | None, Field(default=None, description=_REVISION.format("machine"))
]


class RegisterMachinesBody(_Strict):
    machines: list[MachineInput] = Field(min_length=1, max_length=100)
    expected_revision: FacilityRevision


class UpdateMachineBody(MachineDetails):
    """The details to change. Null clears a field; one left out is kept."""

    expected_revision: MachineRevision


class MachineStatusBody(_Strict):
    status: MachineStatus
    expected_return: date | None = Field(
        default=None,
        description="Only with down. For information: the status does not change by "
        "itself on this date.",
    )
    retired_reason: RetiredReason | None = Field(
        default=None, description="Only with retired"
    )
    replaced_by: str | None = Field(
        default=None,
        description="Only with retired: the ID of another machine in this facility",
    )
    expected_revision: MachineRevision


class ReplaceMachineBody(_Strict):
    machine: MachineInput = Field(description="The new machine. Its count must be 1.")
    expected_revision: MachineRevision


class SplitMachineBody(_Strict):
    expected_revision: MachineRevision


class RemoveDeclaredProcessesBody(_Strict):
    processes: list[str] = Field(
        min_length=1, description="As written in the facility's manufacturing_processes"
    )
    expected_revision: FacilityRevision


class MachineIssue(BaseModel):
    field: str
    message: str


class MachineDraftResponse(BaseModel):
    """What registering this machine would do. Nothing has been stored.

    An importer returns this same shape. It lists what it could not find in
    ``missing``; it does not guess.
    """

    machine: dict[str, Any] = Field(
        description="The machine as it would be stored, sizes in mm"
    )
    errors: list[MachineIssue] = Field(description="Registering is refused for these")
    warnings: list[MachineIssue]
    missing: list[str] = Field(description="Useful fields that are still empty")
    summary: str = Field(description="What it will match, in one sentence")
    narrowed_processes: list[str] = Field(
        description="Processes the facility declares that this machine would answer "
        "for from now on, so its status and size decide"
    )


class MachineView(BaseModel):
    """A machine, and what is needed to change it safely."""

    machine: dict[str, Any] = Field(
        description="The machine under its OKW names, sizes in mm. Empty fields are "
        "left out, and so are those only the facility's creator may see."
    )
    revision: str | None = Field(
        default=None,
        description="Send back as expected_revision. Only for the facility's creator.",
    )


class MachineListResponse(BaseModel):
    machines: list[MachineView]
    inventory_hidden: bool = Field(
        description="True when the facility does not show its machines to you"
    )
    revision: str | None = Field(
        default=None, description="The facility's. Only for its creator."
    )


class MachineChangeResponse(BaseModel):
    machines: list[MachineView] = Field(
        description="The machine you named, if it is still there, and any added or changed"
    )
    narrowed_processes: list[str] = Field(
        description="Declared processes a machine now answers for"
    )
    leftover_declarations: list[str] = Field(
        description="Declared processes that count again, because no machine answers "
        "for them any more. Remove them if the facility can no longer do them."
    )
    revision: str = Field(description="The facility's new revision")
