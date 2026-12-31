"""
Authentication service for API key management and validation.

This service handles API key creation, validation, permission checking,
and integrates with storage for persistence.
"""

import hashlib
import json
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Set, Tuple, Union
from uuid import UUID, uuid4

import bcrypt
from fastapi import HTTPException, Request, status

from src.config import settings
from src.config.auth_constants import AUTH_MODE_ENV, AUTH_MODE_HYBRID, AUTH_MODE_STORAGE
from src.config.security_policy import (
    SecurityMode,
    allows_full_metadata_logging,
    get_security_policy,
)

from ..auth.origin import assert_password_channel
from ..auth import admin_role, invites, setup_links
from ..auth.attempt_counts import AttemptCounts
from ..auth.registration import (
    Registration,
    effective as effective_registration,
    refuse_uninvited,
    save as save_registration,
)
from ..auth.login_limit import (
    clear_login_attempts,
    login_blocked,
    note_login_failure,
)
from ..auth.passwords import (
    DUMMY_PASSWORD_HASH,
    hash_password,
    password_needs_rehash,
    password_problem,
    verify_password,
)
from ..auth.refusals import Refusal, RefusalReason
from ..auth.sessions import (
    ABSOLUTE_DAYS,
    UNSAFE_METHODS,
    session_idle_expired,
    session_should_touch,
)
from ..auth.usernames import normalize_username, validate_username
from ..federation.identity import (
    NodeIdentity,
    generate_identity,
    sign_payload,
    verify_payload,
)
from ..models.account import (
    ROOT_ACCOUNT_ID,
    Account,
    AccountCreate,
    AccountKind,
    AccountSummary,
)
from ..models.auth import (
    APIKey,
    APIKeyCreate,
    APIKeyResponse,
    AuthenticatedUser,
    KeyOwner,
    LinkUse,
    RegistrationResponse,
    Script,
    ScriptCreate,
    ScriptWithKey,
)
from ..models.capability import (
    COORDINATE_GRANT_TTL_DAYS,
    KNOWN_SCOPE_KINDS,
    CapabilityGrant,
    Scope,
    is_known_verb,
)
from ..models.identity import Identity, IdentityKind, IdentityLink
from ..models.visibility import ANONYMOUS_SCOPE, DEV_LOCAL_SCOPE, ViewerScope
from ..models.provenance import RecordProvenance, sign_provenance
from ..models.attestation import (
    KNOWN_ATTESTATION_TYPES,
    Attestation,
    verify_attestation,
)
from ..models.binding import (
    DirectoryEntry,
    IdentityBinding,
    domain_external_id,
    oauth_external_id,
    well_known_document,
    well_known_url,
)
from ..models.space import SpaceClaim
from ..services.domain_bind import WellKnownFetcher, fetch_and_validate_domain
from ..services.storage_service import StorageService
from ..storage.account_storage import AccountStorage, UsernameTaken
from ..storage.attestation_store import AttestationStore
from ..storage.auth_storage import AuthStorage
from ..storage.binding_store import BindingStore, DirectoryStore
from ..storage.grant_store import GrantStore
from ..storage.identity_key_store import (
    EncryptedIdentityStore,
    IdentityKeyStore,
    IdentityKeyUnreadable,
    open_identity_store,
)
from ..storage.space_claim_store import SpaceClaimStore

logger = logging.getLogger(__name__)


#: What a credential minted without an operator in the loop may ever carry.
#: Three paths reach it now — registration, recovery-code redemption, and a
#: person minting their own second key — and none may hand out `admin`.
#: Recovery especially, since the account it restores might have held it, and
#: self-service key creation, since otherwise "manage your own keys" would be a
#: route to it. Stated once because two copies of a permission floor is one too
#: many.
SELF_SERVICE_PERMISSIONS = ["read", "write"]


def self_service_expiry() -> datetime:
    """When a key issued without an operator expires, and the latest it may."""
    return datetime.utcnow() + timedelta(days=get_security_policy().key_ttl_days)


def refuse_longer_key(expires_at: datetime) -> None:
    """Refuse a key that would outlast what this node allows."""
    if expires_at > self_service_expiry():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "On this node a key can last at most "
                f"{get_security_policy().key_ttl_days} days"
            ),
        )


#: One message for a wrong password, an unknown username, and a username that
#: is not a username. Anything more specific is an oracle.
LOGIN_FAILURE = "Username or password is incorrect."


def _signup_day(day: str, counts: Dict[str, int]) -> Dict[str, Any]:
    """One day's counts, sorted by what was attempted."""
    row: Dict[str, Any] = {
        action: {"reasons": {}} for action in ("sign_up", "sign_in", "recovery")
    }
    for name, count in counts.items():
        action, outcome, *reason = name.split("/")
        tally = row[action]
        tally[outcome] = tally.get(outcome, 0) + count
        if reason:
            tally["reasons"][reason[0]] = tally["reasons"].get(reason[0], 0) + count
    sign_up = row["sign_up"]
    return {
        **row,
        "date": day,
        "nobody_joined": not sign_up.get("succeeded")
        and bool(sign_up.get("refused") or sign_up.get("failed")),
        "server_fault": any(tally.get("failed") for tally in row.values()),
    }


class AuthenticationService:
    """Service for authentication and authorization."""

    _instance = None

    def __init__(self):
        """Initialize authentication service."""
        # None until first asked; see _legacy_keys. Never holds key material.
        self._has_legacy_keys: Optional[bool] = None
        self._auth_storage: Optional[AuthStorage] = None
        self._account_storage: Optional[AccountStorage] = None
        self._identity_store: EncryptedIdentityStore | IdentityKeyStore | None = None
        self._grant_store: Optional[GrantStore] = None
        self._space_claim_store: Optional[SpaceClaimStore] = None
        self._attestation_store: Optional[AttestationStore] = None
        self._binding_store: Optional[BindingStore] = None
        self._directory_store: Optional[DirectoryStore] = None
        self._node_signing: Optional[NodeIdentity] = None
        self._initialized = False

    @classmethod
    async def get_instance(cls) -> "AuthenticationService":
        """Get singleton instance of authentication service."""
        if cls._instance is None:
            cls._instance = cls()
            await cls._instance._initialize()
        return cls._instance

    async def _initialize(self) -> None:
        """Initialize the service with dependencies."""
        if self._initialized:
            return

        try:
            storage_service = await StorageService.get_instance()
            self._auth_storage = AuthStorage(storage_service)
            self._account_storage = AccountStorage(storage_service)
            self._grant_store = GrantStore(storage_service)
            self._space_claim_store = SpaceClaimStore(storage_service)
            self._attestation_store = AttestationStore(storage_service)
            self._binding_store = BindingStore(storage_service)
            self._directory_store = DirectoryStore(storage_service)
            self._identity_store = await open_identity_store(
                storage_service, Path(settings.OHM_FEDERATION_DATA_DIR)
            )
            self._initialized = True
            logger.info("Authentication service initialized")
        except Exception as e:
            logger.error(f"Failed to initialize authentication service: {e}")
            # Service can still work with env keys even if storage fails
            self._initialized = True

    def _hash_token(self, token: str) -> str:
        """
        Hash a token using bcrypt.

        Args:
            token: Plain text token to hash

        Returns:
            Hashed token string
        """
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(token.encode("utf-8"), salt)
        return hashed.decode("utf-8")

    def _verify_token(self, token: str, key: APIKey) -> bool:
        """Verify a presented token against a stored key.

        Digest comparison for keys that carry one, bcrypt for the pre-#409 keys
        that do not. bcrypt is not doing security work for the first group: it
        exists to make guessing a *password* expensive, and these tokens are 256
        bits of CSPRNG output with nothing to guess. Since #409 stores a SHA-256
        of the token beside the bcrypt hash, an attacker holding the store
        already holds the weaker artifact — so bcrypt was costing 186ms on every
        request while raising no floor.

        Compared against the digest on the **key record**, never against the one
        the lookup was made with. That is what keeps a write to the index from
        being an authentication bypass: pointing a digest at someone else's key
        still fails, because that key's own digest does not match the presented
        token.
        """
        try:
            if key.token_digest:
                return secrets.compare_digest(
                    self._token_digest(token), key.token_digest
                )
            return bcrypt.checkpw(token.encode("utf-8"), key.key_hash.encode("utf-8"))
        except Exception as e:
            logger.warning(f"Token verification failed: {e}")
            return False

    @staticmethod
    def _token_digest(token: str) -> str:
        """SHA-256 of a token, used purely as a lookup key (#409).

        Deliberately not a stretching function. Stretching defends a *password*,
        whose entropy is low enough to brute-force offline; these tokens are 256
        bits of CSPRNG output, so there is nothing to brute-force and a plain
        digest is as unreversible as anything slower would be. bcrypt still does
        the verification — this only decides which single key to verify against.
        """
        return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()

    def _generate_token(self, length: int = 32) -> str:
        """
        Generate a secure random token.

        Args:
            length: Length of token in bytes (default 32)

        Returns:
            Base64-encoded token string
        """
        import base64

        token_bytes = secrets.token_bytes(length)
        token = base64.urlsafe_b64encode(token_bytes).decode("utf-8").rstrip("=")
        return token

    async def _legacy_keys(self) -> List[APIKey]:
        """Keys issued before #409, which have no digest to look up by.

        A bcrypt hash cannot be reversed, so these can never be backfilled — the
        plaintext token exists only wherever its owner put it. They therefore
        keep the old scan, bounded to however many pre-#409 keys a node has
        (operator-made, typically single digits) rather than to every key ever
        issued. The set only shrinks: every key minted from now on is
        addressable, so the scan disappears as the old ones are rotated out.

        Guarded by a one-shot check, because this is also the path an *unknown*
        token takes: without the guard a bogus token would still cost a full
        listing of the key store on every request — no bcrypt, but one object
        read per key, which is the same denial-of-service shape a step quieter.
        Nodes with no pre-#409 keys, which is every new deployment, never list.

        The check memoises only *whether* legacy keys exist, never the keys
        themselves: a cached key object would let a since-revoked key keep
        authenticating from a stale ``revoked`` flag.
        """
        if not self._auth_storage or self._has_legacy_keys is False:
            return []
        legacy = [k for k in await self._auth_storage.list_keys() if not k.token_digest]
        if self._has_legacy_keys is None:
            self._has_legacy_keys = bool(legacy)
            if legacy:
                logger.warning(
                    f"{len(legacy)} API key(s) predate the digest index and still "
                    "require a scan to authenticate; rotate them to remove it"
                )
        return legacy

    async def validate_api_key(self, token: str) -> AuthenticatedUser:
        """
        Validate an API key token and return authenticated user.

        Args:
            token: Plain text API key token

        Returns:
            AuthenticatedUser with key_id, name, and permissions

        Raises:
            HTTPException with 401 if invalid/expired/revoked
        """
        # Check AUTH_MODE setting to determine which sources to check
        auth_mode = getattr(settings, "AUTH_MODE", AUTH_MODE_HYBRID)

        # Check environment variable keys if mode allows
        if auth_mode in (AUTH_MODE_ENV, AUTH_MODE_HYBRID):
            env_user = self._check_env_keys(token)
            if env_user:
                return env_user

        # Check storage-based keys if mode allows
        if auth_mode in (AUTH_MODE_STORAGE, AUTH_MODE_HYBRID):
            if self._auth_storage:
                try:
                    # One lookup, then one digest comparison (#409). Before
                    # this, every request bcrypt-checked keys until one matched,
                    # so an invalid token cost a full scan — 186ms per key on
                    # the machine this was measured on — and self-service
                    # registration made the key count grow without bound.
                    candidate = await self._auth_storage.find_by_digest(
                        self._token_digest(token)
                    )
                    keys = [candidate] if candidate else await self._legacy_keys()

                    for key in keys:
                        if self._verify_token(token, key):
                            # A session cookie pasted into Authorization is not
                            # an API key. Refusing it here is what keeps a
                            # stolen cookie from being replayed by a client
                            # that never sends the CSRF header (#570).
                            if key.kind == "session":
                                logger.warning(
                                    "A browser session was presented as a bearer token"
                                )
                                raise HTTPException(
                                    status_code=status.HTTP_401_UNAUTHORIZED,
                                    detail="Invalid authentication token",
                                )

                            # Check if key is revoked
                            if key.revoked:
                                logger.warning(
                                    f"Attempted use of revoked key: {key.key_id}"
                                )
                                raise HTTPException(
                                    status_code=status.HTTP_401_UNAUTHORIZED,
                                    detail="API key has been revoked",
                                )

                            # Check if key is expired
                            if key.expires_at and key.expires_at < datetime.utcnow():
                                logger.warning(
                                    f"Attempted use of expired key: {key.key_id}"
                                )
                                raise HTTPException(
                                    status_code=status.HTTP_401_UNAUTHORIZED,
                                    detail="API key has expired",
                                )

                            await self._refuse_disabled(key)

                            # Update last_used_at
                            key.last_used_at = datetime.utcnow()
                            await self._auth_storage.save_key(key)

                            logger.info(f"Successfully authenticated key: {key.key_id}")
                            account_id = self._account_id_from_key(key)
                            return AuthenticatedUser(
                                key_id=key.key_id,
                                name=key.name,
                                permissions=key.permissions,
                                account_id=account_id,
                                subject_did=await self._subject_did_for(account_id),
                            )
                except HTTPException:
                    raise
                except Exception as e:
                    logger.error(f"Error validating API key from storage: {e}")
                    # Fall through to raise 401

        # Token not found
        logger.warning("Invalid API key token provided")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        )

    async def authenticate_session(
        self, token: str, request: Request
    ) -> AuthenticatedUser:
        """Resolve a session cookie. Unsafe methods must pass the CSRF check.

        The digest is compared to the one stored on the session, not to the
        cookie. A request that overwrites the cookie still cannot mint a header
        the server will accept.
        """
        if not self._auth_storage:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token",
            )
        key = await self._auth_storage.find_by_digest(self._token_digest(token))
        if key is None or key.kind != "session" or not self._verify_token(token, key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token",
            )
        if key.revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key has been revoked",
            )
        now = datetime.utcnow()
        if (key.expires_at and key.expires_at < now) or session_idle_expired(
            key.last_used_at, now
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key has expired",
            )
        await self._refuse_disabled(key)
        if request.method in UNSAFE_METHODS:
            presented = request.headers.get("x-ohm-csrf") or ""
            digest = self._token_digest(presented) if presented else ""
            expected = key.csrf_digest or ""
            if (
                not presented
                or not expected
                or not secrets.compare_digest(digest, expected)
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This request failed the CSRF check.",
                )
        if session_should_touch(key.last_used_at, now):
            key.last_used_at = now
            await self._auth_storage.save_key(key)
        user = await self._user_for_key(key)
        user.unlocked_at = await admin_role.unlocked_since(
            self._settings_manager(), user.key_id, user.account_id
        )
        if user.unlocked_at:
            user.permissions = [*user.permissions, "admin"]
        return user

    async def _is_disabled(self, account_id: UUID) -> bool:
        """The root account never is: ``disable_account`` refuses it."""
        if account_id == ROOT_ACCOUNT_ID or not self._account_storage:
            return False
        return await self._account_storage.is_disabled(account_id)

    async def _refuse_disabled(self, key: APIKey) -> None:
        if await self._is_disabled(self._account_id_from_key(key)):
            logger.warning(f"Attempted use of a disabled account's key: {key.key_id}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="That account is disabled",
            )

    async def revoke_session_token(self, token: str) -> None:
        """Revoke the session this cookie holds. An API key is left alone."""
        if not token or not self._auth_storage:
            return
        key = await self._auth_storage.find_by_digest(self._token_digest(token))
        if (
            key is None
            or key.kind != "session"
            or key.revoked
            or not self._verify_token(token, key)
        ):
            return
        key.revoked = True
        await self._auth_storage.save_key(key)

    async def _user_for_key(self, key: APIKey) -> AuthenticatedUser:
        account_id = self._account_id_from_key(key)
        return AuthenticatedUser(
            key_id=key.key_id,
            name=key.name,
            permissions=key.permissions,
            account_id=account_id,
            subject_did=await self._subject_did_for(account_id),
            is_session=key.kind == "session",
        )

    @staticmethod
    def _account_id_from_key(key: APIKey) -> UUID:
        """Resolve the owning account for a stored key (``created_by`` holds it)."""
        try:
            return UUID(str(key.created_by))
        except (ValueError, TypeError):
            return ROOT_ACCOUNT_ID

    async def _subject_did_for(self, account_id: UUID) -> Optional[str]:
        """The primary DID bound to ``account_id``, if this node holds one."""
        if self._identity_store:
            return await self._identity_store.find_primary_did(str(account_id))
        return None

    async def viewer_scope(self, user: Optional[AuthenticatedUser]) -> ViewerScope:
        """Resolve which records ``user`` may see in a list.

        Walks the rotation chain: a rotated identity carries every DID it
        supersedes, so ownership survives a key rotation. Without this, rotating
        your key hides your own drafts from you.

        ``admin`` is deliberately not consulted — an admin's record scope is
        identical to any other authenticated user's (ADR §9).
        """
        if user is None:
            # Outside production an unauthenticated caller is a person rather
            # than nobody, so what they create without a key is readable back to
            # them. See DEV_LOCAL_ACCOUNT for why this is an identity and not a
            # widened scope.
            from src.config.schema import is_production_like
            from src.config.settings import ENVIRONMENT

            return (
                ANONYMOUS_SCOPE if is_production_like(ENVIRONMENT) else DEV_LOCAL_SCOPE
            )
        dids: set[str] = set()
        if user.subject_did:
            dids.add(user.subject_did)
            identity = (
                await self._identity_store.load_identity(user.subject_did)
                if self._identity_store
                else None
            )
            if identity:
                dids.update(link.from_did for link in identity.links_in)
        return ViewerScope(
            account_id=str(user.account_id), dids=frozenset(dids), authenticated=True
        )

    async def check_permission(
        self,
        user: AuthenticatedUser,
        required_permissions: List[str],
        scope: Optional[Scope] = None,
    ) -> bool:
        """
        Check if user has required permissions.

        Args:
            user: Authenticated user
            required_permissions: List of required permissions
            scope: When provided and the user has a subject DID, capability grants
                resolved for that DID on ``scope`` are unioned with the key's own
                (implicit-grant) permissions. Omitting ``scope`` preserves the
                legacy flat-key behavior exactly.

        Returns:
            True if user has all required permissions
        """
        if not required_permissions:
            return True

        user_permissions = set(user.permissions)
        if scope is not None and user.subject_did:
            user_permissions |= await self.resolve_capabilities(user.subject_did, scope)

        # Admin has all permissions
        if "admin" in user_permissions:
            return True

        # Check each required permission
        for required in required_permissions:
            # Check exact match
            if required in user_permissions:
                continue

            # Check permission hierarchy: write implies read
            if required == "read" and "write" in user_permissions:
                continue

            # Check domain permissions
            if required.startswith("domain:"):
                if required in user_permissions:
                    continue

            # Permission not found
            return False

        return True

    async def create_api_key(self, key_data: APIKeyCreate) -> APIKeyResponse:
        """
        Create a new API key.

        Args:
            key_data: Key creation data

        Returns:
            APIKeyResponse with generated token (only time it's returned)

        Raises:
            HTTPException with 409 if the owning account is disabled, or a script
        """
        await self._refuse_script(
            key_data.account_id, "Replace its key to give it a new one"
        )
        return await self._create_key(key_data)

    async def _create_key(self, key_data: APIKeyCreate) -> APIKeyResponse:
        if not self._auth_storage:
            raise RuntimeError("Storage not available for API key creation")

        # Bind the key to an owning account (defaults to the root account).
        account_id = key_data.account_id or ROOT_ACCOUNT_ID
        if await self._is_disabled(account_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That account is disabled, so it cannot get a new key",
            )

        # Generate token
        token = self._generate_token(
            settings.AUTH_KEY_LENGTH if hasattr(settings, "AUTH_KEY_LENGTH") else 32
        )
        key_hash = self._hash_token(token)

        # Create API key
        api_key = APIKey(
            key_id=uuid4(),
            key_hash=key_hash,
            token_digest=self._token_digest(token),
            name=key_data.name,
            description=key_data.description,
            permissions=key_data.permissions,
            created_at=datetime.utcnow(),
            expires_at=key_data.expires_at,
            revoked=False,
            created_by=str(account_id),
        )

        # Save to storage
        await self._auth_storage.save_key(api_key)

        logger.info(f"Created new API key: {api_key.key_id}")

        # Return response with token (only time it's returned)
        return self._key_response(api_key, token=token)

    @staticmethod
    def _key_response(key: APIKey, **more: Any) -> APIKeyResponse:
        return APIKeyResponse(
            **key.model_dump(include=set(APIKeyResponse.model_fields)), **more
        )

    async def revoke_api_key(self, key_id: UUID) -> None:
        """
        Revoke an API key.

        Args:
            key_id: UUID of the key to revoke
        """
        if not self._auth_storage:
            raise RuntimeError("Storage not available for API key revocation")

        # Load key
        key = await self._auth_storage.load_key(key_id)
        if not key:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="API key not found"
            )

        # Revoke key
        key.revoked = True
        await self._auth_storage.save_key(key)

        logger.info(f"Revoked API key: {key_id}")

    @staticmethod
    def _owns(key: APIKey, account_id: UUID) -> bool:
        """Whether ``key`` belongs to ``account_id``."""
        return str(key.created_by) == str(account_id)

    async def list_api_keys_for(
        self, user: AuthenticatedUser, mine: bool = False
    ) -> List[APIKeyResponse]:
        """The keys ``user`` may see: their own, or all of them for an admin.

        Same scoping move #403 made for records, applied to the identity plane.
        An admin's node-wide view also names each key's owner; an ordinary person
        has one over their own keys.
        """
        if not self._auth_storage:
            return []
        keys = [k for k in await self._auth_storage.list_keys() if k.kind != "session"]
        if "admin" not in user.permissions or mine:
            return [
                self._key_response(k) for k in keys if self._owns(k, user.account_id)
            ]
        accounts = {a.id: a for a in await self.list_accounts()}
        answer = []
        for key in keys:
            owner = KeyOwner(id=self._account_id_from_key(key))
            if account := accounts.get(owner.id):
                owner.name, owner.kind = account.display_name, account.kind
            answer.append(self._key_response(key, owner=owner))
        return answer

    async def revoke_api_key_for(self, user: AuthenticatedUser, key_id: UUID) -> None:
        """Revoke ``key_id`` if ``user`` may.

        A key belonging to someone else is refused exactly as a key that does
        not exist is: otherwise the error message is an oracle for which key ids
        are real.
        """
        if "admin" not in user.permissions:
            if not self._auth_storage:
                raise RuntimeError("Storage not available for API key revocation")
            key = await self._auth_storage.load_key(key_id)
            if key is None or not self._owns(key, user.account_id):
                await self.refuse_locked_admin(user)
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="API key not found"
                )
        await self.revoke_api_key(key_id)

    async def revoke_other_keys(self, user: AuthenticatedUser) -> int:
        """Revoke every key on the caller's account except the one in use.

        The realistic panic is "I pasted my key somewhere I should not have",
        and asking someone in that state to enumerate and revoke individually is
        the wrong thing to ask. Returns how many were revoked.
        """
        if not self._auth_storage:
            raise RuntimeError("Storage not available for API key revocation")
        revoked = await self._revoke_account_keys(
            user.account_id, lambda key: key.key_id != user.key_id
        )
        logger.info(f"Revoked {revoked} other key(s) for account {user.account_id}")
        return revoked

    async def renew_api_key(
        self, user: AuthenticatedUser, key_id: UUID
    ) -> APIKeyResponse:
        """Push a key's expiry out by the policy TTL, without minting a new one.

        Renewal keeps the same token, so nothing has to be re-pasted anywhere it
        is already stored — which is the whole point of having it rather than
        telling people to create a replacement.
        """
        if not self._auth_storage:
            raise RuntimeError("Storage not available for API key renewal")
        key = await self._auth_storage.load_key(key_id)
        if key is None or (
            "admin" not in user.permissions and not self._owns(key, user.account_id)
        ):
            await self.refuse_locked_admin(user)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="API key not found"
            )
        if key.revoked:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A revoked key cannot be renewed",
            )
        await self._refuse_script(
            self._account_id_from_key(key), "Replace its key instead of renewing it"
        )
        key.expires_at = self_service_expiry()
        await self._auth_storage.save_key(key)
        return self._key_response(key)

    async def list_api_keys(self) -> List[APIKeyResponse]:
        """
        List all API keys (without tokens).

        Returns:
            List of APIKeyResponse instances
        """
        if not self._auth_storage:
            return []

        return [
            self._key_response(key)
            for key in await self._auth_storage.list_keys()
            if key.kind != "session"
        ]

    def _check_env_keys(self, token: str) -> Optional[AuthenticatedUser]:
        """
        Check environment variable keys (backward compatibility).

        Args:
            token: Plain text token to check

        Returns:
            AuthenticatedUser if token matches env key, None otherwise
        """
        env_keys = getattr(settings, "API_KEYS", [])
        if not env_keys:
            return None

        # Check if token matches any env key
        for env_key in env_keys:
            # Constant-time: a plain == leaks the length of the shared prefix,
            # which is a usable oracle against a configured secret.
            if env_key and secrets.compare_digest(env_key.strip(), token.strip()):
                logger.info("Authenticated using environment variable key")
                return AuthenticatedUser(
                    key_id=UUID(
                        "00000000-0000-0000-0000-000000000000"
                    ),  # Dummy UUID for env keys
                    name="Environment Key",
                    permissions=["read", "write", "admin"],  # Env keys have full access
                    account_id=ROOT_ACCOUNT_ID,  # attribute env keys to the root account
                )

        return None

    async def create_account(self, data: AccountCreate) -> Account:
        """Create and persist a new account (person or space)."""
        if not self._account_storage:
            raise RuntimeError("Storage not available for account creation")
        account = Account(display_name=data.display_name, kind=data.kind)
        await self._account_storage.save_account(account)
        logger.info(f"Created account {account.id} ({account.kind.value})")
        return account

    def _settings_manager(self) -> Any:
        """Object store holding the node's settings, or None before it connects."""
        return self._auth_storage and self._auth_storage.storage_service.manager

    async def set_registration(self, value: str) -> str:
        """Store the operator's choice of who may register. Overrides the mode."""
        try:
            chosen = Registration(value)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Registration must be open, invite, or closed.",
            ) from exc
        await save_registration(self._settings_manager(), chosen)
        return chosen.value

    async def save_attempt_counts(self, counts: AttemptCounts) -> None:
        """Store what this process has counted (sign-ups, sign-ins, recoveries)."""
        await counts.save(self._settings_manager())

    async def signup_stats(self, counts: AttemptCounts) -> List[Dict[str, Any]]:
        """Each of the last 30 days with an attempt, newest first."""
        days = await counts.read(self._settings_manager())
        return [_signup_day(day, days[day]) for day in sorted(days, reverse=True)]

    async def mint_invite(
        self, ttl_days: int, use_limit: Optional[int] = None
    ) -> invites.MintedInvite:
        """Mint a multi-use invite. The token is returned once.

        ``use_limit`` caps how many people can register with it. Unset, it
        works until it expires or is revoked.
        """
        if not self._auth_storage:
            raise RuntimeError("Storage not available for invites")
        token = self._generate_token()
        invite = invites.Invite(
            invite_id=uuid4(),
            token_digest=self._token_digest(token),
            expires_at=datetime.utcnow() + timedelta(days=ttl_days),
            use_limit=use_limit,
        )
        await invites.save(self._auth_storage.storage_service.manager, invite)
        return invites.MintedInvite(
            invite_id=invite.invite_id,
            token=token,
            expires_at=invite.expires_at,
            use_limit=invite.use_limit,
        )

    async def list_invites(self) -> list[invites.Invite]:
        if not self._auth_storage:
            raise RuntimeError("Storage not available for invites")
        return await invites.list_all(self._auth_storage.storage_service.manager)

    async def revoke_invite(self, invite_id: UUID) -> invites.Invite:
        if not self._auth_storage:
            raise RuntimeError("Storage not available for invites")
        manager = self._auth_storage.storage_service.manager
        invite = await invites.load(manager, invite_id)
        if invite is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No invite with that id.",
            )
        invite.revoked = True
        await invites.save(manager, invite)
        return invite

    async def _require_invite(self, token: str) -> invites.Invite:
        if not self._auth_storage:
            raise RuntimeError("Storage not available for invites")
        digest = self._token_digest(token)
        found = await invites.find(self._auth_storage.storage_service.manager, digest)
        if found is None or not secrets.compare_digest(digest, found.token_digest):
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.INVITE_UNKNOWN,
                "That invite is not valid.",
            )
        if found.revoked:
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.INVITE_REVOKED,
                "That invite has been revoked.",
            )
        if found.expires_at <= datetime.utcnow():
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.INVITE_EXPIRED,
                "That invite has expired.",
            )
        if found.use_limit is not None and found.uses >= found.use_limit:
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.INVITE_USED_UP,
                "That invite has no uses left.",
            )
        return found

    @asynccontextmanager
    async def _all_or_nothing(self, account: Account) -> AsyncIterator[None]:
        """Remove everything a sign-up saved when one of its steps fails.

        Otherwise the name stays taken by an account nobody was given the
        recovery code for.
        """
        try:
            yield
        except Exception:
            # Each on its own: one that fails must not keep the others, and the
            # username above all, from being given back.
            for discard in (
                self._account_storage.discard(account),
                self._identity_store.discard(str(account.id)),
                self._delete_account_keys(account),
            ):
                try:
                    await discard
                except Exception as exc:  # noqa: BLE001 (the first failure is raised)
                    logger.error(
                        "A sign-up failed, and part of account %s could not be "
                        "removed: %s",
                        account.id,
                        exc,
                    )
            raise

    async def _delete_account_keys(self, account: Account) -> None:
        for key in await self._auth_storage.list_keys():
            if self._owns(key, account.id):
                await self._auth_storage.delete_key(key)

    async def register(self, display_name: str) -> RegistrationResponse:
        """Self-service onboarding: account + person DID + first key, in one call.

        The permission floor is ``read``+``write`` and never ``admin`` — a node
        must not hand out operator rights to anyone who can reach the endpoint.
        Refused unless registration is open.
        """
        await refuse_uninvited(get_security_policy(), self._settings_manager())
        if not self._account_storage:
            raise RuntimeError("Storage not available for account creation")
        self._identity_store.require_writable()
        account = Account(display_name=display_name)
        async with self._all_or_nothing(account):
            await self._account_storage.save_account(account)
            identity = await self.create_identity(
                account.id,
                IdentityKind.PERSON,
                display_name,
                # Sign-ups were open, and on a shielded node only an operator opens them.
                operator_opened=True,
            )
            key = await self.create_api_key(
                APIKeyCreate(
                    name=f"{display_name} (first key)",
                    description="Issued by self-service registration",
                    permissions=list(SELF_SERVICE_PERMISSIONS),
                    account_id=account.id,
                    # Bounded, so an abandoned key stops working on its own.
                    expires_at=self_service_expiry(),
                )
            )
            recovery_code = await self._issue_recovery_code(account)
        logger.info(f"Registered account {account.id} with identity {identity.did}")
        return RegistrationResponse(
            account_id=account.id,
            display_name=account.display_name,
            did=identity.did,
            key=key,
            recovery_code=recovery_code,
        )

    async def register_member(
        self,
        username: str,
        password: str,
        display_name: str,
        *,
        https: bool,
        invite: Optional[str] = None,
    ) -> tuple[RegistrationResponse, str, str]:
        """Account, person DID, recovery code and a browser session.

        No API token. The returned strings are the session and CSRF values
        that go into cookies and nowhere in the JSON body.
        """
        assert_password_channel(https)
        policy = get_security_policy()
        accepted = None
        manager = self._settings_manager()
        if (
            invite
            and await effective_registration(policy, manager) is Registration.INVITE
        ):
            accepted = await self._require_invite(invite)
        else:
            await refuse_uninvited(policy, manager)
        username = self._usable_username(username)
        problem = password_problem(password, username, display_name)
        if problem:
            raise Refusal(status.HTTP_422_UNPROCESSABLE_ENTITY, *problem)
        if not self._account_storage:
            raise RuntimeError("Storage not available for account creation")
        self._identity_store.require_writable()
        account = Account(
            display_name=display_name, password_hash=hash_password(password)
        )
        await self._claim_username(account, username)
        async with self._all_or_nothing(account):
            await self.create_identity(
                account.id,
                IdentityKind.PERSON,
                display_name,
                # Sign-ups were open, and on a shielded node only an operator opens them.
                operator_opened=True,
            )
            signed_in = await self._first_session(account)
            if accepted is not None:
                accepted.uses += 1
                await invites.save(manager, accepted)
        logger.info(f"Registered member {account.id}")
        return signed_in

    async def login(
        self, username: str, password: str, *, https: bool
    ) -> tuple[AuthenticatedUser, str, str]:
        """Check a password and issue a session. One failure message.

        An unknown username still runs Argon2 against a fixed dummy hash.
        """
        assert_password_channel(https)
        name = normalize_username(username)
        self._refuse_if_slowed(name)
        account: Optional[Account] = None
        try:
            stored = validate_username(username)
        except ValueError:
            stored = None
        if not self._account_storage:
            raise RuntimeError("Storage not available for sign-in")
        if stored:
            account = await self._account_storage.find_by_username(stored)
        if account is not None and account.password_hash:
            ok = verify_password(password, account.password_hash)
            if ok and password_needs_rehash(account.password_hash):
                account.password_hash = hash_password(password)
                await self._account_storage.save_account(account)
        else:
            verify_password(password, DUMMY_PASSWORD_HASH)
            ok = False
        if account is not None and account.disabled and ok:
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.ACCOUNT_DISABLED,
                "That account is disabled",
            )
        if not ok or account is None:
            note_login_failure(name)
            raise Refusal(
                status.HTTP_401_UNAUTHORIZED,
                RefusalReason.WRONG_CREDENTIALS,
                LOGIN_FAILURE,
            )
        clear_login_attempts(name)
        try:
            await self._ensure_identity(account)
        except Exception as exc:  # noqa: BLE001 (they can still sign in and read)
            logger.error("Could not give account %s an identity: %s", account.id, exc)
        token, csrf, session = await self._issue_session(account)
        user = await self._user_for_key(session)
        user.admin_role = await self.has_admin_role(account.id)
        return user, token, csrf

    @staticmethod
    def _refuse_if_slowed(username: str) -> None:
        if login_blocked(username):
            raise Refusal(
                status.HTTP_429_TOO_MANY_REQUESTS,
                RefusalReason.RATE_LIMITED,
                "Too many attempts. Wait a minute and try again.",
            )

    async def _issue_session(self, account: Account) -> tuple[str, str, APIKey]:
        """Mint a session. Returns the raw token, the raw CSRF token, the key."""
        if not self._auth_storage:
            raise RuntimeError("Storage not available for session creation")
        token = self._generate_token()
        csrf = self._generate_token()
        policy = get_security_policy()
        days = (
            policy.key_ttl_days
            if policy.mode == SecurityMode.SHIELDED
            else ABSOLUTE_DAYS
        )
        now = datetime.utcnow()
        session = APIKey(
            key_id=uuid4(),
            key_hash=self._hash_token(token),
            token_digest=self._token_digest(token),
            name=account.display_name,
            description="Browser session",
            permissions=list(SELF_SERVICE_PERMISSIONS),
            created_at=now,
            last_used_at=now,
            expires_at=now + timedelta(days=days),
            revoked=False,
            created_by=str(account.id),
            kind="session",
            csrf_digest=self._token_digest(csrf),
        )
        await self._auth_storage.save_key(session)
        return token, csrf, session

    async def _issue_recovery_code(self, account: Account) -> str:
        """Mint a fresh recovery code for ``account`` and return it once.

        Same generator as an API token, so the same entropy argument holds: 256
        bits of CSPRNG output has no brute-force surface, which is what makes a
        plain digest a sound lookup key and means guessing is not the threat a
        rate limit has to stop. Only the digest is persisted.
        """
        code = self._generate_token()
        await self._account_storage.bind_recovery_digest(
            account, self._token_digest(code)
        )
        return code

    async def _account_for_recovery_code(self, code: str) -> Account:
        """The account this code opens. Does not consume the code."""
        policy = get_security_policy()
        if not policy.open_registration:
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.RECOVERY_OFF,
                "Recovery codes are turned off on this node. To get back in, "
                f"contact {settings.OHM_NODE_OPERATOR}.",
            )
        if not self._account_storage or not self._auth_storage:
            raise RuntimeError("Storage not available for recovery")

        digest = self._token_digest(code)
        account = await self._account_storage.find_by_recovery_digest(digest)
        # Verified against the account's own stored digest, never against the
        # index that found it: otherwise writing a pointer would be enough to
        # take over an account without holding its code.
        if (
            account is None
            or not account.recovery_digest
            or not secrets.compare_digest(digest, account.recovery_digest)
        ):
            raise Refusal(
                status.HTTP_401_UNAUTHORIZED,
                RefusalReason.RECOVERY_CODE_UNKNOWN,
                "That recovery code is not valid",
            )
        if account.disabled:
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.ACCOUNT_DISABLED,
                "That account is disabled",
            )
        return account

    async def _revoke_account_keys(
        self, account_id: UUID, which: Callable[[APIKey], bool] = lambda key: True
    ) -> int:
        """Revoke the account's keys and sessions, or only some. Returns how many."""
        revoked = 0
        for key in await self._auth_storage.list_keys():
            if self._owns(key, account_id) and not key.revoked and which(key):
                key.revoked = True
                await self._auth_storage.save_key(key)
                revoked += 1
        return revoked

    async def _ensure_identity(self, account: Account, *, lost: bool = True) -> str:
        """The DID ``account`` acts as, making a new one if it has none.

        Only for someone who has just proved the account is theirs. A key that
        is held but cannot be decrypted still has its DID, so it is never
        replaced here.
        """
        did = await self._subject_did_for(account.id)
        if did:
            return did
        identity = await self.create_identity(
            account.id, IdentityKind.PERSON, account.display_name, operator_opened=True
        )
        if lost:
            logger.warning(
                "Account %s had no identity on this node, so it was given a new one. "
                "Roles it held under the old one must be granted again",
                account.id,
            )
        return identity.did

    async def redeem_recovery_code(self, code: str) -> RegistrationResponse:
        """Trade a recovery code for a working key on the same account and DID.

        Serves two cases that want the same outcome — "I lost my token" and "my
        token leaked" — so it revokes the account's existing keys rather than
        adding to them, and replaces the code it consumed. The website sends a
        password instead and uses :meth:`recover_password`.
        """
        account = await self._account_for_recovery_code(code)
        # Before anything is spent: a failure here must leave the code usable.
        did = await self._ensure_identity(account)
        await self._revoke_account_keys(account.id)
        key = await self.create_api_key(
            APIKeyCreate(
                name=f"{account.display_name} (recovered)",
                description="Issued by recovery-code redemption",
                # Never inherits what the account held: a way back in, not a way up.
                permissions=list(SELF_SERVICE_PERMISSIONS),
                account_id=account.id,
                expires_at=self_service_expiry(),
            )
        )
        replacement = await self._issue_recovery_code(account)
        logger.info(f"Recovered account {account.id}")
        return RegistrationResponse(
            account_id=account.id,
            display_name=account.display_name,
            did=did,
            key=key,
            recovery_code=replacement,
        )

    async def recover_password(
        self, code: str, password: str, *, https: bool
    ) -> tuple[RegistrationResponse, str, str]:
        """Set a new password, revoke every key and session, and sign in.

        A password the policy refuses does not spend the code. The returned
        strings are the session and CSRF values. The body carries the
        replacement recovery code and no API token.
        """
        assert_password_channel(https)
        account = await self._account_for_recovery_code(code)
        admin = await self.has_admin_role(account.id)
        problem = password_problem(
            password, account.username or "", account.display_name, admin=admin
        )
        if problem:
            raise Refusal(status.HTTP_422_UNPROCESSABLE_ENTITY, *problem)
        # Before anything is spent: a failure here must leave the code usable.
        await self._ensure_identity(account)
        signed_in = await self._sign_in_anew(account, password)
        logger.info(
            f"Recovered {'admin ' if admin else ''}account {account.id} "
            "with a new password"
        )
        return signed_in

    async def _sign_in_anew(
        self, account: Account, password: str
    ) -> tuple[RegistrationResponse, str, str]:
        """End everything the account had, set ``password`` and sign in.

        Returns what is shown (with a new recovery code), and the session and
        CSRF values for the cookies.
        """
        await self._revoke_account_keys(account.id)
        account.password_hash = hash_password(password)
        await self._account_storage.save_account(account)
        return await self._first_session(account)

    async def _first_session(
        self, account: Account
    ) -> tuple[RegistrationResponse, str, str]:
        """A recovery code and a session, for someone who has just set a password."""
        recovery_code = await self._issue_recovery_code(account)
        token, csrf, _session = await self._issue_session(account)
        body = RegistrationResponse(
            account_id=account.id,
            display_name=account.display_name,
            did=await self._subject_did_for(account.id),
            key=None,
            recovery_code=recovery_code,
        )
        return body, token, csrf

    # ------------------------------------------------------------------
    # Setup and reset links (see auth/setup_links.py)
    # ------------------------------------------------------------------

    @staticmethod
    def _link_kind(account: Account) -> Optional[setup_links.LinkKind]:
        """The link that can be made for ``account``, if any."""
        if (
            account.kind != AccountKind.PERSON
            or account.disabled
            or account.id == ROOT_ACCOUNT_ID
        ):
            return None
        return "reset" if account.password_hash else "setup"

    async def create_setup_link(
        self,
        by: AuthenticatedUser,
        account_id: Optional[UUID] = None,
        display_name: Optional[str] = None,
        first_admin: Optional[bool] = None,
        ttl_days: Optional[int] = None,
    ) -> tuple[setup_links.SetupLink, setup_links.LinkKind, str]:
        """A link for an account, a new one with ``display_name``, or the first admin.

        Changes nothing on the account. Replaces the link it had before. The
        returned token is not stored.
        """
        if account_id:
            account = await self._managed_account(account_id)
        elif first_admin:
            account = await self._first_admin_account()
        else:
            account = await self.create_account(
                AccountCreate(display_name=display_name)
            )
        kind = self._link_kind(account)
        if kind is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "That account is disabled, so nobody can sign in to it."
                    if account.disabled
                    else "Nobody signs in to that account, so it cannot have a link."
                ),
            )
        manager = self._settings_manager()
        previous = await setup_links.load(manager, account.id)
        token = f"{account.id.hex}.{self._generate_token()}"
        now = datetime.utcnow()
        lasts = setup_links.LASTS["reset" if first_admin else kind]
        link = setup_links.SetupLink(
            account_id=account.id,
            digest=self._token_digest(token),
            created_at=now,
            created_by=by.account_id,
            expires_at=now + (timedelta(days=ttl_days) if ttl_days else lasts),
            admin=bool(first_admin),
            uses=previous.uses if previous else [],
        )
        await setup_links.save(manager, link)
        logger.info(
            f"Created a {kind} link for account {account.id} by {by.account_id}"
        )
        return link, kind, token

    async def _first_admin_account(self) -> Account:
        """The account for the first admin: one still waiting for them, or a new one.

        Asking again must not leave an account behind each time.
        """
        for admin in await self._role_holders():
            if not await self._is_disabled(admin):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "This node already has an admin. An admin makes someone else "
                        "one under People → Members. If the only one is locked out, "
                        "create a reset link for their account."
                    ),
                )
        for link, _name in await self.list_setup_links():
            if link.admin and not link.used:
                account = await self._managed_account(link.account_id)
                if self._link_kind(account) == "setup":
                    return account
        return await self.create_account(AccountCreate(display_name="Admin"))

    async def list_setup_links(self) -> List[Tuple[setup_links.SetupLink, str]]:
        """Each account's latest link, newest first, with the account's name."""
        names = {a.id: a.display_name for a in await self.list_accounts()}
        links = await setup_links.list_all(self._settings_manager())
        links.sort(key=lambda link: link.created_at, reverse=True)
        return [(link, names.get(link.account_id, "")) for link in links]

    async def revoke_setup_link(
        self, account_id: UUID, by: AuthenticatedUser
    ) -> setup_links.SetupLink:
        manager = self._settings_manager()
        link = await setup_links.load(manager, account_id)
        if link is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="That account has no link.",
            )
        link.revoked = True
        await setup_links.save(manager, link)
        logger.info(f"Cancelled the link for account {account_id} by {by.account_id}")
        return link

    async def link_uses(self, account_id: UUID) -> List[LinkUse]:
        """When links set this account's password, and which admin made them."""
        link = await setup_links.load(self._settings_manager(), account_id)
        uses = []
        for use in link.uses if link else []:
            # The root account is not stored. It is the key the node was set up with.
            maker = await self._account_storage.load_account(use.by)
            name = maker.display_name if maker else "the node's admin key"
            uses.append(LinkUse(at=use.at, by=name))
        return uses

    async def open_setup_link(
        self, token: str
    ) -> tuple[setup_links.SetupLink, Account, setup_links.LinkKind]:
        """The link and its account, if it can be used now. Does not spend it."""
        account_id = setup_links.token_account(token)
        link = account_id and await setup_links.load(
            self._settings_manager(), account_id
        )
        account = link and await self._account_storage.load_account(link.account_id)
        if not account or not secrets.compare_digest(
            self._token_digest(token), link.digest
        ):
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.SETUP_LINK_UNKNOWN,
                "That link is not complete, or a newer one has replaced it.",
            )
        if link.status in setup_links.ENDED:
            raise Refusal(status.HTTP_403_FORBIDDEN, *setup_links.ENDED[link.status])
        kind = self._link_kind(account)
        if kind is None:
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.ACCOUNT_DISABLED,
                "That account is disabled",
            )
        return link, account, kind

    async def use_setup_link(
        self,
        link: setup_links.SetupLink,
        account: Account,
        kind: setup_links.LinkKind,
        password: str,
        username: Optional[str] = None,
        display_name: Optional[str] = None,
    ) -> tuple[RegistrationResponse, str, str]:
        """Set how they sign in, and sign them in. Returns as recovery does.

        A setup link leaves the keys and records the account has. A reset link
        ends its keys and sessions, since someone else may hold them. Spent last,
        so a link that was refused or broke half way can be used again.
        """
        if kind == "setup":
            username = self._usable_username(username or "")
            account.display_name = display_name or account.display_name
        elif username and normalize_username(username) != account.username:
            raise Refusal(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                RefusalReason.USERNAME_INVALID,
                f"This account already has the username {account.username}.",
            )
        problem = password_problem(
            password,
            username or account.username or "",
            account.display_name,
            admin=link.admin or await self.has_admin_role(account.id),
        )
        if problem:
            raise Refusal(status.HTTP_422_UNPROCESSABLE_ENTITY, *problem)
        if kind == "setup":
            self._identity_store.require_writable()
            account.password_hash = hash_password(password)
            await self._claim_username(account, username, new_account=False)
            await self._ensure_identity(account, lost=False)
            signed_in = await self._first_session(account)
        else:
            await self._ensure_identity(account)
            signed_in = await self._sign_in_anew(account, password)
        if link.admin:
            manager = self._settings_manager()
            await admin_role.grant(manager, account.id, link.created_by)
            logger.info(f"Account {account.id} made an admin by {link.created_by}")
        link.used = True
        link.uses.append(setup_links.LinkUse(datetime.utcnow(), link.created_by))
        await setup_links.save(self._settings_manager(), link)
        logger.info(f"Account {account.id} was opened with a {kind} link")
        return signed_in

    @staticmethod
    def _usable_username(username: str) -> str:
        try:
            return validate_username(username)
        except ValueError as exc:
            raise Refusal(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                RefusalReason.USERNAME_INVALID,
                str(exc),
            ) from exc

    async def _claim_username(
        self, account: Account, username: str, *, new_account: bool = True
    ) -> None:
        try:
            await self._account_storage.claim_username(
                account, username, new_account=new_account
            )
        except UsernameTaken:
            raise Refusal(
                status.HTTP_409_CONFLICT,
                RefusalReason.USERNAME_TAKEN,
                "That username is already taken.",
            ) from None

    async def change_password(
        self, user: AuthenticatedUser, current: str, new: str, *, https: bool
    ) -> int:
        """Replace the caller's own password. Returns how many browsers it signed out.

        Every browser but the one asking, since a password is often changed
        because someone else knows it. API keys are left alone: scripts would
        stop, and they have their own revoke.
        """
        account = await self._account_with_password(user, current, https=https)
        return await self._replace_password(account, new, user)

    async def _account_with_password(
        self, user: AuthenticatedUser, password: str, *, https: bool
    ) -> Account:
        """The caller's own account, once they have entered its password."""
        assert_password_channel(https)
        if not self._account_storage or not self._auth_storage:
            raise RuntimeError("Storage not available for checking a password")
        account = await self._account_storage.load_account(user.account_id)
        if account is None or not account.username or not account.password_hash:
            raise Refusal(
                status.HTTP_409_CONFLICT,
                RefusalReason.NO_PASSWORD,
                "This account has no password. It is used with a key.",
            )
        self._refuse_if_slowed(account.username)
        if not verify_password(password, account.password_hash):
            note_login_failure(account.username)
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.WRONG_CREDENTIALS,
                "That is not your current password.",
            )
        clear_login_attempts(account.username)
        return account

    async def _replace_password(
        self, account: Account, new: str, user: AuthenticatedUser
    ) -> int:
        """Set ``new`` and sign out every browser but the one ``user`` is on."""
        problem = password_problem(
            new,
            account.username or "",
            account.display_name,
            admin=await self.has_admin_role(account.id),
        )
        if problem:
            raise Refusal(status.HTTP_422_UNPROCESSABLE_ENTITY, *problem)
        account.password_hash = hash_password(new)
        # First, as in recovery: if it fails, the old password still works and
        # they can try again.
        signed_out = await self._revoke_account_keys(
            account.id,
            lambda key: key.kind == "session" and key.key_id != user.key_id,
        )
        await self._account_storage.save_account(account)
        logger.info(f"Changed the password of account {account.id}")
        return signed_out

    # ------------------------------------------------------------------
    # The admin role (see auth/admin_role.py)
    # ------------------------------------------------------------------

    async def has_admin_role(self, account_id: UUID) -> bool:
        manager = self._settings_manager()
        return bool(manager) and await admin_role.is_admin(manager, account_id)

    async def _role_holders(self) -> Set[UUID]:
        manager = self._settings_manager()
        return await admin_role.list_admins(manager) if manager else set()

    async def refuse_locked_admin(self, user: AuthenticatedUser) -> None:
        """Ask for the password, when entering it is all that is missing.

        Does nothing for anyone else: the caller then refuses in its own words.
        """
        if user.is_session and await self.has_admin_role(user.account_id):
            logger.info(f"Admin access is locked for account {user.account_id}")
            raise Refusal(
                status.HTTP_403_FORBIDDEN,
                RefusalReason.ADMIN_PASSWORD_NEEDED,
                "Enter your password to use admin access.",
            )

    async def record_admin_use(self, user: AuthenticatedUser) -> None:
        """Keep the caller's admin access unlocked, if that is how they got in."""
        if user.unlocked_at:
            await admin_role.record_use(self._settings_manager(), user.key_id)

    async def unlock_admin(
        self,
        user: AuthenticatedUser,
        password: str,
        new_password: Optional[str],
        *,
        https: bool,
    ) -> None:
        """Give this browser session admin access, until it locks again.

        A password that was good enough for a member may not be for an admin.
        Only a hash is stored, so this is the one moment the node can tell.
        """
        if not user.is_session:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only a browser is unlocked. A key works as it is.",
            )
        if not await self.has_admin_role(user.account_id):
            logger.warning(f"Unlock refused: {user.account_id} is not an admin")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account is not an admin on this node.",
            )
        try:
            account = await self._account_with_password(user, password, https=https)
            problem = password_problem(
                password, account.username or "", account.display_name, admin=True
            )
            if new_password:
                await self._replace_password(account, new_password, user)
            elif problem:
                raise Refusal(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    RefusalReason.ADMIN_PASSWORD_WEAK,
                    f"Choose a stronger password to use admin access. {problem[1]}",
                )
        except Refusal as refused:
            logger.warning(
                f"Unlock refused for account {user.account_id}: {refused.reason.value}"
            )
            raise
        await admin_role.unlock(self._settings_manager(), user.key_id)
        logger.info(f"Unlocked admin access for account {user.account_id}")

    async def lock_admin(self, user: AuthenticatedUser) -> None:
        """End admin access in this browser now."""
        if user.unlocked_at:
            await admin_role.lock(self._settings_manager(), user.key_id)
            logger.info(f"Locked admin access for account {user.account_id}")

    async def make_admin(self, account_id: UUID, by: AuthenticatedUser) -> Account:
        """Give an account the role. It does nothing until they unlock it."""
        account = await self._managed_account(account_id)
        problem = None
        if account.kind != AccountKind.PERSON:
            problem = "Only a person can be an admin."
        elif account.disabled:
            problem = "That account is disabled, so it cannot be an admin."
        elif not account.password_hash:
            problem = "That account has no password, so it cannot be an admin."
        if problem:
            logger.info(f"Did not make account {account_id} an admin: {problem}")
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=problem)
        # Granting it again would lock them, for no reason they could see.
        if not await self.has_admin_role(account_id):
            await admin_role.grant(self._settings_manager(), account_id, by.account_id)
            logger.info(f"Account {account_id} made an admin by {by.account_id}")
        return account

    async def remove_admin(self, account_id: UUID, by: AuthenticatedUser) -> Account:
        """Take the role away, and revoke the account's admin keys with it."""
        account = await self._managed_account(account_id)
        if await self.has_admin_role(account_id):
            await self._refuse_last_admin(account_id, "stop being one")
            await admin_role.remove(self._settings_manager(), account_id, by.account_id)
            logger.info(f"Account {account_id} removed as admin by {by.account_id}")
        # Outside the check, so that asking again finishes a removal that failed here.
        await self._revoke_account_keys(
            account_id, lambda key: "admin" in key.permissions
        )
        return account

    async def adopt_disk_identities(self) -> None:
        """Copy identities an older version kept on this server's disk."""
        if isinstance(self._identity_store, EncryptedIdentityStore):
            folder = Path(settings.OHM_FEDERATION_DATA_DIR)
            adopted = await self._identity_store.adopt(IdentityKeyStore(folder))
            if adopted:
                logger.info(
                    "Copied %d identity key(s) into storage, encrypted. The "
                    "originals are still in %s/identities",
                    adopted,
                    folder,
                )
        elif self._identity_store:
            logger.warning(
                "Members' identity keys are kept unencrypted in %s, and are lost "
                "if this server is replaced without it. Set OHM_ENCRYPTION_SALT "
                "and OHM_ENCRYPTION_PASSWORD to keep them encrypted in storage",
                settings.OHM_FEDERATION_DATA_DIR,
            )

    async def warn_of_lost_identities(self) -> int:
        """Log an error for each kind of trouble. Returns how many have none."""
        if not self._account_storage or not self._identity_store:
            return 0
        if isinstance(self._identity_store, EncryptedIdentityStore):
            unreadable = await self._identity_store.count_unreadable()
            if unreadable:
                logger.error(
                    "%d identity key(s) cannot be decrypted, so their owners cannot "
                    "sign new work. Put back the OHM_ENCRYPTION_* values they were "
                    "saved under",
                    unreadable,
                )
        held = {i.account_id for i in await self._identity_store.list_identities()}
        lost = [
            account
            for account in await self.list_accounts()
            if (account.username or account.recovery_digest)
            and str(account.id) not in held
        ]
        if lost:
            logger.error(
                "%d member(s) have no identity on this node. Each is given a new "
                "one the next time they sign in or recover their account",
                len(lost),
            )
        return len(lost)

    async def list_accounts(self) -> List[Account]:
        """List all accounts (empty when storage is unavailable)."""
        if not self._account_storage:
            return []
        return await self._account_storage.list_accounts()

    async def account_summaries(self, unused: bool = False) -> List[AccountSummary]:
        """Accounts as an admin sees them, or only those nobody can use."""
        accounts = await (
            self.list_unused_accounts() if unused else self.list_accounts()
        )
        admins = await self._role_holders()
        lost = await self._lost_admin_grants()
        return [
            AccountSummary(
                **account.model_dump(),
                admin=account.id in admins,
                lost_admin_did=lost.get(account.id),
                link_kind=self._link_kind(account),
            )
            for account in accounts
        ]

    async def _lost_admin_grants(self) -> Dict[UUID, str]:
        """Accounts a grant made an admin until 0.20.0, and that are not one now,
        each with the DID the grant names.

        Someone who should still be an admin has to be given the role by hand.
        """
        scope = self.local_node_scope()
        if not (scope and self._grant_store and self._identity_store):
            return {}
        subjects = {
            grant.subject_did
            for grant in await self._grant_store.list_all()
            if "admin" in [*grant.permissions, *grant.coarse_floor]
            and await self._grant_counts(grant, scope)
        }
        identities = [await self._identity_store.load_identity(d) for d in subjects]
        owners = {i.account_id for i in identities if i}
        if not owners:
            return {}
        admins = await self._role_holders()
        lost = {}
        for account in await self.list_accounts():
            if str(account.id) in owners and not account.disabled:
                did = await self._subject_did_for(account.id)
                # A grant to an identity they have since replaced already gave nothing
                if did in subjects and account.id not in admins:
                    lost[account.id] = did
        return lost

    async def warn_of_admin_grants(self) -> int:
        """Log who lost admin access with their grant. Returns how many."""
        lost = await self._lost_admin_grants()
        if lost:
            logger.warning(
                "%d account(s) had admin access through a grant, which no longer "
                "gives it: %s. For anyone who should still be an admin, choose Make "
                "admin under People > Members, or run `ohm identity accounts "
                "make-admin ACCOUNT_ID`",
                len(lost),
                ", ".join(sorted(map(str, lost))),
            )
        return len(lost)

    async def list_unused_accounts(self) -> List[Account]:
        """Accounts nobody can sign in to or act as.

        Before 0.19.0 each sign-up refused for a taken username left one. An
        account an admin made looks the same, unless a link to it is waiting.
        """
        in_use = {str(ROOT_ACCOUNT_ID)}
        for link, _name in await self.list_setup_links():
            if link.status == "waiting":
                in_use.add(str(link.account_id))
        if self._auth_storage:
            in_use |= {str(k.created_by) for k in await self._auth_storage.list_keys()}
        if self._identity_store:
            identities = await self._identity_store.list_identities()
            in_use |= {str(i.account_id) for i in identities}
        return [
            account
            for account in await self.list_accounts()
            if str(account.id) not in in_use
            and account.kind == AccountKind.PERSON
            and not (account.disabled or account.username or account.recovery_digest)
        ]

    async def member_account_ids(self) -> Set[str]:
        """Ids of this node's members: its enabled person accounts.

        Spaces are organisations, not members; a disabled account no longer is.
        """
        return {
            str(a.id)
            for a in await self.list_accounts()
            if a.kind == AccountKind.PERSON and not a.disabled
        }

    async def member_inventory(self, facilities: list[dict]) -> list[dict]:
        """Accounts a coordinator may see, and the facilities each one authored.

        Name and display name, plus each facility's name, processes and
        visibility. Nothing else: not a password, not a design, not the
        facility's address.
        """
        by_account: dict[str, list[dict]] = {}
        for facility in facilities:
            account_id = facility.get("created_by_account")
            if not account_id:
                continue
            by_account.setdefault(str(account_id), []).append(
                {
                    "name": facility.get("name") or "",
                    "processes": list(facility.get("processes") or []),
                    "visibility": facility.get("visibility") or "private",
                }
            )
        rows = []
        for account in await self.list_accounts():
            if account.kind != AccountKind.PERSON or account.disabled:
                continue
            rows.append(
                {
                    "username": account.username,
                    "display_name": account.display_name,
                    "facilities": by_account.get(str(account.id), []),
                }
            )
        return rows

    async def _admin_accounts(self) -> Set[UUID]:
        """Accounts that can act as admin now, through the role or a key."""
        auth_mode = getattr(settings, "AUTH_MODE", AUTH_MODE_HYBRID)
        admins: Set[UUID] = set()
        if auth_mode != AUTH_MODE_STORAGE and any(getattr(settings, "API_KEYS", [])):
            admins.add(ROOT_ACCOUNT_ID)
        now = datetime.utcnow()
        for key in await self._auth_storage.list_keys() if self._auth_storage else []:
            user = await self._user_for_key(key)
            if (
                user.account_id not in admins
                and not key.revoked
                and not (key.expires_at and key.expires_at < now)
                and "admin" in user.permissions
                and not await self._is_disabled(user.account_id)
            ):
                admins.add(user.account_id)
        holders = await self._role_holders()
        admins |= {
            account.id
            for account in await self.list_accounts()
            if account.id in holders and account.password_hash and not account.disabled
        }
        return admins

    async def _refuse_last_admin(self, account_id: UUID, change: str) -> None:
        """A node always has someone who can run it."""
        if await self._admin_accounts() == {account_id}:
            logger.warning(f"Kept account {account_id} an admin: it is the only one")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This is the only account with admin access, so it cannot "
                    f"{change}. Make someone else an admin first"
                ),
            )

    async def _managed_account(self, account_id: UUID) -> Account:
        """The account an admin is about to change."""
        if not self._account_storage:
            raise RuntimeError("Storage not available for account management")
        account = await self._account_storage.load_account(account_id)
        if not account:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Account not found"
            )
        return account

    async def disable_account(self, account_id: UUID) -> Account:
        """Refuse an account's sign-in, keys and sessions from the next request on.

        Its keys are not revoked. The root account and the last admin cannot be
        disabled, so that a node always has someone who can run it.
        """
        if account_id == ROOT_ACCOUNT_ID:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The root account cannot be disabled",
            )
        account = await self._managed_account(account_id)
        await self._refuse_last_admin(account_id, "be disabled")
        account.disabled = True
        await self._account_storage.save_account(account)
        logger.info(f"Disabled account {account_id}")
        return account

    # ------------------------------------------------------------------
    # Scripts: accounts of kind ``service``, each with one key
    # ------------------------------------------------------------------

    async def _refuse_script(self, account_id: Optional[UUID], instead: str) -> None:
        """Refuse what would let a script outgrow the key it was given."""
        account = (
            await self._account_storage.load_account(account_id)
            if account_id and self._account_storage
            else None
        )
        if account and account.kind == AccountKind.SERVICE:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"That account is a script. {instead}",
            )

    async def _script_account(self, account_id: UUID) -> Account:
        account = await self._managed_account(account_id)
        if account.kind != AccountKind.SERVICE:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Script not found"
            )
        return account

    @staticmethod
    def _script(account: Account, key: Union[APIKey, APIKeyResponse, None]) -> Script:
        """``key`` is the newest the account has had."""
        working = None if key is None or key.revoked else key
        return Script(
            id=account.id,
            name=account.display_name,
            access="write" if key and "write" in key.permissions else "read",
            created_at=account.created_at,
            disabled=account.disabled,
            key_expires_at=working and working.expires_at,
            key_last_used_at=working and working.last_used_at,
        )

    async def _newest_keys(self) -> Dict[UUID, APIKey]:
        """The key each account was given last, revoked or not."""
        keys = await self._auth_storage.list_keys() if self._auth_storage else []
        keys.sort(key=lambda key: key.created_at)
        return {self._account_id_from_key(key): key for key in keys}

    async def _give_script_key(
        self, account: Account, access: str, expires_at: datetime
    ) -> ScriptWithKey:
        key = await self._create_key(
            APIKeyCreate(
                name=account.display_name,
                permissions=["read", "write"] if access == "write" else ["read"],
                expires_at=expires_at,
                account_id=account.id,
            )
        )
        script = self._script(account, key)
        return ScriptWithKey(**script.model_dump(), token=key.token)

    async def list_scripts(self) -> List[Script]:
        """Every script on this node, by name."""
        keys = await self._newest_keys()
        scripts = [
            self._script(account, keys.get(account.id))
            for account in await self.list_accounts()
            if account.kind == AccountKind.SERVICE
        ]
        return sorted(scripts, key=lambda script: script.name.lower())

    async def add_script(self, data: ScriptCreate) -> ScriptWithKey:
        """Give a script an account and its first key."""
        expires_at = self._script_expiry(data.days)
        if not self._account_storage:
            raise RuntimeError("Storage not available for account creation")
        account = Account(display_name=data.name, kind=AccountKind.SERVICE)
        await self._account_storage.save_account(account)
        made = await self._give_script_key(account, data.access, expires_at)
        logger.info(f"Added script {account.id}")
        return made

    @staticmethod
    def _script_expiry(days: Optional[int]) -> datetime:
        if days is None:
            return self_service_expiry()
        expires_at = datetime.utcnow() + timedelta(days=days)
        refuse_longer_key(expires_at)
        return expires_at

    async def replace_script_key(
        self, account_id: UUID, days: Optional[int] = None
    ) -> ScriptWithKey:
        """Give a script a new key, and stop the one it had."""
        account = await self._script_account(account_id)
        old = (await self._newest_keys()).get(account_id)
        expires_at = self._script_expiry(days)
        if days is None and old and old.expires_at:
            lasted = old.expires_at - old.created_at
            expires_at = min(expires_at, datetime.utcnow() + lasted)
        made = await self._give_script_key(
            account, self._script(account, old).access, expires_at
        )
        # Only now, so that a failure above leaves the script working
        replacement = self._token_digest(made.token)
        await self._revoke_account_keys(
            account_id, lambda key: key.token_digest != replacement
        )
        logger.info(f"Replaced the key of script {account_id}")
        return made

    async def disable_script(self, account_id: UUID) -> Script:
        """Refuse a script's key from the next request on. Its records stay."""
        await self._script_account(account_id)
        account = await self.disable_account(account_id)
        return self._script(account, (await self._newest_keys()).get(account_id))

    # ------------------------------------------------------------------
    # Self-sovereign identity (Slice 2)
    # ------------------------------------------------------------------

    def _node_signing_identity(self) -> Optional[NodeIdentity]:
        """Load this node's federation signing identity (trust root), if present.

        Read-only: never creates a node identity as a side effect of authz.
        """
        if self._node_signing is not None:
            return self._node_signing
        path = Path(settings.OHM_FEDERATION_DATA_DIR).expanduser() / "identity.json"
        if path.is_file():
            self._node_signing = NodeIdentity.from_identity_file(
                json.loads(path.read_text(encoding="utf-8"))
            )
        return self._node_signing

    async def sign_provenance_if_possible(
        self, provenance: RecordProvenance
    ) -> RecordProvenance:
        """Sign a provenance claim with the publisher's key, then an author's.

        The organisation named in ``on_behalf_of`` does not sign. If no
        publisher or author key is held, the claim is returned unsigned.
        """
        # The publisher signs. The organisation's key is never a fallback:
        # a caller must not obtain a signature that reads as the space.
        signer = provenance.published_by
        if not signer:
            signer = next(
                (c.subject_did for c in provenance.authored_by if c.subject_did), None
            )
        if signer:
            try:
                key = await self._signing_key_for(signer)
            except IdentityKeyUnreadable as exc:
                logger.error("Saved without a signature: %s", exc)
                key = None
            if key:
                sign_provenance(provenance, key.private_key, signer)
        return provenance

    def local_node_scope(self) -> Optional[Scope]:
        """The node-scoped :class:`Scope` writes are authorized against, if any.

        ``None`` when this node has no federation identity yet — in which case
        grant-based authorization is simply unavailable and only flat-key
        permissions apply.
        """
        node = self._node_signing_identity()
        return Scope(kind="node", target=node.did) if node else None

    async def _signing_key_for(self, did: str) -> Optional[NodeIdentity]:
        """Return a held signing key for ``did`` (node identity or local identity)."""
        node = self._node_signing_identity()
        if node and node.did == did:
            return node
        if self._identity_store:
            return await self._identity_store.load_signing_key(did)
        return None

    async def create_identity(
        self,
        account_id: UUID,
        kind: IdentityKind = IdentityKind.PERSON,
        display_name: str = "",
        *,
        operator_opened: bool = False,
    ) -> Identity:
        """Mint a new Ed25519 identity and bind it to ``account_id`` (custodial).

        Shielded mode disables custodial minting (``custodial_keys_allowed=False``).
        An operator who explicitly opens registration has chosen to hold the
        keys of the people who then sign up, including on a shielded node.
        """
        if not self._identity_store:
            raise RuntimeError("Identity store not available")
        await self._refuse_script(
            account_id, "Only a person or a space has an identity"
        )
        if not operator_opened and not get_security_policy().custodial_keys_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Custodial identity minting is disabled under the active "
                    "security mode; bring your own key or switch mode"
                ),
            )
        signing_key = generate_identity(display_name or str(account_id))
        identity = Identity(
            did=signing_key.did,
            kind=kind,
            display_name=display_name or str(account_id),
            account_id=str(account_id),
            custodial=True,
        )
        await self._identity_store.save(signing_key, identity)
        if allows_full_metadata_logging():
            logger.info(f"Minted identity {identity.did} for account {account_id}")
        else:
            logger.debug("Minted custodial identity")
        return identity

    async def get_identity(self, did: str) -> Optional[Identity]:
        """Return the public identity record for ``did``, if held locally."""
        if not self._identity_store:
            return None
        return await self._identity_store.load_identity(did)

    async def rotate_identity(self, did: str) -> Identity:
        """Rotate ``did`` to a fresh keypair, linking old -> new (signed by old)."""
        if not self._identity_store:
            raise RuntimeError("Identity store not available")
        old_key = await self._identity_store.load_signing_key(did)
        old_identity = await self._identity_store.load_identity(did)
        if not old_key or not old_identity:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Identity not found"
            )

        new_key = generate_identity(old_identity.display_name)
        link = IdentityLink(
            from_did=did,
            to_did=new_key.did,
            reason="rotation",
            signed_by=did,
            signature="",
        )
        link.signature = sign_payload(old_key.private_key, link.signing_payload())

        new_identity = Identity(
            did=new_key.did,
            kind=old_identity.kind,
            display_name=old_identity.display_name,
            account_id=old_identity.account_id,
            custodial=old_identity.custodial,
            links_in=[*old_identity.links_in, link],
        )
        await self._identity_store.save(new_key, new_identity)
        logger.info(f"Rotated identity {did} -> {new_key.did}")
        return new_identity

    # ------------------------------------------------------------------
    # Capability grants (Slice 2)
    # ------------------------------------------------------------------

    async def issue_grant(
        self,
        issuer_did: str,
        subject_did: str,
        permissions: List[str],
        scope: Scope,
        ttl_days: Optional[int] = None,
        coarse_floor: Optional[List[str]] = None,
    ) -> CapabilityGrant:
        """Issue and sign a capability grant.

        Slice 2 trust root: the issuer must be a key this node holds (the node
        identity, or a locally-held identity issuing to itself — the edge
        bootstrap / self-asserted case).
        """
        if not self._grant_store:
            raise RuntimeError("Grant store not available")
        if "admin" in {*permissions, *(coarse_floor or [])}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "A grant cannot make someone an admin. Use Make admin under "
                    "People > Members, or `ohm identity accounts make-admin`"
                ),
            )
        signing_key = await self._signing_key_for(issuer_did)
        if not signing_key:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No signing key held for issuer; cannot issue grant",
            )

        if ttl_days is not None:
            ttl = ttl_days
        elif "coordinate" in permissions:
            ttl = COORDINATE_GRANT_TTL_DAYS
        else:
            ttl = get_security_policy().grant_ttl_days
        now = datetime.utcnow()
        grant = CapabilityGrant(
            issuer_did=issuer_did,
            subject_did=subject_did,
            permissions=permissions,
            coarse_floor=coarse_floor or ["read"],
            scope=scope,
            issued_at=now,
            expires_at=now + timedelta(days=ttl),
        )
        grant.signature = sign_payload(signing_key.private_key, grant.signing_payload())
        await self._grant_store.save_grant(grant)
        logger.info(f"Issued grant {grant.grant_id} to {subject_did} on {scope.key()}")
        return grant

    async def issue_coordinate_grant(self, subject_did: str) -> CapabilityGrant:
        """Grant ``coordinate`` on this node. Lasts 180 days in every mode."""
        scope = self.local_node_scope()
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No local node identity; cannot issue a coordinate grant",
            )
        return await self.issue_grant(
            issuer_did=scope.target,
            subject_did=subject_did,
            permissions=["coordinate"],
            scope=scope,
        )

    async def list_grants(self, subject_did: str) -> List[CapabilityGrant]:
        """List all grants whose subject is ``subject_did``."""
        if not self._grant_store:
            return []
        return await self._grant_store.list_for_subject(subject_did)

    async def revoke_grant(self, grant_id: UUID) -> None:
        """Revoke (delete) a grant by id."""
        if not self._grant_store:
            raise RuntimeError("Grant store not available")
        await self._grant_store.delete_grant(grant_id)
        logger.info(f"Revoked grant {grant_id}")

    def _is_followed_peer(self, did: str) -> bool:
        """True if ``did`` is on this node's federation follow allowlist."""
        try:
            from ..federation.store import FederationStore

            if not getattr(settings, "OHM_FEDERATION_ENABLED", False):
                return False
            return FederationStore(Path(settings.OHM_FEDERATION_DATA_DIR)).is_followed(
                did
            )
        except Exception:
            return False

    async def _is_issuer_trusted(self, grant: CapabilityGrant) -> bool:
        """Trust roots (Slices 2 + 5): local node, self-asserted, space admin, peer.

        - Local node identity — always trusted.
        - Self-asserted (issuer == subject) — edge bootstrap; honored locally only.
        - Claimed space admin — trusted for grants whose scope is that space.
        - Followed peer DID — trusted as a local issuer for its cluster.
        """
        node = self._node_signing_identity()
        if node and grant.issuer_did == node.did:
            return True
        if grant.issuer_did == grant.subject_did:
            return True
        if self._is_followed_peer(grant.issuer_did):
            return True
        if grant.scope.kind == "space":
            claim = await self.get_space_claim(grant.scope.target)
            if (
                claim
                and claim.admin_did == grant.issuer_did
                and verify_payload(
                    claim.space_did, claim.signing_payload(), claim.signature
                )
            ):
                return True
        return False

    def verify_grant(self, grant: CapabilityGrant) -> bool:
        """Offline validity: signature + time window + known scope kind.

        Does *not* consult the trust root or the requested scope — those are
        applied in :meth:`resolve_capabilities`.
        """
        if not verify_payload(
            grant.issuer_did, grant.signing_payload(), grant.signature
        ):
            return False
        now = datetime.utcnow()
        if grant.not_before and now < grant.not_before:
            return False
        if now >= grant.expires_at:
            return False
        if grant.scope.kind not in KNOWN_SCOPE_KINDS:
            return False  # fail closed on unknown scope kind
        return True

    def _grant_effective_permissions(self, grant: CapabilityGrant) -> Set[str]:
        """Effective permissions a valid, trusted grant confers.

        Known verbs from ``permissions`` unioned with the coarse floor (the floor
        is honored even when the node does not understand the richer verbs).
        Never ``admin``: a grant would give it to a session that has not entered a
        password. Grants from before 0.20.0 can still name it.
        """
        known = {p for p in grant.permissions if is_known_verb(p)}
        return (known | set(grant.coarse_floor)) - {"admin"}

    async def _grant_counts(self, grant: CapabilityGrant, scope: Scope) -> bool:
        """Whether a grant is for ``scope``, valid now, and from a trusted issuer."""
        return (
            grant.scope.key() == scope.key()
            and self.verify_grant(grant)
            and await self._is_issuer_trusted(grant)
        )

    async def resolve_capabilities(self, subject_did: str, scope: Scope) -> Set[str]:
        """Effective permissions for ``subject_did`` on ``scope`` (fully offline).

        Implements the 6-step verification: for each of the subject's grants that
        matches the requested scope, honor it only if it verifies (signature/time/
        known-kind) and its issuer is trusted; union the effective permissions.
        """
        if not self._grant_store:
            return set()
        effective: Set[str] = set()
        for grant in await self._grant_store.list_for_subject(subject_did):
            if await self._grant_counts(grant, scope):
                effective |= self._grant_effective_permissions(grant)
        return effective

    # ------------------------------------------------------------------
    # Space claims + edge bootstrap (Slice 5)
    # ------------------------------------------------------------------

    async def claim_space(self, space_did: str, admin_did: str) -> SpaceClaim:
        """TOFU-claim ``space_did`` for ``admin_did`` (first claimer wins).

        The space key signs the claim. Requires this node to hold the space
        signing key and for ``space_did`` to be a SPACE identity. Domain
        binding is out of scope for peacetime Slice 5.
        """
        if not self._space_claim_store or not self._identity_store:
            raise RuntimeError("Space claim store not available")

        space = await self._identity_store.load_identity(space_did)
        if not space or space.kind is not IdentityKind.SPACE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="space_did must refer to a locally held SPACE identity",
            )
        admin = await self._identity_store.load_identity(admin_did)
        if not admin or admin.kind is not IdentityKind.PERSON:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="admin_did must refer to a locally held PERSON identity",
            )

        existing = await self._space_claim_store.load(space_did)
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Space already claimed by {existing.admin_did}",
            )

        space_key = await self._identity_store.load_signing_key(space_did)
        if not space_key:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No signing key held for space; cannot claim",
            )

        claim = SpaceClaim(space_did=space_did, admin_did=admin_did)
        claim.signature = sign_payload(space_key.private_key, claim.signing_payload())
        await self._space_claim_store.save(claim)
        logger.info(f"Space {space_did} claimed by admin {admin_did}")
        return claim

    async def get_space_claim(self, space_did: str) -> Optional[SpaceClaim]:
        """Return the TOFU claim for ``space_did``, if any."""
        if not self._space_claim_store:
            return None
        return await self._space_claim_store.load(space_did)

    async def affiliate(
        self, caller_did: Optional[str], space_did: str, subject_did: str
    ) -> CapabilityGrant:
        """Issue a publish grant for ``space_did``. Only its claimed admin may."""
        issuer_did = await self._require_org_admin(caller_did, space_did)
        return await self.issue_grant(
            issuer_did=issuer_did,
            subject_did=subject_did,
            permissions=["publish"],
            scope=Scope(kind="space", target=space_did),
        )

    async def renew_affiliation(
        self, caller_did: Optional[str], grant_id: UUID
    ) -> CapabilityGrant:
        """Replace a publish grant with a fresh one. The old signature stays on records already made."""
        grant = await self._publish_grant(grant_id)
        issuer_did = await self._require_org_admin(caller_did, grant.scope.target)
        renewed = await self.issue_grant(
            issuer_did=issuer_did,
            subject_did=grant.subject_did,
            permissions=["publish"],
            scope=grant.scope,
        )
        await self.revoke_grant(grant_id)
        return renewed

    async def unaffiliate(self, caller_did: Optional[str], grant_id: UUID) -> None:
        """Revoke a publish grant. Only the organisation's claimed admin may."""
        grant = await self._publish_grant(grant_id)
        await self._require_org_admin(caller_did, grant.scope.target)
        await self.revoke_grant(grant_id)

    async def _require_org_admin(
        self, caller_did: Optional[str], space_did: str
    ) -> str:
        claim = await self.get_space_claim(space_did)
        if claim is None or not caller_did or claim.admin_did != caller_did:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only that organisation's admin can change its affiliations.",
            )
        return caller_did

    async def _publish_grant(self, grant_id: UUID) -> CapabilityGrant:
        if self._grant_store:
            for grant in await self._grant_store.list_all():
                if (
                    grant.grant_id == grant_id
                    and grant.scope.kind == "space"
                    and "publish" in grant.permissions
                ):
                    return grant
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Affiliation not found"
        )

    async def current_affiliation(
        self, subject_did: str, space_did: str
    ) -> Optional[Tuple[SpaceClaim, CapabilityGrant]]:
        """The claim and publish grant affiliating ``subject_did`` to ``space_did``.

        ``None`` when the space is unclaimed, or no current grant from its
        admin confers ``publish``. An admin key does not count.
        """
        claim = await self.get_space_claim(space_did)
        if claim is None:
            return None
        scope = Scope(kind="space", target=space_did)
        for grant in await self._current_publish_grants(subject_did):
            if grant.scope.key() == scope.key():
                return claim, grant
        return None

    async def list_administered(self, caller_did: str) -> list[dict]:
        """Organisations this person administers, and each current affiliation."""
        if not caller_did or not self._grant_store:
            return []
        claims = [
            claim
            for claim in await self.list_space_claims()
            if claim.admin_did == caller_did
        ]
        grants = await self._grant_store.list_all()
        rows = []
        for claim in claims:
            members = []
            for grant in grants:
                if grant.scope.kind != "space" or grant.scope.target != claim.space_did:
                    continue
                if "publish" not in grant.permissions:
                    continue
                if not self.verify_grant(grant) or not await self._is_issuer_trusted(
                    grant
                ):
                    continue
                members.append(
                    {
                        "subject_did": grant.subject_did,
                        "display_name": await self._display_name(grant.subject_did),
                        "grant_id": grant.grant_id,
                        "expires_at": grant.expires_at,
                    }
                )
            rows.append(
                {
                    "space_did": claim.space_did,
                    "display_name": await self._display_name(claim.space_did),
                    "members": members,
                }
            )
        return rows

    async def list_affiliations(self, subject_did: str) -> list[dict]:
        """Current publish grants this person holds."""
        return [
            {
                "space_did": grant.scope.target,
                "display_name": await self._display_name(grant.scope.target),
                "expires_at": grant.expires_at,
            }
            for grant in await self._current_publish_grants(subject_did)
        ]

    async def _display_name(self, did: str) -> str:
        identity = await self.get_identity(did)
        if identity and identity.display_name:
            return identity.display_name
        return did

    async def _current_publish_grants(self, subject_did: str) -> list:
        """Space-scoped publish grants that still verify and whose issuer is trusted."""
        if not self._grant_store:
            return []
        kept = []
        for grant in await self._grant_store.list_for_subject(subject_did):
            if grant.scope.kind != "space" or "publish" not in grant.permissions:
                continue
            if not self.verify_grant(grant) or not await self._is_issuer_trusted(grant):
                continue
            kept.append(grant)
        return kept

    async def list_space_claims(self) -> List[SpaceClaim]:
        """List every space claim held by this node."""
        if not self._space_claim_store:
            return []
        return await self._space_claim_store.list_all()

    async def bootstrap_edge_grant(
        self,
        subject_did: str,
        permissions: Optional[List[str]] = None,
        ttl_days: Optional[int] = None,
    ) -> CapabilityGrant:
        """Self-issue a genesis capability on the local node scope (edge bootstrap).

        The subject signs its own grant (issuer == subject). Honored locally;
        carries no global weight until a followed peer endorses the subject.
        """
        scope = self.local_node_scope()
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No local node identity; cannot bootstrap edge grant",
            )
        return await self.issue_grant(
            issuer_did=subject_did,
            subject_did=subject_did,
            permissions=permissions or ["write"],
            scope=scope,
            ttl_days=ttl_days,
            coarse_floor=["read", "write"],
        )

    # ------------------------------------------------------------------
    # Attestations (Slice 6)
    # ------------------------------------------------------------------

    async def issue_attestation(
        self,
        type: str,
        subject_did: str,
        issuer_did: Optional[str] = None,
        content_hash: Optional[str] = None,
        claim: Optional[Dict] = None,
        expires_at: Optional[datetime] = None,
    ) -> Attestation:
        """Issue and sign a durable attestation. Issuer must be a held key."""
        if not self._attestation_store:
            raise RuntimeError("Attestation store not available")

        if not issuer_did:
            node = self._node_signing_identity()
            if not node:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No local node identity to issue from; specify issuer_did",
                )
            issuer_did = node.did

        signing_key = await self._signing_key_for(issuer_did)
        if not signing_key:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No signing key held for issuer; cannot issue attestation",
            )

        attestation = Attestation(
            type=type,
            issuer_did=issuer_did,
            subject_did=subject_did,
            content_hash=content_hash,
            claim=claim or {},
            expires_at=expires_at,
        )
        attestation.signature = sign_payload(
            signing_key.private_key, attestation.signing_payload()
        )
        await self._attestation_store.save(attestation)
        logger.info(
            f"Issued {type} attestation {attestation.attestation_id} "
            f"about {subject_did}"
        )
        return attestation

    async def certify(
        self,
        subject_did: str,
        bundle_hash: str,
        version: str,
        issuer_did: Optional[str] = None,
        claim: Optional[Dict] = None,
        manifest_content_hash: Optional[str] = None,
    ) -> Attestation:
        """Issue a ``certified`` attestation binding firm DID → bundle → version.

        ``bundle_hash`` is the R3 release identity (see ``packaging.pin.bundle_hash``).
        When ``manifest_content_hash`` is provided it is stored in the claim so the
        attestation can ride the matching federation catalog record.
        """
        payload = dict(claim or {})
        payload["version"] = version
        if manifest_content_hash:
            payload["manifest_content_hash"] = manifest_content_hash
        return await self.issue_attestation(
            type="certified",
            subject_did=subject_did,
            issuer_did=issuer_did,
            content_hash=bundle_hash,
            claim=payload,
        )

    async def save_attestation(self, attestation: Attestation) -> None:
        """Persist a (typically federated) attestation without re-signing."""
        if not self._attestation_store:
            raise RuntimeError("Attestation store not available")
        await self._attestation_store.save(attestation)

    async def list_attestations(
        self,
        subject_did: Optional[str] = None,
        content_hash: Optional[str] = None,
    ) -> List[Attestation]:
        """List attestations filtered by subject and/or content hash."""
        if not self._attestation_store:
            return []
        if subject_did:
            atts = await self._attestation_store.list_for_subject(subject_did)
            if content_hash:
                return [a for a in atts if a.content_hash == content_hash]
            return atts
        if content_hash:
            return await self._attestation_store.list_for_content(content_hash)
        return await self._attestation_store.list_all()

    async def list_attestations_for(
        self,
        user: AuthenticatedUser,
        subject_did: Optional[str] = None,
        content_hash: Optional[str] = None,
    ) -> List[Attestation]:
        """Attestations ``user`` may read: their own subject, or all for an admin.

        Scoped for the same reason keys and records are (#403, #413), and with
        one specific consequence: break-glass writes an ``admin_access``
        attestation naming the record's owner as the subject, and an accounting
        the subject cannot read is not an accounting. Before this the whole
        surface was admin-only, so the person it was written for was the one
        person who could not see it.
        """
        if "admin" in user.permissions:
            return await self.list_attestations(subject_did, content_hash)
        owned = (await self.viewer_scope(user)).dids
        if not owned:
            return []
        if subject_did and subject_did not in owned:
            return []
        results: List[Attestation] = []
        for did in sorted(owned) if not subject_did else [subject_did]:
            results.extend(await self.list_attestations(did, content_hash))
        return results

    def can_record_admin_access(self) -> bool:
        """Whether this node can sign an access record at all.

        Break-glass without an accounting is just an admin reading a private
        record, which is the thing the boundary forbids — so a node with no
        signing identity must refuse the access rather than make it silently
        unaccountable.
        """
        return self._node_signing_identity() is not None

    async def record_admin_access(
        self,
        user: AuthenticatedUser,
        record_id: str,
        record_type: str,
        owner_did: Optional[str],
        reason: str,
    ) -> Attestation:
        """Write the durable fact that an admin read one private record.

        Subject is the record's **owner**, not the admin: that is who needs to
        find it, and ``list_attestations_for`` scopes by subject. The admin is
        named in the claim, which is what makes this an accounting rather than
        a log nobody reads.

        Issued and signed by the node, because the point is a fact the node
        stands behind — an admin signing their own access would be a diary.
        """
        return await self.issue_attestation(
            type="admin_access",
            # Falls back to the node's own DID when the record predates DID
            # attribution: an unattributable read is still worth recording, and
            # dropping it would make the absence of a row meaningless.
            subject_did=owner_did or self._node_signing_identity().did,
            claim={
                "record_id": record_id,
                "record_type": record_type,
                "accessed_by_did": user.subject_did,
                "accessed_by_account": str(user.account_id),
                "reason": reason,
                "owner_attributed": bool(owner_did),
            },
        )

    async def list_attestations_for_catalog(
        self, manifest_content_hash: str
    ) -> List[Attestation]:
        """Attestations that should ride a catalog record for this design hash."""
        if not self._attestation_store:
            return []
        return await self._attestation_store.list_for_catalog(manifest_content_hash)

    async def list_reputation(self, subject_did: str) -> List[Attestation]:
        """Known-type, signature-valid attestations about ``subject_did``.

        No numeric scoring yet — reputation is the filtered attestation set over
        the identity chain. Unknown types are stored/relayed but omitted here.
        """
        out: List[Attestation] = []
        for a in await self.list_attestations(subject_did=subject_did):
            if a.type not in KNOWN_ATTESTATION_TYPES:
                continue
            if not verify_attestation(a):
                continue
            out.append(a)
        return out

    # ------------------------------------------------------------------
    # Bindings + trust-on-follow directory (Slice 7)
    # ------------------------------------------------------------------

    async def start_domain_binding(
        self, subject_did: str, domain: str
    ) -> Dict[str, Any]:
        """Begin a domain bind: issue challenge + well-known document to host.

        Requires a held signing key for ``subject_did``. Does not hit the network.
        """
        if not self._binding_store:
            raise RuntimeError("Binding store not available")
        signing_key = await self._signing_key_for(subject_did)
        if not signing_key:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No signing key held for subject; cannot start domain bind",
            )

        external_id = domain_external_id(domain)
        existing = await self._binding_store.find_by_external_id(external_id)
        if existing and existing.verified:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Domain already bound to {existing.subject_did}",
            )

        challenge = secrets.token_urlsafe(24)
        host = external_id.removeprefix("domain:")
        binding = IdentityBinding(
            subject_did=subject_did,
            kind="domain",
            external_id=external_id,
            challenge=challenge,
            evidence={"domain": host, "well_known_url": well_known_url(host)},
            verified=False,
        )
        # Sign the pending (unverified) claim so the challenge issuer is accountable.
        binding.signature = sign_payload(
            signing_key.private_key, binding.signing_payload()
        )
        await self._binding_store.save(binding)
        doc = well_known_document(subject_did, challenge)
        return {
            "binding": binding,
            "well_known_url": well_known_url(host),
            "well_known_document": doc,
        }

    async def verify_domain_binding(
        self,
        subject_did: str,
        domain: str,
        *,
        fetcher: Optional[WellKnownFetcher] = None,
    ) -> IdentityBinding:
        """Fetch ``.well-known/ohm-did.json`` and mark the binding verified.

        On success, issues a ``domain_bound`` attestation and refreshes the
        trust-on-follow directory entry. ``fetcher`` is injectable for tests.
        """
        if not self._binding_store:
            raise RuntimeError("Binding store not available")

        external_id = domain_external_id(domain)
        binding = await self._binding_store.find_by_external_id(external_id)
        if not binding or binding.subject_did != subject_did:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No pending domain binding for this subject/domain",
            )
        if binding.verified:
            return binding
        if not binding.challenge:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Binding has no challenge; restart domain bind",
            )

        try:
            await fetch_and_validate_domain(
                domain,
                expected_did=subject_did,
                expected_challenge=binding.challenge,
                fetcher=fetcher,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        signing_key = await self._signing_key_for(subject_did)
        if not signing_key:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No signing key held for subject; cannot finalize domain bind",
            )

        now = datetime.utcnow()
        binding.verified = True
        binding.verified_at = now
        binding.challenge = None  # single-use
        binding.signature = sign_payload(
            signing_key.private_key, binding.signing_payload()
        )
        await self._binding_store.save(binding)

        # Durable reputation fact (Slice 6 substrate).
        await self.issue_attestation(
            type="domain_bound",
            subject_did=subject_did,
            issuer_did=subject_did,
            claim={
                "external_id": external_id,
                "domain": external_id.removeprefix("domain:"),
            },
        )
        await self._refresh_directory_from_bindings(subject_did)
        logger.info(f"Domain binding verified: {external_id} -> {subject_did}")
        return binding

    async def bind_oauth(
        self,
        subject_did: str,
        provider: str,
        external_subject: str,
        evidence: Optional[Dict] = None,
        verified: bool = True,
    ) -> IdentityBinding:
        """Record an OAuth/OIDC external-subject binding.

        The IdP redirect dance is out of band (frontend); this persists the
        resulting binding once claims are accepted. Requires a held subject key.
        """
        if not self._binding_store:
            raise RuntimeError("Binding store not available")
        signing_key = await self._signing_key_for(subject_did)
        if not signing_key:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No signing key held for subject; cannot bind OAuth identity",
            )

        external_id = oauth_external_id(provider, external_subject)
        existing = await self._binding_store.find_by_external_id(external_id)
        if existing and existing.verified and existing.subject_did != subject_did:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"OAuth identity already bound to {existing.subject_did}",
            )

        now = datetime.utcnow() if verified else None
        binding = IdentityBinding(
            binding_id=existing.binding_id if existing else uuid4(),
            subject_did=subject_did,
            kind="oauth",
            external_id=external_id,
            evidence={
                "provider": provider.strip().lower(),
                "external_subject": external_subject.strip(),
                **(evidence or {}),
            },
            verified=verified,
            verified_at=now,
        )
        binding.signature = sign_payload(
            signing_key.private_key, binding.signing_payload()
        )
        await self._binding_store.save(binding)

        if verified:
            await self.issue_attestation(
                type="oauth_bound",
                subject_did=subject_did,
                issuer_did=subject_did,
                claim={
                    "external_id": external_id,
                    "provider": provider.strip().lower(),
                },
            )
            await self._refresh_directory_from_bindings(subject_did)
        logger.info(f"OAuth binding recorded: {external_id} -> {subject_did}")
        return binding

    async def list_bindings(
        self, subject_did: Optional[str] = None
    ) -> List[IdentityBinding]:
        """List bindings, optionally filtered by subject."""
        if not self._binding_store:
            return []
        if subject_did:
            return await self._binding_store.list_for_subject(subject_did)
        return await self._binding_store.list_all()

    async def publish_directory_entry(
        self,
        did: str,
        display_name: str = "",
        base_url: Optional[str] = None,
        domain: Optional[str] = None,
    ) -> DirectoryEntry:
        """Publish/refresh a trust-on-follow directory entry for ``did``."""
        if not self._directory_store:
            raise RuntimeError("Directory store not available")
        verified = [
            b.external_id
            for b in await self.list_bindings(subject_did=did)
            if b.verified
        ]
        if domain is None:
            for ext in verified:
                if ext.startswith("domain:"):
                    domain = ext.removeprefix("domain:")
                    break
        identity = await self.get_identity(did)
        entry = DirectoryEntry(
            did=did,
            display_name=display_name or (identity.display_name if identity else ""),
            base_url=base_url,
            domain=domain,
            verified_bindings=verified,
            updated_at=datetime.utcnow(),
        )
        await self._directory_store.save(entry)
        return entry

    async def list_directory(self) -> List[DirectoryEntry]:
        """List the local trust-on-follow directory.

        Under ``registry_attestations=ca_pinned`` (shielded), only entries with a
        verified domain binding are returned — the peacetime directory is
        otherwise unfiltered.
        """
        if not self._directory_store:
            return []
        entries = await self._directory_store.list_all()
        if get_security_policy().registry_attestations != "ca_pinned":
            return entries
        return [
            e
            for e in entries
            if e.domain
            or any(b.startswith("domain:") for b in (e.verified_bindings or []))
        ]

    async def _refresh_directory_from_bindings(self, subject_did: str) -> None:
        """Upsert directory entry after a binding verifies."""
        if not self._directory_store:
            return
        existing = await self._directory_store.load(subject_did)
        await self.publish_directory_entry(
            did=subject_did,
            display_name=existing.display_name if existing else "",
            base_url=existing.base_url if existing else None,
            domain=existing.domain if existing else None,
        )
