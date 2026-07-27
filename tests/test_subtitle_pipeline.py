"""Unit and integration tests for Subtitle Pipeline and Subtitle Authority Service (Prompt 10)."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from agents.base import AgentContext, BaseAgent
from agents.subtitle_editor import SubtitleLinguisticEditorAgent
from domain.common import ReasonCode, SemanticRisk
from domain.editorial import EditorialOperation, EditorialProposal
from domain.subtitles import SubtitleUnit
from domain.transcription import Transcript, TranscriptWord
from subtitles.authority_service import SubtitleAuthorityService
from subtitles.exceptions import SubtitleReviewRequiredError, SubtitleSecurityError
from subtitles.validator import SemanticValidator
from timeline.commit_service import TimelineCommitService


@pytest.fixture(autouse=True)
def reset_concurrency() -> None:
    """Reset agent concurrency counter before and after each test."""
    BaseAgent.reset_concurrency()


def test_semantic_validator_protected_elements() -> None:
    """Verify detection of negations, numbers, dates, and proper nouns (ADR 0004)."""
    text = "Carlos dijo que no ganaremos $100 en enero."
    protected = SemanticValidator.find_protected_elements(text)
    assert "Carlos" in protected
    assert "no" in protected
    assert "$100" in protected
    assert "enero" in protected


def test_semantic_validator_risk_evaluation() -> None:
    """Verify deterministic semantic risk calculation."""
    # Identical text -> LOW
    assert SemanticValidator.evaluate_risk("hola mundo", "hola mundo") == SemanticRisk.LOW

    # Filler word removal -> LOW
    assert SemanticValidator.evaluate_risk("ehm hola mundo", "hola mundo") == SemanticRisk.LOW

    # Standard reordering / phrasing -> MEDIUM
    assert (
        SemanticValidator.evaluate_risk("vamos a salir hoy", "hoy vamos a salir")
        == SemanticRisk.MEDIUM
    )

    # Removal of negation -> HIGH
    assert SemanticValidator.evaluate_risk("no quiero ir", "quiero ir") == SemanticRisk.HIGH

    # Addition of financial value -> HIGH
    assert SemanticValidator.evaluate_risk("cuesta mucho", "cuesta $500") == SemanticRisk.HIGH


def test_authority_service_immutability_and_generation(tmp_path: Path) -> None:
    """Test subtitle generation, linguistic edits, and source immutability."""
    service = SubtitleAuthorityService(storage_root=tmp_path)
    transcript = Transcript(
        transcript_id="tr-1",
        asset_id="asset-1",
        language_code="es",
        full_text="ehm hola mundo.",
        words=[
            TranscriptWord(
                word_id="w1",
                start_ms=0,
                end_ms=500,
                text="ehm",
                confidence=0.9,
                word_type="word",
            ),
            TranscriptWord(
                word_id="w2",
                start_ms=510,
                end_ms=1000,
                text="hola",
                confidence=0.9,
                word_type="word",
            ),
            TranscriptWord(
                word_id="w3",
                start_ms=1010,
                end_ms=1500,
                text="mundo.",
                confidence=0.9,
                word_type="word",
            ),
        ],
    )

    units = service.generate_from_transcript("proj-1", 1, transcript, max_words_per_unit=5)
    assert len(units) == 1
    unit = units[0]
    assert unit.source_text == "ehm hola mundo."
    assert unit.display_text == "ehm hola mundo."
    assert unit.source_word_ids == ["w1", "w2", "w3"]

    # Verify immutability: direct assignment to source_text must raise ValidationError
    with pytest.raises(ValidationError):
        unit.source_text = "otra cosa"  # type: ignore[misc]

    # Apply linguistic edit via service
    updated = service.apply_linguistic_edit(
        unit=unit,
        new_display_text="hola mundo.",
        reason_code=ReasonCode.REMOVE_FILLER_WORD,
        author_agent="subtitle-editor",
    )
    assert updated.source_text == "ehm hola mundo."  # Unchanged!
    assert updated.display_text == "hola mundo."
    assert updated.semantic_risk == SemanticRisk.LOW
    assert len(updated.changes) == 1
    assert updated.changes[0].previous_display_text == "ehm hola mundo."
    assert updated.changes[0].new_display_text == "hola mundo."


def test_authority_service_human_review_gate(tmp_path: Path) -> None:
    """Test safety gate blocking HIGH risk subtitle commits without approval."""
    service = SubtitleAuthorityService(storage_root=tmp_path)
    commit_service = TimelineCommitService(storage_root=tmp_path)
    commit_service.init_project_timeline("proj-gate")

    unit = SubtitleUnit(
        unit_id="sub-gate-1",
        project_id="proj-gate",
        timeline_version=1,
        source_word_ids=["w1", "w2"],
        start_ms=0,
        end_ms=1000,
        source_text="no salgas",
        normalized_text="no salgas",
        display_text="no salgas",
        canonical_meaning="canonical:no salgas",
        semantic_risk=SemanticRisk.LOW,
    )

    # Edit removes negation -> risk HIGH
    edited = service.apply_linguistic_edit(
        unit=unit,
        new_display_text="salgas",
        reason_code=ReasonCode.CLARIFY_MEANING,
        author_agent="editor",
    )
    assert edited.semantic_risk == SemanticRisk.HIGH

    # Commit without approval must fail
    with pytest.raises(SubtitleReviewRequiredError):
        service.validate_and_commit([edited], commit_service, "proj-gate", sync_otio=False)

    # Approve unit and retry commit -> must succeed
    approved = service.approve_unit(edited, approver="human-rev", approver_role="Reviewer")
    count = service.validate_and_commit([approved], commit_service, "proj-gate", sync_otio=False)
    assert count == 1

    # Test SubtitleSecurityError on project mismatch
    mismatched = approved.model_copy(update={"project_id": "other-proj"})
    with pytest.raises(SubtitleSecurityError):
        service.validate_and_commit([mismatched], commit_service, "proj-gate", sync_otio=False)


def test_authority_service_otio_sync(tmp_path: Path) -> None:
    """Test syncing subtitle clips into the OTIO timeline subtitles_0 track."""
    service = SubtitleAuthorityService(storage_root=tmp_path)
    commit_service = TimelineCommitService(storage_root=tmp_path)
    ver = commit_service.init_project_timeline("proj-otio")

    unit1 = SubtitleUnit(
        unit_id="sub-100",
        project_id="proj-otio",
        timeline_version=ver.version_id,
        source_word_ids=["w1"],
        start_ms=0,
        end_ms=2000,
        source_text="primer subtítulo",
        normalized_text="primer subtítulo",
        display_text="primer subtítulo",
        canonical_meaning="canonical:primer subtítulo",
        semantic_risk=SemanticRisk.LOW,
    )

    service.validate_and_commit([unit1], commit_service, "proj-otio", sync_otio=True)

    timeline = commit_service.get_otio_timeline("proj-otio", ver.version_id)
    tracks = [t for t in timeline.tracks if t.name == "subtitles_0"]
    assert len(tracks) == 1
    assert len(tracks[0]) == 1
    assert tracks[0][0].name == "sub-100"


def test_authority_service_timeline_diff_alignment(tmp_path: Path) -> None:
    """Test subtitle pruning and timestamp shifting when video segments are removed."""
    service = SubtitleAuthorityService(storage_root=tmp_path)

    unit1 = SubtitleUnit(
        unit_id="sub-a",
        project_id="proj-diff",
        timeline_version=1,
        source_word_ids=["w1"],
        start_ms=0,
        end_ms=2000,
        source_text="parte inicial",
        normalized_text="parte inicial",
        display_text="parte inicial",
        canonical_meaning="canonical:parte inicial",
        semantic_risk=SemanticRisk.LOW,
    )
    unit2 = SubtitleUnit(
        unit_id="sub-b",
        project_id="proj-diff",
        timeline_version=1,
        source_word_ids=["w2"],
        start_ms=3000,
        end_ms=5000,
        source_text="parte borrada",
        normalized_text="parte borrada",
        display_text="parte borrada",
        canonical_meaning="canonical:parte borrada",
        semantic_risk=SemanticRisk.LOW,
    )
    unit3 = SubtitleUnit(
        unit_id="sub-c",
        project_id="proj-diff",
        timeline_version=1,
        source_word_ids=["w3"],
        start_ms=6000,
        end_ms=8000,
        source_text="parte final",
        normalized_text="parte final",
        display_text="parte final",
        canonical_meaning="canonical:parte final",
        semantic_risk=SemanticRisk.LOW,
    )

    proposal = EditorialProposal(
        proposal_id="prop-1",
        project_id="proj-diff",
        base_timeline_version=1,
        scope_start_ms=2500,
        scope_end_ms=5500,
        operations=[
            EditorialOperation(
                op_id="op-1",
                operation_type="remove",
                target_track="video_0",
                start_ms=2500,
                end_ms=5500,
            )
        ],
        reason_code=ReasonCode.REMOVE_SILENCE,
        evidence_refs=["ev-1"],
        confidence=0.9,
        semantic_risk=SemanticRisk.LOW,
        invalidated_dependencies=["subtitles"],
        idempotency_key="key-1",
    )

    aligned = service.align_with_timeline_diff([unit1, unit2, unit3], proposal)
    assert len(aligned) == 2
    assert aligned[0].unit_id == "sub-a"
    assert aligned[0].start_ms == 0
    assert aligned[0].end_ms == 2000

    assert aligned[1].unit_id == "sub-c"
    assert aligned[1].start_ms == 3000
    assert aligned[1].end_ms == 5000


@pytest.mark.asyncio
async def test_subtitle_editor_agent_deliberation() -> None:
    """Test SubtitleLinguisticEditorAgent heuristic fallback and injected runner."""
    agent = SubtitleLinguisticEditorAgent(agent_id="sub-agent")
    ctx = AgentContext(
        project_id="proj-sub",
        base_timeline_version=1,
        video_duration_ms=10000,
        user_brief="Clean subtitles",
    )

    unit = SubtitleUnit(
        unit_id="sub-200",
        project_id="proj-sub",
        timeline_version=1,
        source_word_ids=["w10"],
        start_ms=0,
        end_ms=1000,
        source_text="ehm hola cómo estás",
        normalized_text="ehm hola cómo estás",
        display_text="ehm hola cómo estás",
        canonical_meaning="canonical:ehm hola cómo estás",
        semantic_risk=SemanticRisk.LOW,
    )

    proposals = await agent.deliberate(ctx, [unit])
    assert len(proposals) == 1
    assert proposals[0]["unit_id"] == "sub-200"
    assert proposals[0]["new_display_text"] == "hola cómo estás"
    assert proposals[0]["reason_code"] == ReasonCode.REMOVE_FILLER_WORD

    # Test custom runner injection
    def custom_runner(
        context: AgentContext, units: list[SubtitleUnit], prompt: str
    ) -> list[dict[str, Any]]:
        return [
            {
                "unit_id": units[0].unit_id,
                "new_display_text": "¡Hola! ¿Cómo estás?",
                "reason_code": ReasonCode.CLARIFY_MEANING,
                "rationale": "Added proper punctuation.",
            }
        ]

    proposals_custom = await agent.deliberate(ctx, [unit], runner=custom_runner)
    assert proposals_custom[0]["new_display_text"] == "¡Hola! ¿Cómo estás?"
