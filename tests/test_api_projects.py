"""Unit and end-to-end API tests for projects, media ingestion, subtitles, and QA."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app
from apps.api.routes.projects import _resolve_production_timeline
from apps.api.state import ProjectStore
from domain.common import ReasonCode
from domain.production import ProductionAssetInput, ProductionClip, ProductionJob
from timeline.commit_service import TimelineCommitService
from workflows.production_pipeline import ProductionPipeline

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_project_store() -> None:
    """Reset the in-memory project store before each test."""
    ProjectStore.clear()
    ProjectStore.setup()


def test_create_project_and_get_project() -> None:
    """Test creating a project and retrieving it by ID."""
    response = client.post(
        "/api/v1/projects",
        json={"title": "Test Project API", "config": {"target_resolution": "1920x1080"}},
    )
    assert response.status_code == 201
    data = response.json()
    project_id = data["project_id"]
    assert data["title"] == "Test Project API"
    assert data["active_timeline_version"] == 1

    get_response = client.get(f"/api/v1/projects/{project_id}")
    assert get_response.status_code == 200
    assert get_response.json()["project_id"] == project_id


def test_ingest_media_rejects_missing_source() -> None:
    """The API must not fabricate an asset when the requested source is absent."""
    create_res = client.post("/api/v1/projects", json={"title": "Media Project"})
    project_id = create_res.json()["project_id"]

    ingest_res = client.post(
        f"/api/v1/projects/{project_id}/ingest",
        json={"file_uri": "file:///tmp/dummy_video.mp4", "original_filename": "test.mp4"},
    )
    assert ingest_res.status_code == 422
    assert "does not exist" in ingest_res.json()["detail"]


def test_commit_proposal() -> None:
    """Test submitting and committing an editorial proposal via REST API."""
    create_res = client.post("/api/v1/projects", json={"title": "Proposal Project"})
    project_id = create_res.json()["project_id"]

    proposal_payload = {
        "proposal_id": "prop_test_api",
        "project_id": project_id,
        "base_timeline_version": 1,
        "scope_start_ms": 0,
        "scope_end_ms": 5000,
        "operations": [
            {
                "op_id": "op_001",
                "operation_type": "insert",
                "target_track": "video_0",
                "start_ms": 0,
                "end_ms": 1000,
                "parameters": {"clip_name": "test_clip", "media_uri": "file:///test.mp4"},
            }
        ],
        "reason_code": ReasonCode.REMOVE_SILENCE.value,
        "evidence_refs": ["w1", "w2"],
        "confidence": 0.95,
        "semantic_risk": "LOW",
        "invalidated_dependencies": ["subtitles", "audio"],
        "idempotency_key": "idemp_test_123",
    }
    res = client.post(f"/api/v1/projects/{project_id}/proposals", json=proposal_payload)
    assert res.status_code == 200
    data = res.json()
    assert data["version_id"] == 2

    # Check project state was updated
    project = client.get(f"/api/v1/projects/{project_id}").json()
    assert project["active_timeline_version"] == 2


def test_edit_subtitle_valid_and_gate_7_rejection() -> None:
    """Test valid linguistic edit and Gate 7 rejection when negation is removed."""
    create_res = client.post("/api/v1/projects", json={"title": "Subtitle Project"})
    project_id = create_res.json()["project_id"]

    # 1. Valid linguistic edit (preserving meaning)
    valid_payload = {
        "unit_id": "sub_001",
        "new_display_text": "El director anunció que la empresa no va a asistir a la cumbre.",
        "reason_code": ReasonCode.CLARIFY_MEANING.value,
        "author_agent": "subtitle-linguistic-editor",
        "rationale": "More natural phrasing in Spanish",
    }
    valid_res = client.post(f"/api/v1/projects/{project_id}/subtitles/edit", json=valid_payload)
    assert valid_res.status_code == 200
    assert (
        valid_res.json()["display_text"]
        == "El director anunció que la empresa no va a asistir a la cumbre."
    )

    # 2. Gate 7 rejection (removing negation "no")
    invalid_payload = {
        "unit_id": "sub_001",
        "new_display_text": "El director anunció que la empresa asistirá a la cumbre.",
        "reason_code": ReasonCode.CLARIFY_MEANING.value,
        "author_agent": "subtitle-linguistic-editor",
        "rationale": "Unauthorized negation removal",
    }
    invalid_res = client.post(f"/api/v1/projects/{project_id}/subtitles/edit", json=invalid_payload)
    assert invalid_res.status_code == 422
    assert "Semantic Quality Gate 7 rejection" in invalid_res.json()["detail"]


def test_reject_qa_and_render_without_a_real_production() -> None:
    """The API must not fabricate QA or a render for an empty timeline."""
    create_res = client.post("/api/v1/projects", json={"title": "Render Project"})
    project_id = create_res.json()["project_id"]

    qa_res = client.get(f"/api/v1/projects/{project_id}/qa")
    assert qa_res.status_code == 409
    assert "No verified production render" in qa_res.json()["detail"]

    render_res = client.post(f"/api/v1/projects/{project_id}/render", json={})
    assert render_res.status_code == 409
    assert "renderable committed production plan" in render_res.json()["detail"]


def test_api_resolves_worker_production_from_shared_otio_store(tmp_path: Path) -> None:
    """A production made by the worker must be usable without in-memory API project state."""
    storage_root = tmp_path / "shared-runtime"
    source = tmp_path / "plan.jpg"
    source.write_bytes(b"image source")
    job = ProductionJob(
        project_id="worker-production",
        title="Worker production",
        assets=[ProductionAssetInput(asset_key="plan", source_path=str(source), kind="image")],
        clips=[ProductionClip(asset_key="plan", duration_ms=1_000, use_source_audio=False)],
        user_brief="Approved production job.",
        transition_ms=0,
    )
    pipeline = ProductionPipeline(storage_root=storage_root)
    pipeline._prepare_committed_production(TimelineCommitService(storage_root), job)
    ProjectStore.setup(storage_root)

    resolved_job, _, latest, timeline = _resolve_production_timeline(job.project_id)

    assert resolved_job.contract_sha256() == job.contract_sha256()
    assert latest.version_id == 2
    assert len(timeline.tracks[0]) == 1


def test_serve_ui() -> None:
    """Test that the studio demonstration UI is served at root and /ui."""
    for path in ["/", "/ui"]:
        res = client.get(path)
        assert res.status_code == 200
        assert "Multiagent Video Studio" in res.text
