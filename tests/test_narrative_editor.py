"""Unit and integration tests for the Narrative Editor cognitive agent (Prompt 9)."""

import pytest

from agents.base import AgentContext, BaseAgent
from agents.exceptions import AgentConcurrencyError, ProposalValidationError
from agents.narrative_editor import NarrativeEditorAgent
from domain.common import ReasonCode, SemanticRisk
from domain.editorial import EditorialOperation, EditorialProposal
from domain.transcription import Transcript, TranscriptWord


@pytest.fixture(autouse=True)
def reset_agent_concurrency() -> None:
    """Ensure concurrency counter is reset before and after each test."""
    BaseAgent.reset_concurrency()


def test_concurrency_guard_limit() -> None:
    """Test strict enforcement of maximum 2 concurrent reasoning agents (ADR 0001)."""
    # 1. First two concurrent locks should succeed without error
    with BaseAgent.concurrency_guard("agent-1"):
        assert BaseAgent._active_agents == 1
        with BaseAgent.concurrency_guard("agent-2"):
            assert BaseAgent._active_agents == 2

            # 2. Third simultaneous attempt must be rejected immediately
            with (
                pytest.raises(AgentConcurrencyError) as exc_info,
                BaseAgent.concurrency_guard("agent-3"),
            ):
                pass
            assert "Maximum concurrent reasoning agents limit" in str(exc_info.value)
            assert "agent-3" in str(exc_info.value)

    # 3. Upon exiting contexts, counter must return to 0
    assert BaseAgent._active_agents == 0


@pytest.mark.asyncio
async def test_default_heuristic_deliberation() -> None:
    """Test fallback heuristic deliberation removing filler words and citing evidence."""
    agent = NarrativeEditorAgent(agent_id="test-editor")

    transcript = Transcript(
        transcript_id="tr-100",
        asset_id="asset-500",
        language_code="es",
        words=[
            TranscriptWord(
                word_id="w_01",
                text="Bueno,",
                start_ms=0,
                end_ms=300,
                confidence=0.99,
                word_type="word",
            ),
            TranscriptWord(
                word_id="w_02",
                text="hoy",
                start_ms=350,
                end_ms=600,
                confidence=0.99,
                word_type="word",
            ),
            TranscriptWord(
                word_id="w_03",
                text="ehm",
                start_ms=650,
                end_ms=900,
                confidence=0.95,
                word_type="word",
            ),
            TranscriptWord(
                word_id="w_04",
                text="empezamos.",
                start_ms=950,
                end_ms=1500,
                confidence=0.99,
                word_type="word",
            ),
        ],
        full_text="Bueno, hoy ehm empezamos.",
    )

    ctx = AgentContext(
        project_id="proj-abc",
        base_timeline_version=1,
        video_duration_ms=5000,
        user_brief="Eliminar muletillas y agilizar el video.",
        transcript=transcript,
    )

    proposal = await agent.deliberate(ctx, runner=None)

    assert proposal.project_id == "proj-abc"
    assert proposal.base_timeline_version == 1
    assert proposal.reason_code == ReasonCode.REMOVE_FILLER_WORD
    assert proposal.semantic_risk == SemanticRisk.LOW
    assert proposal.confidence == 0.85
    assert len(proposal.operations) == 2
    assert proposal.operations[0].operation_type == "remove"
    assert proposal.operations[0].start_ms == 0
    assert proposal.operations[1].start_ms == 650
    assert "w_01" in proposal.evidence_refs
    assert "w_03" in proposal.evidence_refs


@pytest.mark.asyncio
async def test_injected_runner_deliberation_sync_and_async() -> None:
    """Test cognitive deliberation using injected sync and async model runners."""
    agent = NarrativeEditorAgent()
    ctx = AgentContext(
        project_id="proj-123",
        base_timeline_version=2,
        video_duration_ms=10000,
        user_brief="Hacer intro dinámica.",
    )

    # 1. Test synchronous runner injection
    def mock_sync_runner(context: AgentContext, prompt: str) -> EditorialProposal:
        assert "Senior Narrative Video Editor Agent" in prompt
        return EditorialProposal(
            proposal_id="prop-sync-001",
            project_id=context.project_id,
            base_timeline_version=context.base_timeline_version,
            scope_start_ms=0,
            scope_end_ms=4000,
            operations=[
                EditorialOperation(
                    op_id="op_trim_sync",
                    operation_type="trim",
                    target_track="video_0",
                    start_ms=0,
                    end_ms=500,
                    parameters={"reason": "Cut start silence"},
                )
            ],
            reason_code=ReasonCode.TIGHTEN_PACING,
            evidence_refs=["time:0-500ms"],
            confidence=0.95,
            semantic_risk=SemanticRisk.LOW,
            invalidated_dependencies=["subtitles"],
            idempotency_key="idem-sync-001",
        )

    prop_sync = await agent.deliberate(ctx, runner=mock_sync_runner)
    assert prop_sync.proposal_id == "prop-sync-001"
    assert prop_sync.confidence == 0.95

    # 2. Test asynchronous coroutine runner injection
    async def mock_async_runner(context: AgentContext, prompt: str) -> EditorialProposal:
        return EditorialProposal(
            proposal_id="prop-async-002",
            project_id=context.project_id,
            base_timeline_version=context.base_timeline_version,
            scope_start_ms=2000,
            scope_end_ms=6000,
            operations=[
                EditorialOperation(
                    op_id="op_move_async",
                    operation_type="move",
                    target_track="video_0",
                    start_ms=2000,
                    end_ms=4000,
                    target_start_ms=6000,
                    parameters={"reason": "Move b-roll later"},
                )
            ],
            reason_code=ReasonCode.USER_REQUEST,
            evidence_refs=["frame_0005.jpg"],
            confidence=0.90,
            semantic_risk=SemanticRisk.MEDIUM,
            invalidated_dependencies=["subtitles", "audio_mix"],
            idempotency_key="idem-async-002",
        )

    prop_async = await agent.deliberate(ctx, runner=mock_async_runner)
    assert prop_async.proposal_id == "prop-async-002"
    assert prop_async.semantic_risk == SemanticRisk.MEDIUM
    assert prop_async.operations[0].target_start_ms == 6000


@pytest.mark.asyncio
async def test_proposal_validation_rejections() -> None:
    """Test strict rejection of proposals violating domain or temporal boundaries."""
    agent = NarrativeEditorAgent()
    ctx = AgentContext(
        project_id="proj-valid",
        base_timeline_version=1,
        video_duration_ms=5000,
        user_brief="Test validations",
    )

    # 1. Test mismatched project_id rejection
    def bad_project_runner(c: AgentContext, p: str) -> EditorialProposal:
        return EditorialProposal(
            proposal_id="p1",
            project_id="wrong-proj",
            base_timeline_version=1,
            scope_start_ms=0,
            scope_end_ms=1000,
            operations=[
                EditorialOperation(
                    op_id="o1",
                    operation_type="trim",
                    target_track="video_0",
                    start_ms=0,
                    end_ms=500,
                )
            ],
            reason_code=ReasonCode.TIGHTEN_PACING,
            evidence_refs=["e1"],
            confidence=0.9,
            semantic_risk=SemanticRisk.LOW,
            invalidated_dependencies=[],
            idempotency_key="i1",
        )

    with pytest.raises(ProposalValidationError) as exc_info:
        await agent.deliberate(ctx, runner=bad_project_runner)
    assert "does not match context" in str(exc_info.value)

    # 2. Test empty evidence_refs rejection
    def no_evidence_runner(c: AgentContext, p: str) -> EditorialProposal:
        return EditorialProposal(
            proposal_id="p2",
            project_id="proj-valid",
            base_timeline_version=1,
            scope_start_ms=0,
            scope_end_ms=1000,
            operations=[
                EditorialOperation(
                    op_id="o2",
                    operation_type="trim",
                    target_track="video_0",
                    start_ms=0,
                    end_ms=500,
                )
            ],
            reason_code=ReasonCode.TIGHTEN_PACING,
            evidence_refs=[],  # Illegal!
            confidence=0.9,
            semantic_risk=SemanticRisk.LOW,
            invalidated_dependencies=[],
            idempotency_key="i2",
        )

    with pytest.raises(ProposalValidationError) as exc_info:
        await agent.deliberate(ctx, runner=no_evidence_runner)
    assert "must cite supporting evidence" in str(exc_info.value)

    # 3. Test operation exceeding video duration rejection
    def out_of_bounds_runner(c: AgentContext, p: str) -> EditorialProposal:
        return EditorialProposal(
            proposal_id="p3",
            project_id="proj-valid",
            base_timeline_version=1,
            scope_start_ms=0,
            scope_end_ms=5000,
            operations=[
                EditorialOperation(
                    op_id="o3",
                    operation_type="trim",
                    target_track="video_0",
                    start_ms=4000,
                    end_ms=9000,  # Exceeds video duration 5000ms!
                )
            ],
            reason_code=ReasonCode.TIGHTEN_PACING,
            evidence_refs=["time:9000ms"],
            confidence=0.9,
            semantic_risk=SemanticRisk.LOW,
            invalidated_dependencies=[],
            idempotency_key="i3",
        )

    with pytest.raises(ProposalValidationError) as exc_info:
        await agent.deliberate(ctx, runner=out_of_bounds_runner)
    assert "exceeds video duration" in str(exc_info.value)


@pytest.mark.asyncio
async def test_ephemeral_execution_and_isolation() -> None:
    """Test that agents are truly ephemeral and do not retain state between calls."""
    agent = NarrativeEditorAgent()
    ctx1 = AgentContext(
        project_id="proj-A",
        base_timeline_version=1,
        video_duration_ms=4000,
        user_brief="Brief A",
    )
    ctx2 = AgentContext(
        project_id="proj-B",
        base_timeline_version=5,
        video_duration_ms=8000,
        user_brief="Brief B",
    )

    prop1 = await agent.deliberate(ctx1)
    prop2 = await agent.deliberate(ctx2)

    assert prop1.project_id == "proj-A"
    assert prop2.project_id == "proj-B"
    assert prop1.base_timeline_version == 1
    assert prop2.base_timeline_version == 5
    assert prop1.proposal_id != prop2.proposal_id
    assert prop1.idempotency_key != prop2.idempotency_key
