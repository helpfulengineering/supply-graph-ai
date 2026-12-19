"""LLM credential store: encrypted persistence through the public store interface."""

import pytest
from cryptography.fernet import Fernet

from src.config.llm_config import CredentialManager, LLMProvider
from src.core.storage.llm_credential_store import (
    CredentialUnreadableError,
    LLMCredentialStore,
)


class _InMemoryManager:
    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}

    async def put_object(self, key, data, content_type=None, metadata=None):
        self._objects[key] = data

    async def get_object(self, key):
        return self._objects[key]

    async def delete_object(self, key):
        self._objects.pop(key, None)
        return True

    async def list_objects(self, prefix=None):
        for key, data in self._objects.items():
            if prefix is None or key.startswith(prefix):
                yield {"key": key, "data": data}


class _FakeStorageService:
    def __init__(self) -> None:
        self.manager = _InMemoryManager()


@pytest.fixture
def store() -> LLMCredentialStore:
    key = Fernet.generate_key().decode()
    return LLMCredentialStore(
        _FakeStorageService(),
        CredentialManager(encryption_key=key),
    )


@pytest.mark.asyncio
async def test_saved_credential_is_retrievable(store: LLMCredentialStore):
    await store.save(LLMProvider.ANTHROPIC, "sk-test-secret")
    assert await store.load(LLMProvider.ANTHROPIC) == "sk-test-secret"


@pytest.mark.asyncio
async def test_refuses_to_store_under_default_encryption(monkeypatch):
    # Clear the preferred OHM_ names as well as the deprecated LLM_ ones: the
    # app reads either (src/config/encryption_env.py), and OHM_ wins. Clearing
    # only the legacy names made this pass in CI, where nothing is set, and fail
    # on any machine whose shell or .env supplies real encryption values.
    for suffix in ("KEY", "SALT", "PASSWORD"):
        monkeypatch.delenv(f"OHM_ENCRYPTION_{suffix}", raising=False)
        monkeypatch.delenv(f"LLM_ENCRYPTION_{suffix}", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")
    store = LLMCredentialStore(_FakeStorageService(), CredentialManager())
    with pytest.raises(ValueError, match="default encryption"):
        await store.save(LLMProvider.ANTHROPIC, "sk-should-not-persist")
    assert await store.load(LLMProvider.ANTHROPIC) is None


@pytest.mark.asyncio
async def test_missing_credential_is_absent(store: LLMCredentialStore):
    assert await store.load(LLMProvider.OPENAI) is None


@pytest.mark.asyncio
async def test_deleted_credential_is_absent(store: LLMCredentialStore):
    await store.save(LLMProvider.ANTHROPIC, "sk-temp")
    assert await store.delete(LLMProvider.ANTHROPIC) is True
    assert await store.load(LLMProvider.ANTHROPIC) is None


@pytest.mark.asyncio
async def test_status_never_exposes_full_key(store: LLMCredentialStore):
    secret = "sk-ant-api03-SUPER-SECRET-VALUE-123456"
    await store.save(LLMProvider.ANTHROPIC, secret, model="claude-3-sonnet")
    statuses = await store.list_status()
    assert len(statuses) == 1
    status = statuses[0]
    assert status["provider"] == "anthropic"
    assert status["model"] == "claude-3-sonnet"
    assert status["masked_key"].endswith(secret[-4:])
    assert secret not in status["masked_key"]
    assert "encrypted" not in status
    assert "api_key" not in status


@pytest.mark.asyncio
async def test_status_reports_a_readable_credential(store: LLMCredentialStore):
    await store.save(LLMProvider.ANTHROPIC, "sk-readable")
    assert (await store.list_status())[0]["readable"] is True


@pytest.mark.asyncio
async def test_status_reports_unreadable_after_encryption_material_changes():
    """A key saved under one Fernet key, read back under another.

    This is the production failure: the node still lists the credential as
    configured — and, holding the active record, as active — because every
    field driving that display is plaintext metadata stored beside the key.
    Only decrypting reveals that the runtime can never load it.
    """
    shared_storage = _FakeStorageService()
    original = LLMCredentialStore(
        shared_storage, CredentialManager(encryption_key=Fernet.generate_key().decode())
    )
    await original.save(LLMProvider.ANTHROPIC, "sk-written-under-the-old-key")
    await original.set_active(LLMProvider.ANTHROPIC)
    assert (await original.list_status())[0]["readable"] is True

    rotated = LLMCredentialStore(
        shared_storage, CredentialManager(encryption_key=Fernet.generate_key().decode())
    )
    row = (await rotated.list_status())[0]

    assert row["configured"] is True, "metadata still says a credential is stored"
    assert row["is_active"] is True, "the active record is plaintext and survives"
    assert row["readable"] is False, "but the key itself can no longer be decrypted"

    # Unreadable is reported as its own failure, never as absence: returning
    # None here would make "cannot decrypt" look identical to "never saved".
    with pytest.raises(CredentialUnreadableError, match="cannot be decrypted"):
        await rotated.load(LLMProvider.ANTHROPIC)


@pytest.mark.asyncio
async def test_absent_credential_is_none_not_an_error(store: LLMCredentialStore):
    assert await store.load(LLMProvider.ANTHROPIC) is None


@pytest.mark.asyncio
async def test_set_model_changes_the_model_and_keeps_the_key(
    store: LLMCredentialStore,
):
    # The stored key is never shown again, so changing only the model has to
    # work without it (#680).
    await store.save(LLMProvider.ANTHROPIC, "sk-test-secret", model="old-model")
    before = (await store.list_status())[0]

    assert await store.set_model(LLMProvider.ANTHROPIC, "new-model") is True

    assert await store.model_for(LLMProvider.ANTHROPIC) == "new-model"
    assert await store.load(LLMProvider.ANTHROPIC) == "sk-test-secret"
    after = (await store.list_status())[0]
    assert after["model"] == "new-model"
    assert after["masked_key"] == before["masked_key"]
    assert after["readable"] is True


@pytest.mark.asyncio
async def test_set_model_does_not_invent_a_credential(store: LLMCredentialStore):
    assert await store.set_model(LLMProvider.ANTHROPIC, "new-model") is False
    assert await store.list_status() == []
    assert await store.model_for(LLMProvider.ANTHROPIC) is None


@pytest.mark.asyncio
async def test_model_for_is_none_when_none_was_chosen(store: LLMCredentialStore):
    await store.save(LLMProvider.ANTHROPIC, "sk-test-secret")
    assert await store.model_for(LLMProvider.ANTHROPIC) is None
