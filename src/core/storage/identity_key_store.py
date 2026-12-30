"""Where a node keeps the signing keys it holds for people and organisations.

:class:`EncryptedIdentityStore` keeps them with the node's data, the private key
encrypted with the node's own secret, so they survive replacing the server. A
private key is never written there unencrypted, and is never federated.

:class:`IdentityKeyStore` keeps them as 0600 files under
``OHM_FEDERATION_DATA_DIR/identities``. It is what a node without a secret of its
own uses, and where every node kept them before 0.18.2.

:func:`open_identity_store` chooses between them.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, List, Optional

from fastapi import status

from src.config.llm_config import CredentialManager

from ..auth.refusals import Refusal, RefusalReason
from ..federation.identity import (
    NodeIdentity,
    public_key_to_did,
    secret_dir,
    write_secret_file,
)
from ..models.identity import Identity, IdentityKind, IdentityLink
from .constants import IDENTITY_BY_ACCOUNT_PREFIX, IDENTITY_KEYS_PREFIX

logger = logging.getLogger(__name__)

_READS_AT_ONCE = 16


class IdentityKeyUnreadable(Refusal):
    """The node holds this key but cannot use it. A 503 wherever nobody catches it.

    Distinct from not holding it, which is ``None``. A caller must never answer
    this by making a new identity: putting the secret back restores the old one.
    """

    def __init__(self, detail: str) -> None:
        super().__init__(
            status.HTTP_503_SERVICE_UNAVAILABLE, RefusalReason.SERVER_FAULT, detail
        )


def primary_identity(identities: Iterable[Identity]) -> Optional[Identity]:
    """The one an account acts as: its first person identity, as last rotated."""
    held = list(identities)
    superseded = {link.from_did for i in held for link in i.links_in}
    return min(
        (i for i in held if i.did not in superseded),
        key=lambda i: (i.kind is not IdentityKind.PERSON, i.created_at, i.did),
        default=None,
    )


def _public_record(identity: Identity) -> dict:
    return {
        "did": identity.did,
        "display_name": identity.display_name,
        "kind": identity.kind.value,
        "created_at": identity.created_at.isoformat(),
        "account_id": identity.account_id,
        "custodial": identity.custodial,
        "links_in": [
            {**link.signing_payload(), "signature": link.signature}
            for link in identity.links_in
        ],
    }


def _deserialize(data: dict) -> Identity:
    return Identity(
        did=data["did"],
        kind=IdentityKind(data.get("kind", "person")),
        display_name=str(data.get("display_name", "")),
        created_at=(
            datetime.fromisoformat(data["created_at"])
            if data.get("created_at")
            else datetime.utcnow()
        ),
        account_id=data.get("account_id"),
        custodial=bool(data.get("custodial", False)),
        links_in=[
            IdentityLink(
                from_did=link["from_did"],
                to_did=link["to_did"],
                reason=link["reason"],
                signed_by=link["signed_by"],
                signature=link["signature"],
                created_at=datetime.fromisoformat(link["created_at"]),
            )
            for link in data.get("links_in", [])
        ],
    )


class IdentityKeyStore:
    """Identities as files on this server's disk, readable only by the node."""

    def __init__(self, data_dir: Path) -> None:
        self._dir = Path(data_dir).expanduser() / "identities"

    def _path(self, did: str) -> Path:
        # did:key:z... contains no path separators, but slashes are impossible in
        # base58 anyway; guard defensively.
        safe = did.replace("/", "_")
        return self._dir / f"{safe}.json"

    def _read(self, did: str) -> Optional[dict]:
        path = self._path(did)
        return json.loads(path.read_text("utf-8")) if path.is_file() else None

    def require_writable(self) -> None:
        """A disk store needs no secret."""

    async def save(self, signing_key: NodeIdentity, identity: Identity) -> None:
        """Persist a keypair + its public identity record."""
        secret_dir(self._dir)
        data = {**signing_key.to_identity_file(), **_public_record(identity)}
        write_secret_file(self._path(identity.did), json.dumps(data, indent=2))

    async def load_signing_key(self, did: str) -> Optional[NodeIdentity]:
        """Load the Ed25519 keypair for ``did`` (for signing), or None."""
        data = self._read(did)
        return NodeIdentity.from_identity_file(data) if data else None

    async def load_identity(self, did: str) -> Optional[Identity]:
        """Load the public :class:`Identity` record for ``did``, or None."""
        data = self._read(did)
        return _deserialize(data) if data else None

    async def list_identities(self) -> List[Identity]:
        """List all public identity records held by this node."""
        out: List[Identity] = []
        for path in sorted(self._dir.glob("*.json")):
            try:
                out.append(_deserialize(json.loads(path.read_text("utf-8"))))
            except (ValueError, KeyError) as exc:
                logger.error("Unreadable identity file %s: %r", path, exc)
        return out

    async def find_primary_did(self, account_id: str) -> Optional[str]:
        """Return the DID ``account_id`` acts as."""
        found = primary_identity(
            i for i in await self.list_identities() if i.account_id == account_id
        )
        return found.did if found else None

    async def discard(self, account_id: str) -> None:
        """Delete what an unfinished sign-up saved for ``account_id``."""
        for identity in await self.list_identities():
            if identity.account_id == account_id:
                self._path(identity.did).unlink()


class EncryptedIdentityStore:
    """Identities in the node's data store, private keys encrypted.

    ``cipher`` is None on a node that has lost the secret its keys were saved
    under. It can still tell who everyone is, but not sign or save.
    """

    def __init__(self, storage_service: Any, cipher: Optional[CredentialManager]):
        self.storage_service = storage_service
        self._cipher = cipher

    @staticmethod
    def _key(did: str) -> str:
        return f"{IDENTITY_KEYS_PREFIX}/{did.replace('/', '_')}.json"

    @staticmethod
    def _account_key(account_id: str) -> str:
        return f"{IDENTITY_BY_ACCOUNT_PREFIX}/{account_id}.json"

    async def _get(self, key: str) -> Optional[dict]:
        """The object, or None when there is none. Any other failure raises."""
        try:
            return json.loads(await self.storage_service.manager.get_object(key))
        except FileNotFoundError:
            return None

    async def _put(self, key: str, value: dict) -> None:
        await self.storage_service.manager.put_object(
            key=key,
            data=json.dumps(value).encode("utf-8"),
            content_type="application/json",
        )

    def require_writable(self) -> CredentialManager:
        """The cipher, or :class:`IdentityKeyUnreadable` when there is none."""
        if self._cipher is None:
            raise IdentityKeyUnreadable(
                "This node's identity keys are encrypted, and it has no usable "
                "encryption secret. Put back the OHM_ENCRYPTION_* values they were "
                "saved under."
            )
        return self._cipher

    async def save(self, signing_key: NodeIdentity, identity: Identity) -> None:
        """Persist an identity, and point its account at the right one."""
        secret = signing_key.to_identity_file()
        await self._put(
            self._key(identity.did),
            {
                **_public_record(identity),
                "public_key_hex": secret["public_key_hex"],
                "private_key_encrypted": self.require_writable().encrypt_credential(
                    secret["private_key_hex"]
                ),
            },
        )
        if not identity.account_id:
            return
        current_did = await self.find_primary_did(identity.account_id)
        current = await self.load_identity(current_did) if current_did else None
        primary = primary_identity([identity, current] if current else [identity])
        if (
            current
            and primary is current
            and identity.did not in {link.from_did for link in current.links_in}
            and await self._unreadable(current.did)
        ):
            # A key nobody can use any more gives way to one an admin has made.
            primary = identity
        if primary and primary.did != current_did:
            await self._put(
                self._account_key(identity.account_id), {"did": primary.did}
            )

    async def load_signing_key(self, did: str) -> Optional[NodeIdentity]:
        """Load the Ed25519 keypair for ``did``, or None when not held."""
        data = await self._get(self._key(did))
        if data is None:
            return None
        cipher = self.require_writable()
        try:
            key = NodeIdentity.from_identity_file(
                {
                    "display_name": data["display_name"],
                    "private_key_hex": cipher.decrypt_credential(
                        data["private_key_encrypted"]
                    ),
                }
            )
        except Exception as exc:  # noqa: BLE001 (cryptography raises several)
            raise IdentityKeyUnreadable(
                f"The key for {did} cannot be decrypted. Put back the "
                "OHM_ENCRYPTION_* values it was saved under."
            ) from exc
        # Without this, whoever can write to the store could swap in the key of
        # another identity.
        if public_key_to_did(key.public_key) != did:
            raise IdentityKeyUnreadable(f"The stored key for {did} is not its own")
        return key

    async def load_identity(self, did: str) -> Optional[Identity]:
        """Load the public :class:`Identity` record for ``did``, or None."""
        data = await self._get(self._key(did))
        return _deserialize(data) if data else None

    async def _dids(self) -> List[str]:
        prefix = f"{IDENTITY_KEYS_PREFIX}/"
        return [
            obj["key"][len(prefix) : -len(".json")]
            async for obj in self.storage_service.manager.list_objects(prefix=prefix)
        ]

    async def list_identities(self) -> List[Identity]:
        """List all public identity records held by this node."""
        found = await _gather(self.load_identity, await self._dids())
        return [identity for identity in found if identity]

    async def find_primary_did(self, account_id: str) -> Optional[str]:
        """Return the DID ``account_id`` acts as."""
        found = await self._get(self._account_key(account_id))
        return found["did"] if found else None

    async def discard(self, account_id: str) -> None:
        """Delete what an unfinished sign-up saved for ``account_id``."""
        manager = self.storage_service.manager
        await manager.delete_object(self._account_key(account_id))
        for identity in await self.list_identities():
            if identity.account_id == account_id:
                await manager.delete_object(self._key(identity.did))

    async def _unreadable(self, did: str) -> bool:
        try:
            await self.load_signing_key(did)
        except IdentityKeyUnreadable:
            return True
        return False

    async def count_unreadable(self) -> int:
        """How many held keys cannot be decrypted."""
        return sum(await _gather(self._unreadable, await self._dids()))

    async def adopt(self, disk: IdentityKeyStore) -> int:
        """Copy identities an older version kept on disk. Returns how many.

        Each copy is read back before it counts. The files stay where they are,
        so going back to the older version still works.
        """
        adopted = 0
        for identity in await disk.list_identities():
            # A copy that can no longer be decrypted is replaced from the file.
            held = await self.load_identity(identity.did)
            if held and not await self._unreadable(identity.did):
                continue
            await self.save(await disk.load_signing_key(identity.did), identity)
            await self.load_signing_key(identity.did)
            adopted += 1
        return adopted


async def _gather(read: Any, dids: List[str]) -> list:
    limit = asyncio.Semaphore(_READS_AT_ONCE)

    async def one(did: str) -> Any:
        async with limit:
            return await read(did)

    return await asyncio.gather(*(one(did) for did in dids))


async def open_identity_store(
    storage_service: Any, data_dir: Path
) -> EncryptedIdentityStore | IdentityKeyStore:
    """The store this node should use.

    With a secret of its own, always the encrypted one. Without, the disk, unless
    encrypted keys already exist: then the secret has gone missing, and falling
    back would make every member look as if they had no identity.
    """
    try:
        cipher = CredentialManager()
        if not cipher.uses_default_encryption:
            return EncryptedIdentityStore(storage_service, cipher)
    except ValueError as exc:
        logger.error("No usable encryption secret for identity keys: %s", exc)

    encrypted = EncryptedIdentityStore(storage_service, None)
    try:
        if not await encrypted._dids():
            return IdentityKeyStore(data_dir)
    except Exception as exc:  # noqa: BLE001 (cannot tell, so do not fall back)
        logger.error("Cannot tell whether identity keys are encrypted: %s", exc)
    return encrypted
