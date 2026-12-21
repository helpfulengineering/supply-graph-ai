"""`GET /v1/api/utility/version` says which release is serving (#704).

The web interface needs to show what it is talking to, and `/health` cannot be
that: it lives at the API root, which the web origin does not proxy, and it
carries a storage fingerprint that has no business in a page footer. This is the
two facts a footer needs and nothing else.
"""

from __future__ import annotations

import httpx
import pytest

from src.core.main import app
from src.core.version import get_version

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]


async def _version() -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        # No credentials: the footer renders for everyone, signed in or not.
        return await client.get("/v1/api/utility/version")


async def test_reports_the_package_version_and_the_baked_in_build(monkeypatch):
    monkeypatch.setenv("GIT_SHA", "9ff79be63ca34d4d8fd0ea92aa6adae4001a94f4")

    response = await _version()

    assert response.status_code == 200
    assert response.json() == {
        "version": get_version(),
        "build": "9ff79be63ca34d4d8fd0ea92aa6adae4001a94f4",
    }


async def test_a_build_with_no_commit_baked_in_says_unknown(monkeypatch):
    monkeypatch.delenv("GIT_SHA", raising=False)

    assert (await _version()).json()["build"] == "unknown"


async def test_says_nothing_beyond_version_and_build(monkeypatch):
    monkeypatch.setenv("GIT_SHA", "abc")

    assert set((await _version()).json()) == {"version", "build"}
