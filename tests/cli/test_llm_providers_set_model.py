"""`ohm llm providers set --model` saves the model it reports (#680).

It used to apply the model to the CLI's own in-process service and print
``model: X`` without writing it to the credential store, so on the node it
changed nothing.
"""

from __future__ import annotations

import asyncio
from typing import List

import pytest
from click.testing import CliRunner
from cryptography.fernet import Fernet

from src.cli.main import cli
from src.config.llm_config import CredentialManager, LLMProvider
from src.core.llm.providers.base import BaseLLMProvider, LLMProviderType
from src.core.llm.service import LLMService, LLMServiceConfig
from src.core.services.storage_service import StorageService
from src.core.storage.llm_credential_store import LLMCredentialStore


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


class _FakeStorage:
    def __init__(self) -> None:
        self.manager = _InMemoryManager()


class _FakeProvider(BaseLLMProvider):
    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    async def generate(self, request):
        raise NotImplementedError

    async def health_check(self) -> bool:
        return self._connected

    def get_available_models(self) -> List[str]:
        return [self.config.model]

    def estimate_cost(self, request) -> float:
        return 0.0


@pytest.fixture
def node(monkeypatch):
    """A node's storage and LLM service, stood in, plus the store the CLI reads."""
    key = Fernet.generate_key().decode()
    storage = _FakeStorage()
    service = LLMService(
        "test-llm-providers-set",
        LLMServiceConfig(name="test-llm-providers-set", providers={}),
    )
    service._provider_classes = {LLMProviderType.ANTHROPIC: _FakeProvider}
    service._providers = {}
    service._provider_configs = {}

    async def get_storage():
        return storage

    async def get_service():
        return service

    monkeypatch.setattr(StorageService, "get_instance", staticmethod(get_storage))
    monkeypatch.setattr(LLMService, "get_instance", staticmethod(get_service))
    monkeypatch.setattr(
        "src.config.llm_config.CredentialManager",
        lambda: CredentialManager(encryption_key=key),
    )
    store = LLMCredentialStore(storage, CredentialManager(encryption_key=key))
    return store, service


def _set(*args):
    return CliRunner().invoke(cli, ["llm", "providers", "set", "anthropic", *args])


def test_the_model_is_saved_not_just_reported(node):
    store, service = node
    asyncio.run(store.save(LLMProvider.ANTHROPIC, "sk-live-key", model="old-model"))

    result = _set("--model", "new-model")

    assert result.exit_code == 0, result.output
    assert asyncio.run(store.model_for(LLMProvider.ANTHROPIC)) == "new-model"
    config = service._provider_configs[LLMProviderType.ANTHROPIC]
    assert config.model == "new-model"
    assert "new-model" in result.output


def test_the_key_survives_a_model_change(node):
    store, _ = node
    asyncio.run(store.save(LLMProvider.ANTHROPIC, "sk-live-key", model="old-model"))

    _set("--model", "new-model")

    assert asyncio.run(store.load(LLMProvider.ANTHROPIC)) == "sk-live-key"


def test_without_a_model_the_stored_one_is_used(node):
    store, service = node
    asyncio.run(store.save(LLMProvider.ANTHROPIC, "sk-live-key", model="stored-model"))

    result = _set()

    assert result.exit_code == 0, result.output
    config = service._provider_configs[LLMProviderType.ANTHROPIC]
    assert config.model == "stored-model"


def test_it_does_not_invent_a_credential(node):
    store, _ = node

    result = _set("--model", "new-model")

    assert result.exit_code == 1
    assert asyncio.run(store.model_for(LLMProvider.ANTHROPIC)) is None
    assert asyncio.run(store.list_status()) == []
