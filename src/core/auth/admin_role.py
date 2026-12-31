"""The admin role: who holds it, and which browser sessions have it unlocked.

Three kinds of object, each written on its own. None is a field on the account or
the session, because those are read, changed and saved whole: a request already
in progress would write back a role or an unlock that had just been taken away.

Taking one away is a write too, never a delete. Storage answers a failed delete
the same way as a missing object, and a role that could not be removed must not
look removed.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Optional
from uuid import UUID

from src.core.storage.constants import (
    AUTH_ADMIN_ACTIVITY_PREFIX,
    AUTH_ADMIN_UNLOCKS_PREFIX,
    AUTH_ADMINS_PREFIX,
)

IDLE_LIMIT = timedelta(minutes=30)
UNLOCK_LIMIT = timedelta(hours=4)
RECENT_PASSWORD = timedelta(minutes=5)
_RECORD_USE_EVERY = timedelta(minutes=1)


async def _read(manager: Any, prefix: str, name: UUID) -> Optional[datetime]:
    """The time stored there. None when there is none; any other failure raises."""
    try:
        data = await manager.get_object(f"{prefix}/{name}.json")
    except FileNotFoundError:
        return None
    at = json.loads(data.decode("utf-8"))["at"]
    return datetime.fromisoformat(at) if at else None


async def _write(
    manager: Any, prefix: str, name: UUID, at: Optional[datetime], **details: str
) -> None:
    await manager.put_object(
        key=f"{prefix}/{name}.json",
        data=json.dumps({"at": at and at.isoformat(), **details}).encode("utf-8"),
        content_type="application/json",
    )


async def is_admin(manager: Any, account_id: UUID) -> bool:
    return await _read(manager, AUTH_ADMINS_PREFIX, account_id) is not None


async def list_admins(manager: Any) -> set[UUID]:
    prefix = f"{AUTH_ADMINS_PREFIX}/"
    ids = [
        UUID(obj["key"].removeprefix(prefix).removesuffix(".json"))
        async for obj in manager.list_objects(prefix=prefix)
    ]
    return {account_id for account_id in ids if await is_admin(manager, account_id)}


async def grant(manager: Any, account_id: UUID, by: UUID) -> None:
    await _write(manager, AUTH_ADMINS_PREFIX, account_id, datetime.utcnow(), by=str(by))


async def remove(manager: Any, account_id: UUID, by: UUID) -> None:
    await _write(manager, AUTH_ADMINS_PREFIX, account_id, None, by=str(by))


async def unlock(manager: Any, session_id: UUID) -> None:
    await _write(manager, AUTH_ADMIN_UNLOCKS_PREFIX, session_id, datetime.utcnow())


async def lock(manager: Any, session_id: UUID) -> None:
    await _write(manager, AUTH_ADMIN_UNLOCKS_PREFIX, session_id, None)


async def unlocked_since(
    manager: Any, session_id: UUID, account_id: UUID
) -> Optional[datetime]:
    """When this session's password was last entered, or None while it is locked.

    One read for everyone who has not unlocked, which is almost every request.
    """
    at = await _read(manager, AUTH_ADMIN_UNLOCKS_PREFIX, session_id)
    now = datetime.utcnow()
    if at is None or now - at >= UNLOCK_LIMIT:
        return None
    if now - at >= IDLE_LIMIT:
        used = await _read(manager, AUTH_ADMIN_ACTIVITY_PREFIX, session_id)
        if used is None or now - used >= IDLE_LIMIT:
            return None
    # An unlock from before the role was last given does not count: the role may
    # have been taken away in between.
    granted = await _read(manager, AUTH_ADMINS_PREFIX, account_id)
    return at if granted and granted <= at else None


async def record_use(manager: Any, session_id: UUID) -> None:
    """Note an admin request, at most once a minute."""
    now = datetime.utcnow()
    used = await _read(manager, AUTH_ADMIN_ACTIVITY_PREFIX, session_id)
    if used is None or now - used >= _RECORD_USE_EVERY:
        await _write(manager, AUTH_ADMIN_ACTIVITY_PREFIX, session_id, now)
