"""Contract tests for admin LLM credential management.

Credential endpoints must reject anonymous callers even when
ENVIRONMENT=development (unlike require_admin, which relaxes in peacetime).
"""

from __future__ import annotations

import os
import sys
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))


def _get_app() -> tuple[FastAPI, FastAPI]:
    from src.core.main import api_v1

    app = FastAPI()
    app.mount("/v1", api_v1)
    return app, api_v1


@pytest.mark.asyncio
@pytest.mark.contract
async def test_put_credential_rejects_anonymous_in_development(monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    app, _ = _get_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        resp = await client.put(
            "/v1/api/llm/credentials/anthropic",
            json={"api_key": "sk-secret", "model": "claude-test"},
        )
    assert resp.status_code == 401, resp.text


@pytest.mark.asyncio
@pytest.mark.contract
async def test_put_credential_stores_and_returns_masked_status(monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    from src.core.api.dependencies import require_admin_strict
    from src.core.api.routes.llm import get_llm_credential_store, get_llm_service
    from src.core.models.auth import AuthenticatedUser

    admin = AuthenticatedUser(
        key_id=uuid4(), name="admin", permissions=["admin"], account_id=uuid4()
    )
    store = MagicMock()
    store.save = AsyncMock(return_value=None)
    store.list_status = AsyncMock(
        return_value=[
            {
                "provider": "anthropic",
                "model": "claude-test",
                "masked_key": "****1234",
                "configured": True,
                "is_active": True,
                "readable": True,
            }
        ]
    )
    llm_svc = MagicMock()
    llm_svc.add_provider = AsyncMock(return_value=True)
    llm_svc.set_active_provider = AsyncMock(return_value=True)
    llm_svc.remove_provider = AsyncMock(return_value=True)

    app, api_v1 = _get_app()
    api_v1.dependency_overrides[require_admin_strict] = lambda: admin
    api_v1.dependency_overrides[get_llm_credential_store] = lambda: store
    api_v1.dependency_overrides[get_llm_service] = lambda: llm_svc
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            resp = await client.put(
                "/v1/api/llm/credentials/anthropic",
                json={
                    "api_key": "sk-secret-1234",
                    "model": "claude-test",
                    "activate": False,
                },
            )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["provider"] == "anthropic"
        assert body["masked_key"] == "****1234"
        assert "sk-secret" not in resp.text
        store.save.assert_awaited()
    finally:
        api_v1.dependency_overrides.clear()


# --- Changing only the model (#680) -----------------------------------------


def _status_row(model: str, *, is_active: bool = True) -> dict:
    return {
        "provider": "anthropic",
        "model": model,
        "masked_key": "****1234",
        "configured": True,
        "is_active": is_active,
        "readable": True,
    }


async def _patch_model(store, llm_svc, body, *, admin=True):
    """PATCH the credential with the store and service stood in, return the reply."""
    from src.core.api.dependencies import require_admin_strict
    from src.core.api.routes.llm import get_llm_credential_store, get_llm_service
    from src.core.models.auth import AuthenticatedUser

    caller = AuthenticatedUser(
        key_id=uuid4(), name="admin", permissions=["admin"], account_id=uuid4()
    )
    app, api_v1 = _get_app()
    if admin:
        api_v1.dependency_overrides[require_admin_strict] = lambda: caller
    api_v1.dependency_overrides[get_llm_credential_store] = lambda: store
    api_v1.dependency_overrides[get_llm_service] = lambda: llm_svc
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            return await client.patch("/v1/api/llm/credentials/anthropic", json=body)
    finally:
        api_v1.dependency_overrides.clear()


def _stand_ins(*, active: bool = True):
    from src.config.llm_config import LLMProvider

    store = MagicMock()
    store.load = AsyncMock(return_value="sk-stored-key")
    store.set_model = AsyncMock(return_value=True)
    store.model_for = AsyncMock(return_value="claude-new")
    store.get_active = AsyncMock(return_value=LLMProvider.ANTHROPIC if active else None)
    store.list_status = AsyncMock(return_value=[_status_row("claude-new")])
    llm_svc = MagicMock()
    llm_svc._providers = {}
    llm_svc.config = MagicMock(default_model="the-default")
    llm_svc.add_provider = AsyncMock(return_value=True)
    llm_svc.remove_provider = AsyncMock(return_value=True)
    llm_svc.set_active_provider = AsyncMock(return_value=True)
    return store, llm_svc


@pytest.mark.asyncio
@pytest.mark.contract
async def test_patch_credential_rejects_anonymous_in_development(monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    store, llm_svc = _stand_ins()

    resp = await _patch_model(store, llm_svc, {"model": "claude-new"}, admin=False)

    assert resp.status_code == 401, resp.text
    store.set_model.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.contract
async def test_patch_changes_the_model_without_the_key(monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    store, llm_svc = _stand_ins()

    resp = await _patch_model(store, llm_svc, {"model": "claude-new"})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["provider"] == "anthropic"
    assert body["model"] == "claude-new"
    assert body["masked_key"] == "****1234"
    assert "sk-stored-key" not in resp.text
    store.set_model.assert_awaited_once()
    assert store.set_model.await_args.args[1] == "claude-new"
    store.save.assert_not_called()  # the key is never rewritten


@pytest.mark.asyncio
@pytest.mark.contract
async def test_patch_applies_the_model_to_the_running_service(monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    store, llm_svc = _stand_ins(active=True)

    resp = await _patch_model(store, llm_svc, {"model": "claude-new"})

    assert resp.status_code == 200, resp.text
    config = llm_svc.add_provider.await_args.args[0]
    assert config.model == "claude-new"
    assert config.api_key == "sk-stored-key"
    llm_svc.set_active_provider.assert_awaited()


@pytest.mark.asyncio
@pytest.mark.contract
async def test_patch_does_not_make_an_inactive_provider_active(monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    store, llm_svc = _stand_ins(active=False)

    resp = await _patch_model(store, llm_svc, {"model": "claude-new"})

    assert resp.status_code == 200, resp.text
    llm_svc.set_active_provider.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.contract
async def test_patch_is_404_when_nothing_is_stored(monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    store, llm_svc = _stand_ins()
    store.load = AsyncMock(return_value=None)

    resp = await _patch_model(store, llm_svc, {"model": "claude-new"})

    assert resp.status_code == 404, resp.text
    store.set_model.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.contract
async def test_patch_is_409_when_the_stored_key_cannot_be_read(monkeypatch):
    from src.core.storage.llm_credential_store import CredentialUnreadableError

    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    store, llm_svc = _stand_ins()
    store.load = AsyncMock(side_effect=CredentialUnreadableError("cannot decrypt"))

    resp = await _patch_model(store, llm_svc, {"model": "claude-new"})

    assert resp.status_code == 409, resp.text
    store.set_model.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.contract
@pytest.mark.parametrize("body", [{"model": ""}, {"model": "   "}, {}])
async def test_patch_refuses_a_blank_or_missing_model(monkeypatch, body):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "development")
    store, llm_svc = _stand_ins()

    resp = await _patch_model(store, llm_svc, body)

    assert resp.status_code == 422, resp.text
    store.set_model.assert_not_awaited()
