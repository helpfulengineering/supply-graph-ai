"""Unit tests for OKW disclosure profiles and projection."""

from __future__ import annotations

from dataclasses import fields
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.models.disclosure import (
    _SHARED_MACHINE_FIELDS,
    DisclosureAudience,
    DisclosureGroup,
    AudienceDisclosure,
    DisclosureProfile,
    default_disclosure_profile,
    groups_for_audience,
    inventory_level,
    project_facility,
)
from src.core.models.okw import Equipment, ManufacturingFacility
from src.core.models.visibility import VisibilityLevel
from src.core.storage.disclosure_store import DisclosureStore

FACILITY = ManufacturingFacility.from_dict(
    {
        "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "name": "Fab Lab",
        "facility_status": "Active",
        "description": "A lab",
        "location": {"address": {"city": "Secret City", "street": "1 CNC Rd"}},
        "manufacturing_processes": ["CNC Milling", "Laser cutting"],
        "equipment": [
            {
                "equipment_type": "cnc",
                "manufacturing_process": "CNC Milling",
                "make": "Haas",
                "serial_number": "SN-1",
                "status": "broken",
                "bed_size": "about a metre",
            }
        ],
        "opening_hours": "9-5",
    }
)
F, P = VisibilityLevel.FOLLOWERS, VisibilityLevel.PUBLIC


def _profile(followers=(), public=(), inventory=None) -> DisclosureProfile:
    return DisclosureProfile(
        followers=AudienceDisclosure(groups=list(followers)),
        public=AudienceDisclosure(groups=list(public)),
        inventory_visibility=inventory,
    )


def test_default_profile_is_identity_only() -> None:
    profile = default_disclosure_profile()
    groups = groups_for_audience(profile, DisclosureAudience.FOLLOWERS)
    assert groups == {DisclosureGroup.IDENTITY}


def test_project_fail_closed_strips_location_and_equipment() -> None:
    out = project_facility(FACILITY, default_disclosure_profile(), F)
    assert out["name"] == "Fab Lab"
    assert "location" not in out
    assert "equipment" not in out
    assert "manufacturing_processes" not in out
    assert "opening_hours" not in out


def test_project_with_location_group() -> None:
    out = project_facility(FACILITY, _profile([DisclosureGroup.LOCATION]), F)
    assert "location" in out
    assert "equipment" not in out


def test_shared_machines_travel_without_creator_only_fields() -> None:
    out = project_facility(FACILITY, _profile(inventory=P), F)
    [machine] = out["equipment"]
    assert machine["make"] == "Haas"
    assert machine["status"] == "broken"
    assert "serial_number" not in machine
    # A size that could not be read is kept with the additional properties.
    assert "bed_size" not in machine


def test_withheld_machines_leave_only_what_the_facility_can_do_now() -> None:
    """A peer cannot tell the mill is broken, so its process is not claimed."""
    out = project_facility(FACILITY, _profile([DisclosureGroup.OPERATIONS]), F)
    assert "equipment" not in out
    assert out["manufacturing_processes"] == ["laser_cutting"]


@pytest.mark.parametrize(
    "profile,visibility,expected",
    [
        # Nothing chosen: members, unless equipment is ticked for the audience.
        (_profile(), "public", "members"),
        (_profile(), "private", "private"),
        (_profile(public=[DisclosureGroup.EQUIPMENT]), "public", "public"),
        (_profile(public=[DisclosureGroup.EQUIPMENT]), "followers", "members"),
        (_profile(followers=[DisclosureGroup.EQUIPMENT]), "followers", "followers"),
        (_profile(followers=[DisclosureGroup.EQUIPMENT]), "public", "members"),
        # Chosen: the ticked group no longer counts, and the facility is the limit.
        (
            _profile(public=[DisclosureGroup.EQUIPMENT], inventory="private"),
            "public",
            "private",
        ),
        (_profile(inventory="public"), "members", "members"),
        (_profile(inventory="followers"), "public", "followers"),
    ],
)
def test_inventory_level(profile, visibility, expected) -> None:
    assert inventory_level(profile, VisibilityLevel(visibility)).value == expected


def test_a_stored_profile_without_the_setting_still_loads() -> None:
    old = (
        '{"followers": {"groups": ["identity", "equipment"]}, "public": {"groups": []}}'
    )
    assert DisclosureProfile.model_validate_json(old).inventory_visibility is None


def test_every_machine_field_is_shared_or_deliberately_not() -> None:
    """A new field is hidden until someone decides, and this makes them decide."""
    creator_only = {
        "serial_number",
        "owner",
        "location",
        "notes",
        "additional_properties",
    }
    assert {f.name for f in fields(Equipment)} == _SHARED_MACHINE_FIELDS | creator_only


def test_groups_for_audience_always_includes_identity() -> None:
    profile = DisclosureProfile(
        followers=AudienceDisclosure(groups=[DisclosureGroup.LOCATION]),
        public=AudienceDisclosure(groups=[]),
    )
    groups = groups_for_audience(profile, DisclosureAudience.FOLLOWERS)
    assert DisclosureGroup.IDENTITY in groups
    assert DisclosureGroup.LOCATION in groups


@pytest.mark.asyncio
async def test_preview_disclosure_exported_flag() -> None:
    from uuid import uuid4

    from src.core.services.okw_service import OKWService

    facility_id = uuid4()
    svc = OKWService.__new__(OKWService)
    svc.ensure_initialized = AsyncMock()
    svc.get = AsyncMock(return_value=FACILITY)
    svc.get_visibility = AsyncMock(return_value=VisibilityLevel.PRIVATE)
    svc.get_disclosure = AsyncMock(return_value=default_disclosure_profile())

    preview = await svc.preview_disclosure(facility_id, DisclosureAudience.FOLLOWERS)
    assert preview["exported"] is False
    assert "location" not in preview["facility"]
    assert preview["facility"]["name"] == "Fab Lab"

    svc.get_visibility = AsyncMock(return_value=VisibilityLevel.FOLLOWERS)
    svc.get_disclosure = AsyncMock(
        return_value=DisclosureProfile(
            followers=AudienceDisclosure(
                groups=[DisclosureGroup.IDENTITY, DisclosureGroup.LOCATION]
            ),
            public=AudienceDisclosure(groups=[DisclosureGroup.IDENTITY]),
        )
    )
    preview2 = await svc.preview_disclosure(facility_id, DisclosureAudience.FOLLOWERS)
    assert preview2["exported"] is True
    assert "location" in preview2["facility"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stored,expected",
    [
        (FileNotFoundError("none"), None),
        (ConnectionError("storage is down"), VisibilityLevel.PRIVATE),
        ([b"not json"], VisibilityLevel.PRIVATE),
    ],
)
async def test_an_unreadable_profile_hides_the_machines(stored, expected) -> None:
    storage = MagicMock()
    storage.manager.get_object = AsyncMock(side_effect=stored)
    profile = await DisclosureStore(storage).load_or_default("f1")
    assert profile.inventory_visibility is expected
    assert profile.public.groups == [DisclosureGroup.IDENTITY]
