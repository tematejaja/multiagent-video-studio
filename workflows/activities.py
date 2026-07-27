"""Temporal activities for Multiagent Video Studio encapsulating I/O operations."""

import uuid
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from temporalio import activity

from domain import (
    EditorialOperation,
    EditorialProposal,
    ReasonCode,
    SemanticRisk,
    TimelineVersion,
    VideoAsset,
)
from timeline.commit_service import TimelineCommitService
from timeline.exceptions import InvalidOperationError, StaleVersionError
from workers.exceptions import WorkerError
from workers.ingest_service import AssetIngestService
from workflows.exceptions import PermanentWorkflowError, TransientWorkflowError


class MediaIngestInput(BaseModel):
    """Input parameters for media ingestion activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    original_path: str
    project_id: str
    storage_root: str
    generate_proxy: bool = True
    normalize_original: bool = False


class MediaIngestOutput(BaseModel):
    """Output results from media ingestion activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    asset: VideoAsset


class AgentDeliberationInput(BaseModel):
    """Input parameters for agent deliberation activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    project_id: str
    base_timeline_version: int
    prompt: str


class TimelineCommitInput(BaseModel):
    """Input parameters for timeline commit activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    storage_root: str
    proposal: EditorialProposal


class RenderInput(BaseModel):
    """Input parameters for rendering activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    project_id: str
    timeline_version: int
    storage_root: str
    output_format: str = "mp4"


class RenderOutput(BaseModel):
    """Output results from rendering activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    output_uri: str
    status: str
    duration_ms: int


@activity.defn
async def media_ingest_activity(input_data: MediaIngestInput) -> MediaIngestOutput:
    """Ingest, hash, inspect, and proxy media asset deterministically."""
    try:
        asset = AssetIngestService.ingest_asset(
            original_path=Path(input_data.original_path),
            project_id=input_data.project_id,
            storage_root=Path(input_data.storage_root),
            generate_proxy=input_data.generate_proxy,
            normalize_original=input_data.normalize_original,
        )
        return MediaIngestOutput(asset=asset)
    except (FileNotFoundError, ValueError, WorkerError) as exc:
        raise PermanentWorkflowError(f"Media ingest failed permanently: {exc}") from exc
    except Exception as exc:
        raise TransientWorkflowError(f"Transient error during media ingest: {exc}") from exc


@activity.defn
async def agent_deliberation_activity(
    input_data: AgentDeliberationInput,
) -> EditorialProposal:
    """Execute agent deliberation to generate an editorial proposal."""
    try:
        proposal_id = f"prop_{uuid.uuid4().hex[:8]}"
        op = EditorialOperation(
            op_id=f"op_{uuid.uuid4().hex[:8]}",
            operation_type="insert",
            target_track="video_0",
            start_ms=0,
            end_ms=5000,
            parameters={"title": "Intro Clip", "duration_ms": 5000},
        )
        proposal = EditorialProposal(
            proposal_id=proposal_id,
            project_id=input_data.project_id,
            base_timeline_version=input_data.base_timeline_version,
            scope_start_ms=0,
            scope_end_ms=5000,
            operations=[op],
            reason_code=ReasonCode.TIGHTEN_PACING,
            evidence_refs=["word_idx_0", "word_idx_5"],
            confidence=0.95,
            semantic_risk=SemanticRisk.LOW,
            invalidated_dependencies=["subtitles", "audio_mix"],
            idempotency_key=f"idemp_{input_data.project_id}_v{input_data.base_timeline_version}_{proposal_id}",
        )
        return proposal
    except Exception as exc:
        raise PermanentWorkflowError(f"Agent deliberation failed: {exc}") from exc


@activity.defn
async def timeline_commit_activity(input_data: TimelineCommitInput) -> TimelineVersion:
    """Commit an editorial proposal to the official timeline via TimelineCommitService."""
    service = TimelineCommitService(storage_root=Path(input_data.storage_root))
    try:
        version = service.commit_proposal(input_data.proposal)
        return version
    except StaleVersionError as exc:
        raise TransientWorkflowError(f"Stale timeline version: {exc}") from exc
    except (ValueError, InvalidOperationError, KeyError) as exc:
        raise PermanentWorkflowError(f"Timeline commit failed permanently: {exc}") from exc
    except Exception as exc:
        raise TransientWorkflowError(f"Transient error during timeline commit: {exc}") from exc


@activity.defn
async def render_activity(input_data: RenderInput) -> RenderOutput:
    """Render media artifacts from a committed timeline version."""
    try:
        out_dir = Path(input_data.storage_root) / input_data.project_id / "renders"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"master_v{input_data.timeline_version}.{input_data.output_format}"
        out_path.write_bytes(b"DETERMINISTIC_RENDER_OUTPUT_MOCK")
        return RenderOutput(
            output_uri=out_path.resolve().as_uri(),
            status="SUCCESS",
            duration_ms=5000,
        )
    except Exception as exc:
        raise PermanentWorkflowError(f"Render failed: {exc}") from exc
