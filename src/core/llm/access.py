"""Who may use the language model on this node, and the daily limit for strangers.

An operator pays for every run. The setting decides who may start one:

- ``off``: nobody
- ``members``: anyone signed in (the default)
- ``everyone``: also signed-out visitors, up to a node-wide number a day

The environment can only make it stricter. ``LLM_ENABLED=false`` is off whatever
is stored, and ``GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM=true`` rules out
``everyone``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from ..storage import node_settings
from ..storage.constants import LLM_SIGNED_OUT_RUNS_PREFIX
from ..storage.node_settings import SettingUnreadable

logger = logging.getLogger(__name__)

_SETTING = "llm-access"
DEFAULT_SIGNED_OUT_RUNS_PER_DAY = 20


class LLMAccess(str, Enum):
    OFF = "off"
    MEMBERS = "members"
    EVERYONE = "everyone"


@dataclass(frozen=True)
class AccessInForce:
    access: LLMAccess
    signed_out_runs_per_day: int
    everyone_allowed: bool
    # The environment variable holding the setting at ``off``, if one is.
    locked_by: Optional[str] = None


async def _manager() -> Optional[Any]:
    """The node's object store, or None when this process has none.

    Without one nothing can have been stored, which is a command-line run on a
    laptop rather than a setting that could not be read.
    """
    from ..services.storage_service import StorageService

    return (await StorageService.get_instance()).manager


async def in_force() -> AccessInForce:
    """The setting this node is applying now."""
    from src.config.schema import get_settings

    settings = get_settings()
    account_required = settings.generate_from_url_require_auth_for_llm
    access = LLMAccess.EVERYONE if account_required is False else LLMAccess.MEMBERS
    per_day = DEFAULT_SIGNED_OUT_RUNS_PER_DAY
    try:
        manager = await _manager()
        stored = await node_settings.read(manager, _SETTING) if manager else None
        if stored is not None:
            access = LLMAccess(stored["access"])
            per_day = int(stored["signed_out_runs_per_day"])
    except (SettingUnreadable, KeyError, TypeError, ValueError) as exc:
        logger.error("Language model off: cannot read who may use it (%s)", exc)
        access = LLMAccess.OFF

    if account_required and access is LLMAccess.EVERYONE:
        access = LLMAccess.MEMBERS
    locked_by = None if settings.llm_enabled else "LLM_ENABLED"
    return AccessInForce(
        access=LLMAccess.OFF if locked_by else access,
        signed_out_runs_per_day=per_day,
        everyone_allowed=account_required is not True,
        locked_by=locked_by,
    )


async def save(access: LLMAccess, signed_out_runs_per_day: int) -> None:
    await node_settings.write(
        await _manager(),
        _SETTING,
        {
            "access": access.value,
            "signed_out_runs_per_day": signed_out_runs_per_day,
        },
    )


async def signed_out_runs_today() -> int:
    manager = await _manager()
    today = _today()
    return sum([1 async for _ in manager.list_objects(prefix=today)]) if manager else 0


async def reserve_signed_out_runs(count: int) -> bool:
    """Take ``count`` of today's signed-out runs, or none when too few are left.

    One object per run, written before counting. Two requests racing for the
    last run may both be refused, but the limit is never passed, and no process
    has to hold the count.
    """
    limit = (await in_force()).signed_out_runs_per_day
    try:
        manager = await _manager()
        if manager is None:
            return False
        today = _today()
        mine = [f"{today}{uuid4()}.json" for _ in range(count)]
        for key in mine:
            await manager.put_object(
                key=key, data=b"{}", content_type="application/json"
            )
        runs = [
            obj["key"]
            async for obj in manager.list_objects(
                prefix=f"{LLM_SIGNED_OUT_RUNS_PREFIX}/"
            )
        ]
        kept = sum(key.startswith(today) for key in runs) <= limit
        for key in runs:
            if not key.startswith(today) or (not kept and key in mine):
                await manager.delete_object(key)
        return kept
    except Exception as exc:  # noqa: BLE001 (no count means no spending)
        logger.error("Cannot count signed-out language model runs: %s", exc)
        return False


def _today() -> str:
    return f"{LLM_SIGNED_OUT_RUNS_PREFIX}/{datetime.now(timezone.utc):%Y-%m-%d}/"
