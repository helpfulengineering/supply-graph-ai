"""Public security-policy response model (#373).

Derived from ``tests/api/golden/identity_security_policy.json``.

**Keep this in step with :class:`~src.config.security_policy.SecurityPolicy`.**
The route returns ``to_public_dict()``, an ``asdict`` of that dataclass, so a
knob added there and not here would be silently filtered out of the response —
the exact failure a response model introduces. The golden in
``tests/integration/test_okh_misc_contract.py`` fails when the two diverge,
which is what makes this a coupling with a gate rather than a comment.
"""

from datetime import date, datetime
from typing import Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from src.core.auth.setup_links import LinkKind, LinkStatus


class SecurityPolicyResponse(BaseModel):
    """The deployment's identity/trust posture. Knobs, not secrets."""

    mode: str
    require_auth_for_writes: bool
    custodial_keys_allowed: bool
    grant_ttl_days: int
    recovery: str
    trust_bootstrap: str
    mdns_advertise: bool
    metadata_logging: str
    registry_attestations: str
    anonymous_submission_allowed: bool
    open_registration: bool
    # Who may register right now: open, invite, or closed. This follows an
    # operator's stored choice when there is one, and the mode otherwise.
    # open_registration stays the mode's own knob.
    registration: str
    key_ttl_days: int
    admin_break_glass: bool
    # Not mode knobs. The route attaches them from settings so the signup form
    # can name the node and the person who runs it.
    node_name: str
    operator_name: str


class RegistrationUpdate(BaseModel):
    """An operator's choice of who may register on this node."""

    registration: Literal["open", "invite", "closed"]


class RegistrationState(BaseModel):
    registration: Literal["open", "invite", "closed"]


class InviteMint(BaseModel):
    """An admin's request for an invite link."""

    ttl_days: int = Field(..., gt=0)
    use_limit: Optional[int] = Field(default=None, gt=0)


class MintedInviteResponse(BaseModel):
    """The token exists only in this response."""

    invite_id: UUID
    token: str
    expires_at: datetime
    use_limit: Optional[int] = None


class InviteSummary(BaseModel):
    invite_id: UUID
    expires_at: datetime
    use_limit: Optional[int] = None
    uses: int
    revoked: bool


class SetupLinkCreate(BaseModel):
    """Who the link is for: an account, a new person, or the node's first admin."""

    account_id: Optional[UUID] = None
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    first_admin: Optional[bool] = Field(
        default=None,
        description="Using the link makes the person an admin. Refused with 409 "
        "once the node has one",
    )
    ttl_days: Optional[int] = Field(
        default=None,
        ge=1,
        le=30,
        description="Unset, a setup link lasts 7 days, and a reset link or one for "
        "the first admin 1",
    )

    @model_validator(mode="after")
    def _one_of_them(self) -> "SetupLinkCreate":
        if sum(map(bool, (self.account_id, self.display_name, self.first_admin))) != 1:
            raise ValueError("Give one of account_id, display_name or first_admin")
        return self


class CreatedSetupLink(BaseModel):
    """The token exists only in this response. It goes after ``/setup#``."""

    account_id: UUID
    kind: LinkKind
    token: str
    expires_at: datetime


class SetupLinkSummary(BaseModel):
    """An account's latest link. Its secret is not repeated here."""

    account_id: UUID
    display_name: str
    status: LinkStatus
    admin: bool = Field(description="Using it makes the account an admin")
    created_at: datetime
    expires_at: datetime


class OpenedSetupLink(BaseModel):
    """What the page needs to ask the person who opened a link."""

    kind: LinkKind
    display_name: str
    username: Optional[str] = None
    admin: bool = Field(description="Their password has to be good enough for one")


class CoordinateGrant(BaseModel):
    """An admin making someone a coordinator on this node."""

    subject_did: str


class MemberFacilitySummary(BaseModel):
    name: str
    processes: List[str]
    visibility: str


class AdministeredMember(BaseModel):
    """One person affiliated to an organisation the caller administers."""

    subject_did: str
    display_name: str
    grant_id: UUID
    expires_at: datetime


class AdministeredOrganisation(BaseModel):
    """An organisation whose claimed admin is the caller, and its members."""

    space_did: str
    display_name: str
    members: List[AdministeredMember]


class AffiliationCreate(BaseModel):
    """The organisation admin affiliating a person."""

    space_did: str
    subject_did: str


class AffiliationSummary(BaseModel):
    """One organisation the caller may publish for."""

    space_did: str
    display_name: str
    expires_at: datetime


class MemberInventoryRow(BaseModel):
    """What a coordinator sees of one member. Not a directory."""

    username: Optional[str] = None
    display_name: str
    facilities: List[MemberFacilitySummary]


AccountAction = Literal["sign_up", "sign_in", "recovery"]


class FormOpened(BaseModel):
    """The web app saying that someone was shown one of the three forms."""

    form: AccountAction


class AttemptTally(BaseModel):
    """How one kind of attempt went on one day. Counts, never who."""

    opened: int = Field(0, description="Times the form was shown")
    succeeded: int = 0
    refused: int = Field(0, description="The node said no")
    failed: int = Field(0, description="The node broke")
    reasons: Dict[str, int] = Field(description="Refused and failed, by reason")


class SignupDay(BaseModel):
    """One day (UTC) of sign-ups, sign-ins and recoveries."""

    date: date
    sign_up: AttemptTally
    sign_in: AttemptTally
    recovery: AttemptTally
    nobody_joined: bool = Field(description="People tried to join and none could")
    server_fault: bool = Field(description="An attempt failed because the node broke")
