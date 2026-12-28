"""Once a key is revoked, nothing that was already running can bring it back.

Several operations read a key, wait, and save the whole of it. One that read the
key before it was revoked used to save it as not revoked. These run against real
local storage, because what is stored is the point.
"""

import asyncio

import pytest
from fastapi import HTTPException

from src.core.models.auth import APIKeyCreate, AuthenticatedUser
from src.core.services.auth_service import AuthenticationService
from src.core.storage.auth_storage import AuthStorage
from src.core.storage.base import StorageConfig
from src.core.storage.constants import AUTH_REVOCATIONS_PREFIX
from src.core.storage.manager import StorageManager


class _Storage:
    def __init__(self, path) -> None:
        self.manager = StorageManager(
            StorageConfig(provider="local", bucket_name=str(path))
        )


@pytest.fixture
def service(tmp_path) -> AuthenticationService:
    svc = AuthenticationService()
    svc._auth_storage = AuthStorage(_Storage(tmp_path))
    svc._initialized = True
    return svc


async def _minted(service):
    return await service.create_api_key(APIKeyCreate(name="k", permissions=["read"]))


async def _finish_after_revocation(service, key, operation):
    """Run ``operation`` up to its save, revoke the key, then let it save."""
    storage = service._auth_storage
    save = storage.save_key
    about_to_save, revoked = asyncio.Event(), asyncio.Event()

    async def held(stale):
        about_to_save.set()
        await revoked.wait()
        await save(stale)

    storage.save_key = held
    running = asyncio.create_task(operation)
    await asyncio.wait_for(about_to_save.wait(), 5)
    storage.save_key = save
    await service.revoke_api_key(key.key_id)
    revoked.set()
    await running


async def _assert_revoked(service, key):
    with pytest.raises(HTTPException) as refused:
        await service.validate_api_key(key.token)
    assert refused.value.status_code == 401
    # Not only refused, but also shown as revoked to the person who checks.
    (listed,) = await service.list_api_keys()
    assert listed.revoked is True


@pytest.mark.asyncio
async def test_a_request_in_progress_does_not_undo_a_revocation(service):
    key = await _minted(service)
    await _finish_after_revocation(service, key, service.validate_api_key(key.token))
    await _assert_revoked(service, key)


@pytest.mark.asyncio
async def test_a_renewal_in_progress_does_not_undo_a_revocation(service):
    key = await _minted(service)
    admin = AuthenticatedUser(key_id=key.key_id, name="a", permissions=["admin"])
    await _finish_after_revocation(
        service, key, service.renew_api_key(admin, key.key_id)
    )
    await _assert_revoked(service, key)


@pytest.mark.asyncio
async def test_a_key_is_refused_when_its_revocation_cannot_be_checked(service):
    key = await _minted(service)
    assert await service.validate_api_key(key.token)
    manager = service._auth_storage.storage_service.manager
    get_object = manager.get_object

    async def failing(name, *args):
        if name.startswith(AUTH_REVOCATIONS_PREFIX):
            raise ConnectionError("storage is unreachable")
        return await get_object(name, *args)

    manager.get_object = failing
    with pytest.raises(HTTPException) as refused:
        await service.validate_api_key(key.token)
    assert refused.value.status_code == 401
