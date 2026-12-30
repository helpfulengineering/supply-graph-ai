"""Self-service registration (#403).

A node operator must not be the only way to become someone on a node — that is
what would make one node structurally special rather than merely well-known
(ADR §9). These cover the parts a route contract test cannot: the permission
floor, the mode gate, and that one call produces all three planes.
"""

import asyncio
import json
from uuid import uuid4

import pytest
from fastapi import HTTPException

from src.config.llm_config import CredentialManager
from src.config.security_policy import SecurityMode, get_security_policy
from src.core.federation.identity import generate_identity
from src.core.models.account import AccountCreate
from src.core.models.provenance import RecordProvenance
from src.core.services.auth_service import AuthenticationService
from src.core.storage.account_storage import AccountStorage
from src.core.storage.auth_storage import AuthStorage
from src.core.storage.identity_key_store import (
    EncryptedIdentityStore,
    IdentityKeyStore,
)


class _InMemoryManager:
    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}

    async def put_object(self, key, data, content_type=None, metadata=None):
        self._objects[key] = data

    async def get_object(self, key):
        if key not in self._objects:
            raise FileNotFoundError(key)
        try:
            return self._objects[key]
        except KeyError:
            raise FileNotFoundError(key) from None  # as every real provider does

    async def delete_object(self, key):
        self._objects.pop(key, None)

    async def list_objects(self, prefix=None):
        for key, data in list(self._objects.items()):
            if prefix is None or key.startswith(prefix):
                yield {"key": key, "data": data}


class _FakeStorageService:
    def __init__(self) -> None:
        self.manager = _InMemoryManager()


@pytest.fixture
def service(tmp_path, monkeypatch) -> AuthenticationService:
    # Refusals name the operator, and a checkout's own .env may set one.
    monkeypatch.setattr("src.config.settings.OHM_NODE_OPERATOR", "Mitra")
    svc = AuthenticationService()
    storage = _FakeStorageService()
    svc._auth_storage = AuthStorage(storage)
    svc._account_storage = AccountStorage(storage)
    svc._identity_store = IdentityKeyStore(tmp_path)
    svc._node_signing = generate_identity("test-node")
    svc._initialized = True
    return svc


@pytest.mark.asyncio
async def test_registration_mints_account_identity_and_key(service):
    result = await service.register("Ada Lovelace")

    assert result.display_name == "Ada Lovelace"
    assert result.did.startswith("did:key:z")
    # The token exists exactly once, at creation.
    assert result.key.token

    # All three planes agree on the same account.
    accounts = await service.list_accounts()
    assert [a.id for a in accounts] == [result.account_id]
    assert (
        await service._identity_store.find_primary_did(str(result.account_id))
        == result.did
    )


@pytest.mark.asyncio
async def test_registered_key_never_carries_admin(service):
    result = await service.register("Grace")

    assert set(result.key.permissions) == {"read", "write"}
    assert "admin" not in result.key.permissions


@pytest.mark.asyncio
async def test_registered_key_authenticates_as_its_own_account(service):
    result = await service.register("Katherine")

    user = await service.validate_api_key(result.key.token)
    assert user is not None
    assert user.account_id == result.account_id
    # The DID is resolved from the account binding, which is what record
    # ownership keys on — without it a registrant owns nothing they create.
    assert user.subject_did == result.did


@pytest.mark.asyncio
async def test_shielded_mode_refuses_registration(service, monkeypatch):
    monkeypatch.setattr(
        "src.core.services.auth_service.get_security_policy",
        lambda: get_security_policy(SecurityMode.SHIELDED),
    )

    with pytest.raises(HTTPException) as exc:
        await service.register("Nobody")

    assert exc.value.status_code == 403
    # Said to a stranger, so it names who to ask and not the node's mode, which
    # an operator can read from the security policy.
    assert exc.value.detail == (
        "This node is closed to new sign-ups. To ask about joining, contact Mitra."
    )
    assert await service.list_accounts() == []


@pytest.mark.asyncio
async def test_an_operator_closing_registration_refuses_signup(
    service, tmp_path, monkeypatch
):
    """A peacetime node stays open until an operator says otherwise (#568)."""
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("closed")

    with pytest.raises(HTTPException) as exc:
        await service.register("Nobody")

    assert exc.value.status_code == 403
    assert exc.value.detail == (
        "This node is closed to new sign-ups. " "To ask about joining, contact Mitra."
    )
    assert await service.list_accounts() == []


@pytest.mark.asyncio
async def test_closing_registration_also_refuses_a_password_signup(
    service, tmp_path, monkeypatch
):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("closed")

    with pytest.raises(HTTPException) as exc:
        await service.register_member("ada", "correct horse", "Ada", https=False)

    assert exc.value.status_code == 403
    assert exc.value.detail == (
        "This node is closed to new sign-ups. " "To ask about joining, contact Mitra."
    )
    assert await service.list_accounts() == []


@pytest.mark.asyncio
async def test_invite_registration_refuses_a_signup_without_an_invite(
    service, tmp_path, monkeypatch
):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("invite")

    with pytest.raises(HTTPException) as exc:
        await service.register_member("ada", "correct horse", "Ada", https=False)

    assert exc.value.status_code == 403
    assert exc.value.detail == (
        "New accounts here need an invite link. " "To get one, contact Mitra."
    )
    assert await service.list_accounts() == []


@pytest.mark.asyncio
async def test_a_valid_invite_registers_a_member(service, tmp_path, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("invite")
    invite = await service.mint_invite(ttl_days=7)

    result, _token, _csrf = await service.register_member(
        "ada",
        "correct horse",
        "Ada",
        https=False,
        invite=invite.token,
    )

    assert result.did.startswith("did:key:z")
    assert result.display_name == "Ada"


@pytest.mark.asyncio
async def test_an_invite_registers_on_a_shielded_node(service, tmp_path, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        "src.core.services.auth_service.get_security_policy",
        lambda: get_security_policy(SecurityMode.SHIELDED),
    )
    await service.set_registration("invite")
    invite = await service.mint_invite(ttl_days=7)

    result, _token, _csrf = await service.register_member(
        "ada",
        "correct horse",
        "Ada",
        https=True,
        invite=invite.token,
    )

    assert result.did.startswith("did:key:z")


@pytest.mark.asyncio
async def test_an_expired_invite_is_refused(service, tmp_path, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("invite")
    invite = await service.mint_invite(ttl_days=-1)

    with pytest.raises(HTTPException) as exc:
        await service.register_member(
            "ada", "correct horse", "Ada", https=False, invite=invite.token
        )

    assert exc.value.status_code == 403
    assert "expired" in exc.value.detail.lower()
    assert await service.list_accounts() == []


@pytest.mark.asyncio
async def test_a_revoked_invite_is_refused(service, tmp_path, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("invite")
    invite = await service.mint_invite(ttl_days=7)
    await service.revoke_invite(invite.invite_id)

    with pytest.raises(HTTPException) as exc:
        await service.register_member(
            "ada", "correct horse", "Ada", https=False, invite=invite.token
        )

    assert exc.value.status_code == 403
    assert "revoked" in exc.value.detail.lower()
    assert await service.list_accounts() == []


@pytest.mark.asyncio
async def test_an_invite_stops_accepting_once_its_use_limit_is_spent(
    service, tmp_path, monkeypatch
):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("invite")
    invite = await service.mint_invite(ttl_days=7, use_limit=1)
    await service.register_member(
        "ada", "correct horse", "Ada", https=False, invite=invite.token
    )

    with pytest.raises(HTTPException) as exc:
        await service.register_member(
            "grace", "correct horse", "Grace", https=False, invite=invite.token
        )

    assert exc.value.status_code == 403
    assert "use" in exc.value.detail.lower()
    accounts = await service.list_accounts()
    assert [a.display_name for a in accounts] == ["Ada"]


@pytest.mark.asyncio
async def test_listing_invites_does_not_repeat_the_token(service):
    invite = await service.mint_invite(ttl_days=7, use_limit=3)

    listed = await service.list_invites()

    assert [item.invite_id for item in listed] == [invite.invite_id]
    assert listed[0].use_limit == 3
    assert listed[0].uses == 0
    assert listed[0].revoked is False
    assert getattr(listed[0], "token", None) is None


@pytest.mark.asyncio
async def test_an_admin_mints_and_lists_an_invite_over_http(service):
    from uuid import uuid4

    import httpx
    from fastapi import FastAPI

    from src.core.api.dependencies import require_admin_strict, require_coordinate
    from src.core.api.routes.identity import get_auth_service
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
    api_v1.dependency_overrides[get_auth_service] = lambda: service
    api_v1.dependency_overrides[require_admin_strict] = lambda: admin
    api_v1.dependency_overrides[require_coordinate] = lambda: admin
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            minted = await client.post(
                "/v1/api/identity/invites", json={"ttl_days": 7, "use_limit": 4}
            )
            assert minted.status_code == 201, minted.text
            body = minted.json()
            listed = await client.get("/v1/api/identity/invites")
    finally:
        api_v1.dependency_overrides.pop(get_auth_service, None)
        api_v1.dependency_overrides.pop(require_admin_strict, None)
        api_v1.dependency_overrides.pop(require_coordinate, None)

    assert body["token"]
    assert body["use_limit"] == 4
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["invite_id"] == body["invite_id"]
    assert "token" not in listed.json()[0]


@pytest.mark.asyncio
async def test_an_admin_revokes_an_invite_over_http(service):
    from uuid import uuid4

    import httpx
    from fastapi import FastAPI

    from src.core.api.dependencies import require_coordinate
    from src.core.api.routes.identity import get_auth_service
    from src.core.main import api_v1
    from src.core.models.auth import AuthenticatedUser

    invite = await service.mint_invite(ttl_days=7)
    admin = AuthenticatedUser(
        key_id=uuid4(),
        name="admin",
        permissions=["admin"],
        account_id=uuid4(),
    )
    app = FastAPI()
    app.mount("/v1", api_v1)
    api_v1.dependency_overrides[get_auth_service] = lambda: service
    api_v1.dependency_overrides[require_coordinate] = lambda: admin
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            revoked = await client.post(
                f"/v1/api/identity/invites/{invite.invite_id}/revoke"
            )
            listed = await client.get("/v1/api/identity/invites")
    finally:
        api_v1.dependency_overrides.pop(get_auth_service, None)
        api_v1.dependency_overrides.pop(require_coordinate, None)

    assert revoked.status_code == 200, revoked.text
    assert listed.json()[0]["revoked"] is True


@pytest.mark.asyncio
async def test_registering_over_http_carries_the_invite(service, tmp_path, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    await service.set_registration("invite")
    invite = await service.mint_invite(ttl_days=7)

    import httpx
    from fastapi import FastAPI

    from src.core.api.routes.identity import get_auth_service
    from src.core.main import api_v1

    app = FastAPI()
    app.mount("/v1", api_v1)
    api_v1.dependency_overrides[get_auth_service] = lambda: service
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            registered = await client.post(
                "/v1/api/identity/register",
                json={
                    "username": "ada",
                    "password": "correct horse",
                    "display_name": "Ada",
                    "invite": invite.token,
                },
            )
    finally:
        api_v1.dependency_overrides.pop(get_auth_service, None)

    assert registered.status_code == 201, registered.text
    assert registered.json()["display_name"] == "Ada"


@pytest.mark.asyncio
async def test_an_operator_can_open_registration_on_a_shielded_node(
    service, tmp_path, monkeypatch
):
    from src.config import settings

    monkeypatch.setattr(settings, "OHM_FEDERATION_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        "src.core.services.auth_service.get_security_policy",
        lambda: get_security_policy(SecurityMode.SHIELDED),
    )
    await service.set_registration("open")

    result, _token, _csrf = await service.register_member(
        "ada", "correct horse", "Ada", https=True
    )

    assert result.did.startswith("did:key:z")
    assert result.display_name == "Ada"


# --- Recovery (#414) --------------------------------------------------------
#
# Without this, a person who registers, closes the tab and did not save the
# token has permanently lost their identity and every private record it made —
# unreachable by everyone, including the operator, because registration collects
# no email, no password and no second factor.


@pytest.mark.asyncio
async def test_registration_issues_a_recovery_code_alongside_the_token(service):
    result = await service.register("Ada")

    assert result.recovery_code
    assert result.recovery_code != result.key.token

    # Stored only as a hash, like the token.
    accounts = await service.list_accounts()
    stored = accounts[0]
    assert stored.recovery_digest
    assert result.recovery_code not in str(stored.model_dump())


@pytest.mark.asyncio
async def test_redeeming_returns_a_key_on_the_same_account_and_did(service):
    registered = await service.register("Ada")

    recovered = await service.redeem_recovery_code(registered.recovery_code)

    assert recovered.account_id == registered.account_id
    assert recovered.did == registered.did, "recovery must not orphan the identity"
    user = await service.validate_api_key(recovered.key.token)
    assert user.account_id == registered.account_id
    # The DID is what record ownership keys on, so this is what makes the
    # account's own private records visible again.
    assert user.subject_did == registered.did


@pytest.mark.asyncio
async def test_redeeming_revokes_the_keys_it_replaces(service):
    """Serves 'it leaked' as well as 'I lost it', so the old key must die."""
    from fastapi import HTTPException

    registered = await service.register("Ada")
    await service.redeem_recovery_code(registered.recovery_code)

    with pytest.raises(HTTPException) as exc:
        await service.validate_api_key(registered.key.token)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_a_code_cannot_be_redeemed_twice(service):
    from fastapi import HTTPException

    registered = await service.register("Ada")
    replacement = await service.redeem_recovery_code(registered.recovery_code)

    with pytest.raises(HTTPException) as exc:
        await service.redeem_recovery_code(registered.recovery_code)
    assert exc.value.status_code == 401

    # ...and the replacement it issued does work.
    again = await service.redeem_recovery_code(replacement.recovery_code)
    assert again.account_id == registered.account_id


@pytest.mark.asyncio
async def test_a_recovered_key_never_carries_admin(service):
    """A way back in, never a way up — whatever the account held before."""
    registered = await service.register("Ada")
    keys = await service._auth_storage.list_keys()
    promoted = keys[0]
    promoted.permissions = ["read", "write", "admin"]
    await service._auth_storage.save_key(promoted)

    recovered = await service.redeem_recovery_code(registered.recovery_code)
    assert "admin" not in recovered.key.permissions


@pytest.mark.asyncio
async def test_an_unknown_code_is_refused_without_naming_an_account(service):
    from fastapi import HTTPException

    await service.register("Ada")

    with pytest.raises(HTTPException) as exc:
        await service.redeem_recovery_code("not-a-real-code")
    assert exc.value.status_code == 401
    assert "Ada" not in str(exc.value.detail)


@pytest.mark.asyncio
async def test_an_index_pointer_alone_cannot_take_over_an_account(service):
    """Verification reads the digest off the account record, not off the index
    that found it — the same rule that keeps a written index entry from being
    an authentication bypass for API keys."""
    import json

    from fastapi import HTTPException

    victim = await service.register("Victim")
    attacker_code = "attacker-chosen-value"
    storage = service._account_storage
    await storage.storage_service.manager.put_object(
        storage._recovery_index_key(service._token_digest(attacker_code)),
        json.dumps({"account_id": str(victim.account_id)}).encode("utf-8"),
    )

    with pytest.raises(HTTPException) as exc:
        await service.redeem_recovery_code(attacker_code)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_shielded_mode_refuses_recovery_and_names_who_to_ask(
    service, monkeypatch
):
    registered = await service.register("Ada")
    monkeypatch.setattr(
        "src.core.services.auth_service.get_security_policy",
        lambda: get_security_policy(SecurityMode.SHIELDED),
    )

    with pytest.raises(HTTPException) as exc:
        await service.redeem_recovery_code(registered.recovery_code)
    assert exc.value.status_code == 403
    assert exc.value.detail == (
        "Recovery codes are turned off on this node. To get back in, contact Mitra."
    )


@pytest.mark.asyncio
async def test_recovering_with_a_password_replaces_it_and_signs_in(service):
    """#571: the recovery code sets a new password and spends itself."""
    from src.core.auth.passwords import verify_password

    registered, session, _csrf = await service.register_member(
        "ada", "correct horse", "Ada Lovelace", https=True
    )
    recovered, new_session, _csrf = await service.recover_password(
        registered.recovery_code, "brand new horse", https=True
    )

    assert recovered.key is None
    assert recovered.account_id == registered.account_id
    assert recovered.did == registered.did
    assert recovered.recovery_code != registered.recovery_code
    account = await service._account_storage.find_by_username("ada")
    assert verify_password("brand new horse", account.password_hash)
    old = await service._auth_storage.find_by_digest(service._token_digest(session))
    assert old.revoked
    new = await service._auth_storage.find_by_digest(service._token_digest(new_session))
    assert new is not None and not new.revoked and new.kind == "session"

    with pytest.raises(HTTPException) as exc:
        await service.recover_password(
            registered.recovery_code, "brand new horse", https=True
        )
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_a_refused_password_does_not_spend_the_recovery_code(service):
    registered, _session, _csrf = await service.register_member(
        "ada", "correct horse", "Ada Lovelace", https=True
    )

    with pytest.raises(HTTPException) as exc:
        await service.recover_password(registered.recovery_code, "short", https=True)
    assert exc.value.status_code == 422

    recovered, _session, _csrf = await service.recover_password(
        registered.recovery_code, "brand new horse", https=True
    )
    assert recovered.recovery_code


@pytest.mark.asyncio
async def test_a_replaced_server_reports_members_without_identities(
    service, tmp_path, caplog
):
    """They can still sign in, so nothing else would say the keys are gone."""
    await service.register_member("ada", "correct horse", "Ada", https=True)
    assert await service.warn_of_lost_identities() == 0

    service._identity_store = IdentityKeyStore(tmp_path / "replaced")
    assert await service.warn_of_lost_identities() == 1
    assert "1 member(s) have no identity" in caplog.text
    assert "ada" not in caplog.text.split("member(s)")[1].lower()


@pytest.mark.asyncio
async def test_a_member_who_lost_their_identity_gets_one_at_sign_in(service, tmp_path):
    joined = await service.register_member("ada", "correct horse", "Ada", https=True)
    first = joined[0]
    service._identity_store = IdentityKeyStore(tmp_path / "replaced")

    user, _token, _csrf = await service.login("ada", "correct horse", https=True)
    assert user.subject_did and user.subject_did != first.did
    assert await service.warn_of_lost_identities() == 0
    # Once: signing in again keeps it.
    again, _token, _csrf = await service.login("ada", "correct horse", https=True)
    assert again.subject_did == user.subject_did


@pytest.mark.asyncio
async def test_recovery_works_when_the_identity_is_lost(service, tmp_path):
    """It used to change the password, spend the code, and then fail."""
    body, _token, _csrf = await service.register_member(
        "ada", "correct horse", "Ada", https=True
    )
    service._identity_store = IdentityKeyStore(tmp_path / "replaced")
    recovered, _token, _csrf = await service.recover_password(
        body.recovery_code, "brand new horse", https=True
    )
    assert recovered.did and recovered.recovery_code

    service._identity_store = IdentityKeyStore(tmp_path / "replaced-again")
    by_command_line = await service.redeem_recovery_code(recovered.recovery_code)
    assert by_command_line.did and by_command_line.key.token


@pytest.mark.asyncio
async def test_a_failed_recovery_does_not_spend_the_code(service, tmp_path):
    body, _token, _csrf = await service.register_member(
        "ada", "correct horse", "Ada", https=True
    )
    working = service._identity_store
    service._identity_store = EncryptedIdentityStore(_FakeStorageService(), None)
    with pytest.raises(HTTPException) as refused:
        await service.recover_password(
            body.recovery_code, "brand new horse", https=True
        )
    assert refused.value.status_code == 503

    service._identity_store = working
    await service.login("ada", "correct horse", https=True)
    await service.recover_password(body.recovery_code, "brand new horse", https=True)


@pytest.mark.asyncio
async def test_sign_up_is_refused_whole_when_keys_cannot_be_saved(service):
    service._identity_store = EncryptedIdentityStore(_FakeStorageService(), None)
    with pytest.raises(HTTPException) as refused:
        await service.register_member("ada", "correct horse", "Ada", https=True)
    assert refused.value.status_code == 503
    with pytest.raises(HTTPException):
        await service.register("Ada")
    assert await service.list_accounts() == []


@pytest.mark.asyncio
async def test_sign_in_survives_an_identity_store_that_cannot_save(service, tmp_path):
    await service.register_member("ada", "correct horse", "Ada", https=True)

    class _Broken(IdentityKeyStore):
        async def save(self, signing_key, identity):
            raise OSError("disk full")

    service._identity_store = _Broken(tmp_path / "broken")
    user, token, _csrf = await service.login("ada", "correct horse", https=True)
    assert token and user.subject_did is None


@pytest.mark.asyncio
async def test_new_work_is_saved_unsigned_while_a_key_cannot_be_read(
    service, monkeypatch, caplog
):
    """Losing the secret must not stop people publishing, or pass unnoticed."""
    monkeypatch.setenv("OHM_ENCRYPTION_SALT", "a-salt")
    monkeypatch.setenv("OHM_ENCRYPTION_PASSWORD", "a-password")
    storage = _FakeStorageService()
    service._identity_store = EncryptedIdentityStore(storage, CredentialManager())
    ada = await service.create_identity(uuid4(), display_name="Ada")

    signed = await service.sign_provenance_if_possible(
        RecordProvenance(published_by=ada.did)
    )
    assert signed.signed_by == ada.did and signed.signature

    service._identity_store = EncryptedIdentityStore(storage, None)
    unsigned = await service.sign_provenance_if_possible(
        RecordProvenance(published_by=ada.did)
    )
    assert not unsigned.signature
    assert "Saved without a signature" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("encrypted", [True, False], ids=["storage", "disk"])
async def test_a_failed_sign_up_removes_its_identity(service, monkeypatch, encrypted):
    """Wherever the node keeps identities, one nobody was given does not stay."""
    storage = service._account_storage.storage_service
    if encrypted:
        monkeypatch.setenv("OHM_ENCRYPTION_SALT", "salt")
        monkeypatch.setenv("OHM_ENCRYPTION_PASSWORD", "password")
        service._identity_store = EncryptedIdentityStore(storage, CredentialManager())
    kept = await service.register("Ada")
    before = dict(storage.manager._objects)

    async def fail(_account):
        raise OSError("storage is down")

    monkeypatch.setattr(service, "_issue_session", fail)
    with pytest.raises(OSError):
        await service.register_member("grace", "correct horse", "Grace", https=False)

    assert storage.manager._objects == before
    held = await service._identity_store.list_identities()
    assert [i.did for i in held] == [kept.did]


@pytest.mark.asyncio
async def test_two_people_claiming_one_name_at_once_give_one_winner(service):
    results = await asyncio.gather(
        *(
            service.register_member("ada", "correct horse", f"Ada {n}", https=False)
            for n in range(5)
        ),
        return_exceptions=True,
    )
    won = [r for r in results if not isinstance(r, Exception)]
    assert len(won) == 1
    assert {r.reason.value for r in results if isinstance(r, Exception)} == {
        "username_taken"
    }
    assert [a.id for a in await service.list_accounts()] == [won[0][0].account_id]


@pytest.mark.asyncio
async def test_losing_a_name_to_another_server_leaves_the_winner_alone(service):
    """Two processes share no lock, so the loser finds out by reading back."""
    winner = await service.create_account(AccountCreate(display_name="Winner"))
    manager = service._account_storage.storage_service.manager
    put = manager.put_object

    async def overtaken(key, data, *args, **kwargs):
        await put(key, data, *args, **kwargs)
        if key == "auth/usernames/ada.json":
            await put(key, json.dumps({"account_id": str(winner.id)}).encode())

    manager.put_object = overtaken
    with pytest.raises(HTTPException) as exc:
        await service.register_member("ada", "correct horse", "Ada", https=False)

    assert exc.value.status_code == 409
    assert [a.id for a in await service.list_accounts()] == [winner.id]
    assert (await service._account_storage.find_by_username("ada")).id == winner.id
