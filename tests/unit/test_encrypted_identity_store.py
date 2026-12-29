"""Members' signing keys kept with the node's data, encrypted."""

import json
from datetime import datetime, timedelta

import pytest
import pytest_asyncio

from src.config.llm_config import CredentialManager
from src.core.federation.identity import generate_identity
from src.core.models.identity import Identity, IdentityKind, IdentityLink
from src.core.storage.identity_key_store import (
    EncryptedIdentityStore,
    IdentityKeyStore,
    IdentityKeyUnreadable,
    open_identity_store,
    primary_identity,
)
from src.core.storage.manager import StorageManager
from src.config.storage_config import StorageConfig

BORN = datetime(2026, 1, 1)


@pytest.fixture
def secret(monkeypatch):
    def use(password: str) -> CredentialManager:
        monkeypatch.setenv("OHM_ENCRYPTION_KEY", "")
        monkeypatch.setenv("LLM_ENCRYPTION_KEY", "")
        monkeypatch.setenv("LLM_ENCRYPTION_SALT", "")
        monkeypatch.setenv("LLM_ENCRYPTION_PASSWORD", "")
        monkeypatch.setenv("OHM_ENCRYPTION_SALT", "a-salt" if password else "")
        monkeypatch.setenv("OHM_ENCRYPTION_PASSWORD", password)
        return CredentialManager()

    return use


class _Service:
    def __init__(self, manager):
        self.manager = manager


@pytest_asyncio.fixture
async def storage(tmp_path):
    """The real local provider, so a missing object fails as it does in use."""
    manager = StorageManager(
        StorageConfig(provider="local", bucket_name=str(tmp_path / "objects"))
    )
    await manager.connect()
    return _Service(manager)


def _person(name="Ada", account="acct", kind=IdentityKind.PERSON, age=0, links=()):
    key = generate_identity(name)
    return key, Identity(
        did=key.did,
        kind=kind,
        display_name=name,
        account_id=account,
        created_at=BORN + timedelta(days=age),
        links_in=list(links),
    )


def _rotation(old: Identity, new_did: str) -> IdentityLink:
    return IdentityLink(
        from_did=old.did,
        to_did=new_did,
        reason="rotation",
        signed_by=old.did,
        signature="00",
    )


@pytest.mark.asyncio
async def test_a_key_survives_a_new_server_and_is_never_stored_in_the_clear(
    storage, secret, tmp_path
):
    key, identity = _person()
    await EncryptedIdentityStore(storage, secret("one")).save(key, identity)

    # A replacement server: same storage and secret, nothing on its disk.
    replacement = await open_identity_store(storage, tmp_path / "empty")
    held = await replacement.load_signing_key(key.did)
    assert held.to_identity_file()["private_key_hex"] == (
        key.to_identity_file()["private_key_hex"]
    )
    assert await replacement.load_identity(key.did) == identity
    assert await replacement.find_primary_did("acct") == key.did
    assert await replacement.list_identities() == [identity]

    private = key.to_identity_file()["private_key_hex"].encode()
    files = [f for f in (tmp_path / "objects").rglob("*") if f.is_file()]
    assert files
    assert not [f for f in files if private in f.read_bytes()]


@pytest.mark.asyncio
async def test_missing_is_none_and_never_an_error(storage, secret):
    store = EncryptedIdentityStore(storage, secret("one"))
    assert await store.load_signing_key("did:key:zMissing") is None
    assert await store.load_identity("did:key:zMissing") is None
    assert await store.find_primary_did("nobody") is None


@pytest.mark.asyncio
async def test_a_storage_failure_is_not_a_missing_identity(secret):
    """Reading it as missing would replace the identity of whoever signs in."""

    class _Down:
        async def get_object(self, key):
            raise ConnectionError("down")

    store = EncryptedIdentityStore(_Service(_Down()), secret("one"))
    with pytest.raises(ConnectionError):
        await store.find_primary_did("acct")


@pytest.mark.parametrize("password", ["two", ""])
@pytest.mark.asyncio
async def test_a_changed_or_missing_secret_keeps_the_identity_and_says_so(
    storage, secret, tmp_path, password
):
    key, identity = _person()
    await EncryptedIdentityStore(storage, secret("one")).save(key, identity)

    secret(password)
    store = await open_identity_store(storage, tmp_path)
    assert isinstance(store, EncryptedIdentityStore), "fell back to an empty disk"
    assert await store.find_primary_did("acct") == key.did
    assert await store.count_unreadable() == 1
    with pytest.raises(IdentityKeyUnreadable):
        await store.load_signing_key(key.did)

    secret("one")
    restored = await open_identity_store(storage, tmp_path)
    assert (await restored.load_signing_key(key.did)).did == key.did
    assert await restored.count_unreadable() == 0


@pytest.mark.asyncio
async def test_another_identitys_key_is_refused(storage, secret):
    store = EncryptedIdentityStore(storage, secret("one"))
    ada, bob = _person("Ada", "ada"), _person("Bob", "bob")
    await store.save(*ada)
    await store.save(*bob)
    swapped = json.loads(await storage.manager.get_object(store._key(bob[0].did)))
    swapped["did"] = ada[0].did
    await store._put(store._key(ada[0].did), swapped)

    with pytest.raises(IdentityKeyUnreadable):
        await store.load_signing_key(ada[0].did)


@pytest.mark.asyncio
async def test_a_node_without_a_secret_keeps_using_the_disk(storage, secret, tmp_path):
    secret("")
    assert isinstance(await open_identity_store(storage, tmp_path), IdentityKeyStore)


@pytest.mark.asyncio
async def test_no_fallback_to_disk_when_storage_cannot_be_read(secret, tmp_path):
    secret("")
    store = await open_identity_store(_Service(None), tmp_path)
    with pytest.raises(IdentityKeyUnreadable):
        await store.save(*_person())


@pytest.mark.parametrize("encrypted", [True, False])
@pytest.mark.asyncio
async def test_an_account_acts_as_its_newest_rotation(
    storage, secret, tmp_path, encrypted
):
    """The old disk lookup took whichever DID sorted first."""
    store = (
        EncryptedIdentityStore(storage, secret("one"))
        if encrypted
        else IdentityKeyStore(tmp_path)
    )
    for n in range(8):  # one try passes half the time by luck
        account = f"acct-{n}"
        key, first = _person(account=account)
        await store.save(key, first)
        new_key, second = _person(account=account, age=1)
        second.links_in = [_rotation(first, second.did)]
        await store.save(new_key, second)
        assert await store.find_primary_did(account) == second.did


def test_which_identity_is_primary():
    _, person = _person(age=1)
    _, later = _person(age=2)
    _, space = _person(kind=IdentityKind.SPACE, age=0)
    assert primary_identity([space, later, person]) is person
    assert primary_identity([space]) is space
    assert primary_identity([]) is None


@pytest.mark.asyncio
async def test_identities_on_disk_are_copied_and_the_files_kept(
    storage, secret, tmp_path
):
    disk = IdentityKeyStore(tmp_path / "fed")
    key, first = _person()
    new_key, second = _person(age=1)
    second.links_in = [_rotation(first, second.did)]
    await disk.save(key, first)
    await disk.save(new_key, second)
    (tmp_path / "fed" / "identities" / "broken.json").write_text("{")

    store = EncryptedIdentityStore(storage, secret("one"))
    assert await store.adopt(disk) == 2
    assert await store.find_primary_did("acct") == second.did
    assert (await store.load_signing_key(key.did)).did == key.did
    assert len(await disk.list_identities()) == 2
    assert await store.adopt(disk) == 0, "a second start copies nothing"


@pytest.mark.asyncio
async def test_the_file_on_disk_repairs_a_key_the_secret_no_longer_opens(
    storage, secret, tmp_path
):
    disk = IdentityKeyStore(tmp_path / "fed")
    pair = _person()
    await disk.save(*pair)
    await EncryptedIdentityStore(storage, secret("one")).adopt(disk)

    store = EncryptedIdentityStore(storage, secret("two"))
    assert await store.count_unreadable() == 1
    assert await store.adopt(disk) == 1
    assert await store.count_unreadable() == 0


@pytest.mark.asyncio
async def test_an_admin_can_replace_a_key_only_once_it_is_unusable(storage, secret):
    """`ohm identity identities create`, for a secret that is lost for good."""
    key, first = _person()
    await EncryptedIdentityStore(storage, secret("one")).save(key, first)

    readable = EncryptedIdentityStore(storage, secret("one"))
    await readable.save(*_person(age=1))
    assert await readable.find_primary_did("acct") == first.did

    lost = EncryptedIdentityStore(storage, secret("two"))
    new_key, replacement = _person(age=2)
    await lost.save(new_key, replacement)
    assert await lost.find_primary_did("acct") == replacement.did


@pytest.mark.asyncio
async def test_an_old_file_never_brings_back_a_superseded_identity(
    storage, secret, tmp_path
):
    """The file predates a rotation, and the secret is briefly wrong."""
    disk = IdentityKeyStore(tmp_path / "fed")
    key, first = _person()
    await disk.save(key, first)
    store = EncryptedIdentityStore(storage, secret("one"))
    await store.adopt(disk)
    new_key, second = _person(age=1)
    second.links_in = [_rotation(first, second.did)]
    await store.save(new_key, second)

    wrong = EncryptedIdentityStore(storage, secret("two"))
    await wrong.adopt(disk)
    assert await wrong.find_primary_did("acct") == second.did
