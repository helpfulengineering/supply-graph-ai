"""Loading and saving a facility must not lose anything.

Every edit is a load and a save, so a field ``to_dict`` writes and ``from_dict``
forgets is erased the first time anyone touches the record.
"""

from dataclasses import fields, is_dataclass
from datetime import date, datetime
from enum import Enum
from typing import Union, get_args, get_origin, get_type_hints
from uuid import UUID, uuid4

import pytest

from src.core.models.okw import Agent, ManufacturingFacility

pytestmark = pytest.mark.unit

_SCALARS = {
    str: "text",
    int: 7,
    bool: True,
    float: 1.5,
    date: date(2020, 1, 2),
    datetime: datetime(2020, 1, 2, 3, 4),
}


def _filled(kind):
    """A value of ``kind`` with every field set, so a new field is covered too."""
    if get_origin(kind) is Union:
        return _filled(next(a for a in get_args(kind) if a is not type(None)))
    if get_origin(kind) is list:
        return [_filled(get_args(kind)[0])]
    if get_origin(kind) is dict:
        return {"custom_property": "kept"}
    if kind is UUID:
        return uuid4()
    if is_dataclass(kind):
        hints = get_type_hints(kind)
        return kind(**{f.name: _filled(hints[f.name]) for f in fields(kind)})
    if issubclass(kind, Enum):
        return list(kind)[-1]
    return _SCALARS[kind]


def test_a_facility_with_every_field_set_survives_a_save_and_a_load():
    facility = _filled(ManufacturingFacility)

    assert ManufacturingFacility.from_dict(facility.to_dict()) == facility


def test_contact_details_written_flat_are_read():
    """The web form sent this shape, and every channel in it was dropped."""
    agent = Agent.from_dict(
        {"email": "a@example.org", "phone": "555", "url": "https://example.org"}
    )

    assert agent.contact.email == "a@example.org"
    assert agent.contact.landline == "555"
    assert agent.website == "https://example.org"


def test_unreadable_record_data_does_not_make_the_facility_unloadable():
    """It used to be ignored, so older records may hold anything here."""
    facility = ManufacturingFacility.from_dict(
        {"name": "Lab", "record_data": {"date_created": "last spring"}}
    )

    assert facility.name == "Lab"
    assert facility.record_data is None
