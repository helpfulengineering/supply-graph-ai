"""A reader of the local store sees an object as it was, or as it is: never half.

Every request with an API key rewrites that key's file (``last_used_at``). The
write used to empty the file first, so a parallel request could read nothing,
fail to authenticate, and be told that its own private record does not exist.
"""

import asyncio
import json

import pytest

from src.core.storage.base import StorageConfig
from src.core.storage.providers.local import LocalStorageProvider

KEY = "auth/api-keys/one.json"
OLD, NEW = b'{"v": 1}', b'{"v": 2}'


@pytest.fixture
def store(tmp_path):
    return LocalStorageProvider(
        StorageConfig(provider="local", bucket_name=str(tmp_path))
    )


async def _listed(store):
    return [obj["key"] async for obj in store.list_objects()]


@pytest.mark.asyncio
async def test_reads_during_a_rewrite_see_a_whole_object(store):
    await store.put_object(KEY, OLD)

    async def write():
        for _ in range(100):
            await store.put_object(KEY, NEW)

    async def read():
        for _ in range(100):
            json.loads(await store.get_object(KEY))
            # Loads the metadata file, which is rewritten in the same way.
            assert await _listed(store) == [KEY]

    await asyncio.gather(write(), read(), read(), read())


@pytest.mark.asyncio
async def test_a_failed_write_keeps_the_old_object_and_leaves_nothing(
    store, tmp_path, monkeypatch
):
    await store.put_object(KEY, OLD)
    before = sorted(tmp_path.rglob("*"))

    def refuse(*_args):
        raise OSError("disk full")

    monkeypatch.setattr("src.core.storage.providers.local.os.replace", refuse)
    with pytest.raises(OSError, match="disk full"):
        await store.put_object(KEY, NEW)

    assert await store.get_object(KEY) == OLD
    assert sorted(tmp_path.rglob("*")) == before


@pytest.mark.asyncio
async def test_a_file_left_by_a_killed_write_is_not_an_object(store, monkeypatch):
    await store.put_object(KEY, OLD)
    # A process that is killed cleans nothing up.
    monkeypatch.setattr("src.core.storage.providers.local.os.replace", lambda *_: None)
    await store.put_object(KEY, NEW)
    assert await _listed(store) == [KEY]
