"""Unit and end-to-end API tests for projects, media ingestion, subtitles, and QA."""

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app
from apps.api.state import ProjectStore
from domain.common import ReasonCode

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


def test_ingest_media() -> None:
    """Test simulating media ingestion into a project."""
    create_res = client.post("/api/v1/projects", json={"title": "Media Project"})
    project_id = create_res.json()["project_id"]

    ingest_res = client.post(
        f"/api/v1/projects/{project_id}/ingest",
        json={"file_uri": "file:///tmp/dummy_video.mp4", "original_filename": "test.mp4"},
    )
    assert ingest_res.status_code == 200
    asset_data = ingest_res.json()
    assert asset_data["project_id"] == project_id
    assert len(asset_data["sha256_hash"]) == 64
    assert asset_data["technical_metadata"]["width"] == 1920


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


def test_get_qa_assessment_and_render() -> None:
    """Test running QA assessment and requesting master render."""
    create_res = client.post("/api/v1/projects", json={"title": "Render Project"})
    project_id = create_res.json()["project_id"]

    qa_res = client.get(f"/api/v1/projects/{project_id}/qa")
    assert qa_res.status_code == 200
    assert "overall_passed" in qa_res.json()

    render_res = client.post(f"/api/v1/projects/{project_id}/render", json={})
    assert render_res.status_code == 200
    render_data = render_res.json()
    assert render_data["status"] == "completed"
    assert render_data["output_uri"].endswith("_master.mp4")


def test_serve_ui() -> None:
    """Test that the studio demonstration UI is served at root and /ui."""
    for path in ["/", "/ui"]:
        res = client.get(path)
        assert res.status_code == 200
        assert "Multiagent Video Studio" in res.text
