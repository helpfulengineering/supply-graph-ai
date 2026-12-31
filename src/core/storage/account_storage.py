"""Account storage layer.

Persists :class:`Account` objects as one JSON object per account under a shared
prefix, mirroring :class:`AuthStorage`.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional
from uuid import UUID

from ..models.account import Account
from ..services.storage_service import StorageService
from .constants import (
    AUTH_ACCOUNTS_PREFIX,
    AUTH_RECOVERY_INDEX_PREFIX,
    AUTH_USERNAME_INDEX_PREFIX,
    STORAGE_OBJECT_TYPE_ACCOUNT,
)

logger = logging.getLogger(__name__)

# One lock per username, in this process. The object store has no
# create-if-absent, so two requests here cannot both claim the same name.
# Two replicas still can (#414).
_username_locks: Dict[str, asyncio.Lock] = {}
_username_locks_guard = asyncio.Lock()


class UsernameTaken(Exception):
    """The username already points at a different account."""


async def _username_lock(username: str) -> asyncio.Lock:
    async with _username_locks_guard:
        lock = _username_locks.get(username)
        if lock is None:
            lock = asyncio.Lock()
            _username_locks[username] = lock
        return lock


class AccountStorage:
    """Storage layer for account persistence."""

    def __init__(self, storage_service: StorageService):
        self.storage_service = storage_service
        self._storage_prefix = AUTH_ACCOUNTS_PREFIX

    @staticmethod
    def _recovery_index_key(digest: str) -> str:
        """Storage key for a recovery-digest pointer. The digest is hex."""
        return f"{AUTH_RECOVERY_INDEX_PREFIX}/{digest}.json"

    async def bind_recovery_digest(self, account: Account, digest: str) -> None:
        """Point ``digest`` at ``account`` and drop the pointer it replaces.

        The old pointer goes first: a crash between the two leaves a code that
        resolves to nothing, which fails closed. Doing it the other way round
        would leave a superseded code still resolving, which does not.
        """
        previous = account.recovery_digest
        if previous and previous != digest:
            try:
                await self.storage_service.manager.delete_object(
                    self._recovery_index_key(previous)
                )
            except Exception as exc:  # pragma: no cover - backend-specific
                logger.warning(f"Could not remove superseded recovery pointer: {exc}")
        account.recovery_digest = digest
        await self.save_account(account)
        await self.storage_service.manager.put_object(
            key=self._recovery_index_key(digest),
            data=json.dumps({"account_id": str(account.id)}).encode("utf-8"),
            content_type="application/json",
            metadata={"type": STORAGE_OBJECT_TYPE_ACCOUNT, "id": str(account.id)},
        )

    async def find_by_recovery_digest(self, digest: str) -> Optional[Account]:
        """Resolve a recovery digest to its account in constant work, or None.

        One point read then one load, rather than scanning every account — the
        same shape as API key lookup (#409), and for the same reason: an
        unknown code must not cost work proportional to the user count.
        """
        account_id = await self._pointer(self._recovery_index_key(digest))
        return await self.load_account(account_id) if account_id else None

    async def _pointer(self, key: str) -> Optional[UUID]:
        """The account an index entry names, or None when there is no entry.

        Any other failure raises. Answering None would tell someone that their
        password or code is wrong when it is the storage that is down.
        """
        try:
            data = await self.storage_service.manager.get_object(key)
        except FileNotFoundError:
            return None
        return UUID(json.loads(data.decode("utf-8"))["account_id"])

    @staticmethod
    def _username_index_key(username: str) -> str:
        return f"{AUTH_USERNAME_INDEX_PREFIX}/{username}.json"

    async def find_by_username(self, username: str) -> Optional[Account]:
        """Resolve a username to its account, or None."""
        account_id = await self._pointer(self._username_index_key(username))
        return await self.load_account(account_id) if account_id else None

    async def claim_username(
        self, account: Account, username: str, *, new_account: bool = True
    ) -> None:
        """Point ``username`` at ``account``.

        Read, write, read back. Nothing is saved when the name is taken. A lost
        race leaves the other account's pointer in place, removes ``account``
        and raises :class:`UsernameTaken`. An account that was there before is put
        back as it was instead.
        """
        async with await _username_lock(username):
            existing = await self.find_by_username(username)
            if existing is not None and existing.id != account.id:
                raise UsernameTaken(username)
            before = None if new_account else await self.load_account(account.id)
            account.username = username
            try:
                await self.save_account(account)
                await self.storage_service.manager.put_object(
                    key=self._username_index_key(username),
                    data=json.dumps({"account_id": str(account.id)}).encode("utf-8"),
                    content_type="application/json",
                    metadata={
                        "type": STORAGE_OBJECT_TYPE_ACCOUNT,
                        "id": str(account.id),
                    },
                )
                again = await self.find_by_username(username)
                if again is None or again.id != account.id:
                    raise UsernameTaken(username)
            except Exception:
                if before is None:
                    await self.discard(account)
                else:
                    await self.save_account(before)
                    await self._release_username(account)
                raise

    async def _release_username(self, account: Account) -> None:
        """Free the account's name, unless someone else has won it."""
        if account.username:
            index_key = self._username_index_key(account.username)
            if await self._pointer(index_key) == account.id:
                await self.storage_service.manager.delete_object(index_key)

    async def discard(self, account: Account) -> None:
        """Delete an unfinished sign-up's account and what points at it."""
        manager = self.storage_service.manager
        # First: a name that points at no account is free again.
        await manager.delete_object(self._get_storage_key(account.id))
        await self._release_username(account)
        if account.recovery_digest:
            await manager.delete_object(
                self._recovery_index_key(account.recovery_digest)
            )

    async def is_disabled(self, account_id: UUID) -> bool:
        """Whether the account is disabled. Raises if that cannot be read."""
        try:
            data = await self.storage_service.manager.get_object(
                self._get_storage_key(account_id)
            )
        except FileNotFoundError:
            return False
        return self._deserialize(json.loads(data.decode("utf-8"))).disabled

    async def save_account(self, account: Account) -> None:
        """Persist an account (create or update).

        A disabled account stays disabled, even if ``account`` was read before
        it was: sign-in and recovery change an account and save all of it.
        """
        if not account.disabled:
            account.disabled = await self.is_disabled(account.id)
        account_data = account.model_dump(mode="json")
        # ``password_hash`` is excluded from serialisation so an API response
        # cannot include it. Storage is the one place it has to be written.
        account_data["password_hash"] = account.password_hash
        account_data["id"] = str(account.id)
        account_data["created_at"] = account.created_at.isoformat()

        data = json.dumps(account_data).encode("utf-8")
        await self.storage_service.manager.put_object(
            key=self._get_storage_key(account.id),
            data=data,
            content_type="application/json",
            metadata={
                "type": STORAGE_OBJECT_TYPE_ACCOUNT,
                "id": str(account.id),
                "kind": account.kind.value,
            },
        )

    async def load_account(self, account_id: UUID) -> Optional[Account]:
        """Load a single account, or ``None`` when there is none."""
        try:
            data = await self.storage_service.manager.get_object(
                self._get_storage_key(account_id)
            )
        except FileNotFoundError:
            return None
        return self._deserialize(json.loads(data.decode("utf-8")))

    async def list_accounts(self) -> List[Account]:
        """List all accounts."""
        accounts: List[Account] = []
        prefix = f"{self._storage_prefix}/"
        try:
            async for obj in self.storage_service.manager.list_objects(prefix=prefix):
                data = obj.get("data") or await self.storage_service.manager.get_object(
                    obj["key"]
                )
                try:
                    accounts.append(self._deserialize(json.loads(data.decode("utf-8"))))
                except Exception as e:
                    logger.warning(
                        f"Failed to parse account from {obj.get('key', 'unknown')}: {e}"
                    )
        except Exception as e:
            logger.error(f"Failed to list accounts: {e}")
            raise
        return accounts

    @staticmethod
    def _deserialize(account_data: dict) -> Account:
        account_data["id"] = UUID(account_data["id"])
        if account_data.get("created_at"):
            account_data["created_at"] = datetime.fromisoformat(
                account_data["created_at"]
            )
        return Account(**account_data)

    def _get_storage_key(self, account_id: UUID) -> str:
        return f"{self._storage_prefix}/{account_id}.json"
