"""Narrative Editor cognitive agent implementation (ADR 0001 / Prompt 9)."""

import inspect
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

from agents.base import AgentContext, BaseAgent
from agents.exceptions import AgentDeliberationError, ProposalValidationError
from domain.common import ReasonCode, SemanticRisk
from domain.editorial import EditorialOperation, EditorialProposal

NARRATIVE_EDITOR_SYSTEM_PROMPT = (
    "You are the Senior Narrative Video Editor Agent (Director de Montaje).\n"
    "Your role is to analyze audio transcripts, keyframes, and briefs.\n\n"
    "Key Directives:\n"
    "1. Pacing & Rhythm: Remove dead air, pauses, and filler words (e.g. 'ehm').\n"
    "2. Story Structure: Reorder or trim scenes for a logical narrative arc.\n"
    "3. Evidence-Based Editing: Every edit MUST be justified in `evidence_refs`.\n"
    "4. Immutability & Autonomy: Do NOT modify timelines directly.\n"
    "5. Risk Assessment: Score confidence (0.0 to 1.0) and evaluate risk:\n"
    "   - 'LOW': Trimming silences/fillers without changing sentence meaning.\n"
    "   - 'MEDIUM': Reordering sentences or removing redundant clauses.\n"
    "   - 'HIGH': Cutting key statements or major restructuring.\n"
    "6. Reason Codes: Use exact enum values like 'REMOVE_FILLER_WORD'."
)


class NarrativeEditorAgent(BaseAgent):
    """Narrative Editor Agent responsible for editorial pacing and story structure.

    Consumes word-level transcript and keyframes to generate validated EditorialProposals.
    Enforces maximum concurrency limit (max 2 agents) and temporal scope validation.
    """

    def __init__(self, agent_id: str = "narrative-editor") -> None:
        super().__init__(agent_id)

    async def deliberate(
        self,
        context: AgentContext,
        runner: (
            Callable[
                [AgentContext, str],
                EditorialProposal | Coroutine[Any, Any, EditorialProposal],
            ]
            | None
        ) = None,
    ) -> EditorialProposal:
        """Execute cognitive deliberation under concurrency guard to generate a proposal."""
        with self.concurrency_guard(self.agent_id):
            if runner is not None:
                try:
                    res = runner(context, NARRATIVE_EDITOR_SYSTEM_PROMPT)
                    if inspect.isawaitable(res):
                        proposal = await res
                    else:
                        proposal = res
                except Exception as exc:
                    raise AgentDeliberationError(
                        f"Runner deliberation failed: {exc}",
                        agent_id=self.agent_id,
                    ) from exc
            else:
                proposal = self._default_deliberation(context)

            self._validate_proposal(context, proposal)
            return proposal

    def _default_deliberation(self, context: AgentContext) -> EditorialProposal:
        """Fallback deterministic heuristic deliberation when no external LLM runner is injected."""
        ops: list[EditorialOperation] = []
        ev_refs: list[str] = []

        if context.transcript and context.transcript.words:
            filler_words = {"ehm", "eh", "um", "este", "bueno", "aah"}
            for w in context.transcript.words:
                clean_word = w.text.lower().strip(".,!?")
                if clean_word in filler_words and w.end_ms <= context.video_duration_ms:
                    ops.append(
                        EditorialOperation(
                            op_id=f"op_rem_{w.word_id}",
                            operation_type="remove",
                            target_track="video_0",
                            start_ms=w.start_ms,
                            end_ms=w.end_ms,
                            parameters={"reason": f"Remove filler word '{w.text}'"},
                        )
                    )
                    ev_refs.append(w.word_id)

        if not ops:
            trim_end = min(500, context.video_duration_ms // 10)
            ops.append(
                EditorialOperation(
                    op_id="op_trim_lead",
                    operation_type="trim",
                    target_track="video_0",
                    start_ms=0,
                    end_ms=trim_end,
                    parameters={"reason": "Trim initial dead air/setup time"},
                )
            )
            ev_refs.append("frame_0001.jpg" if context.keyframe_paths else "time:0ms")

        reason = ReasonCode.REMOVE_FILLER_WORD if len(ops) > 1 else ReasonCode.TIGHTEN_PACING

        return EditorialProposal(
            proposal_id=f"prop-{uuid.uuid4().hex[:8]}",
            project_id=context.project_id,
            base_timeline_version=context.base_timeline_version,
            scope_start_ms=0,
            scope_end_ms=min(context.video_duration_ms, 10000),
            operations=ops,
            reason_code=reason,
            evidence_refs=ev_refs,
            confidence=0.85,
            semantic_risk=SemanticRisk.LOW,
            invalidated_dependencies=["subtitles", "audio_mix"],
            idempotency_key=f"idem-ne-{context.base_timeline_version}-{uuid.uuid4().hex[:6]}",
        )

    def _validate_proposal(self, context: AgentContext, proposal: EditorialProposal) -> None:
        """Validate that the generated proposal adheres to domain and temporal limits."""
        if proposal.project_id != context.project_id:
            raise ProposalValidationError(
                f"Proposal project_id '{proposal.project_id}' does not match "
                f"context '{context.project_id}'.",
                agent_id=self.agent_id,
            )

        if proposal.base_timeline_version != context.base_timeline_version:
            raise ProposalValidationError(
                f"Proposal version '{proposal.base_timeline_version}' does not match "
                f"context '{context.base_timeline_version}'.",
                agent_id=self.agent_id,
            )

        if not proposal.evidence_refs:
            raise ProposalValidationError(
                "Proposal must cite supporting evidence in evidence_refs.",
                agent_id=self.agent_id,
            )

        if proposal.scope_end_ms > context.video_duration_ms:
            raise ProposalValidationError(
                f"Proposal scope_end_ms ({proposal.scope_end_ms}) exceeds video duration "
                f"({context.video_duration_ms}ms).",
                agent_id=self.agent_id,
            )

        for op in proposal.operations:
            if op.end_ms > context.video_duration_ms:
                raise ProposalValidationError(
                    f"Operation '{op.op_id}' end_ms ({op.end_ms}) exceeds video duration "
                    f"({context.video_duration_ms}ms).",
                    agent_id=self.agent_id,
                )
