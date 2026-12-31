"""One-time links that let one person set how they sign in to one account.

An account nobody can sign in to yet gets a *setup* link, any other a *reset*
link. Which one it is depends on the account when the link is opened, so it is
not stored.

Each account has one object, so a new link replaces the last one. Only the digest
of the secret is kept.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any, List, Literal, Optional
from uuid import UUID

from src.core.auth.refusals import RefusalReason
from src.core.storage.constants import AUTH_SETUP_LINKS_PREFIX

LinkKind = Literal["setup", "reset"]
LinkStatus = Literal["waiting", "used", "expired", "revoked"]

# A reset link opens an account that has something in it.
LASTS = {"setup": timedelta(days=7), "reset": timedelta(days=1)}


@dataclass
class LinkUse:
    at: datetime
    by: UUID  # Who made the link, not who used it


@dataclass
class SetupLink:
    account_id: UUID
    digest: str
    created_at: datetime
    created_by: UUID
    expires_at: datetime
    # Using it also makes the account an admin
    admin: bool = False
    used: bool = False
    revoked: bool = False
    # The uses of this account's links, this one and those before it
    uses: List[LinkUse] = field(default_factory=list)

    @property
    def status(self) -> LinkStatus:
        if self.used:
            return "used"
        if self.revoked:
            return "revoked"
        return "waiting" if datetime.utcnow() < self.expires_at else "expired"


#: What to say about a link that is no longer waiting to be used.
ENDED = {
    "used": (RefusalReason.SETUP_LINK_USED, "That link has already been used."),
    "revoked": (RefusalReason.SETUP_LINK_REVOKED, "That link has been cancelled."),
    "expired": (RefusalReason.SETUP_LINK_EXPIRED, "That link has expired."),
}


def token_account(token: str) -> Optional[UUID]:
    """The account a link's token names. Its secret still has to match."""
    try:
        return UUID(token.split(".")[0])
    except ValueError:
        return None


def _key(account_id: UUID) -> str:
    return f"{AUTH_SETUP_LINKS_PREFIX}/{account_id}.json"


async def save(manager: Any, link: SetupLink) -> None:
    await manager.put_object(
        key=_key(link.account_id),
        # Ids and times are the only values here that JSON does not know.
        data=json.dumps(
            asdict(link),
            default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v),
        ).encode("utf-8"),
        content_type="application/json",
    )


def _load(data: bytes) -> SetupLink:
    body = json.loads(data.decode("utf-8"))
    return SetupLink(
        **{
            **body,
            "account_id": UUID(body["account_id"]),
            "created_at": datetime.fromisoformat(body["created_at"]),
            "created_by": UUID(body["created_by"]),
            "expires_at": datetime.fromisoformat(body["expires_at"]),
            "uses": [
                LinkUse(datetime.fromisoformat(use["at"]), UUID(use["by"]))
                for use in body["uses"]
            ],
        }
    )


async def load(manager: Any, account_id: UUID) -> Optional[SetupLink]:
    try:
        return _load(await manager.get_object(_key(account_id)))
    except FileNotFoundError:
        return None


async def list_all(manager: Any) -> List[SetupLink]:
    prefix = f"{AUTH_SETUP_LINKS_PREFIX}/"
    return [
        _load(obj.get("data") or await manager.get_object(obj["key"]))
        async for obj in manager.list_objects(prefix=prefix)
    ]
