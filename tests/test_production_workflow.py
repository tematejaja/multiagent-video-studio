"""Tests for the durable multiasset production workflow."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from domain.production import ProductionAssetInput, ProductionClip, ProductionJob
from workers.production_renderer import RenderedArtifact
from workflows.activities import ProductionRunInput, production_run_activity
from workflows.exceptions import TransientWorkflowError
from workflows.production_dispatch import prepare_container_job
from workflows.production_pipeline import ProductionPipeline
from workflows.production_workflow import ProductionWorkflow, ProductionWorkflowInput


@pytest.mark.asyncio
async def test_production_workflow_dispatches_approved_multiasset_job(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Temporal must execute the same multiasset pipeline used by the local production CLI."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "storage" / "production" / "renders" / "master_v2.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"artifact")

    def fake_run(self: ProductionPipeline, job: ProductionJob) -> object:
        return SimpleNamespace(
            timeline_version=SimpleNamespace(version_id=2),
            artifact=RenderedArtifact(
                output_path=output,
                duration_ms=1_000,
                width=1080,
                height=1920,
                fps=30.0,
                audio_present=True,
            ),
            qa_assessment=SimpleNamespace(overall_passed=True, summary_notes="QA passed"),
        )

    monkeypatch.setattr(ProductionPipeline, "run", fake_run)
    job = ProductionJob(
        project_id="production",
        title="Production test",
        assets=[ProductionAssetInput(asset_key="source", source_path=str(source), kind="video")],
        clips=[ProductionClip(asset_key="source", duration_ms=1_000)],
        user_brief="Approved multiasset production job.",
        transition_ms=0,
    )

    async with (
        await WorkflowEnvironment.start_time_skipping(
            data_converter=pydantic_data_converter
        ) as env,
        Worker(
            env.client,
            task_queue="production-workflow-test",
            workflows=[ProductionWorkflow],
            activities=[production_run_activity],
        ),
    ):
        handle = await env.client.start_workflow(
            ProductionWorkflow.run,
            ProductionWorkflowInput(
                job_json=job.model_dump_json(),
                storage_root=str(tmp_path / "storage"),
            ),
            id="production-workflow-test-id",
            task_queue="production-workflow-test",
        )
        result = await handle.result()

    assert result.project_id == "production"
    assert result.timeline_version == 2
    assert result.output_uri == output.resolve().as_uri()
    assert result.qa_passed is True


@pytest.mark.asyncio
async def test_production_activity_marks_worker_failure_retryable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A temporary render failure must allow the durable workflow's bounded retry."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    job = ProductionJob(
        project_id="retryable",
        title="Retryable production test",
        assets=[ProductionAssetInput(asset_key="source", source_path=str(source), kind="video")],
        clips=[ProductionClip(asset_key="source", duration_ms=1_000)],
        user_brief="Approved multiasset production job.",
        transition_ms=0,
    )

    def fake_run(self: ProductionPipeline, job: ProductionJob) -> object:
        from workers.exceptions import TimeoutError

        raise TimeoutError("transient FFmpeg timeout")

    monkeypatch.setattr(ProductionPipeline, "run", fake_run)

    with pytest.raises(TransientWorkflowError, match="Transient production worker failure"):
        await production_run_activity(
            input_data=ProductionRunInput(
                job_json=job.model_dump_json(),
                storage_root=str(tmp_path / "storage"),
            )
        )


def test_container_dispatch_stages_host_sources_with_container_paths(tmp_path: Path) -> None:
    """Docker workers must receive inputs from the shared runtime mount, never Downloads paths."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    job = ProductionJob(
        project_id="container-dispatch",
        title="Container dispatch",
        assets=[ProductionAssetInput(asset_key="source", source_path=str(source), kind="video")],
        clips=[ProductionClip(asset_key="source", duration_ms=1_000)],
        user_brief="Approved multiasset production job.",
        transition_ms=0,
    )

    payload = json.loads(
        prepare_container_job(job, tmp_path / "runtime", "/workspace/runtime")
    )
    staged_source = payload["assets"][0]["source_path"]
    assert staged_source.startswith("/workspace/runtime/dispatch/")
    assert (tmp_path / "runtime" / staged_source.removeprefix("/workspace/runtime/")).is_file()
