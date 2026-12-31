"""
Authentication and authorization data models.

This module defines the data models for API key management,
authentication, and authorization.
"""

from datetime import datetime, timezone
from typing import Annotated, List, Literal, Optional
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from .account import ROOT_ACCOUNT_ID, AccountKind


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


# A time in UTC without a timezone, like ``datetime.utcnow()``, which it is
# compared with. A time sent with a timezone is converted.
NaiveUtc = Annotated[datetime, AfterValidator(_naive_utc)]


class APIKey(BaseModel):
    """API Key model for storage"""

    key_id: UUID
    key_hash: str  # bcrypt hashed token
    # SHA-256 of the token, used only as a lookup key so authentication does not
    # have to scan (#409). Safe as a plain digest because the token is 256 bits
    # of CSPRNG output, not a password: there is no brute-force surface for a
    # stretching function to defend. ``None`` on keys issued before #409 — a
    # bcrypt hash cannot be reversed, so those can never gain one.
    token_digest: Optional[str] = None
    name: str
    description: Optional[str] = None
    permissions: List[str] = Field(default_factory=list)
    created_at: datetime
    last_used_at: Optional[datetime] = None
    expires_at: Optional[NaiveUtc] = None
    revoked: bool = False
    created_by: str = "system"
    # ``session`` is a browser sign-in. It lives in this store so revoking
    # every key (recovery) ends sessions too, and it is refused when presented
    # as a Bearer token (#570).
    kind: str = "api_key"
    # SHA-256 of the CSRF token issued with a session. Compared against the
    # ``X-OHM-CSRF`` header, never against the cookie that delivered it.
    csrf_digest: Optional[str] = None


class APIKeyCreate(BaseModel):
    """Request model for creating API key"""

    name: str
    description: Optional[str] = None
    permissions: List[str] = Field(default_factory=lambda: ["read"])
    expires_at: Optional[NaiveUtc] = None
    account_id: Optional[UUID] = None  # owning account; defaults to the root account


class KeyOwner(BaseModel):
    """The account a key belongs to. Only the id, if no account is stored for it."""

    id: UUID
    name: Optional[str] = None
    kind: Optional[AccountKind] = None


class APIKeyResponse(BaseModel):
    """Response model for API key (without hash)"""

    key_id: UUID
    name: str
    description: Optional[str] = None
    permissions: List[str]
    created_at: datetime
    last_used_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    revoked: bool = False
    token: Optional[str] = None  # Only returned on creation
    owner: Optional[KeyOwner] = None  # Only when an admin lists every key


class ScriptKeyRequest(BaseModel):
    """How long a script's new key works."""

    days: Optional[int] = Field(
        default=None,
        gt=0,
        le=3650,
        description=(
            "Up to the node's `key_ttl_days`. Left out, a first key gets all of "
            "them, and a replacement lasts as long as the key before it"
        ),
    )


class ScriptCreate(ScriptKeyRequest):
    """A script to add. ``write`` includes ``read``."""

    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    access: Literal["read", "write"]


class Script(BaseModel):
    """A script's account, and the key it uses."""

    id: UUID
    name: str
    access: Literal["read", "write"]
    created_at: datetime
    disabled: bool
    # None when its key was revoked and not replaced
    key_expires_at: Optional[datetime] = None
    key_last_used_at: Optional[datetime] = None


class ScriptWithKey(Script):
    """The only answer that holds the key."""

    token: str


class LinkUse(BaseModel):
    """A link from an admin set this account's password."""

    at: datetime
    by: str = Field(description="The admin who made the link")


class AuthenticatedUser(BaseModel):
    """Model representing the identity behind an authenticated request.

    Backed today by an API key; ``account_id`` is who writes are attributed to,
    and ``subject_did`` is a placeholder for the self-sovereign DID added in Slice 2.
    """

    key_id: UUID
    name: str
    permissions: List[str]
    account_id: UUID = ROOT_ACCOUNT_ID
    subject_did: Optional[str] = None
    # Verbs a grant on this node adds. Empty until whoami resolves them.
    # The key's own permissions stay in ``permissions``.
    capabilities: List[str] = Field(default_factory=list)
    # The account holds the admin role. ``permissions`` has ``admin`` only while
    # it is unlocked. Filled by whoami and sign-in; False anywhere else.
    admin_role: bool = False
    # Links from admins that set this account's password. Filled by whoami, so that
    # its owner can spot one that was not theirs.
    link_uses: List[LinkUse] = Field(default_factory=list)
    # A browser session, and when its password was last entered for admin work
    # (None while locked). For the node's own checks, never sent.
    is_session: bool = Field(default=False, exclude=True)
    unlocked_at: Optional[datetime] = Field(default=None, exclude=True)


class RegistrationCreate(BaseModel):
    """Request payload for self-service registration.

    A username and password sign the person in with a session cookie (#570).
    Leaving both out keeps the command-line registration, which still returns
    a token, for one release.
    """

    display_name: str = Field(..., min_length=1, max_length=200)
    # Bounded well above the node's own rules (auth/usernames.py, passwords.py),
    # so that a value which breaks one is refused with the rule it broke.
    username: Optional[str] = Field(default=None, max_length=1024)
    password: Optional[str] = Field(default=None, max_length=1024)
    # Presented by someone who followed an invite link. Ignored when the node
    # is open. Required when the node is invite-only.
    invite: Optional[str] = Field(default=None, max_length=128)


class LoginRequest(BaseModel):
    """Username and password for a browser session."""

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class RegistrationResponse(BaseModel):
    """What a newly registered person needs to start using the node.

    Flat rather than nesting the full ``Identity``: a registrant needs their DID,
    not the rotation chain, and ``key.token`` is the only time the token exists.
    """

    account_id: UUID
    display_name: str
    did: str
    # Present for command-line registration. Website registration leaves this
    # empty and sets a session cookie instead (#570).
    key: Optional[APIKeyResponse] = None
    #: The way back in if the token is lost. Shown once, like the token, and
    #: stored only as a hash. Registration is the only place it is issued, and
    #: redeeming it issues a replacement.
    recovery_code: Optional[str] = None


class SetupLinkCheck(BaseModel):
    """The part of a setup or reset link after the ``#``."""

    token: str = Field(..., min_length=1, max_length=512)


class SetupLinkUse(SetupLinkCheck):
    """How they will sign in. A reset link takes only the password."""

    # Bounded as in RegistrationCreate
    password: str = Field(..., min_length=1, max_length=1024)
    username: Optional[str] = Field(default=None, max_length=1024)
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=200)


class PasswordChange(BaseModel):
    """The password in use now, and the one to replace it."""

    # Bounded as in RegistrationCreate
    current_password: str = Field(..., min_length=1, max_length=1024)
    new_password: str = Field(..., min_length=1, max_length=1024)


class AdminUnlock(BaseModel):
    """The caller's own password, to do admin work in this browser."""

    # Bounded as in RegistrationCreate
    password: str = Field(..., min_length=1, max_length=1024)
    # Only when the node answers that the password is too weak for an admin
    new_password: Optional[str] = Field(default=None, min_length=1, max_length=1024)


class RecoveryRedeem(BaseModel):
    """Request payload for redeeming a recovery code.

    A password sets a new one, signs the browser in, and returns no API token
    (#571). Omitting it keeps the command-line recovery, which still returns a
    token, for one release.
    """

    code: str = Field(..., min_length=1, max_length=512)
    # Bounded as in RegistrationCreate
    password: Optional[str] = Field(default=None, max_length=1024)
