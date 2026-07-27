"""Timeline Commit Service implementing single-writer pattern and optimistic concurrency."""

import json
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import opentimelineio as otio

from domain.editorial import EditorialOperation, EditorialProposal, TimelineVersion
from timeline.exceptions import (
    InvalidOperationError,
    StaleVersionError,
    TimelineError,
    TimelineNotFoundError,
)
from timeline.otio_adapter import OTIOAdapter


class TimelineCommitService:
    """Single-writer authority for OpenTimelineIO timelines.

    Enforces ADR 0005:
    - Only this service may modify or commit timeline versions.
    - Uses optimistic concurrency via base_timeline_version checks.
    - All-or-nothing atomic commit validation.
    - Immutable versioned storage of .otio files.
    """

    def __init__(self, storage_root: Path) -> None:
        self.storage_root = storage_root

    def _get_project_dir(self, project_id: str) -> Path:
        """Get the storage folder for a project's timelines."""
        return self.storage_root / project_id / "timelines"

    def _get_manifest_path(self, project_id: str) -> Path:
        """Get the path to the project's version manifest."""
        return self._get_project_dir(project_id) / "manifest.json"

    def _uri_to_path(self, uri: str) -> Path:
        """Convert a file:// URI back to a local Path object."""
        parsed = urllib.parse.urlparse(uri)
        return Path(urllib.request.url2pathname(parsed.path)).resolve()

    def _load_manifest(self, project_id: str) -> list[TimelineVersion]:
        """Load the version manifest for a project."""
        manifest_path = self._get_manifest_path(project_id)
        if not manifest_path.exists():
            return []
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            return [TimelineVersion.model_validate(item) for item in data]
        except Exception as exc:
            raise TimelineError(
                f"Failed to read timeline manifest for '{project_id}': {exc}"
            ) from exc

    def _save_manifest(self, project_id: str, versions: list[TimelineVersion]) -> None:
        """Save the version manifest for a project."""
        manifest_path = self._get_manifest_path(project_id)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        data = [v.model_dump(mode="json") for v in versions]
        manifest_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def init_project_timeline(
        self,
        project_id: str,
        initial_otio: Any | None = None,
        commit_message: str = "Initial ingest",
        committed_by: str = "system",
    ) -> TimelineVersion:
        """Initialize the v1 timeline for a project."""
        versions = self._load_manifest(project_id)
        if versions:
            raise TimelineError(f"Timeline already initialized for project '{project_id}'.")

        timeline = (
            initial_otio
            if initial_otio is not None
            else OTIOAdapter.create_base_timeline(project_id)
        )
        proj_dir = self._get_project_dir(project_id)
        v1_path = proj_dir / "v1.otio"
        OTIOAdapter.serialize_to_file(timeline, v1_path)

        now_iso = datetime.now(UTC).isoformat()
        v1 = TimelineVersion(
            version_id=1,
            project_id=project_id,
            parent_version_id=None,
            otio_uri=v1_path.resolve().as_uri(),
            commit_message=commit_message,
            committed_by=committed_by,
            committed_at=now_iso,
            proposal_id=None,
        )
        self._save_manifest(project_id, [v1])
        return v1

    def get_latest_version(self, project_id: str) -> TimelineVersion:
        """Retrieve the latest committed TimelineVersion entity for a project."""
        versions = self._load_manifest(project_id)
        if not versions:
            raise TimelineNotFoundError(project_id)
        return versions[-1]

    def get_version(self, project_id: str, version_id: int) -> TimelineVersion:
        """Retrieve a specific TimelineVersion entity by ID."""
        versions = self._load_manifest(project_id)
        for ver in versions:
            if ver.version_id == version_id:
                return ver
        raise TimelineNotFoundError(project_id, version_id)

    def get_otio_timeline(self, project_id: str, version_id: int | None = None) -> Any:
        """Load the OpenTimelineIO timeline object into memory for a given version."""
        ver = (
            self.get_latest_version(project_id)
            if version_id is None
            else self.get_version(project_id, version_id)
        )
        path = self._uri_to_path(ver.otio_uri)
        return OTIOAdapter.deserialize_from_file(path)

    def commit_proposal(self, proposal: EditorialProposal) -> TimelineVersion:
        """Validate and commit an EditorialProposal, creating a new immutable timeline version.

        Enforces optimistic concurrency control (ADR 0005).
        If validation or execution of any atomic operation fails, aborts without modifying files.
        """
        current_ver = self.get_latest_version(proposal.project_id)
        if proposal.base_timeline_version != current_ver.version_id:
            raise StaleVersionError(
                project_id=proposal.project_id,
                base_version=proposal.base_timeline_version,
                current_version=current_ver.version_id,
            )

        timeline = self.get_otio_timeline(proposal.project_id, current_ver.version_id)
        self._apply_operations(timeline, proposal.operations)

        new_version_id = current_ver.version_id + 1
        new_path = self._get_project_dir(proposal.project_id) / f"v{new_version_id}.otio"
        OTIOAdapter.serialize_to_file(timeline, new_path)

        now_iso = datetime.now(UTC).isoformat()
        new_ver = TimelineVersion(
            version_id=new_version_id,
            project_id=proposal.project_id,
            parent_version_id=current_ver.version_id,
            otio_uri=new_path.resolve().as_uri(),
            commit_message=f"Applied proposal {proposal.proposal_id}: {proposal.reason_code.value}",
            committed_by="timeline-commit-service",
            committed_at=now_iso,
            proposal_id=proposal.proposal_id,
        )

        versions = self._load_manifest(proposal.project_id)
        versions.append(new_ver)
        self._save_manifest(proposal.project_id, versions)
        return new_ver

    def _apply_operations(self, timeline: Any, operations: list[EditorialOperation]) -> None:
        """Apply a sequence of atomic editorial operations in memory."""
        for op in operations:
            if op.operation_type == "insert":
                clip_name = str(op.parameters.get("clip_name", f"clip_{op.op_id}"))
                media_uri = str(op.parameters.get("media_uri", "file:///placeholder.mp4"))
                duration_ms = op.end_ms - op.start_ms
                source_start_ms = op.parameters.get("source_start_ms", 0)
                render_metadata = op.parameters.get("mavs_render")
                if not isinstance(source_start_ms, int) or source_start_ms < 0:
                    raise InvalidOperationError(
                        op_id=op.op_id,
                        operation_type=op.operation_type,
                        target_track=op.target_track,
                        reason=(
                            "source_start_ms must be a non-negative integer "
                            "for insert operations."
                        ),
                    )
                if render_metadata is not None and not isinstance(render_metadata, dict):
                    raise InvalidOperationError(
                        op_id=op.op_id,
                        operation_type=op.operation_type,
                        target_track=op.target_track,
                        reason="mavs_render must be an object when provided.",
                    )
                OTIOAdapter.add_clip_to_track(
                    timeline=timeline,
                    track_name=op.target_track,
                    clip_name=clip_name,
                    media_uri=media_uri,
                    start_ms=source_start_ms,
                    duration_ms=duration_ms,
                    metadata=render_metadata,
                )
            elif op.operation_type == "remove":
                clip_index = op.parameters.get("clip_index")
                if not isinstance(clip_index, int):
                    raise InvalidOperationError(
                        op_id=op.op_id,
                        operation_type=op.operation_type,
                        target_track=op.target_track,
                        reason="Missing integer 'clip_index' in parameters for remove operation.",
                    )
                OTIOAdapter.remove_clip_from_track(timeline, op.target_track, clip_index)
            elif op.operation_type == "trim":
                clip_index = op.parameters.get("clip_index")
                if not isinstance(clip_index, int):
                    raise InvalidOperationError(
                        op_id=op.op_id,
                        operation_type=op.operation_type,
                        target_track=op.target_track,
                        reason="Missing integer 'clip_index' in parameters for trim operation.",
                    )
                track = OTIOAdapter.get_track_by_name(timeline, op.target_track)
                if track is None or clip_index < 0 or clip_index >= len(track):
                    raise InvalidOperationError(
                        op_id=op.op_id,
                        operation_type=op.operation_type,
                        target_track=op.target_track,
                        reason=f"Clip index {clip_index} out of bounds for trim operation.",
                    )
                clip: Any = track[clip_index]
                new_duration_ms = op.end_ms - op.start_ms
                if new_duration_ms <= 0:
                    raise InvalidOperationError(
                        op_id=op.op_id,
                        operation_type=op.operation_type,
                        target_track=op.target_track,
                        reason="Trim duration must be positive.",
                    )
                rt_start = otio.opentime.RationalTime(value=float(op.start_ms), rate=1000.0)
                rt_dur = otio.opentime.RationalTime(value=float(new_duration_ms), rate=1000.0)
                clip.source_range = otio.opentime.TimeRange(start_time=rt_start, duration=rt_dur)
            else:
                raise InvalidOperationError(
                    op_id=op.op_id,
                    operation_type=op.operation_type,
                    target_track=op.target_track,
                    reason=f"Operation type '{op.operation_type}' is not currently supported.",
                )
