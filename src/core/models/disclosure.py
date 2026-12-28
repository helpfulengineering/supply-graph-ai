"""OKW disclosure profiles — which parts of a facility leave, and to whom.

Field groups shape what peers receive. ``inventory_visibility`` decides who sees
the facility's machines anywhere, this node's own API included.
"""

from __future__ import annotations

from dataclasses import replace
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from .okw import Equipment, ManufacturingFacility
from .visibility import ViewerScope, VisibilityLevel, is_shareable, visible_to


class DisclosureAudience(str, Enum):
    FOLLOWERS = "followers"
    PUBLIC = "public"


class DisclosureGroup(str, Enum):
    IDENTITY = "identity"
    LOCATION = "location"
    EQUIPMENT = "equipment"
    OPERATIONS = "operations"
    SUPPLY = "supply"


_LOCATION_KEYS = frozenset(
    {
        "location",
        "wheelchair_accessibility",
        "road_access",
        "loading_dock",
    }
)
_OPERATIONS_KEYS = frozenset(
    {
        "opening_hours",
        "access_type",
        "manufacturing_processes",
        "typical_batch_size",
        "floor_size",
        "storage_capacity",
        "certifications",
        "backup_generator",
        "uninterrupted_power_supply",
        "maintenance_schedule",
        "human_capacity",
        "innovation_space",
        "circular_economy",
        "contact",
    }
)
_SUPPLY_KEYS = frozenset({"typical_materials", "typical_products"})
_IDENTITY_KEYS = frozenset(
    {
        "id",
        "name",
        "description",
        "date_founded",
        "facility_status",
        "owner",
        "affiliations",
        "partners_funders",
        "customer_reviews",
        "domain",
        "record_data",
    }
)


class AudienceDisclosure(BaseModel):
    """Which field groups are included for one audience."""

    groups: list[DisclosureGroup] = Field(
        default_factory=lambda: [DisclosureGroup.IDENTITY]
    )


class DisclosureProfile(BaseModel):
    """Per-facility disclosure config for followers and public audiences."""

    followers: AudienceDisclosure = Field(default_factory=AudienceDisclosure)
    public: AudienceDisclosure = Field(default_factory=AudienceDisclosure)
    inventory_visibility: VisibilityLevel | None = Field(
        default=None,
        description="Who sees the machines. Null until the owner chooses.",
    )


class DisclosureBody(BaseModel):
    """PUT body for disclosure profiles."""

    followers: AudienceDisclosure | None = None
    public: AudienceDisclosure | None = None


class DisclosureResponse(BaseModel):
    id: UUID
    disclosure: DisclosureProfile


class InventoryVisibilityBody(BaseModel):
    """PUT body for who sees a facility's machines."""

    inventory_visibility: VisibilityLevel


class InventoryVisibilityResponse(BaseModel):
    id: UUID
    inventory_visibility: VisibilityLevel | None = Field(
        description="What the owner chose, or null"
    )
    effective: VisibilityLevel = Field(
        description="Who sees the machines now: never wider than the facility itself"
    )


class DisclosurePreviewResponse(BaseModel):
    """Redacted facility projection for one federation audience."""

    id: UUID
    audience: DisclosureAudience
    visibility: str
    exported: bool = Field(
        description="True when current visibility would export this audience's projection"
    )
    groups: list[DisclosureGroup]
    facility: dict[str, Any]


def default_disclosure_profile() -> DisclosureProfile:
    return DisclosureProfile(
        followers=AudienceDisclosure(groups=[DisclosureGroup.IDENTITY]),
        public=AudienceDisclosure(groups=[DisclosureGroup.IDENTITY]),
    )


def groups_for_audience(
    profile: DisclosureProfile | None,
    audience: DisclosureAudience,
) -> set[DisclosureGroup]:
    profile = profile or default_disclosure_profile()
    audience_cfg = (
        profile.followers
        if audience == DisclosureAudience.FOLLOWERS
        else profile.public
    )
    groups = set(audience_cfg.groups or [])
    groups.add(DisclosureGroup.IDENTITY)  # always on for any shareable export
    return groups


_GROUP_KEYS: dict[DisclosureGroup, frozenset[str]] = {
    DisclosureGroup.IDENTITY: _IDENTITY_KEYS,
    DisclosureGroup.LOCATION: _LOCATION_KEYS,
    DisclosureGroup.OPERATIONS: _OPERATIONS_KEYS,
    DisclosureGroup.SUPPLY: _SUPPLY_KEYS,
}


def audience_for(visibility: VisibilityLevel) -> DisclosureAudience:
    """Whose field groups apply at this facility visibility."""
    return (
        DisclosureAudience.PUBLIC
        if visibility == VisibilityLevel.PUBLIC
        else DisclosureAudience.FOLLOWERS
    )


def inventory_level(
    profile: DisclosureProfile, visibility: VisibilityLevel
) -> VisibilityLevel:
    """Who sees the machines of a facility with this profile and visibility.

    Until the owner chooses, an "equipment" group ticked for the current audience
    still counts, and anything else means members.
    """
    if profile.inventory_visibility:
        level = profile.inventory_visibility
    elif DisclosureGroup.EQUIPMENT in groups_for_audience(
        profile, audience_for(visibility)
    ):
        level = visibility
    else:
        level = VisibilityLevel.MEMBERS
    # Levels are declared narrowest first.
    return min(level, visibility, key=list(VisibilityLevel).index)


#: Machine fields shown to someone who is not the facility's creator. A list of
#: what is shown, so a new field stays with the creator until it is added here.
_SHARED_MACHINE_FIELDS = frozenset(
    {
        "id",
        "name",
        "equipment_type",
        "manufacturing_process",
        "make",
        "model",
        "condition",
        "quantity",
        "throughput",
        "power_rating",
        "materials_worked",
        "maintenance_schedule",
        "usage_levels",
        "tolerance_class",
        "current_firmware",
        "uninterrupted_power_supply",
        "status",
        "status_changed_at",
        "expected_return",
        "retired_reason",
        "replaced_by",
        "source",
        "axes",
        "bed_size",
        "build_volume",
        "computer_controlled",
        "extraction_system",
        "laser_power",
        "nozzle_size",
        "working_surface",
        "x_travel",
        "y_travel",
        "z_travel",
        "turning_capacity",
        "distance_between_centres",
    }
)


def _shared_machine(machine: Equipment) -> dict[str, Any]:
    # Emptied first: it may hold an unreadable value under a shared field's name.
    known = replace(machine, additional_properties={}).to_dict()
    return {k: v for k, v in known.items() if k in _SHARED_MACHINE_FIELDS}


def visible_equipment(
    facility: ManufacturingFacility,
    level: VisibilityLevel,
    viewer: ViewerScope,
    *,
    owned: bool,
) -> dict[str, Any]:
    """The machine fields of a response: what ``viewer`` may see of them.

    The creator also gets the facility's ``revision``.

    Every route that returns a stored facility takes its machines from here;
    tests/parity/test_inventory_visibility_ratchet.py checks that.
    """
    if owned:
        return {
            "equipment": [machine.to_dict() for machine in facility.equipment],
            "inventory_hidden": False,
            "revision": facility.revision(),
        }
    hidden = not visible_to(level, viewer, None, None)
    return {
        "equipment": [] if hidden else [_shared_machine(m) for m in facility.equipment],
        "inventory_hidden": hidden,
    }


def project_facility(
    facility: ManufacturingFacility,
    profile: DisclosureProfile,
    visibility: VisibilityLevel,
) -> dict[str, Any]:
    """The facility as peers receive it at this visibility."""
    from ..matching.facility_offer import effective_processes

    allowed_keys: set[str] = {"id", "name", "facility_status"}
    for group in groups_for_audience(profile, audience_for(visibility)):
        allowed_keys |= _GROUP_KEYS.get(group, frozenset())
    projected = {k: v for k, v in facility.to_dict().items() if k in allowed_keys}
    if is_shareable(inventory_level(profile, visibility)):
        projected["equipment"] = [_shared_machine(m) for m in facility.equipment]
    elif "manufacturing_processes" in projected:
        # Without the machines a peer cannot tell that one is broken.
        projected["manufacturing_processes"] = effective_processes(facility)
    return projected
