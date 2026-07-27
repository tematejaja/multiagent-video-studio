"""Prepare approved host jobs for execution by a containerized production worker."""

import json
from pathlib import Path, PurePosixPath

from domain.production import ProductionJob
from workers.hash_service import HashService


def prepare_container_job(
    job: ProductionJob,
    storage_root: Path,
    container_storage_root: str,
) -> str:
    """Copy host originals into shared storage and return a container-readable job JSON."""
    container_root = PurePosixPath(container_storage_root)
    if not container_root.is_absolute():
        raise ValueError("container_storage_root must be an absolute POSIX path")

    dispatch_dir = storage_root / "dispatch" / job.contract_sha256() / "sources"
    payload = job.model_dump(mode="json")
    for asset in payload["assets"]:
        source_path = Path(asset["source_path"])
        sha256_hash = HashService.compute_sha256(source_path)
        staged_path = HashService.store_immutable_copy(
            source_path,
            dispatch_dir,
            sha256_hash=sha256_hash,
        )
        relative_path = staged_path.relative_to(storage_root).as_posix()
        asset["source_path"] = str(container_root / PurePosixPath(relative_path))
    return json.dumps(payload, ensure_ascii=False)
