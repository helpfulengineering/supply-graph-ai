"""A pulled facility is owned and shared, not stored private and unowned (#686).

The same defect #667 fixed for designs: ingest stored every facility private with
no owner, so it vanished from every list and no one could change or delete it
(ownership has no admin bypass). It now stamps the node's root account as owner
and mirrors the visibility the publisher signed.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.federation.identity import generate_identity
from src.core.federation.okw_catalog import OkwCatalogRecord, SignedOkwRecord
from src.core.federation.okw_ingest import OkwIngestError, verify_and_store_okw
from src.core.federation.store import FederationStore
from src.core.models.account import ROOT_ACCOUNT_ID
from src.core.models.visibility import VisibilityLevel


def _signed(publisher_did: str, visibility: str) -> SignedOkwRecord:
    facility_id = uuid4()
    return SignedOkwRecord(
        catalog_record=OkwCatalogRecord(
            facility_id=facility_id,
            content_hash="sha256:abc",
            name="Seed Lab",
            updated_at=datetime.now(timezone.utc),
            publisher_did=publisher_did,
            visibility=visibility,
            signature="00" * 64,
        ),
        facility={"id": str(facility_id), "name": "Seed Lab"},
        facility_signature="00" * 64,
    )


async def _ingest(tmp_path, visibility: str) -> AsyncMock:
    publisher = generate_identity("Seed Peer")
    store = FederationStore(tmp_path)
    store.set_followed(publisher.did, True)
    okw = AsyncMock()
    okw.get = AsyncMock(return_value=None)
    okw.create = AsyncMock(return_value=MagicMock())
    with patch(
        "src.core.federation.okw_ingest.verify_signed_okw_record", return_value=None
    ):
        await verify_and_store_okw(
            _signed(publisher.did, visibility),
            publisher_did=publisher.did,
            store=store,
            okw_service=okw,
            local_content_hashes=set(),
        )
    return okw


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_pulled_facility_is_owned_by_the_nodes_root_account(tmp_path) -> None:
    okw = await _ingest(tmp_path, "followers")

    assert okw.create.call_args.kwargs["created_by"] == str(ROOT_ACCOUNT_ID)


@pytest.mark.unit
@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["followers", "public"])
async def test_a_pulled_facility_is_shared_as_its_publisher_shared_it(
    tmp_path, level
) -> None:
    okw = await _ingest(tmp_path, level)

    assert okw.create.call_args.kwargs["visibility"] == VisibilityLevel(level)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_visibility_this_node_does_not_know_is_refused_not_guessed(
    tmp_path,
) -> None:
    publisher = generate_identity("Seed Peer")
    store = FederationStore(tmp_path)
    store.set_followed(publisher.did, True)
    okw = AsyncMock()
    okw.get = AsyncMock(return_value=None)
    okw.create = AsyncMock()

    with patch(
        "src.core.federation.okw_ingest.verify_signed_okw_record", return_value=None
    ):
        with pytest.raises(OkwIngestError, match="visibility"):
            await verify_and_store_okw(
                _signed(publisher.did, "everyone-and-their-dog"),
                publisher_did=publisher.did,
                store=store,
                okw_service=okw,
                local_content_hashes=set(),
            )

    okw.create.assert_not_awaited()
