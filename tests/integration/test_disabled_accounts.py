"""Disabling an account stops everything it holds, from the next request on (#725)."""

from uuid import uuid4

import pytest

from src.config import settings
from src.core.models.account import ROOT_ACCOUNT_ID, AccountCreate
from src.core.models.auth import APIKeyCreate
from src.core.services.auth_service import AuthenticationService

pytestmark = pytest.mark.integration

DISABLED = "That account is disabled"


@pytest.fixture(autouse=True)
def signed_out(client):
    client.cookies.clear()
    yield
    client.cookies.clear()


@pytest.fixture
def account(client):
    """Create an account and a key for it: ``(account ID, headers, key ID)``."""

    def _account(*permissions):
        async def create():
            service = await AuthenticationService.get_instance()
            made = await service.create_account(AccountCreate(display_name="Ada"))
            key = await service.create_api_key(
                APIKeyCreate(
                    name="k", permissions=list(permissions), account_id=made.id
                )
            )
            return made.id, _bearer(key.token), key.key_id

        return client.portal.call(create)

    return _account


@pytest.fixture
def admin(account):
    return account("admin")[1]


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _disable(client, account_id, headers):
    return client.post(f"/api/identity/accounts/{account_id}/disable", headers=headers)


def test_its_keys_are_refused(client, account, admin):
    account_id, member, key_id = account("read", "write")
    whoami = "/api/identity/whoami"
    assert client.get(whoami, headers=member).status_code == 200

    assert _disable(client, account_id, admin).status_code == 200

    for refused in (
        client.get(whoami, headers=member),
        client.post("/api/identity/keys", json={"name": "k"}, headers=member),
        client.post(f"/api/identity/keys/{key_id}/renew", headers=member),
    ):
        assert (refused.status_code, refused.json()["detail"]) == (401, DISABLED)


def test_its_keys_are_not_revoked(client, account, admin):
    account_id, _, key_id = account("read")
    _disable(client, account_id, admin)

    keys = client.get("/api/identity/keys", headers=admin).json()

    assert [k["revoked"] for k in keys if k["key_id"] == str(key_id)] == [False]


def test_its_browser_sessions_are_refused(client, admin):
    registered = client.post(
        "/api/identity/register",
        json={
            "display_name": "Grace",
            "username": f"grace-{uuid4().hex[:8]}",
            "password": "correct horse",
        },
    )
    assert client.get("/api/identity/whoami").status_code == 200

    _disable(client, registered.json()["account_id"], admin)

    refused = client.get("/api/identity/whoami")
    assert (refused.status_code, refused.json()["detail"]) == (401, DISABLED)


def test_an_admin_cannot_create_a_key_for_it(client, account, admin):
    account_id, _, _ = account("read")
    _disable(client, account_id, admin)

    refused = client.post(
        "/api/identity/keys",
        json={"name": "k", "account_id": str(account_id)},
        headers=admin,
    )

    assert refused.status_code == 409
    assert DISABLED in refused.json()["detail"]


def test_the_root_account_cannot_be_disabled(client, admin):
    refused = _disable(client, ROOT_ACCOUNT_ID, admin)

    assert refused.status_code == 409
    assert refused.json()["detail"] == "The root account cannot be disabled"


@pytest.fixture
def only_these_admins(client, monkeypatch):
    """Ignore admins that other tests left behind on the shared node."""
    monkeypatch.setattr(settings, "API_KEYS", [])

    async def revoke_all():
        service = await AuthenticationService.get_instance()
        for key in await service.list_api_keys():
            if "admin" in key.permissions and not key.revoked:
                await service.revoke_api_key(key.key_id)

    client.portal.call(revoke_all)


def test_the_last_admin_cannot_be_disabled(client, only_these_admins, account):
    first_id, first, _ = account("admin")
    refused = _disable(client, first_id, first)
    assert refused.status_code == 409
    assert "only account with admin access" in refused.json()["detail"]
    assert client.get("/api/identity/whoami", headers=first).status_code == 200

    second_id, second, _ = account("admin")
    assert _disable(client, first_id, first).status_code == 200

    # A disabled admin does not count as another one.
    assert _disable(client, second_id, second).status_code == 409


def test_an_operator_key_counts_as_an_admin(
    client, only_these_admins, account, monkeypatch
):
    account_id, headers, _ = account("admin")
    monkeypatch.setattr(settings, "API_KEYS", ["operator"])

    assert _disable(client, account_id, headers).status_code == 200


def test_a_change_in_progress_does_not_enable_it_again(client, account, admin):
    """Recovery reads the account, does slow work, then saves all of it."""
    account_id, member, _ = account("read")

    async def load():
        service = await AuthenticationService.get_instance()
        return await service._account_storage.load_account(account_id)

    async def save(stale):
        service = await AuthenticationService.get_instance()
        await service._account_storage.save_account(stale)

    stale = client.portal.call(load)
    _disable(client, account_id, admin)
    client.portal.call(save, stale)

    assert client.get("/api/identity/whoami", headers=member).status_code == 401


def test_a_key_is_refused_when_its_account_cannot_be_read(client, account, monkeypatch):
    account_id, member, _ = account("read")

    async def manager():
        service = await AuthenticationService.get_instance()
        return service._account_storage.storage_service.manager

    storage = client.portal.call(manager)
    get_object = storage.get_object

    async def failing(name, *args):
        if str(account_id) in name:
            raise ConnectionError("storage is unreachable")
        return await get_object(name, *args)

    monkeypatch.setattr(storage, "get_object", failing)

    assert client.get("/api/identity/whoami", headers=member).status_code == 401


def test_a_key_whose_expiry_has_a_timezone_works(client, account, admin):
    """Comparing it with the clock used to fail, so the key was always refused."""
    made = client.post(
        "/api/identity/keys",
        json={"name": "k", "expires_at": "2099-01-01T02:00:00+02:00"},
        headers=admin,
    ).json()
    assert made["expires_at"] == "2099-01-01T00:00:00"

    whoami = client.get("/api/identity/whoami", headers=_bearer(made["token"]))
    assert whoami.status_code == 200
    account_id, _, _ = account("read")
    assert _disable(client, account_id, admin).status_code == 200
