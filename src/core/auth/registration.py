"""Who may register on this node (#568).

Unset follows the security mode: peacetime and crisis are open, shielded is
closed. A value an operator stores overrides the mode.
"""

from __future__ import annotations

import json
import logging
from enum import Enum
from pathlib import Path
from typing import Any

from fastapi import status

from src.config import settings
from src.config.security_policy import SecurityPolicy
from src.core.storage import node_settings
from src.core.storage.node_settings import SettingUnreadable

from .refusals import Refusal, RefusalReason

logger = logging.getLogger(__name__)


class Registration(str, Enum):
    OPEN = "open"
    INVITE = "invite"
    CLOSED = "closed"


_SETTING = "registration"


def _legacy_file() -> Path:
    """Where the choice was kept before it moved in with the node's data."""
    return Path(settings.OHM_FEDERATION_DATA_DIR).expanduser() / "registration.json"


def _parse(value: dict) -> Registration:
    try:
        return Registration(value["registration"])
    except (KeyError, ValueError) as exc:
        raise SettingUnreadable(f"{_SETTING}: {exc!r}") from exc


def _load_legacy() -> Registration | None:
    file = _legacy_file()
    if not file.is_file():
        return None
    try:
        return _parse(json.loads(file.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise SettingUnreadable(f"{file}: {exc}") from exc


async def load(manager: Any) -> Registration | None:
    """The operator's choice, or None when they have not made one.

    Raises :class:`SettingUnreadable` when it cannot be read.
    """
    stored = await node_settings.read(manager, _SETTING)
    # The file still counts until it has been moved, so a node whose first
    # start could not reach storage does not forget that it was closed.
    return _parse(stored) if stored is not None else _load_legacy()


async def save(manager: Any, value: Registration) -> None:
    await node_settings.write(manager, _SETTING, {"registration": value.value})
    _legacy_file().unlink(missing_ok=True)


async def adopt_legacy_file(manager: Any) -> None:
    """Move a choice kept on disk by an older version. Storage wins if both exist."""
    legacy = _load_legacy()
    if legacy is None:
        return
    if await node_settings.read(manager, _SETTING) is None:
        await save(manager, legacy)
        logger.info("Moved the sign-up setting (%s) into storage", legacy.value)
    else:
        _legacy_file().unlink(missing_ok=True)


async def effective(policy: SecurityPolicy, manager: Any) -> Registration:
    """The value in force: an operator's choice, or the mode's default.

    Closed when the choice cannot be read. Falling back to the mode would open
    a node its operator had closed.
    """
    try:
        stored = await load(manager)
    except SettingUnreadable as exc:
        logger.error("Sign-ups refused: cannot read the sign-up setting (%s)", exc)
        return Registration.CLOSED
    if stored is not None:
        return stored
    if policy.open_registration:
        return Registration.OPEN
    return Registration.CLOSED


async def refuse_uninvited(policy: SecurityPolicy, manager: Any) -> None:
    """Refuse signup when this node is not taking uninvited registrations."""
    registration = await effective(policy, manager)
    if registration is Registration.OPEN:
        return
    if registration is Registration.CLOSED:
        reason = RefusalReason.REGISTRATION_CLOSED
        detail = (
            "This node is closed to new sign-ups. "
            f"To ask about joining, contact {settings.OHM_NODE_OPERATOR}."
        )
    else:
        reason = RefusalReason.INVITE_REQUIRED
        detail = (
            "New accounts here need an invite link. "
            f"To get one, contact {settings.OHM_NODE_OPERATOR}."
        )
    raise Refusal(status.HTTP_403_FORBIDDEN, reason, detail)
