"""Unit tests for Temporal durable workflow and activities enforcing ADR 0006."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from temporalio.client import WorkflowFailureError
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from domain import MediaTechnicalMetadata
from timeline.commit_service import TimelineCommitService
from workers.ffprobe_inspector import FFprobeInspector
from workers.production_renderer import ProductionRenderer, RenderedArtifact
from workers.proxy_worker import ProxyWorker
from workflows import (
    ApprovalSignal,
    VideoEditingWorkflow,
    WorkflowInput,
    agent_deliberation_activity,
    media_ingest_activity,
    render_activity,
    timeline_commit_activity,
)


@pytest.fixture
def mock_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mock ffmpeg and ffprobe calls for deterministic workflow testing."""

    def mock_inspect(*args: Any, **kwargs: Any) -> MediaTechnicalMetadata:
        return MediaTechnicalMetadata(
            duration_ms=60000,
            width=1920,
            height=1080,
            fps=24.0,
            video_codec="h264",
            audio_codec="aac",
            audio_sample_rate=48000,
            audio_channels=2,
        )

    def mock_proxy(in_p: Path, out_p: Path, **kwargs: Any) -> Path:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(b"mock proxy video content")
        return out_p

    monkeypatch.setattr(FFprobeInspector, "inspect", mock_inspect)
    monkeypatch.setattr(ProxyWorker, "generate_proxy", mock_proxy)

    def mock_render(self: ProductionRenderer, **kwargs: Any) -> RenderedArtifact:
        output = (
            self.storage_root
            / str(kwargs["project_id"])
            / "renders"
            / f"master_v{kwargs['timeline_version']}.mp4"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"verified-render-placeholder")
        return RenderedArtifact(
            output_path=output,
            duration_ms=5_000,
            width=1080,
            height=1920,
            fps=30.0,
            audio_present=True,
        )

    monkeypatch.setattr(ProductionRenderer, "render", mock_render)


@pytest.mark.asyncio
async def test_workflow_end_to_end_success(mock_workers: None, tmp_path: Path) -> None:
    """Test full workflow progression: ingest -> propose -> human review -> commit -> render."""
    storage_root = tmp_path / "storage"
    source_file = tmp_path / "original.mp4"
    source_file.write_bytes(b"test video binary data")

    # Initialize v1 timeline in commit service
    project_id = f"proj_{uuid.uuid4().hex[:8]}"
    commit_service = TimelineCommitService(storage_root=storage_root)
    commit_service.init_project_timeline(project_id)

    async with await WorkflowEnvironment.start_time_skipping(  # noqa: SIM117
        data_converter=pydantic_data_converter
    ) as env:
        async with Worker(
            env.client,
            task_queue="test-video-queue",
            workflows=[VideoEditingWorkflow],
            activities=[
                media_ingest_activity,
                agent_deliberation_activity,
                timeline_commit_activity,
                render_activity,
            ],
        ):
            input_data = WorkflowInput(
                project_id=project_id,
                original_path=source_file.resolve().as_posix(),
                storage_root=storage_root.resolve().as_posix(),
            )

            handle = await env.client.start_workflow(
                VideoEditingWorkflow.run,
                input_data,
                id=f"wf-{project_id}",
                task_queue="test-video-queue",
            )

            # Wait until workflow reaches WAITING_HUMAN state
            status = await handle.query(VideoEditingWorkflow.get_status)
            while status.state not in ("WAITING_HUMAN", "FAILED_PERMANENT", "DELIVERED"):
                await env.sleep(0.5)
                status = await handle.query(VideoEditingWorkflow.get_status)

            assert status.state == "WAITING_HUMAN"
            assert status.timeline_version == 1
            assert (
                "proposal" in status.last_checkpoint.lower()
                or "waiting" in status.last_checkpoint.lower()
            )

            # Send human approval signal (ADR 0006 Rule 6)
            await handle.signal(
                VideoEditingWorkflow.approve_step,
                ApprovalSignal(approved=True, reviewer="reviewer-1", comment="Looks great!"),
            )

            # Await completion
            final_status = await handle.result()
            assert final_status.state == "DELIVERED"
            assert final_status.is_approved is True
            assert final_status.timeline_version == 2
            assert "delivered" in final_status.last_checkpoint.lower()

            # Verify on disk that v2 timeline exists
            ver_2 = commit_service.get_version(project_id, 2)
            assert ver_2.version_id == 2
            assert ver_2.parent_version_id == 1


@pytest.mark.asyncio
async def test_workflow_permanent_error_handling(mock_workers: None, tmp_path: Path) -> None:
    """Test immediate failure on non-existent source file without infinite retries."""
    storage_root = tmp_path / "storage"
    project_id = f"proj_err_{uuid.uuid4().hex[:8]}"
    missing_file = tmp_path / "non_existent.mp4"

    async with await WorkflowEnvironment.start_time_skipping(  # noqa: SIM117
        data_converter=pydantic_data_converter
    ) as env:
        async with Worker(
            env.client,
            task_queue="test-error-queue",
            workflows=[VideoEditingWorkflow],
            activities=[
                media_ingest_activity,
                agent_deliberation_activity,
                timeline_commit_activity,
                render_activity,
            ],
        ):
            input_data = WorkflowInput(
                project_id=project_id,
                original_path=missing_file.resolve().as_posix(),
                storage_root=storage_root.resolve().as_posix(),
            )

            handle = await env.client.start_workflow(
                VideoEditingWorkflow.run,
                input_data,
                id=f"wf-err-{project_id}",
                task_queue="test-error-queue",
            )

            with pytest.raises(WorkflowFailureError):
                await handle.result()

            # Check that permanent error state was recorded
            status = await handle.query(VideoEditingWorkflow.get_status)
            assert status.state == "FAILED_PERMANENT"
            assert status.error_message is not None
            assert (
                "permanent" in status.error_message.lower()
                or "not found" in status.error_message.lower()
            )


@pytest.mark.asyncio
async def test_workflow_cancellation(mock_workers: None, tmp_path: Path) -> None:
    """Test workflow cancellation during waiting state."""
    storage_root = tmp_path / "storage"
    source_file = tmp_path / "original.mp4"
    source_file.write_bytes(b"test video binary data")

    project_id = f"proj_cancel_{uuid.uuid4().hex[:8]}"
    commit_service = TimelineCommitService(storage_root=storage_root)
    commit_service.init_project_timeline(project_id)

    async with (
        await WorkflowEnvironment.start_time_skipping(
            data_converter=pydantic_data_converter
        ) as env,
        Worker(
            env.client,
            task_queue="test-cancel-queue",
            workflows=[VideoEditingWorkflow],
            activities=[
                media_ingest_activity,
                agent_deliberation_activity,
                timeline_commit_activity,
                render_activity,
            ],
        ),
    ):
        input_data = WorkflowInput(
            project_id=project_id,
            original_path=source_file.resolve().as_posix(),
            storage_root=storage_root.resolve().as_posix(),
        )

        handle = await env.client.start_workflow(
            VideoEditingWorkflow.run,
            input_data,
            id=f"wf-cancel-{project_id}",
            task_queue="test-cancel-queue",
        )

        status = await handle.query(VideoEditingWorkflow.get_status)
        while status.state not in ("WAITING_HUMAN", "FAILED_PERMANENT", "DELIVERED"):
            await env.sleep(0.5)
            status = await handle.query(VideoEditingWorkflow.get_status)

        assert status.state == "WAITING_HUMAN"

        # Send cancellation signal
        await handle.signal(VideoEditingWorkflow.cancel_workflow, "Operator aborted")

        final_status = await handle.result()
        assert final_status.state == "CANCELLED"
        assert final_status.is_cancelled is True
        assert "aborted" in str(final_status.error_message).lower()
