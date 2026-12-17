"""A record can be created already shared, in the same write (#667).

Federation ingest has to store a peer's design with the visibility its
publisher gave it. Creating it private and promoting it afterwards would cost a
second scan of ``okh/`` and leave a window in which the record is not what the
publisher said it was.
"""

import pytest

from src.core.federation.catalog import manifest_content_hash
from src.core.models.okh import OKHManifest
from src.core.models.visibility import DEFAULT_VISIBILITY, VisibilityLevel
from tests.unit.test_okh_process_fields_on_write import (
    _inconsistent,
    _service,
    _stored,
)


@pytest.mark.asyncio
async def test_create_takes_the_visibility_it_is_given():
    svc = _service()
    manifest = _inconsistent()

    await svc.create(manifest, visibility=VisibilityLevel.PUBLIC)

    assert await svc.get_visibility(manifest["id"]) == VisibilityLevel.PUBLIC


@pytest.mark.asyncio
async def test_create_stays_private_unless_told_otherwise():
    svc = _service()
    manifest = _inconsistent()

    await svc.create(manifest)

    assert await svc.get_visibility(manifest["id"]) == DEFAULT_VISIBILITY


@pytest.mark.asyncio
async def test_an_owner_does_not_change_the_content_hash():
    """Authorship rides the stored dict, outside the hash, so the same design
    pulled from two peers still deduplicates."""
    svc = _service()
    manifest = _inconsistent()

    await svc.create(manifest, created_by="some-account", verbatim=True)

    stored = _stored(svc)
    assert stored["ohm_created_by"] == "some-account"
    assert manifest_content_hash(
        OKHManifest.from_dict(stored).to_dict()
    ) == manifest_content_hash(OKHManifest.from_dict(manifest).to_dict())
