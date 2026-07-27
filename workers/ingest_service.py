"""Deterministic asset ingest orchestrator service."""

import uuid
from pathlib import Path

from domain import VideoAsset
from workers.exceptions import WorkerError
from workers.ffprobe_inspector import FFprobeInspector
from workers.hash_service import HashService
from workers.normalization_worker import NormalizationWorker
from workers.proxy_worker import ProxyWorker


class AssetIngestService:
    """Orchestrates asset ingestion: hashing, immutable storage, inspection, and proxying.

    Enforces ADR 0002 & ADR 0005: Originals are immutable and never modified or overwritten.
    All workers invoked are idempotent.
    """

    @classmethod
    def ingest_asset(
        cls,
        original_path: Path,
        project_id: str,
        storage_root: Path,
        generate_proxy: bool = True,
        normalize_original: bool = False,
    ) -> VideoAsset:
        """Ingest a media asset, store immutably, inspect metadata, and generate editing proxy."""
        if not original_path.exists() or not original_path.is_file():
            raise WorkerError(f"Original file not found or not a regular file: {original_path}")

        # 1. Compute SHA-256 hash
        sha256_hash = HashService.compute_sha256(original_path)

        # 2. Store immutable copy in storage_root / "originals"
        originals_dir = storage_root / "originals"
        immutable_path = HashService.store_immutable_copy(
            original_path, originals_dir, sha256_hash=sha256_hash
        )

        # 3. Inspect technical metadata using deterministic ffprobe
        tech_meta = FFprobeInspector.inspect(immutable_path)

        # 4. Optional normalization
        source_for_proxy = immutable_path
        if normalize_original:
            normalized_dir = storage_root / "normalized"
            normalized_path = normalized_dir / f"{sha256_hash}.mp4"
            source_for_proxy = NormalizationWorker.normalize(immutable_path, normalized_path)

        # 5. Generate editable proxy
        proxy_uri = None
        if generate_proxy:
            proxies_dir = storage_root / "proxies"
            proxy_path = proxies_dir / f"{sha256_hash}_proxy.mp4"
            proxy_result = ProxyWorker.generate_proxy(source_for_proxy, proxy_path)
            proxy_uri = f"file://{proxy_result.resolve().as_posix()}"

        # 6. Generate deterministic UUID based on project and hash
        asset_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"asset:{project_id}:{sha256_hash}"))
        storage_uri = f"file://{immutable_path.resolve().as_posix()}"

        return VideoAsset(
            asset_id=asset_id,
            project_id=project_id,
            original_filename=original_path.name,
            sha256_hash=sha256_hash,
            storage_uri=storage_uri,
            proxy_uri=proxy_uri,
            technical_metadata=tech_meta,
        )
