"""The public security policy reports who may register (#568)."""

import httpx
import pytest
import pytest_asyncio

from src.config import settings
from src.config.security_policy import SecurityMode, get_security_policy
from src.core.auth import registration
from src.core.auth.registration import Registration, save
from src.core.services.auth_service import AuthenticationService
from src.core.services.storage_service import StorageService
from src.core.storage.base import StorageConfig
from src.core.storage.node_settings import SettingUnreadable

PEACETIME = get_security_policy(SecurityMode.PEACETIME)


@pytest_asyncio.fixture(autouse=True)
async def manager(tmp_path, monkeypatch):
    """A node with its data in storage, and a separate disk on the server."""
    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path / "disk"))
    (tmp_path / "disk").mkdir()
    service = StorageService()
    await service.configure(
        StorageConfig(provider="local", bucket_name=str(tmp_path / "data"))
    )
    monkeypatch.setattr(StorageService, "_instance", service)
    # Built by an earlier test, it would still hold that test's store.
    monkeypatch.setattr(AuthenticationService, "_instance", None)
    return service.manager


def _old_file(tmp_path, text):
    file = tmp_path / "disk" / "registration.json"
    file.write_text(text)
    return file


@pytest.mark.asyncio
async def test_a_closed_node_stays_closed_when_the_server_is_replaced(
    manager, tmp_path, monkeypatch
):
    await save(manager, Registration.CLOSED)
    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path / "new"))
    assert await registration.effective(PEACETIME, manager) is Registration.CLOSED


@pytest.mark.asyncio
async def test_a_choice_kept_on_disk_counts_and_then_moves(manager, tmp_path):
    file = _old_file(tmp_path, '{"registration": "invite"}')
    assert await registration.load(manager) is Registration.INVITE

    await registration.adopt_legacy_file(manager)
    assert not file.exists()
    assert await registration.load(manager) is Registration.INVITE


@pytest.mark.asyncio
async def test_a_newer_choice_beats_the_file(manager, tmp_path):
    await save(manager, Registration.CLOSED)
    _old_file(tmp_path, '{"registration": "open"}')
    await registration.adopt_legacy_file(manager)
    assert await registration.load(manager) is Registration.CLOSED


@pytest.mark.asyncio
@pytest.mark.parametrize("where", ["storage", "disk", "disconnected"])
async def test_a_choice_that_cannot_be_read_refuses_sign_ups(
    manager, tmp_path, caplog, where
):
    """Not the mode's default, which here is open."""
    if where == "storage":
        await manager.put_object("node-settings/registration.json", b"{oops")
    elif where == "disk":
        _old_file(tmp_path, "{oops")
    store = None if where == "disconnected" else manager

    with pytest.raises(SettingUnreadable):
        await registration.load(store)
    assert await registration.effective(PEACETIME, store) is Registration.CLOSED
    assert "Sign-ups refused" in caplog.text


@pytest.mark.asyncio
async def test_the_public_policy_reports_a_closed_registration(manager):
    await save(manager, Registration.CLOSED)

    from src.core.main import api_v1
    from fastapi import FastAPI

    app = FastAPI()
    app.mount("/v1", api_v1)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        resp = await client.get("/v1/api/identity/security-policy")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["registration"] == "closed"
    # The mode knob stays. Recovery still follows it, and a closed peacetime
    # node has not switched to shielded.
    assert body["open_registration"] is True


@pytest.mark.asyncio
async def test_anonymous_cannot_change_registration():
    from fastapi import FastAPI

    from src.core.main import api_v1

    app = FastAPI()
    app.mount("/v1", api_v1)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        resp = await client.put(
            "/v1/api/identity/registration",
            json={"registration": "closed"},
        )

    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_an_admin_sets_registration_and_the_policy_reports_it():
    from uuid import uuid4

    from fastapi import FastAPI

    from src.core.api.dependencies import require_admin_strict
    from src.core.main import api_v1
    from src.core.models.auth import AuthenticatedUser

    admin = AuthenticatedUser(
        key_id=uuid4(),
        name="admin",
        permissions=["admin"],
        account_id=uuid4(),
    )
    app = FastAPI()
    app.mount("/v1", api_v1)
    api_v1.dependency_overrides[require_admin_strict] = lambda: admin
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            updated = await client.put(
                "/v1/api/identity/registration",
                json={"registration": "invite"},
            )
            assert updated.status_code == 200, updated.text
            assert updated.json() == {"registration": "invite"}
            policy = await client.get("/v1/api/identity/security-policy")
    finally:
        api_v1.dependency_overrides.pop(require_admin_strict, None)

    assert policy.status_code == 200, policy.text
    assert policy.json()["registration"] == "invite"
    assert policy.json()["open_registration"] is True
