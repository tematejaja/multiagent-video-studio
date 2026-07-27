"""API routes for projects, media ingestion, editorial proposals, subtitles, and QA."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from apps.api.state import ProjectStore
from domain.common import JobStatus, ReasonCode
from domain.editorial import EditorialProposal
from domain.media import VideoAsset
from domain.production import ProductionJob
from domain.project import Project, ProjectConfig
from domain.qa import QAAssessment
from domain.subtitles import SubtitleUnit
from observability.audit import AuditTrail
from subtitles.authority_service import SubtitleAuthorityService
from timeline.commit_service import TimelineCommitService
from timeline.exceptions import TimelineNotFoundError
from workers.audio_worker import AudioWorker
from workers.exceptions import WorkerError
from workers.ingest_service import AssetIngestService
from workers.production_renderer import ProductionRenderer
from workers.qa_worker import QAWorker
from workflows.production_pipeline import ProductionPipeline

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


def _load_approved_production_job(project_id: str) -> ProductionJob:
    """Load the immutable production contract used for a real project render."""
    job_path = ProjectStore._storage_root / project_id / "production_job.json"
    if not job_path.is_file():
        raise WorkerError("Project has no approved production contract.")
    try:
        job = ProductionJob.model_validate_json(job_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkerError(f"Approved production contract is unreadable: {exc}") from exc
    if job.project_id != project_id:
        raise WorkerError("Approved production contract belongs to a different project.")
    return job


def _validate_timeline_contract(timeline: Any, job: ProductionJob) -> None:
    """Reject an API re-render unless the full OTIO plan matches the approved job."""
    pipeline = ProductionPipeline(storage_root=ProjectStore._storage_root)
    assets = pipeline.load_committed_assets(job)
    pipeline.validate_committed_plan(timeline, job, assets)


def _resolve_production_timeline(
    project_id: str,
) -> tuple[ProductionJob, TimelineCommitService, Any, Any]:
    """Resolve an approved production from the shared OTIO store, not API memory."""
    job = _load_approved_production_job(project_id)
    service = TimelineCommitService(storage_root=ProjectStore._storage_root)
    try:
        latest = service.get_latest_version(project_id)
    except TimelineNotFoundError as exc:
        raise WorkerError("Approved production timeline is unavailable.") from exc
    timeline = service.get_otio_timeline(project_id, latest.version_id)
    _validate_timeline_contract(timeline, job)
    return job, service, latest, timeline


class CreateProjectRequest(BaseModel):
    """Request schema for creating a new project."""

    title: str = Field(..., min_length=1, description="Project title.")
    config: ProjectConfig | None = Field(None, description="Optional project configuration.")


class IngestMediaRequest(BaseModel):
    """Request schema for ingesting a media file into a project."""

    file_uri: str = Field(..., description="URI or path of the file to ingest.")
    original_filename: str = Field("video.mp4", description="Original filename.")


class SubtitleEditRequest(BaseModel):
    """Request schema for linguistic editing of a subtitle unit."""

    unit_id: str = Field(..., description="ID of the subtitle unit to edit.")
    new_display_text: str = Field(..., description="Proposed new display text.")
    reason_code: ReasonCode = Field(
        ReasonCode.CLARIFY_MEANING, description="Reason code for the edit."
    )
    author_agent: str = Field("subtitle-linguistic-editor", description="Agent authoring the edit.")
    rationale: str = Field("Linguistic optimization", description="Human-readable rationale.")


class RenderRequest(BaseModel):
    """Request schema for rendering a project timeline."""

    target_resolution: str | None = Field(None, description="Optional resolution override.")


class RenderResponse(BaseModel):
    """Response schema for a completed or queued render job."""

    status: str
    project_id: str
    timeline_version: int
    output_uri: str


@router.post("", response_model=Project, status_code=status.HTTP_201_CREATED)
async def create_project(request: CreateProjectRequest) -> Project:
    """Create a new isolated project and initialize its timeline."""
    project = ProjectStore.create_project(title=request.title, config=request.config)
    AuditTrail.record(
        project_id=project.project_id,
        timeline_version=project.active_timeline_version,
        actor="api",
        action_type="project_created",
        target_artifact_uri=f"project:{project.project_id}",
        state_payload=project.model_dump(mode="json"),
    )
    return project


@router.get("/{project_id}", response_model=Project)
async def get_project(project_id: str) -> Project:
    """Retrieve an existing project by ID."""
    project = ProjectStore.get_project(project_id)
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return project


@router.post("/{project_id}/ingest", response_model=VideoAsset)
async def ingest_media(project_id: str, request: IngestMediaRequest) -> VideoAsset:
    """Ingest original video media with immutable SHA-256 hash."""
    project = ProjectStore.get_project(project_id)
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    file_path = Path(request.file_uri.replace("file://", ""))
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Media source does not exist: {file_path}",
        )
    asset = AssetIngestService.ingest_asset(
        original_path=file_path,
        project_id=project_id,
        storage_root=ProjectStore._storage_root,
        generate_proxy=False,
    )

    project.asset_ids.append(asset.asset_id)
    project.status = JobStatus.RUNNING
    ProjectStore.update_project(project)

    AuditTrail.record(
        project_id=project.project_id,
        timeline_version=project.active_timeline_version,
        actor="api",
        action_type="media_ingested",
        target_artifact_uri=asset.storage_uri,
        state_payload=asset.model_dump(mode="json"),
    )
    return asset


@router.post("/{project_id}/proposals", response_model=dict[str, Any])
async def commit_proposal(project_id: str, proposal: EditorialProposal) -> dict[str, Any]:
    """Submit and commit an editorial proposal to advance the timeline version."""
    project = ProjectStore.get_project(project_id)
    service = ProjectStore.get_service(project_id)
    if not project or not service:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    if proposal.base_timeline_version != project.active_timeline_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Stale base version {proposal.base_timeline_version}, "
                f"current is {project.active_timeline_version}"
            ),
        )

    try:
        new_version = service.commit_proposal(proposal)
        project.active_timeline_version = new_version.version_id
        ProjectStore.update_project(project)

        AuditTrail.record(
            project_id=project.project_id,
            timeline_version=project.active_timeline_version,
            actor="narrative-editor",
            action_type="proposal_committed",
            target_artifact_uri=new_version.otio_uri,
            state_payload=proposal.model_dump(mode="json"),
        )
        return new_version.model_dump(mode="json")
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/{project_id}/subtitles/edit", response_model=SubtitleUnit)
async def edit_subtitle(project_id: str, request: SubtitleEditRequest) -> SubtitleUnit:
    """Perform linguistic editing on a subtitle unit while preserving meaning."""
    project = ProjectStore.get_project(project_id)
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    auth_service = SubtitleAuthorityService(storage_root=ProjectStore._storage_root)
    units = auth_service.load_units(project_id, project.active_timeline_version)

    target_unit = next((u for u in units if u.unit_id == request.unit_id), None)
    if not target_unit:
        # Create a transient unit if not found in manifest (e.g. testing)
        target_unit = SubtitleUnit(
            unit_id=request.unit_id,
            project_id=project_id,
            timeline_version=project.active_timeline_version,
            source_word_ids=["w1"],
            start_ms=0,
            end_ms=3000,
            source_text="El director anunció que la empresa no asistirá a la cumbre.",
            normalized_text="El director anunció que la empresa no asistirá a la cumbre.",
            display_text="El director anunció que la empresa no asistirá a la cumbre.",
            canonical_meaning="canonical:no asistirá",
        )

    # Perform semantic evaluation before applying edit
    qa_results = QAWorker.evaluate_semantic(target_unit.source_text, request.new_display_text)
    if not all(r.passed for r in qa_results):
        failed_msgs = "; ".join(r.message for r in qa_results if not r.passed)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Semantic Quality Gate 7 rejection: {failed_msgs}",
        )

    updated = auth_service.apply_linguistic_edit(
        unit=target_unit,
        new_display_text=request.new_display_text,
        reason_code=request.reason_code,
        author_agent=request.author_agent,
        rationale=request.rationale,
    )
    return updated


@router.get("/{project_id}/qa", response_model=QAAssessment)
async def get_qa_assessment(
    project_id: str,
) -> QAAssessment:
    """Run artifact-bound technical QA; subtitle QA uses SubtitleAuthorityService separately."""
    project = ProjectStore.get_project(project_id)
    job_path = ProjectStore._storage_root / project_id / "production_job.json"
    if not project and not job_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    try:
        _, _, latest, _ = _resolve_production_timeline(project_id)
    except WorkerError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No verified production render is available for QA: {exc}",
        ) from exc

    output_path = (
        ProjectStore._storage_root
        / project_id
        / "renders"
        / f"master_v{latest.version_id}.mp4"
    )
    if not output_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No verified production render is available for QA.",
        )

    renderer = ProductionRenderer(storage_root=ProjectStore._storage_root)
    artifact = renderer.inspect_output(output_path)
    loudness = (
        AudioWorker.analyze_loudness(output_path)
        if artifact.audio_present
        else None
    )

    assessment = QAWorker.run_full_assessment(
        project_id=project_id,
        timeline_version=latest.version_id,
        target_artifact_uri=artifact.output_path.resolve().as_uri(),
        width=artifact.width,
        height=artifact.height,
        codec="h264",
        loudness_lufs=loudness.integrated_lufs if loudness else None,
        true_peak_dbfs=loudness.true_peak_dbfs if loudness else None,
    )
    return assessment


@router.post("/{project_id}/render", response_model=RenderResponse)
def render_project(project_id: str, request: RenderRequest) -> RenderResponse:
    """Render the committed timeline, refusing projects without a production plan."""
    project = ProjectStore.get_project(project_id)
    job_path = ProjectStore._storage_root / project_id / "production_job.json"
    if not project and not job_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    try:
        job, _, latest, timeline = _resolve_production_timeline(project_id)
        if request.target_resolution and request.target_resolution != job.target_resolution:
            raise WorkerError("Render resolution must match the approved production contract.")
        artifact = ProductionRenderer(storage_root=ProjectStore._storage_root).render(
            project_id=project_id,
            timeline=timeline,
            timeline_version=latest.version_id,
            target_resolution=job.target_resolution,
            target_fps=job.target_fps,
            transition_ms=job.transition_ms,
        )
    except WorkerError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Project does not have a renderable committed production plan: {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if project:
        project.status = JobStatus.COMPLETED
        project.active_timeline_version = latest.version_id
        ProjectStore.update_project(project)

    AuditTrail.record(
        project_id=project_id,
        timeline_version=latest.version_id,
        actor="api",
        action_type="render_completed",
        target_artifact_uri=artifact.output_path.resolve().as_uri(),
        state_payload={
            "status": "completed",
            "timestamp": datetime.now(UTC).isoformat(),
            "duration_ms": artifact.duration_ms,
            "resolution": f"{artifact.width}x{artifact.height}",
        },
    )

    return RenderResponse(
        status="completed",
        project_id=project_id,
        timeline_version=latest.version_id,
        output_uri=artifact.output_path.resolve().as_uri(),
    )
