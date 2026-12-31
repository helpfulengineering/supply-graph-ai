"""Identity API — the unified surface for API keys and accounts.

Backed by :class:`AuthenticationService` (parity service stem ``auth``) and
exposed under ``tags=["identity"]``. Management operations require the ``admin``
permission when the security policy enforces write auth (peacetime production);
in dev/test they are open, preserving existing flows. See
``notes/federated-identity-spec.md`` Slice 1.
"""

from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    status,
)

from src.config import settings
from src.config.security_policy import SecurityMode, get_security_policy
from src.core.auth.registration import effective as effective_registration

from ...models.account import Account, AccountCreate, AccountSummary
from ...models.attestation import Attestation, AttestationIssue, CertifyRequest
from ...auth.origin import (
    assert_allowed_origin,
    assert_password_channel,
    request_is_https,
)
from ...auth.refusals import Refusal, RefusalBody, RefusalReason
from ...auth.sessions import (
    apply_session_cookies,
    clear_session_cookies,
    read_session_cookie,
)
from ...models.auth import (
    AdminUnlock,
    APIKeyCreate,
    APIKeyResponse,
    AuthenticatedUser,
    LoginRequest,
    PasswordChange,
    RecoveryRedeem,
    RegistrationCreate,
    RegistrationResponse,
    Script,
    ScriptCreate,
    ScriptKeyRequest,
    ScriptWithKey,
    SetupLinkCheck,
    SetupLinkUse,
)
from ...models.binding import (
    DirectoryEntry,
    DirectoryPublishRequest,
    DomainBindRequest,
    DomainBindStartResponse,
    DomainVerifyRequest,
    IdentityBinding,
    OAuthBindRequest,
)
from ...models.capability import CapabilityGrant, GrantIssue
from ...models.identity import Identity, IdentityMint
from ...models.space import SpaceClaim, SpaceClaimRequest
from ...services.storage_service import StorageService
from ...services.auth_service import (
    SELF_SERVICE_PERMISSIONS,
    AuthenticationService,
    refuse_longer_key,
    self_service_expiry,
)
from ..account_attempts import COUNTS, count, count_link_as
from ..dependencies import (
    get_current_user,
    require_admin,
    require_admin_strict,
    require_coordinate,
    require_recent_admin,
)
from ..models.base import SuccessResponse
from ..models.identity.policy import (
    AdministeredOrganisation,
    AffiliationCreate,
    AffiliationSummary,
    CoordinateGrant,
    CreatedSetupLink,
    FormOpened,
    InviteMint,
    InviteSummary,
    MemberInventoryRow,
    MintedInviteResponse,
    OpenedSetupLink,
    RegistrationState,
    RegistrationUpdate,
    SecurityPolicyResponse,
    SetupLinkCreate,
    SetupLinkSummary,
    SignupDay,
)

router = APIRouter()

#: How sign-up, sign-in and recovery say no.
_REFUSALS: Dict[int | str, Dict[str, Any]] = {
    code: {"model": RefusalBody} for code in (401, 403, 409, 429)
}


async def get_auth_service() -> AuthenticationService:
    return await AuthenticationService.get_instance()


@router.get("/whoami", response_model=AuthenticatedUser, summary="Current identity")
async def whoami(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Return the identity (key + account) behind the presented credential.

    ``capabilities`` are the verbs a grant on this node adds. A coordinator
    is named here and is still not an admin. ``admin_role`` says the account is
    one, and ``permissions`` has ``admin`` only while it is unlocked.
    """
    svc = await get_auth_service()
    if user.is_session:
        user.admin_role = await svc.has_admin_role(user.account_id)
        user.link_uses = await svc.link_uses(user.account_id)
    scope = svc.local_node_scope()
    if scope is not None and user.subject_did:
        granted = await svc.resolve_capabilities(user.subject_did, scope)
        user = user.model_copy(update={"capabilities": sorted(granted)})
    return user


@router.get(
    "/security-policy",
    response_model=SecurityPolicyResponse,
    summary="Active security mode policy",
)
async def show_security_policy() -> Dict[str, Any]:
    """Return the active ``SecurityPolicy`` knobs (deployment posture, not secret).

    ``node_name`` and ``operator_name`` are not mode knobs. They travel with
    this public document because the signup form already reads it, and that
    form has to say which node, and who runs it, the account is on.
    """
    policy = get_security_policy()
    data = policy.to_public_dict()
    storage = await StorageService.get_instance()
    chosen = await effective_registration(policy, storage.manager)
    data["registration"] = chosen.value
    data["node_name"] = settings.OHM_FEDERATION_NODE_NAME
    data["operator_name"] = settings.OHM_NODE_OPERATOR
    return data


@router.put(
    "/registration",
    response_model=RegistrationState,
    summary="Set who may register on this node",
)
async def set_registration(
    payload: RegistrationUpdate,
    _admin: AuthenticatedUser = Depends(require_admin_strict),
    svc: AuthenticationService = Depends(get_auth_service),
) -> RegistrationState:
    """Store open, invite, or closed. Overrides the security mode's default.

    Always requires an admin, including in development, because this decides
    whether a stranger can create an account.
    """
    value = await svc.set_registration(payload.registration)
    return RegistrationState(registration=value)


@router.post(
    "/invites",
    response_model=MintedInviteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Mint an invite link",
)
async def mint_invite(
    payload: InviteMint,
    _caller: AuthenticatedUser = Depends(require_coordinate),
    svc: AuthenticationService = Depends(get_auth_service),
) -> MintedInviteResponse:
    """Mint a multi-use invite. The token is in this response and nowhere else."""
    minted = await svc.mint_invite(payload.ttl_days, use_limit=payload.use_limit)
    return MintedInviteResponse(
        invite_id=minted.invite_id,
        token=minted.token,
        expires_at=minted.expires_at,
        use_limit=minted.use_limit,
    )


@router.get(
    "/invites",
    response_model=List[InviteSummary],
    summary="List invite links",
)
async def list_invites(
    _caller: AuthenticatedUser = Depends(require_coordinate),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[InviteSummary]:
    """Invites on this node. Tokens are not repeated here."""
    rows = await svc.list_invites()
    return [
        InviteSummary(
            invite_id=row.invite_id,
            expires_at=row.expires_at,
            use_limit=row.use_limit,
            uses=row.uses,
            revoked=row.revoked,
        )
        for row in rows
    ]


@router.post(
    "/invites/{invite_id}/revoke",
    response_model=InviteSummary,
    summary="Revoke an invite link",
)
async def revoke_invite(
    invite_id: UUID = Path(...),
    _caller: AuthenticatedUser = Depends(require_coordinate),
    svc: AuthenticationService = Depends(get_auth_service),
) -> InviteSummary:
    row = await svc.revoke_invite(invite_id)
    return InviteSummary(
        invite_id=row.invite_id,
        expires_at=row.expires_at,
        use_limit=row.use_limit,
        uses=row.uses,
        revoked=row.revoked,
    )


@router.post(
    "/coordinate",
    response_model=CapabilityGrant,
    status_code=status.HTTP_201_CREATED,
    summary="Grant coordinate on this node",
)
async def issue_coordinate(
    payload: CoordinateGrant,
    _admin: AuthenticatedUser = Depends(require_admin_strict),
    svc: AuthenticationService = Depends(get_auth_service),
) -> CapabilityGrant:
    """Make ``subject_did`` a coordinator here. The response shows the expiry."""
    return await svc.issue_coordinate_grant(payload.subject_did)


@router.post(
    "/affiliations",
    response_model=CapabilityGrant,
    status_code=status.HTTP_201_CREATED,
    summary="Affiliate a person to an organisation",
)
async def affiliate_member(
    payload: AffiliationCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> CapabilityGrant:
    """The organisation's admin issues a space-scoped publish grant."""
    return await svc.affiliate(user.subject_did, payload.space_did, payload.subject_did)


@router.delete(
    "/affiliations/{grant_id}",
    response_model=SuccessResponse,
    summary="Unaffiliate a person",
)
async def unaffiliate_member(
    grant_id: UUID = Path(...),
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SuccessResponse:
    """The organisation's admin revokes the publish grant."""
    await svc.unaffiliate(user.subject_did, grant_id)
    return SuccessResponse(success=True, message=f"Affiliation {grant_id} revoked")


@router.post(
    "/affiliations/{grant_id}/renew",
    response_model=CapabilityGrant,
    status_code=status.HTTP_201_CREATED,
    summary="Renew an affiliation",
)
async def renew_affiliation(
    grant_id: UUID = Path(...),
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> CapabilityGrant:
    """The organisation's admin issues a fresh publish grant and retires the old one."""
    return await svc.renew_affiliation(user.subject_did, grant_id)


@router.get(
    "/affiliations/administered",
    response_model=List[AdministeredOrganisation],
    summary="Organisations the caller administers",
)
async def list_administered_affiliations(
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[AdministeredOrganisation]:
    """Members of organisations this person administers, with each grant's expiry."""
    if not user.subject_did:
        return []
    return await svc.list_administered(user.subject_did)


@router.get(
    "/affiliations",
    response_model=List[AffiliationSummary],
    summary="Organisations the caller may publish for",
)
async def list_affiliations(
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[AffiliationSummary]:
    """Current affiliations. A caller with no personal identity has none."""
    if not user.subject_did:
        return []
    return await svc.list_affiliations(user.subject_did)


async def member_facilities() -> list:
    """Facilities the member inventory joins to accounts."""
    from ...services.okw_service import OKWService

    okw = await OKWService.get_instance()
    return await okw.coordinator_facilities()


@router.get(
    "/members",
    response_model=List[MemberInventoryRow],
    summary="Member inventory for a coordinator",
)
async def list_members(
    _caller: AuthenticatedUser = Depends(require_coordinate),
    svc: AuthenticationService = Depends(get_auth_service),
    facilities: list = Depends(member_facilities),
) -> List[MemberInventoryRow]:
    """Account names and each member's facilities. Not a member directory."""
    return await svc.member_inventory(facilities)


@router.post(
    "/keys",
    response_model=APIKeyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an API key",
)
async def create_key(
    payload: APIKeyCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> APIKeyResponse:
    """Mint an API key. The plaintext token is returned only in this response.

    Scoped rather than admin-only (#413): an ordinary person mints keys on
    their own account — a second one for the CLI, a replacement before revoking
    the old — and cannot mint for anyone else, above the self-service floor, or
    for longer than the policy's ``key_ttl_days``. An admin keeps all three
    abilities, except that an admin key is not made from a browser: a script
    injected into a page could use one long after the browser locks.
    """
    if user.is_session:
        for_someone_else = payload.account_id not in (None, user.account_id)
        if for_someone_else and "admin" not in user.permissions:
            await svc.refuse_locked_admin(user)
        if "admin" in payload.permissions and await svc.has_admin_role(user.account_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "An admin key cannot be created from a browser. Use "
                    "`ohm identity keys create` with an admin key"
                ),
            )
        # Someone signed in means themselves, not the node, unless they say so.
        payload = payload.model_copy(
            update={
                "account_id": payload.account_id or user.account_id,
                "expires_at": payload.expires_at or self_service_expiry(),
            }
        )
    if "admin" not in user.permissions:
        if payload.expires_at:
            refuse_longer_key(payload.expires_at)
        payload = payload.model_copy(
            update={
                "account_id": user.account_id,
                "permissions": [
                    p for p in payload.permissions if p in SELF_SERVICE_PERMISSIONS
                ]
                or list(SELF_SERVICE_PERMISSIONS),
                "expires_at": payload.expires_at or self_service_expiry(),
            }
        )
    return await svc.create_api_key(payload)


@router.get("/keys", response_model=List[APIKeyResponse], summary="List API keys")
async def list_keys(
    mine: bool = Query(False, description="Only your own, for an admin too"),
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[APIKeyResponse]:
    """List API keys — your own, or all of them for an admin.

    Tokens are never returned here.
    """
    return await svc.list_api_keys_for(user, mine)


@router.delete(
    "/keys/{key_id}", response_model=SuccessResponse, summary="Revoke an API key"
)
async def revoke_key(
    key_id: UUID = Path(...),
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SuccessResponse:
    """Revoke a key you own; an admin may revoke any."""
    await svc.revoke_api_key_for(user, key_id)
    return SuccessResponse(success=True, message=f"API key {key_id} revoked")


@router.post(
    "/keys/revoke-others",
    response_model=SuccessResponse,
    summary="Revoke every other key on your account",
)
async def revoke_other_keys(
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SuccessResponse:
    """Kill every key on your account except the one making this request.

    The panic case is "I pasted my key somewhere I should not have"; enumerating
    and revoking one at a time is the wrong thing to ask of someone in it.
    """
    revoked = await svc.revoke_other_keys(user)
    return SuccessResponse(
        success=True, message=f"Revoked {revoked} other key(s) on your account"
    )


@router.post(
    "/keys/{key_id}/renew",
    response_model=APIKeyResponse,
    summary="Extend a key's expiry",
)
async def renew_key(
    key_id: UUID = Path(...),
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> APIKeyResponse:
    """Push the expiry out by the policy TTL, keeping the same token.

    So nothing has to be re-pasted wherever it is already stored.
    """
    return await svc.renew_api_key(user, key_id)


@router.get("/scripts", response_model=List[Script], summary="List scripts")
async def list_scripts(
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[Script]:
    """Every script on this node, and when its key expires."""
    return await svc.list_scripts()


@router.post(
    "/scripts",
    response_model=ScriptWithKey,
    status_code=status.HTTP_201_CREATED,
    summary="Add a script",
)
async def add_script(
    payload: ScriptCreate,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> ScriptWithKey:
    """Give a script its own account and key. Only this response holds the key.

    It reads what a signed-in member can, and changes only its own records. It is
    never an admin or a member, and has no DID.
    """
    return await svc.add_script(payload)


@router.post(
    "/scripts/{account_id}/replace-key",
    response_model=ScriptWithKey,
    summary="Replace a script's key",
)
async def replace_script_key(
    payload: ScriptKeyRequest,
    account_id: UUID = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> ScriptWithKey:
    """Give a script a new key. The old one stops at once; its records stay its own."""
    return await svc.replace_script_key(account_id, payload.days)


@router.post(
    "/scripts/{account_id}/disable",
    response_model=Script,
    summary="Disable a script",
)
async def disable_script(
    account_id: UUID = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Script:
    """Refuse a script's key from the next request on. There is no way to undo it."""
    return await svc.disable_script(account_id)


@router.post(
    "/accounts",
    response_model=Account,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
)
async def create_account(
    payload: AccountCreate,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Account:
    return await svc.create_account(payload)


@router.get("/accounts", response_model=List[AccountSummary], summary="List accounts")
async def list_accounts(
    unused: bool = Query(
        False,
        description=(
            "Only accounts nobody can sign in to or act as: no username, "
            "recovery code, key or identity"
        ),
    ),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[AccountSummary]:
    return await svc.account_summaries(unused)


@router.post(
    "/accounts/{account_id}/disable",
    response_model=Account,
    summary="Disable an account",
)
async def disable_account(
    account_id: UUID = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Account:
    return await svc.disable_account(account_id)


@router.put(
    "/accounts/{account_id}/admin",
    response_model=Account,
    summary="Make an account an admin",
)
async def make_admin(
    account_id: UUID = Path(...),
    admin: AuthenticatedUser = Depends(require_recent_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Account:
    """Give a person the admin role. They enter their password to use it.

    From a browser, needs your own password entered in the last five minutes.
    """
    return await svc.make_admin(account_id, admin)


@router.delete(
    "/accounts/{account_id}/admin",
    response_model=Account,
    summary="Remove an account's admin role",
)
async def remove_admin(
    account_id: UUID = Path(...),
    admin: AuthenticatedUser = Depends(require_recent_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Account:
    """Take the role away from their next request on, and revoke their admin keys.

    Refused for the last admin. From a browser, needs your own password entered
    in the last five minutes.
    """
    return await svc.remove_admin(account_id, admin)


@router.post(
    "/admin/unlock",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unlock admin access",
    responses=_REFUSALS,
)
async def unlock_admin(
    payload: AdminUnlock,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> None:
    """Enter your own password to use the admin role in this browser.

    Locks after 30 minutes without an admin request, and 4 hours after the
    password. When the answer is `admin_password_weak`, send the same password
    again with a `new_password`. A wrong password answers `403`, as in changing it.
    """
    await svc.unlock_admin(
        user,
        payload.password,
        payload.new_password,
        https=request_is_https(request),
    )


@router.post(
    "/admin/lock",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Lock admin access",
)
async def lock_admin(
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> None:
    """End admin access in this browser now, and stay signed in."""
    await svc.lock_admin(user)


# --- Self-service onboarding (#403) ------------------------------------------


@router.post(
    "/register",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a person on this node",
    responses=_REFUSALS,
)
async def register(
    payload: RegistrationCreate,
    request: Request,
    response: Response,
    svc: AuthenticationService = Depends(get_auth_service),
) -> RegistrationResponse:
    """Self-service onboarding — deliberately unauthenticated.

    A username and password sign the person in with a session cookie and
    return no API token (#570). Omitting both keeps the command-line
    registration, which still returns a token, for one release.

    Refused when the active mode closes registration; the issued credential
    never carries ``admin``.
    """
    assert_allowed_origin(request)
    if payload.username is not None or payload.password is not None:
        if not payload.username or not payload.password:
            raise Refusal(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                RefusalReason.INVALID_REQUEST,
                "Username and password are both required.",
            )
        body, token, csrf = await svc.register_member(
            payload.username,
            payload.password,
            payload.display_name,
            https=request_is_https(request),
            invite=payload.invite,
        )
        _set_session(request, response, token, csrf)
        return body
    return await svc.register(payload.display_name)


@router.post(
    "/login",
    response_model=AuthenticatedUser,
    summary="Sign in",
    responses=_REFUSALS,
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    svc: AuthenticationService = Depends(get_auth_service),
) -> AuthenticatedUser:
    """Sign in with a username and password. Sets the session cookies.

    Deliberately unauthenticated. The failure message does not say which of
    the two was wrong.
    """
    assert_allowed_origin(request)
    user, token, csrf = await svc.login(
        payload.username,
        payload.password,
        https=request_is_https(request),
    )
    _set_session(request, response, token, csrf)
    return user


@router.post(
    "/form-opened",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Count a sign-up, sign-in or recovery form being shown",
)
async def form_opened(payload: FormOpened, request: Request) -> None:
    """Someone was shown a form. Counts one, and keeps nothing else.

    Deliberately unauthenticated: they are not signed in yet. Without it, a form
    that nobody manages to send looks the same as a form nobody opened.
    """
    assert_allowed_origin(request)
    count(payload.form, "opened")


@router.get(
    "/signup-stats",
    response_model=List[SignupDay],
    summary="Sign-ups, sign-ins and recoveries per day",
)
async def show_signup_stats(
    _caller: AuthenticatedUser = Depends(require_coordinate),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[Dict[str, Any]]:
    """The last 30 days with any activity, newest first. Counts only."""
    return await svc.signup_stats(COUNTS)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out")
async def logout(
    request: Request,
    svc: AuthenticationService = Depends(get_auth_service),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    """End the browser session and clear its cookies."""
    token = read_session_cookie(request.cookies)
    if token:
        await svc.revoke_session_token(token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response)
    return response


def _set_session(request: Request, response: Response, token: str, csrf: str) -> None:
    https = request_is_https(request)
    apply_session_cookies(
        response,
        token=token,
        csrf=csrf,
        https=https,
        shielded=get_security_policy().mode == SecurityMode.SHIELDED,
    )


@router.post(
    "/recover",
    response_model=RegistrationResponse,
    summary="Redeem a recovery code",
    responses=_REFUSALS,
)
async def recover(
    payload: RecoveryRedeem,
    request: Request,
    response: Response,
    svc: AuthenticationService = Depends(get_auth_service),
) -> RegistrationResponse:
    """Trade a recovery code for a way back in — deliberately unauthenticated.

    A password sets a new one and signs this browser in (#571). Omitting it
    keeps the command-line recovery, which still returns a token, for one
    release. Either way the account's existing keys and sessions are revoked
    and a replacement code is issued.
    """
    assert_allowed_origin(request)
    if payload.password is not None:
        body, token, csrf = await svc.recover_password(
            payload.code,
            payload.password,
            https=request_is_https(request),
        )
        _set_session(request, response, token, csrf)
        return body
    return await svc.redeem_recovery_code(payload.code)


# --- Setup and reset links ----------------------------------------------------


@router.post(
    "/setup-links",
    response_model=CreatedSetupLink,
    status_code=status.HTTP_201_CREATED,
    summary="Create a setup or reset link",
)
async def create_setup_link(
    payload: SetupLinkCreate,
    admin: AuthenticatedUser = Depends(require_recent_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> CreatedSetupLink:
    """A one-time link for one person, to `/setup#` followed by the token.

    With `display_name`, adds a person and lets them choose a username and
    password. With `account_id`, does the same for an account nobody can sign in
    to yet, or lets a member who can no longer sign in choose a new password. The
    account does not change until the link is used, and its last link stops working.

    With `first_admin`, the person who uses it becomes the node's first admin.

    From a browser, needs your own password entered in the last five minutes.
    """
    link, kind, token = await svc.create_setup_link(admin, **payload.model_dump())
    return CreatedSetupLink(
        account_id=link.account_id, kind=kind, token=token, expires_at=link.expires_at
    )


@router.get(
    "/setup-links",
    response_model=List[SetupLinkSummary],
    summary="List setup and reset links",
)
async def list_setup_links(
    _admin: AuthenticatedUser = Depends(require_admin_strict),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[SetupLinkSummary]:
    """Each account's latest link, newest first. Tokens are not repeated here."""
    return [
        SetupLinkSummary(
            account_id=link.account_id,
            display_name=display_name,
            status=link.status,
            admin=link.admin,
            created_at=link.created_at,
            expires_at=link.expires_at,
        )
        for link, display_name in await svc.list_setup_links()
    ]


@router.post(
    "/setup-links/{account_id}/revoke",
    response_model=SuccessResponse,
    summary="Cancel an account's setup or reset link",
)
async def revoke_setup_link(
    account_id: UUID = Path(...),
    admin: AuthenticatedUser = Depends(require_admin_strict),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SuccessResponse:
    await svc.revoke_setup_link(account_id, admin)
    return SuccessResponse(
        success=True, message=f"Link for account {account_id} cancelled"
    )


@router.post(
    "/setup-links/check",
    response_model=OpenedSetupLink,
    summary="Look at a setup or reset link",
    responses=_REFUSALS,
)
async def check_setup_link(
    payload: SetupLinkCheck,
    request: Request,
    svc: AuthenticationService = Depends(get_auth_service),
) -> OpenedSetupLink:
    """What to ask the person who opened a link, or why it does not work.

    Deliberately unauthenticated: the link is the credential. Does not spend it.
    """
    assert_allowed_origin(request)
    link, account, kind = await svc.open_setup_link(payload.token)
    return OpenedSetupLink(
        kind=kind,
        display_name=account.display_name,
        username=account.username,
        admin=link.admin or await svc.has_admin_role(account.id),
    )


@router.post(
    "/setup-links/use",
    response_model=RegistrationResponse,
    summary="Use a setup or reset link",
    responses=_REFUSALS,
)
async def use_setup_link(
    payload: SetupLinkUse,
    request: Request,
    response: Response,
    svc: AuthenticationService = Depends(get_auth_service),
) -> RegistrationResponse:
    """Set how you sign in, and sign this browser in.

    Deliberately unauthenticated: the link is the credential, and works once. A
    setup link needs a `username`. A reset link ends every key and session the
    account had. Both answer with a new recovery code.
    """
    assert_allowed_origin(request)
    assert_password_channel(request_is_https(request))
    link, account, kind = await svc.open_setup_link(payload.token)
    count_link_as(request, kind)
    body, token, csrf = await svc.use_setup_link(
        link,
        account,
        kind,
        payload.password,
        payload.username,
        payload.display_name,
    )
    _set_session(request, response, token, csrf)
    return body


@router.post(
    "/password",
    response_model=SuccessResponse,
    summary="Change your password",
    responses=_REFUSALS,
)
async def change_password(
    payload: PasswordChange,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SuccessResponse:
    """Replace your own password. Asks for the one in use now.

    Signs out every other browser. API keys and the recovery code keep working.
    A wrong current password answers `403`: a `401` means the credential on the
    request itself was not accepted.
    """
    signed_out = await svc.change_password(
        user,
        payload.current_password,
        payload.new_password,
        https=request_is_https(request),
    )
    return SuccessResponse(
        success=True,
        message=f"Password changed. Signed out {signed_out} other browser(s).",
    )


# --- Self-sovereign identities (Slice 2) -------------------------------------


@router.post(
    "/identities",
    response_model=Identity,
    status_code=status.HTTP_201_CREATED,
    summary="Mint an identity",
)
async def mint_identity(
    payload: IdentityMint,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Identity:
    """Mint an Ed25519 ``did:key`` bound (custodially) to an account."""
    return await svc.create_identity(
        payload.account_id, payload.kind, payload.display_name
    )


@router.get("/identities/{did}", response_model=Identity, summary="Show an identity")
async def show_identity(
    did: str = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Identity:
    identity = await svc.get_identity(did)
    if not identity:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Identity not found"
        )
    return identity


@router.post(
    "/identities/{did}/rotate",
    response_model=Identity,
    summary="Rotate an identity's key",
)
async def rotate_identity(
    did: str = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Identity:
    """Rotate to a fresh keypair, linking old -> new (signed by the old key)."""
    return await svc.rotate_identity(did)


# --- Capability grants (Slice 2) ---------------------------------------------


@router.post(
    "/grants",
    response_model=CapabilityGrant,
    status_code=status.HTTP_201_CREATED,
    summary="Issue a capability grant",
)
async def issue_grant(
    payload: GrantIssue,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> CapabilityGrant:
    """Issue a signed grant. ``issuer_did`` defaults to the local node identity."""
    issuer_did = payload.issuer_did
    if not issuer_did:
        scope = svc.local_node_scope()
        if not scope:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No local node identity to issue from; specify issuer_did",
            )
        issuer_did = scope.target
    return await svc.issue_grant(
        issuer_did=issuer_did,
        subject_did=payload.subject_did,
        permissions=payload.permissions,
        scope=payload.scope,
        ttl_days=payload.ttl_days,
        coarse_floor=payload.coarse_floor,
    )


@router.get("/grants", response_model=List[CapabilityGrant], summary="List grants")
async def list_grants(
    subject_did: str = Query(..., description="Subject DID to list grants for"),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[CapabilityGrant]:
    return await svc.list_grants(subject_did)


@router.delete(
    "/grants/{grant_id}", response_model=SuccessResponse, summary="Revoke a grant"
)
async def revoke_grant(
    grant_id: UUID = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SuccessResponse:
    await svc.revoke_grant(grant_id)
    return SuccessResponse(success=True, message=f"Grant {grant_id} revoked")


# --- Space claims + edge bootstrap (Slice 5) ---------------------------------


@router.post(
    "/spaces/claim",
    response_model=SpaceClaim,
    status_code=status.HTTP_201_CREATED,
    summary="Claim a space (TOFU admin bind)",
)
async def claim_space(
    payload: SpaceClaimRequest,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SpaceClaim:
    """Bind a PERSON DID as admin of a SPACE DID. First claimer wins."""
    return await svc.claim_space(payload.space_did, payload.admin_did)


@router.get(
    "/spaces/{space_did}/claim",
    response_model=SpaceClaim,
    summary="Show a space claim",
)
async def show_space_claim(
    space_did: str = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> SpaceClaim:
    claim = await svc.get_space_claim(space_did)
    if not claim:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Space claim not found"
        )
    return claim


@router.get("/spaces", response_model=List[SpaceClaim], summary="List space claims")
async def list_space_claims(
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[SpaceClaim]:
    return await svc.list_space_claims()


@router.post(
    "/grants/bootstrap-edge",
    response_model=CapabilityGrant,
    status_code=status.HTTP_201_CREATED,
    summary="Self-issue an edge genesis grant",
)
async def bootstrap_edge_grant(
    subject_did: str = Query(..., description="Subject DID (signs its own grant)"),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> CapabilityGrant:
    """Isolated-edge bootstrap: subject self-issues write on the local node scope."""
    return await svc.bootstrap_edge_grant(subject_did)


# --- Attestations (Slice 6) --------------------------------------------------


@router.post(
    "/attestations",
    response_model=Attestation,
    status_code=status.HTTP_201_CREATED,
    summary="Issue an attestation",
)
async def issue_attestation(
    payload: AttestationIssue,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Attestation:
    """Issue a signed durable attestation. ``issuer_did`` defaults to the node."""
    return await svc.issue_attestation(
        type=payload.type,
        subject_did=payload.subject_did,
        issuer_did=payload.issuer_did,
        content_hash=payload.content_hash,
        claim=payload.claim,
        expires_at=payload.expires_at,
    )


@router.post(
    "/attestations/certify",
    response_model=Attestation,
    status_code=status.HTTP_201_CREATED,
    summary="Certify a release (bundle hash)",
)
async def certify(
    payload: CertifyRequest,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> Attestation:
    """Bind firm DID → bundle hash → version as a ``certified`` attestation."""
    return await svc.certify(
        subject_did=payload.subject_did,
        bundle_hash=payload.bundle_hash,
        version=payload.version,
        issuer_did=payload.issuer_did,
        claim=payload.claim,
        manifest_content_hash=payload.manifest_content_hash,
    )


@router.get(
    "/attestations",
    response_model=List[Attestation],
    summary="List attestations",
)
async def list_attestations(
    subject_did: Optional[str] = Query(None, description="Filter by subject DID"),
    content_hash: Optional[str] = Query(None, description="Filter by content hash"),
    user: AuthenticatedUser = Depends(get_current_user),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[Attestation]:
    """Attestations about you, or all of them for an admin.

    Scoped rather than admin-only (#406): break-glass records an
    ``admin_access`` attestation whose subject is the record's owner, and an
    accounting the subject cannot read is not an accounting.
    """
    return await svc.list_attestations_for(
        user, subject_did=subject_did, content_hash=content_hash
    )


@router.get(
    "/reputation/{subject_did}",
    response_model=List[Attestation],
    summary="Reputation attestations for a subject",
)
async def list_reputation(
    subject_did: str = Path(...),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[Attestation]:
    """Known-type, signature-valid attestations about ``subject_did`` (no scoring)."""
    return await svc.list_reputation(subject_did)


# --- Bindings + directory (Slice 7) ------------------------------------------


@router.post(
    "/bindings/domain",
    response_model=DomainBindStartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a domain binding",
)
async def start_domain_binding(
    payload: DomainBindRequest,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> DomainBindStartResponse:
    """Issue a challenge and the ``.well-known/ohm-did.json`` document to host."""
    result = await svc.start_domain_binding(payload.subject_did, payload.domain)
    return DomainBindStartResponse(**result)


@router.post(
    "/bindings/domain/verify",
    response_model=IdentityBinding,
    summary="Verify a domain binding via .well-known",
)
async def verify_domain_binding(
    payload: DomainVerifyRequest,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> IdentityBinding:
    """Fetch ``https://{domain}/.well-known/ohm-did.json`` and finalize the bind."""
    return await svc.verify_domain_binding(payload.subject_did, payload.domain)


@router.post(
    "/bindings/oauth",
    response_model=IdentityBinding,
    status_code=status.HTTP_201_CREATED,
    summary="Record an OAuth/OIDC binding",
)
async def bind_oauth(
    payload: OAuthBindRequest,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> IdentityBinding:
    """Store an external IdP subject binding (redirect dance is out of band)."""
    return await svc.bind_oauth(
        subject_did=payload.subject_did,
        provider=payload.provider,
        external_subject=payload.external_subject,
        evidence=payload.evidence,
        verified=payload.verified,
    )


@router.get(
    "/bindings",
    response_model=List[IdentityBinding],
    summary="List identity bindings",
)
async def list_bindings(
    subject_did: Optional[str] = Query(None, description="Filter by subject DID"),
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[IdentityBinding]:
    return await svc.list_bindings(subject_did=subject_did)


@router.post(
    "/directory",
    response_model=DirectoryEntry,
    status_code=status.HTTP_201_CREATED,
    summary="Publish a trust-on-follow directory entry",
)
async def publish_directory_entry(
    payload: DirectoryPublishRequest,
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> DirectoryEntry:
    return await svc.publish_directory_entry(
        did=payload.did,
        display_name=payload.display_name,
        base_url=payload.base_url,
        domain=payload.domain,
    )


@router.get(
    "/directory",
    response_model=List[DirectoryEntry],
    summary="List the trust-on-follow directory",
)
async def list_directory(
    _admin: object = Depends(require_admin),
    svc: AuthenticationService = Depends(get_auth_service),
) -> List[DirectoryEntry]:
    """Peacetime registry posture: a local directory of known DIDs to follow."""
    return await svc.list_directory()
