"""Unit tests for core Pydantic v2 domain models and ADR rule enforcement."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from domain import (
    EditorialOperation,
    EditorialProposal,
    JobStatus,
    MediaTechnicalMetadata,
    Project,
    ProjectConfig,
    QAAssessment,
    QAResult,
    ReasonCode,
    SemanticRisk,
    SubtitleApproval,
    SubtitleChange,
    SubtitleUnit,
    TimelineVersion,
    Transcript,
    TranscriptWord,
    VideoAsset,
)


def test_project_and_config_validation() -> None:
    """Test Project and ProjectConfig creation and ADR 0001 agent limits."""
    config = ProjectConfig(
        target_resolution="1920x1080",
        target_fps=29.97,
        max_concurrent_agents=2,
    )
    project = Project(
        project_id="proj-123",
        title="Test Project",
        status=JobStatus.RUNNING,
        created_at="2026-07-26T18:00:00Z",
        updated_at="2026-07-26T18:00:00Z",
        config=config,
    )
    assert project.active_timeline_version == 1
    assert project.config.max_concurrent_agents == 2

    # Test invalid resolution format
    with pytest.raises(ValidationError):
        ProjectConfig(target_resolution="1080p")

    # Test ADR 0001 violation: max_concurrent_agents > 2
    with pytest.raises(ValidationError):
        ProjectConfig(max_concurrent_agents=3)


def test_video_asset_immutability() -> None:
    """Test VideoAsset creation and ADR 0002/0005 hash immutability."""
    meta = MediaTechnicalMetadata(
        duration_ms=60000,
        width=1920,
        height=1080,
        fps=24.0,
        video_codec="h264",
        audio_codec="aac",
        audio_sample_rate=48000,
        audio_channels=2,
        loudness_integrated_lufs=-14.2,
    )
    valid_hash = "a" * 64
    asset = VideoAsset(
        asset_id="asset-001",
        project_id="proj-123",
        original_filename="video.mp4",
        sha256_hash=valid_hash,
        storage_uri="s3://bucket/video.mp4",
        technical_metadata=meta,
    )
    assert asset.sha256_hash == valid_hash

    # Test invalid sha256 format
    with pytest.raises(ValidationError):
        VideoAsset(
            asset_id="asset-002",
            project_id="proj-123",
            original_filename="video.mp4",
            sha256_hash="invalid-hash",
            storage_uri="s3://bucket/video.mp4",
            technical_metadata=meta,
        )

    # Test frozen attribute immutability
    with pytest.raises(ValidationError):
        asset.sha256_hash = "b" * 64  # type: ignore[misc]

    with pytest.raises(ValidationError):
        asset.storage_uri = "s3://bucket/other.mp4"  # type: ignore[misc]


def test_transcript_immutability() -> None:
    """Test Transcript and TranscriptWord creation and ADR 0004 immutability."""
    word1 = TranscriptWord(
        word_id="w_001",
        text="Hola",
        start_ms=0,
        end_ms=500,
        confidence=0.98,
        speaker_id="speaker_0",
    )
    word2 = TranscriptWord(
        word_id="w_002",
        text="mundo",
        start_ms=550,
        end_ms=1000,
        confidence=0.95,
        speaker_id="speaker_0",
    )

    # Test timing validation: end <= start
    with pytest.raises(ValidationError):
        TranscriptWord(
            word_id="w_003",
            text="invalid",
            start_ms=500,
            end_ms=400,
            confidence=0.9,
        )

    transcript = Transcript(
        transcript_id="trans-001",
        asset_id="asset-001",
        language_code="es",
        words=[word1, word2],
        full_text="Hola mundo",
    )
    assert len(transcript.words) == 2

    # Test frozen transcript attributes per ADR 0004
    with pytest.raises(ValidationError):
        transcript.full_text = "Modified text"  # type: ignore[misc]


def test_subtitle_unit_dual_text_and_audit() -> None:
    """Test SubtitleUnit dual-text model and mandatory audit log per ADR 0004."""
    # When display_text == source_text, changes can be empty
    sub = SubtitleUnit(
        unit_id="sub-001",
        project_id="proj-123",
        timeline_version=1,
        source_word_ids=["w_001", "w_002"],
        start_ms=0,
        end_ms=1000,
        source_text="Hola mundo eh",
        normalized_text="Hola mundo",
        display_text="Hola mundo eh",
        canonical_meaning="Greeting to the world.",
    )
    assert sub.semantic_risk == SemanticRisk.LOW

    # When display_text differs from source_text, empty changes raises ValueError
    with pytest.raises(ValidationError) as exc_info:
        SubtitleUnit(
            unit_id="sub-002",
            project_id="proj-123",
            timeline_version=1,
            source_word_ids=["w_001", "w_002"],
            start_ms=0,
            end_ms=1000,
            source_text="Hola mundo eh",
            normalized_text="Hola mundo",
            display_text="Hola mundo!",
            canonical_meaning="Greeting to the world.",
            changes=[],
        )
    assert "audit trail is empty" in str(exc_info.value)

    # With changes logged, validation passes
    change = SubtitleChange(
        change_id="ch-001",
        timestamp="2026-07-26T18:05:00Z",
        author_agent="subtitle-linguistic-editor",
        previous_display_text="Hola mundo eh",
        new_display_text="Hola mundo!",
        reason_code=ReasonCode.REMOVE_FILLER_WORD,
        semantic_risk=SemanticRisk.LOW,
    )
    approval = SubtitleApproval(
        approval_id="app-001",
        approver="semantic-validator",
        approved_at="2026-07-26T18:06:00Z",
        risk_level_approved=SemanticRisk.LOW,
    )
    sub_edited = SubtitleUnit(
        unit_id="sub-002",
        project_id="proj-123",
        timeline_version=1,
        source_word_ids=["w_001", "w_002"],
        start_ms=0,
        end_ms=1000,
        source_text="Hola mundo eh",
        normalized_text="Hola mundo",
        display_text="Hola mundo!",
        canonical_meaning="Greeting to the world.",
        semantic_risk=SemanticRisk.LOW,
        changes=[change],
        approvals=[approval],
    )
    assert len(sub_edited.changes) == 1
    assert sub_edited.changes[0].reason_code == ReasonCode.REMOVE_FILLER_WORD


def test_editorial_proposal_and_timeline() -> None:
    """Test EditorialOperation, EditorialProposal, and TimelineVersion ADR 0005 rules."""
    op = EditorialOperation(
        op_id="op-001",
        operation_type="remove",
        target_track="audio_0",
        start_ms=1000,
        end_ms=1500,
        parameters={"reason": "silence"},
    )
    proposal = EditorialProposal(
        proposal_id="prop-001",
        project_id="proj-123",
        base_timeline_version=1,
        scope_start_ms=1000,
        scope_end_ms=2000,
        operations=[op],
        reason_code=ReasonCode.REMOVE_SILENCE,
        evidence_refs=["w_010", "w_011"],
        confidence=0.92,
        semantic_risk=SemanticRisk.LOW,
        invalidated_dependencies=["subtitles"],
        idempotency_key="idempotent-key-123",
    )
    assert proposal.operations[0].operation_type == "remove"

    # Test version rules
    v1 = TimelineVersion(
        version_id=1,
        project_id="proj-123",
        parent_version_id=None,
        otio_uri="s3://bucket/v1.otio",
        commit_message="Initial ingest",
        committed_by="ingest-service",
        committed_at="2026-07-26T18:00:00Z",
    )
    assert v1.version_id == 1

    with pytest.raises(ValidationError):
        TimelineVersion(
            version_id=1,
            project_id="proj-123",
            parent_version_id=1,  # Version 1 cannot have parent
            otio_uri="s3://bucket/v1.otio",
            commit_message="Invalid",
            committed_by="system",
            committed_at="2026-07-26T18:00:00Z",
        )

    with pytest.raises(ValidationError):
        TimelineVersion(
            version_id=2,
            project_id="proj-123",
            parent_version_id=None,  # Version > 1 must have parent
            otio_uri="s3://bucket/v2.otio",
            commit_message="Invalid",
            committed_by="system",
            committed_at="2026-07-26T18:00:00Z",
        )


def test_qa_assessment_serialization() -> None:
    """Test QAResult and QAAssessment round-trip JSON serialization."""
    res = QAResult(
        metric_name="loudness_lufs",
        category="technical",
        passed=True,
        measured_value=-14.1,
        threshold_value=-14.0,
        message="Integrated loudness within target specification.",
    )
    assessment = QAAssessment(
        assessment_id="qa-001",
        project_id="proj-123",
        timeline_version=1,
        target_artifact_uri="s3://bucket/master.mp4",
        qa_agent="technical-qa-worker",
        assessed_at="2026-07-26T18:10:00Z",
        results=[res],
        overall_passed=True,
        human_review_required=False,
    )
    json_str = assessment.model_dump_json()
    round_trip = QAAssessment.model_validate_json(json_str)
    assert round_trip == assessment
    assert round_trip.results[0].measured_value == -14.1


def test_json_schema_export_adherence() -> None:
    """Verify that exported JSON schemas match the model definitions."""
    repo_root = Path(__file__).resolve().parent.parent
    schema_dir = repo_root / "schemas" / "json"
    assert schema_dir.exists()
    project_schema_file = schema_dir / "Project.json"
    assert project_schema_file.exists()

    with open(project_schema_file, encoding="utf-8") as f:
        schema_data = json.load(f)

    assert schema_data["title"] == "Project"
    assert "project_id" in schema_data["properties"]
    assert "config" in schema_data["properties"]
