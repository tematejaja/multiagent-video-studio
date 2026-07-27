"""Tests for OpenTimelineIO adapter and Timeline Commit Service."""

import hashlib
from pathlib import Path
from typing import Any

import pytest

from domain.common import ReasonCode, SemanticRisk
from domain.editorial import EditorialOperation, EditorialProposal
from timeline.commit_service import TimelineCommitService
from timeline.exceptions import (
    InvalidOperationError,
    StaleVersionError,
    TimelineError,
    TimelineNotFoundError,
)
from timeline.otio_adapter import OTIOAdapter


def test_otio_roundtrip(tmp_path: Path) -> None:
    """Test serialization and deserialization round-trip of OTIO objects."""
    timeline = OTIOAdapter.create_base_timeline(project_id="test_proj", title="My Title")
    assert timeline.name == "test_proj_My Title"
    assert len(timeline.tracks) == 3

    # Roundtrip via string
    otio_str = OTIOAdapter.serialize_to_string(timeline)
    assert "OTIO_SCHEMA" in otio_str
    deserialized_str: Any = OTIOAdapter.deserialize_from_string(otio_str)
    assert deserialized_str.name == timeline.name
    assert len(deserialized_str.tracks) == 3

    # Roundtrip via file
    file_path = tmp_path / "test.otio"
    OTIOAdapter.serialize_to_file(timeline, file_path)
    assert file_path.exists()
    deserialized_file: Any = OTIOAdapter.deserialize_from_file(file_path)
    assert deserialized_file.name == timeline.name


def test_init_project_timeline(tmp_path: Path) -> None:
    """Test initializing version 1 of the timeline for a project."""
    service = TimelineCommitService(storage_root=tmp_path)
    v1 = service.init_project_timeline(project_id="proj_1", commit_message="Init test")

    assert v1.version_id == 1
    assert v1.project_id == "proj_1"
    assert v1.parent_version_id is None
    assert "v1.otio" in v1.otio_uri

    # Verify we can load it back
    latest = service.get_latest_version("proj_1")
    assert latest.version_id == 1

    # Verify duplicate init raises TimelineError
    with pytest.raises(TimelineError, match="already initialized"):
        service.init_project_timeline(project_id="proj_1")


def test_commit_proposal_success(tmp_path: Path) -> None:
    """Test successfully committing an EditorialProposal advancing from v1 to v2."""
    service = TimelineCommitService(storage_root=tmp_path)
    service.init_project_timeline(project_id="proj_2")

    op = EditorialOperation(
        op_id="op_1",
        operation_type="insert",
        target_track="video_0",
        start_ms=0,
        end_ms=5000,
        parameters={"clip_name": "intro_clip", "media_uri": "file:///media/intro.mp4"},
    )
    proposal = EditorialProposal(
        proposal_id="prop_1",
        project_id="proj_2",
        base_timeline_version=1,
        scope_start_ms=0,
        scope_end_ms=5000,
        operations=[op],
        reason_code=ReasonCode.TIGHTEN_PACING,
        evidence_refs=["word_1", "word_2"],
        confidence=0.95,
        semantic_risk=SemanticRisk.LOW,
        invalidated_dependencies=["subtitles"],
        idempotency_key="key_1",
    )

    v2 = service.commit_proposal(proposal)
    assert v2.version_id == 2
    assert v2.parent_version_id == 1
    assert v2.proposal_id == "prop_1"

    # Verify timeline v2 in memory has the added clip
    t_v2 = service.get_otio_timeline("proj_2", version_id=2)
    assert OTIOAdapter.get_clip_count(t_v2, "video_0") == 1


def test_optimistic_concurrency_rejection(tmp_path: Path) -> None:
    """Test that proposals targeting a stale base_timeline_version are rejected."""
    service = TimelineCommitService(storage_root=tmp_path)
    service.init_project_timeline(project_id="proj_3")

    # Create first proposal advancing v1 -> v2
    op1 = EditorialOperation(
        op_id="op_1",
        operation_type="insert",
        target_track="video_0",
        start_ms=0,
        end_ms=3000,
        parameters={"clip_name": "clip_1"},
    )
    prop1 = EditorialProposal(
        proposal_id="prop_1",
        project_id="proj_3",
        base_timeline_version=1,
        scope_start_ms=0,
        scope_end_ms=3000,
        operations=[op1],
        reason_code=ReasonCode.TIGHTEN_PACING,
        evidence_refs=["ref_1"],
        confidence=0.9,
        semantic_risk=SemanticRisk.LOW,
        invalidated_dependencies=[],
        idempotency_key="key_1",
    )
    service.commit_proposal(prop1)

    # Attempt second proposal ALSO targeting v1 (stale!)
    op2 = EditorialOperation(
        op_id="op_2",
        operation_type="insert",
        target_track="audio_0",
        start_ms=0,
        end_ms=2000,
        parameters={"clip_name": "audio_1"},
    )
    prop_stale = EditorialProposal(
        proposal_id="prop_stale",
        project_id="proj_3",
        base_timeline_version=1,
        scope_start_ms=0,
        scope_end_ms=2000,
        operations=[op2],
        reason_code=ReasonCode.REMOVE_SILENCE,
        evidence_refs=["ref_2"],
        confidence=0.9,
        semantic_risk=SemanticRisk.LOW,
        invalidated_dependencies=[],
        idempotency_key="key_2",
    )

    with pytest.raises(StaleVersionError) as exc_info:
        service.commit_proposal(prop_stale)
    assert "is stale for project" in str(exc_info.value)
    assert exc_info.value.base_version == 1
    assert exc_info.value.current_version == 2


def test_atomic_commit_failure_rollback(tmp_path: Path) -> None:
    """Test that if an operation fails, the commit is aborted with zero side effects on disk."""
    service = TimelineCommitService(storage_root=tmp_path)
    service.init_project_timeline(project_id="proj_4")

    # Proposal trying to remove an out-of-bounds clip index from an empty track
    op_fail = EditorialOperation(
        op_id="op_fail",
        operation_type="remove",
        target_track="video_0",
        start_ms=0,
        end_ms=1000,
        parameters={"clip_index": 99},
    )
    prop_fail = EditorialProposal(
        proposal_id="prop_fail",
        project_id="proj_4",
        base_timeline_version=1,
        scope_start_ms=0,
        scope_end_ms=1000,
        operations=[op_fail],
        reason_code=ReasonCode.TIGHTEN_PACING,
        evidence_refs=["ref_1"],
        confidence=0.8,
        semantic_risk=SemanticRisk.LOW,
        invalidated_dependencies=[],
        idempotency_key="key_fail",
    )

    with pytest.raises(InvalidOperationError):
        service.commit_proposal(prop_fail)

    # Verify latest version is still v1
    assert service.get_latest_version("proj_4").version_id == 1
    # Verify no v2.otio file was created on disk
    v2_file = tmp_path / "proj_4" / "timelines" / "v2.otio"
    assert not v2_file.exists()


def test_immutability_of_previous_versions(tmp_path: Path) -> None:
    """Verify that committing new versions leaves previous .otio files unmodified on disk."""
    service = TimelineCommitService(storage_root=tmp_path)
    service.init_project_timeline(project_id="proj_5")

    v1_file = tmp_path / "proj_5" / "timelines" / "v1.otio"
    v1_hash_before = hashlib.sha256(v1_file.read_bytes()).hexdigest()

    # Commit v2
    op = EditorialOperation(
        op_id="op_1",
        operation_type="insert",
        target_track="video_0",
        start_ms=0,
        end_ms=4000,
        parameters={"clip_name": "clip_v2"},
    )
    prop = EditorialProposal(
        proposal_id="prop_v2",
        project_id="proj_5",
        base_timeline_version=1,
        scope_start_ms=0,
        scope_end_ms=4000,
        operations=[op],
        reason_code=ReasonCode.TIGHTEN_PACING,
        evidence_refs=["ref_1"],
        confidence=0.9,
        semantic_risk=SemanticRisk.LOW,
        invalidated_dependencies=[],
        idempotency_key="key_v2",
    )
    service.commit_proposal(prop)

    # Check v1 hash after committing v2
    v1_hash_after = hashlib.sha256(v1_file.read_bytes()).hexdigest()
    assert v1_hash_before == v1_hash_after

    # Verify v1 in memory has 0 clips, while v2 has 1 clip
    t_v1 = service.get_otio_timeline("proj_5", version_id=1)
    t_v2 = service.get_otio_timeline("proj_5", version_id=2)
    assert OTIOAdapter.get_clip_count(t_v1, "video_0") == 0
    assert OTIOAdapter.get_clip_count(t_v2, "video_0") == 1


def test_missing_timeline_version(tmp_path: Path) -> None:
    """Test querying non-existent versions raises TimelineNotFoundError."""
    service = TimelineCommitService(storage_root=tmp_path)
    with pytest.raises(TimelineNotFoundError):
        service.get_latest_version("non_existent")

    service.init_project_timeline(project_id="proj_6")
    with pytest.raises(TimelineNotFoundError):
        service.get_version("proj_6", version_id=999)
