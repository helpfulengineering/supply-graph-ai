"""`/health` says so when the saved storage configuration can't be used (#665).

Boot falls back to the environment when the saved file can't be decrypted, and
the environment's default is local disk. A node whose data is in Azure then
answered `ok` over an empty disk, with the reason only in a log line nobody
reads. The endpoint stays 200 (it is the container's liveness probe) but the
body no longer says `ok`.
"""

from __future__ import annotations

import httpx
import pytest

from src.core.main import app
from src.core.services.storage_config_store import save_config
from src.core.storage.base import StorageConfig

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]


@pytest.fixture
def saved_config(monkeypatch, tmp_path):
    monkeypatch.setenv("OHM_STORAGE_CONFIG_PATH", str(tmp_path / "cfg.json"))
    monkeypatch.setenv("OHM_ENCRYPTION_SALT", "health-salt")
    monkeypatch.setenv("OHM_ENCRYPTION_PASSWORD", "health-password")
    save_config(
        StorageConfig(
            provider="azure_blob",
            bucket_name="production",
            credentials={"account_key": "secret-value"},
        )
    )


async def _health() -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        return await client.get("/health")


async def test_an_undecryptable_saved_configuration_is_not_reported_as_ok(
    saved_config, monkeypatch
):
    monkeypatch.setenv("OHM_ENCRYPTION_PASSWORD", "a-different-password")

    response = await _health()

    assert response.status_code == 200  # still the liveness probe
    body = response.json()
    assert body["status"] == "degraded"
    assert "decrypt" in body["storage"]["config_error"]


async def test_a_usable_saved_configuration_stays_ok(saved_config):
    body = (await _health()).json()

    assert body["status"] == "ok"
    assert "config_error" not in body["storage"]
