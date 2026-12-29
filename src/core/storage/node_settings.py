"""Settings an operator changes while the node runs, kept with the node's data.

They used to be files on the server's disk, which a hosted node loses whenever
the server is replaced: a node its operator had closed came back open. In the
object store they survive that, and every process reads the same answer.

Nothing here is cached. A setting that decides who may join, or who may spend
the operator's money, has to change everywhere the moment it is saved.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from .constants import NODE_SETTINGS_PREFIX


class SettingUnreadable(RuntimeError):
    """The setting may exist, but this node cannot tell what it says.

    Distinct from "never set", which is ``None``. Callers must not treat this
    as the default: the operator may have chosen something stricter.
    """


def _key(name: str) -> str:
    return f"{NODE_SETTINGS_PREFIX}/{name}.json"


async def read(manager: Any, name: str) -> Optional[Dict[str, Any]]:
    """The stored value, or None when it was never set."""
    if manager is None:
        raise SettingUnreadable(f"{name}: storage is not connected")
    try:
        value = json.loads(await manager.get_object(_key(name)))
    except FileNotFoundError:
        return None
    except Exception as exc:
        raise SettingUnreadable(f"{name}: {exc}") from exc
    if not isinstance(value, dict):
        raise SettingUnreadable(f"{name}: not a settings object")
    return value


async def write(manager: Any, name: str, value: Dict[str, Any]) -> None:
    if manager is None:
        raise SettingUnreadable(f"{name}: storage is not connected")
    await manager.put_object(
        key=_key(name),
        data=json.dumps(value).encode("utf-8"),
        content_type="application/json",
    )
