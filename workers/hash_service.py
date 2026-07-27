"""Hash service for calculating SHA-256 digests and managing immutable media storage."""

import hashlib
import os
import shutil
import stat
from pathlib import Path

from workers.exceptions import AssetExistsError, HashMismatchError, WorkerError


class HashService:
    """Service for computing SHA-256 hashes and storing immutable original assets.

    Enforces ADR 0002 / ADR 0005: Originals are read-only, identified by content hash,
    and never overwritten.
    """

    @staticmethod
    def compute_sha256(path: Path, chunk_size: int = 8192) -> str:
        """Compute the SHA-256 hash of a file in streaming chunks."""
        if not path.exists():
            raise WorkerError(f"File not found: {path}")
        if not path.is_file():
            raise WorkerError(f"Path is not a regular file: {path}")

        hasher = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                while chunk := f.read(chunk_size):
                    hasher.update(chunk)
        except OSError as e:
            raise WorkerError(f"Error reading file {path}: {e}") from e

        return hasher.hexdigest().lower()

    @classmethod
    def verify_hash(cls, path: Path, expected_hash: str, raise_on_mismatch: bool = True) -> bool:
        """Verify that a file's SHA-256 hash matches expected_hash."""
        actual_hash = cls.compute_sha256(path)
        expected_clean = expected_hash.strip().lower()
        if actual_hash != expected_clean:
            if raise_on_mismatch:
                raise HashMismatchError(
                    f"Hash mismatch for {path}: expected {expected_clean}, got {actual_hash}"
                )
            return False
        return True

    @classmethod
    def store_immutable_copy(
        cls, source_path: Path, dest_dir: Path, sha256_hash: str | None = None
    ) -> Path:
        """Copy source file to an immutable storage location named by its SHA-256 hash.

        If the file already exists in dest_dir with the identical hash, this operation
        is idempotent and returns the existing path without copying.
        """
        if not source_path.exists() or not source_path.is_file():
            raise WorkerError(f"Source file does not exist or is not a file: {source_path}")

        if sha256_hash is None:
            sha256_hash = cls.compute_sha256(source_path)
        else:
            sha256_hash = sha256_hash.strip().lower()
            cls.verify_hash(source_path, sha256_hash, raise_on_mismatch=True)

        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_filename = f"{sha256_hash}{source_path.suffix.lower()}"
        dest_path = dest_dir / dest_filename

        if dest_path.exists():
            # Check if existing file matches hash (idempotency check)
            try:
                if cls.verify_hash(dest_path, sha256_hash, raise_on_mismatch=False):
                    return dest_path
            except Exception:
                pass
            raise AssetExistsError(
                f"Destination asset already exists but differs in content or access: {dest_path}"
            )

        try:
            shutil.copyfile(source_path, dest_path)
            # Make read-only where OS supports it to protect original asset
            try:
                mode = os.stat(dest_path).st_mode
                os.chmod(dest_path, mode & ~stat.S_IWRITE & ~stat.S_IWGRP & ~stat.S_IWOTH)
            except OSError:
                pass  # On some filesystems/OS, chmod may not be supported or necessary
        except OSError as e:
            raise WorkerError(f"Failed to copy asset to {dest_path}: {e}") from e

        return dest_path
