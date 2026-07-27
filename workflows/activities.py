"""Temporal activities for Multiagent Video Studio encapsulating I/O operations."""

from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from pydantic import BaseModel, ConfigDict
from temporalio import activity

from agents.production_planner import ProductionPlannerAgent
from domain import (
    EditorialProposal,
    TimelineVersion,
    VideoAsset,
)
from domain.production import (
    FrameMode,
    IngestedProductionAsset,
    ProductionAssetInput,
    ProductionClip,
    ProductionJob,
)
from timeline.commit_service import TimelineCommitService
from timeline.exceptions import InvalidOperationError, StaleVersionError, TimelineError
from workers.exceptions import AssetExistsError, HashMismatchError, WorkerError
from workers.ingest_service import AssetIngestService
from workers.production_renderer import ProductionRenderer
from workflows.exceptions import PermanentWorkflowError, TransientWorkflowError
from workflows.production_pipeline import ProductionPipeline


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
    asset: VideoAsset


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
    target_resolution: str = "1080x1920"
    target_fps: float = 30.0
    transition_ms: int = 0


class RenderOutput(BaseModel):
    """Output results from rendering activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    output_uri: str
    status: str
    duration_ms: int
    width: int
    height: int
    fps: float
    audio_present: bool


class ProductionRunInput(BaseModel):
    """Input parameters for the durable multiasset production activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    job_json: str
    storage_root: str


class ProductionRunOutput(BaseModel):
    """Verified result emitted by the durable multiasset production activity."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    project_id: str
    timeline_version: int
    output_uri: str
    duration_ms: int
    width: int
    height: int
    fps: float
    audio_present: bool
    qa_passed: bool
    qa_summary: str | None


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
        parsed = urlparse(input_data.asset.storage_uri)
        if parsed.scheme != "file":
            raise ValueError("Local production deliberation only supports file:// media assets.")
        source_path = Path(url2pathname(parsed.path)).resolve()
        clip_duration_ms = min(5_000, input_data.asset.technical_metadata.duration_ms)
        job = ProductionJob(
            project_id=input_data.project_id,
            title="Single-source production plan",
            assets=[
                ProductionAssetInput(
                    asset_key="primary",
                    source_path=str(source_path),
                    kind="video",
                )
            ],
            clips=[
                ProductionClip(
                    asset_key="primary",
                    duration_ms=clip_duration_ms,
                    frame_mode=FrameMode.COVER,
                    use_source_audio=True,
                )
            ],
            user_brief=input_data.prompt,
            transition_ms=0,
        )
        ingested_asset = IngestedProductionAsset(
            asset_key="primary",
            kind="video",
            sha256_hash=input_data.asset.sha256_hash,
            storage_uri=input_data.asset.storage_uri,
            has_audio=input_data.asset.technical_metadata.audio_codec.lower() not in {"", "none"},
        )
        return ProductionPlannerAgent().deliberate(
            job,
            {ingested_asset.asset_key: ingested_asset},
            base_timeline_version=input_data.base_timeline_version,
        )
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
        if input_data.output_format.lower() != "mp4":
            raise ValueError("The production renderer currently emits MP4 deliveries only.")
        storage_root = Path(input_data.storage_root)
        timeline = TimelineCommitService(storage_root=storage_root).get_otio_timeline(
            input_data.project_id,
            input_data.timeline_version,
        )
        artifact = ProductionRenderer(storage_root=storage_root).render(
            project_id=input_data.project_id,
            timeline=timeline,
            timeline_version=input_data.timeline_version,
            target_resolution=input_data.target_resolution,
            target_fps=input_data.target_fps,
            transition_ms=input_data.transition_ms,
        )
        return RenderOutput(
            output_uri=artifact.output_path.resolve().as_uri(),
            status="SUCCESS",
            duration_ms=artifact.duration_ms,
            width=artifact.width,
            height=artifact.height,
            fps=artifact.fps,
            audio_present=artifact.audio_present,
        )
    except (ValueError, WorkerError) as exc:
        raise PermanentWorkflowError(f"Render failed: {exc}") from exc
    except Exception as exc:
        raise TransientWorkflowError(f"Transient error during render: {exc}") from exc


@activity.defn
async def production_run_activity(input_data: ProductionRunInput) -> ProductionRunOutput:
    """Run the multiasset production pipeline from an approved job contract."""
    try:
        job = ProductionJob.model_validate_json(input_data.job_json)
        result = ProductionPipeline(storage_root=Path(input_data.storage_root)).run(job)
        return ProductionRunOutput(
            project_id=job.project_id,
            timeline_version=result.timeline_version.version_id,
            output_uri=result.artifact.output_path.resolve().as_uri(),
            duration_ms=result.artifact.duration_ms,
            width=result.artifact.width,
            height=result.artifact.height,
            fps=result.artifact.fps,
            audio_present=result.artifact.audio_present,
            qa_passed=result.qa_assessment.overall_passed,
            qa_summary=result.qa_assessment.summary_notes,
        )
    except (ValueError, TimelineError, AssetExistsError, HashMismatchError) as exc:
        raise PermanentWorkflowError(f"Production pipeline failed permanently: {exc}") from exc
    except WorkerError as exc:
        raise TransientWorkflowError(f"Transient production worker failure: {exc}") from exc
    except Exception as exc:
        raise TransientWorkflowError(f"Transient production pipeline failure: {exc}") from exc
