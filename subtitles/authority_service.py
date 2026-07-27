"""Subtitle Authority Service implementing the exclusive publication authority per ADR 0004."""

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from domain.common import ReasonCode, SemanticRisk
from domain.editorial import EditorialProposal
from domain.subtitles import SubtitleApproval, SubtitleChange, SubtitleUnit
from domain.transcription import Transcript
from subtitles.exceptions import (
    SubtitleReviewRequiredError,
    SubtitleSecurityError,
)
from subtitles.validator import SemanticValidator
from timeline.commit_service import TimelineCommitService
from timeline.otio_adapter import OTIOAdapter


class SubtitleAuthorityService:
    """Exclusive authority for generating, editing, validating, and publishing subtitles.

    Enforces ADR 0004:
    - Verbatim source_text is immutable and never overwritten.
    - Linguistic edits only affect display_text.
    - High semantic risk changes require formal approval before commit.
    """

    def __init__(self, storage_root: Path) -> None:
        self.storage_root = storage_root

    def _get_project_dir(self, project_id: str) -> Path:
        """Get the storage folder for a project's subtitle manifests."""
        return self.storage_root / project_id / "subtitles"

    def _get_manifest_path(self, project_id: str, version_id: int) -> Path:
        """Get the file path for a versioned subtitle manifest."""
        return self._get_project_dir(project_id) / f"v{version_id}.json"

    def save_units(self, project_id: str, version_id: int, units: list[SubtitleUnit]) -> Path:
        """Save subtitle units to disk in an immutable versioned manifest."""
        path = self._get_manifest_path(project_id, version_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = [u.model_dump(mode="json") for u in units]
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def load_units(self, project_id: str, version_id: int) -> list[SubtitleUnit]:
        """Load subtitle units from a versioned manifest."""
        path = self._get_manifest_path(project_id, version_id)
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return [SubtitleUnit.model_validate(item) for item in data]

    def generate_from_transcript(
        self,
        project_id: str,
        timeline_version: int,
        transcript: Transcript,
        max_words_per_unit: int = 8,
    ) -> list[SubtitleUnit]:
        """Generate initial SubtitleUnit list from an immutable ASR Transcript."""
        spoken_words = [w for w in transcript.words if w.word_type == "word"]
        if not spoken_words:
            return []

        units: list[SubtitleUnit] = []
        chunk: list[Any] = []

        for word in spoken_words:
            chunk.append(word)
            ends_sentence = word.text.rstrip().endswith((".", "!", "?"))
            if len(chunk) >= max_words_per_unit or (ends_sentence and len(chunk) >= 3):
                units.append(self._create_unit_from_chunk(project_id, timeline_version, chunk))
                chunk = []

        if chunk:
            units.append(self._create_unit_from_chunk(project_id, timeline_version, chunk))

        self.save_units(project_id, timeline_version, units)
        return units

    def _create_unit_from_chunk(
        self, project_id: str, timeline_version: int, chunk: list[Any]
    ) -> SubtitleUnit:
        """Helper to instantiate a SubtitleUnit from a chunk of TranscriptWord objects."""
        source_ids = [w.word_id for w in chunk]
        start_ms = chunk[0].start_ms
        end_ms = max(start_ms + 1, chunk[-1].end_ms)
        raw_text = " ".join(w.text for w in chunk)

        # Basic normalization: trim whitespace
        norm_text = " ".join(raw_text.split())

        risk = SemanticValidator.evaluate_risk(raw_text, norm_text)

        return SubtitleUnit(
            unit_id=f"sub_{uuid.uuid4().hex[:12]}",
            project_id=project_id,
            timeline_version=timeline_version,
            source_word_ids=source_ids,
            start_ms=start_ms,
            end_ms=end_ms,
            source_text=raw_text,
            normalized_text=norm_text,
            display_text=norm_text,
            canonical_meaning=f"canonical:{raw_text}",
            semantic_risk=risk,
            changes=[],
            approvals=[],
        )

    def apply_linguistic_edit(
        self,
        unit: SubtitleUnit,
        new_display_text: str,
        reason_code: ReasonCode,
        author_agent: str,
        rationale: str = "Linguistic optimization",
    ) -> SubtitleUnit:
        """Apply an editorial edit to display_text without mutating source_text."""
        if new_display_text == unit.display_text:
            return unit

        new_risk = SemanticValidator.evaluate_risk(unit.source_text, new_display_text)

        change = SubtitleChange(
            change_id=f"chg_{uuid.uuid4().hex[:8]}",
            timestamp=datetime.now(UTC).isoformat(),
            author_agent=author_agent,
            previous_display_text=unit.display_text,
            new_display_text=new_display_text,
            reason_code=reason_code,
            semantic_risk=new_risk,
        )

        # Use Pydantic model_copy to update mutable fields while leaving frozen fields untouched
        updated = unit.model_copy(
            update={
                "display_text": new_display_text,
                "semantic_risk": new_risk,
                "changes": unit.changes + [change],
            }
        )
        return updated

    def approve_unit(
        self,
        unit: SubtitleUnit,
        approver: str,
        approver_role: str,
        notes: str | None = None,
    ) -> SubtitleUnit:
        """Grant formal approval to a SubtitleUnit, required for HIGH risk commits."""
        approval = SubtitleApproval(
            approval_id=f"appr_{uuid.uuid4().hex[:8]}",
            approver=approver,
            approved_at=datetime.now(UTC).isoformat(),
            risk_level_approved=unit.semantic_risk,
            notes=notes,
        )
        return unit.model_copy(update={"approvals": unit.approvals + [approval]})

    def validate_and_commit(
        self,
        units: list[SubtitleUnit],
        commit_service: TimelineCommitService,
        project_id: str,
        author: str = "SubtitleAuthorityService",
        sync_otio: bool = True,
    ) -> int:
        """Validate safety gates and commit subtitles to storage and OTIO timeline."""
        for unit in units:
            if unit.project_id != project_id:
                raise SubtitleSecurityError(
                    f"Unit {unit.unit_id} project mismatch ({unit.project_id} != {project_id})."
                )
            if unit.semantic_risk == SemanticRisk.HIGH and not unit.approvals:
                raise SubtitleReviewRequiredError(
                    f"SubtitleUnit {unit.unit_id} has HIGH semantic risk without formal approval."
                )

        latest_ver = commit_service.get_latest_version(project_id)
        self.save_units(project_id, latest_ver.version_id, units)

        if sync_otio:
            timeline = commit_service.get_otio_timeline(project_id, latest_ver.version_id)
            track = OTIOAdapter.get_track_by_name(timeline, "subtitles_0")
            if track is not None:
                del track[:]
                for u in units:
                    dur_ms = u.end_ms - u.start_ms
                    OTIOAdapter.add_clip_to_track(
                        timeline=timeline,
                        track_name="subtitles_0",
                        clip_name=u.unit_id,
                        media_uri=f"subtitle://{u.unit_id}",
                        start_ms=u.start_ms,
                        duration_ms=dur_ms,
                    )
                path = self._uri_to_path(latest_ver.otio_uri)
                OTIOAdapter.serialize_to_file(timeline, path)

        return len(units)

    def _uri_to_path(self, uri: str) -> Path:
        """Convert a file:// URI back to a local Path object."""
        import urllib.parse
        import urllib.request

        parsed = urllib.parse.urlparse(uri)
        return Path(urllib.request.url2pathname(parsed.path)).resolve()

    def align_with_timeline_diff(
        self, units: list[SubtitleUnit], proposal: EditorialProposal
    ) -> list[SubtitleUnit]:
        """Re-align or prune subtitle units when base timeline cuts/trims occur."""
        aligned: list[SubtitleUnit] = []
        for unit in units:
            keep = True
            new_start = unit.start_ms
            new_end = unit.end_ms

            for op in proposal.operations:
                if op.operation_type in ("remove", "trim"):
                    op_dur = op.end_ms - op.start_ms
                    # If subtitle falls entirely within removed range, prune it
                    if unit.start_ms >= op.start_ms and unit.end_ms <= op.end_ms:
                        keep = False
                        break
                    # If subtitle is after the removed range, shift left
                    if unit.start_ms >= op.end_ms:
                        new_start -= op_dur
                        new_end -= op_dur

            if keep and new_end > new_start:
                if new_start != unit.start_ms or new_end != unit.end_ms:
                    aligned.append(
                        unit.model_copy(update={"start_ms": new_start, "end_ms": new_end})
                    )
                else:
                    aligned.append(unit)

        return aligned
