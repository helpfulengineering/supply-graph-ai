import hashlib
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional
from uuid import uuid4

import aiofiles

from ...utils.safe_paths import UnsafePathError
from ..base import StorageConfig, StorageMetadata, StorageProvider
from ..node_local import NodeLocalKeyError, node_local_paths

logger = logging.getLogger(__name__)

# A file being written. One that stays behind belongs to a killed process.
_PARTIAL_PREFIX = ".ohm-partial-"


class LocalStorageProvider(StorageProvider):
    """Local filesystem-based storage provider

    Supports multiple path formats:
    - Relative paths: ./storage, storage, data
    - Absolute paths: /var/lib/ohm, C:\\ohm\\storage
    - Home directory: ~/ohm-data, ~/Documents/ohm
    - Environment variables: $HOME/ohm, ${HOME}/.ohm

    Path expansion and validation happens during initialization.
    """

    def __init__(self, config: StorageConfig):
        self.config = config
        # Expand path (handles ~, environment variables)
        self.base_path = self._expand_path(config.bucket_name)
        self._connected = False
        self._node_local: Optional[List[str]] = None

    def _expand_path(self, path_str: str) -> Path:
        """Expand path to handle ~, environment variables, and make absolute

        Args:
            path_str: Path string (may contain ~ or environment variables)

        Returns:
            Expanded Path object
        """
        # First expand environment variables
        expanded = os.path.expandvars(path_str)
        # Then expand user home directory
        expanded = os.path.expanduser(expanded)
        # Convert to Path object
        path = Path(expanded)
        return path

    async def connect(self) -> None:
        """Create base directory if it doesn't exist with validation"""
        if not self._connected:
            try:
                # Validate path before creating
                validation_result = self._validate_path()
                if not validation_result["is_valid"]:
                    raise RuntimeError(
                        f"Cannot use storage path: {validation_result['error']}\n"
                        f"Suggestion: {validation_result['suggestion']}"
                    )

                # Create directory structure
                os.makedirs(self.base_path, exist_ok=True)
                self._connected = True
            except PermissionError as e:
                raise RuntimeError(
                    f"Permission denied: Cannot create or access storage directory at {self.base_path}\n"
                    f"Suggestion: Choose a directory where you have write permissions, "
                    f"or run: chmod 755 {self.base_path.parent}"
                ) from e
            except OSError as e:
                raise RuntimeError(
                    f"Failed to create storage directory at {self.base_path}: {e}\n"
                    f"Suggestion: Check that the parent directory exists and is writable"
                ) from e

    def _validate_path(self) -> Dict[str, Any]:
        """Validate that the storage path can be used

        Returns:
            Dict with: is_valid (bool), error (str), suggestion (str)
        """
        # Check if path exists
        if self.base_path.exists():
            # Check if it's a directory
            if not self.base_path.is_dir():
                return {
                    "is_valid": False,
                    "error": f"Path exists but is not a directory: {self.base_path}",
                    "suggestion": "Choose a different path or remove the existing file",
                }

            # Check if it's writable
            if not os.access(self.base_path, os.W_OK):
                return {
                    "is_valid": False,
                    "error": f"Directory exists but is not writable: {self.base_path}",
                    "suggestion": f"Run: chmod 755 {self.base_path}",
                }
        else:
            # Check if parent directory exists and is writable
            parent = self.base_path.parent
            if not parent.exists():
                return {
                    "is_valid": False,
                    "error": f"Parent directory does not exist: {parent}",
                    "suggestion": f"Create the parent directory first: mkdir -p {parent}",
                }

            if not os.access(parent, os.W_OK):
                return {
                    "is_valid": False,
                    "error": f"Cannot create directory in {parent} (no write permission)",
                    "suggestion": f"Run: chmod 755 {parent} or choose a different location",
                }

        return {"is_valid": True, "error": None, "suggestion": None}

    async def disconnect(self) -> None:
        """No cleanup needed for local storage"""
        self._connected = False

    async def ensure_connected(self) -> None:
        """Ensure connection to local storage"""
        if not self._connected:
            await self.connect()

    def _node_local_inside(self) -> List[str]:
        """Casefolded paths of this node's own state that lie inside this store.

        Only state strictly *inside* the object root needs protecting: the
        installer keeps it outside (objects/ beside federation/), and there is
        nothing to reach. Computed once, because `list_objects` asks per file.
        Casefolded because the filesystems people run this on (macOS, Windows)
        are case-insensitive, so `Federation/` is `federation/`.
        """
        if self._node_local is None:
            root = os.path.abspath(self.base_path)
            inside = []
            for path in node_local_paths():
                resolved = os.path.abspath(path)
                if resolved != root and resolved.startswith(root + os.sep):
                    inside.append(resolved.casefold())
            self._node_local = inside
        return self._node_local

    def _is_node_local(self, path: str) -> bool:
        folded = os.path.abspath(path).casefold()
        return any(
            folded == local or folded.startswith(local + os.sep)
            for local in self._node_local_inside()
        )

    def _get_object_path(self, key: str) -> Path:
        """Get the filesystem path for an object, or refuse the key.

        This used to be `base_path / key`, which reaches anywhere the key says:
        `../x` leaves the store, and an absolute key *replaces* the base
        (`Path("/store") / "/etc/x"` is `/etc/x`). It also could not tell an
        object from the node's own identity keys, which Compose keeps inside the
        object root. Both are refused here, once, for every operation.
        """
        root = os.path.abspath(self.base_path)
        candidate = os.path.abspath(os.path.join(root, key))
        if candidate != root and not candidate.startswith(root + os.sep):
            raise UnsafePathError(f"Object key {key!r} escapes the object store")
        if self._is_node_local(candidate):
            raise NodeLocalKeyError(
                f"Object key {key!r} names this node's own state (identity keys or "
                "saved storage configuration), which is never an object"
            )
        return Path(candidate)

    def _get_metadata_path(self, key: str) -> Path:
        """Get filesystem path for object metadata"""
        self._get_object_path(key)  # refuse the key before naming its sidecar
        return self.base_path / f"{key}.meta"

    @staticmethod
    async def _write_whole(path: Path, data: bytes) -> None:
        """Write a file so that a reader sees the old content or the new.

        Opening it for writing would empty it first, and a parallel request
        would read nothing. The file for an API key is rewritten on every
        request, so that happened often.
        """
        partial = path.with_name(f"{_PARTIAL_PREFIX}{uuid4().hex}")
        try:
            async with aiofiles.open(partial, "wb") as f:
                await f.write(data)
            os.replace(partial, path)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

    async def _save_metadata(self, key: str, metadata: StorageMetadata) -> None:
        """Save object metadata to filesystem"""
        metadata_path = self._get_metadata_path(key)
        metadata_dict = {
            "content_type": metadata.content_type,
            "size": metadata.size,
            "created_at": metadata.created_at.isoformat(),
            "modified_at": metadata.modified_at.isoformat(),
            "etag": metadata.etag,
            "version_id": metadata.version_id,
            "metadata": metadata.metadata,
        }
        await self._write_whole(metadata_path, json.dumps(metadata_dict).encode())

    async def _load_metadata(self, key: str) -> Optional[StorageMetadata]:
        """Load object metadata from filesystem"""
        metadata_path = self._get_metadata_path(key)
        if not os.path.exists(metadata_path):
            return None

        async with aiofiles.open(metadata_path, "r") as f:
            metadata_dict = json.loads(await f.read())

        return StorageMetadata(
            content_type=metadata_dict["content_type"],
            size=metadata_dict["size"],
            created_at=datetime.fromisoformat(metadata_dict["created_at"]),
            modified_at=datetime.fromisoformat(metadata_dict["modified_at"]),
            etag=metadata_dict["etag"],
            version_id=metadata_dict.get("version_id"),
            metadata=metadata_dict.get("metadata"),
        )

    async def put_object(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        metadata: Optional[Dict[str, str]] = None,
    ) -> StorageMetadata:
        """Store an object in the filesystem"""
        await self.ensure_connected()

        # Create directory structure if needed
        object_path = self._get_object_path(key)
        os.makedirs(object_path.parent, exist_ok=True)

        # Write object data
        await self._write_whole(object_path, data)

        # Generate metadata
        etag = hashlib.md5(data, usedforsecurity=False).hexdigest()
        now = datetime.now()
        storage_metadata = StorageMetadata(
            content_type=content_type,
            size=len(data),
            created_at=now,
            modified_at=now,
            etag=etag,
            metadata=metadata,
        )

        # Save metadata
        await self._save_metadata(key, storage_metadata)

        return storage_metadata

    async def get_object(self, key: str, version_id: Optional[str] = None) -> bytes:
        """Retrieve an object from the filesystem"""
        await self.ensure_connected()

        object_path = self._get_object_path(key)
        if not os.path.exists(object_path):
            raise FileNotFoundError(f"Object not found: {key}")

        async with aiofiles.open(object_path, "rb") as f:
            return await f.read()

    async def delete_object(self, key: str, version_id: Optional[str] = None) -> bool:
        """Delete an object from the filesystem"""
        await self.ensure_connected()

        # Outside the try: a refused key must raise, not be reported as "False".
        object_path = self._get_object_path(key)
        metadata_path = self._get_metadata_path(key)

        try:
            if os.path.exists(object_path):
                os.remove(object_path)
            if os.path.exists(metadata_path):
                os.remove(metadata_path)
            return True
        except Exception as e:
            logger.error(f"Failed to delete object {key}: {e}")
            return False

    async def list_objects(
        self,
        prefix: Optional[str] = None,
        delimiter: Optional[str] = None,
        max_keys: Optional[int] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """List objects in the filesystem.

        All files that match the prefix are yielded, regardless of whether a
        ``.meta`` sidecar file exists.  When metadata is missing the entry is
        populated from filesystem ``stat`` values so that files written outside
        of ``put_object`` (e.g. manually copied, or written by an older version
        of the service) are still discoverable.
        """
        await self.ensure_connected()

        # Normalise prefix separator to forward slash so that prefix strings
        # like "okw/" match correctly on all platforms.
        normalised_prefix = prefix.replace(os.sep, "/") if prefix else None

        count = 0
        for root, dirs, files in os.walk(self.base_path):
            # The node's own state is not content: not listed, and not descended
            # into, so a full walk (migrate, backup, wipe) never sees it.
            dirs[:] = [
                d for d in dirs if not self._is_node_local(os.path.join(root, d))
            ]
            for file in files:
                if file.endswith(".meta") or file.startswith(_PARTIAL_PREFIX):
                    continue

                abs_path = os.path.join(root, file)
                if self._is_node_local(abs_path):
                    continue
                rel_path = os.path.relpath(abs_path, self.base_path)
                # Always use forward slashes for storage keys so that callers
                # on Windows and Unix see consistent key strings.
                key = rel_path.replace(os.sep, "/")

                if normalised_prefix and not key.startswith(normalised_prefix):
                    continue

                # Prefer persisted metadata; fall back to filesystem stats so
                # that files without a sidecar are never silently skipped.
                metadata = await self._load_metadata(rel_path)
                if metadata:
                    yield {
                        "key": key,
                        "size": metadata.size,
                        "last_modified": metadata.modified_at,
                        "etag": metadata.etag,
                        "metadata": metadata.metadata,
                    }
                else:
                    try:
                        stat = os.stat(abs_path)
                        yield {
                            "key": key,
                            "size": stat.st_size,
                            "last_modified": datetime.fromtimestamp(stat.st_mtime),
                            "etag": None,
                            "metadata": {},
                        }
                    except OSError:
                        continue

                count += 1
                if max_keys and count >= max_keys:
                    return

    async def get_object_metadata(
        self, key: str, version_id: Optional[str] = None
    ) -> StorageMetadata:
        """Get metadata for an object"""
        await self.ensure_connected()

        metadata = await self._load_metadata(key)
        if not metadata:
            raise FileNotFoundError(f"Object not found: {key}")

        return metadata

    async def copy_object(
        self,
        source_key: str,
        destination_key: str,
        source_version_id: Optional[str] = None,
    ) -> StorageMetadata:
        """Copy an object to a new location"""
        await self.ensure_connected()

        # Read source object
        data = await self.get_object(source_key, source_version_id)
        metadata = await self.get_object_metadata(source_key, source_version_id)

        # Write to destination
        return await self.put_object(
            destination_key, data, metadata.content_type, metadata.metadata
        )

    async def create_bucket(self, bucket_name: str) -> bool:
        """Create a new bucket (directory)"""
        try:
            os.makedirs(self.base_path / bucket_name, exist_ok=True)
            return True
        except Exception:
            return False

    async def delete_bucket(self, bucket_name: str) -> bool:
        """Delete a bucket (directory)"""
        try:
            os.rmdir(self.base_path / bucket_name)
            return True
        except Exception:
            return False

    async def list_buckets(self) -> List[str]:
        """List all buckets (directories)"""
        await self.ensure_connected()

        buckets = []
        for root, dirs, _ in os.walk(self.base_path):
            dirs[:] = [
                d for d in dirs if not self._is_node_local(os.path.join(root, d))
            ]
            for dir_name in dirs:
                rel_path = os.path.relpath(os.path.join(root, dir_name), self.base_path)
                buckets.append(rel_path)
        return buckets

    async def get_bucket_metadata(self, bucket_name: str) -> Dict[str, Any]:
        """Get metadata for a bucket"""
        await self.ensure_connected()

        bucket_path = self.base_path / bucket_name
        if not os.path.exists(bucket_path):
            raise FileNotFoundError(f"Bucket not found: {bucket_name}")

        # Get basic bucket info
        stats = os.stat(bucket_path)
        return {
            "name": bucket_name,
            "created_at": datetime.fromtimestamp(stats.st_ctime),
            "modified_at": datetime.fromtimestamp(stats.st_mtime),
        }

    async def set_bucket_policy(self, bucket_name: str, policy: Dict[str, Any]) -> bool:
        """Set bucket policy (not implemented for local storage)"""
        return True

    async def get_bucket_policy(self, bucket_name: str) -> Dict[str, Any]:
        """Get bucket policy (not implemented for local storage)"""
        return {}
