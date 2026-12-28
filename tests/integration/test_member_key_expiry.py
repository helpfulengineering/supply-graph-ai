"""No key a member gets without an admin outlives the policy's limit (#726)."""

from datetime import datetime, timedelta

import pytest

from src.config.security_policy import get_security_policy
from src.core.models.auth import APIKeyCreate
from src.core.services.auth_service import AuthenticationService

pytestmark = pytest.mark.integration


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _in(days):
    return datetime.utcnow() + timedelta(days=days)


def _lasts(key, days):
    """Whether the key expires ``days`` from now, give or take a minute."""
    expires_at = datetime.fromisoformat(key["expires_at"])
    return abs(expires_at - _in(days)) < timedelta(minutes=1)


@pytest.fixture
def limit():
    return get_security_policy().key_ttl_days


@pytest.fixture
def registered(client):
    client.cookies.clear()
    return client.post("/api/identity/register", json={"display_name": "Ada"}).json()


@pytest.fixture
def create_key(client, registered):
    def _create(headers=_bearer(registered["key"]["token"]), **fields):
        return client.post(
            "/api/identity/keys", json={"name": "k", **fields}, headers=headers
        )

    return _create


def test_a_key_without_an_expiry_gets_the_policys(create_key, limit):
    created = create_key()

    assert created.status_code == 201
    assert _lasts(created.json(), limit)


# With a timezone, because that is what a browser or another client sends.
@pytest.mark.parametrize("zone", ["", "Z"])
def test_a_longer_expiry_is_refused_with_the_limit(create_key, limit, zone):
    refused = create_key(expires_at=_in(limit + 1).isoformat() + zone)

    assert refused.status_code == 422
    assert f"{limit} days" in refused.json()["detail"]


@pytest.mark.parametrize("zone", ["", "Z"])
def test_a_shorter_expiry_is_kept(client, create_key, zone):
    created = create_key(expires_at=_in(7).isoformat() + zone).json()

    assert _lasts(created, 7)
    whoami = client.get("/api/identity/whoami", headers=_bearer(created["token"]))
    assert whoami.status_code == 200


def test_a_recovered_key_expires(client, registered, limit):
    recovered = client.post(
        "/api/identity/recover", json={"code": registered["recovery_code"]}
    )

    assert recovered.status_code == 200, recovered.text
    assert _lasts(recovered.json()["key"], limit)


def test_an_admin_is_not_limited(client, create_key):
    async def admin_key():
        service = await AuthenticationService.get_instance()
        return await service.create_api_key(
            APIKeyCreate(name="admin", permissions=["admin"])
        )

    admin = _bearer(client.portal.call(admin_key).token)

    assert create_key(headers=admin).json()["expires_at"] is None
    far = create_key(headers=admin, expires_at="2099-01-01T00:00:00")
    assert far.json()["expires_at"] == "2099-01-01T00:00:00"
