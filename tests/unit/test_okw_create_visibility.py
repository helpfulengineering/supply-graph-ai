"""A facility can be created already shared, in the same write (#686).

Federation ingest has to store a peer's facility with the visibility its
publisher gave it, as it does for designs (#667). Creating it private and
promoting it afterwards would leave a window in which the record is not what the
publisher said it was.
"""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.models.visibility import DEFAULT_VISIBILITY, VisibilityLevel
from src.core.services.okw_service import OKWService
from tests.unit.test_okh_process_fields_on_write import _FakeStorage


def _service() -> OKWService:
    svc = OKWService()
    svc.storage = _FakeStorage()
    svc.ensure_initialized = AsyncMock()
    return svc


def _facility() -> dict:
    return {"id": str(uuid4()), "name": "Seed Lab"}


@pytest.mark.asyncio
async def test_create_takes_the_visibility_it_is_given():
    svc = _service()
    facility = _facility()

    await svc.create(facility, visibility=VisibilityLevel.PUBLIC)

    assert await svc.get_visibility(facility["id"]) == VisibilityLevel.PUBLIC


@pytest.mark.asyncio
async def test_create_stays_private_unless_told_otherwise():
    svc = _service()
    facility = _facility()

    await svc.create(facility)

    assert await svc.get_visibility(facility["id"]) == DEFAULT_VISIBILITY
