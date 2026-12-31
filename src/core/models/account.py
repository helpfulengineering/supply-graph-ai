"""Account model — the custodial unit of identity (person, space or script).

An ``Account`` is who a write is attributed to and what an API key belongs to.
In Slice 1 accounts are custodial (no keypair); Slice 2 binds them to a
self-sovereign ``did:key`` via ``subject_did``.
"""

from datetime import datetime
from enum import Enum
from typing import Literal, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class AccountKind(str, Enum):
    """Who an account is for: a human, an organizational space, or a script.

    A ``service`` account has no password or DID, and is never an admin or a
    member. Its records are its own, whichever key it uses.
    """

    PERSON = "person"
    SPACE = "space"
    SERVICE = "service"


# The synthetic account that env-configured API keys map to. Deployments that
# authenticate solely via API_KEYS get a stable, attributable owner instead of a
# blanket-admin dummy.
ROOT_ACCOUNT_ID = UUID("00000000-0000-0000-0000-000000000001")


class Account(BaseModel):
    """A custodial identity that owns API keys and authors records."""

    id: UUID = Field(default_factory=uuid4)
    display_name: str
    kind: AccountKind = AccountKind.PERSON
    created_at: datetime = Field(default_factory=datetime.utcnow)
    disabled: bool = False
    # SHA-256 of the account's current recovery code (#414). The code itself is
    # never stored, and this is verified against directly rather than trusting
    # the index that found the account — the same rule as API key digests.
    recovery_digest: Optional[str] = None
    # Set when the person signed up with a password (#570). Absent on accounts
    # minted by the command-line registration, which still issues a token.
    username: Optional[str] = None
    # Argon2id. Excluded from API serialisation; account storage writes it
    # back explicitly so a response model cannot leak it by forgetting.
    password_hash: Optional[str] = Field(default=None, exclude=True)


class AccountSummary(Account):
    """An account as an admin sees it."""

    # Stored on its own (see auth/admin_role.py), never on the account
    admin: bool = False
    # Set when a grant made them an admin before 0.20.0. It no longer does, and nobody
    # has given them the role. It is the DID that revoking the grant takes
    lost_admin_did: Optional[str] = None
    # The link that can be made for them: "setup" while nobody can sign in to the
    # account, "reset" after that. None for one that no person signs in to
    link_kind: Optional[Literal["setup", "reset"]] = None


class AccountCreate(BaseModel):
    """Request payload for creating an account. A script has its own (``ScriptCreate``)."""

    display_name: str
    kind: Literal[AccountKind.PERSON, AccountKind.SPACE] = AccountKind.PERSON
