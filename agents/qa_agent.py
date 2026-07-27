"""QA Agent for blind multi-level quality assessment (ADR 0001 / Phase 7).

Responsible for evaluating technical, semantic, linguistic, and perceptual quality.
Enforces Quality Gate 7 (detecting and rejecting negation removals in subtitles).
Enforces system-wide concurrency guard (max 2 reasoning agents).
"""

import inspect
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agents.base import AgentContext, BaseAgent
from agents.exceptions import AgentDeliberationError
from domain.qa import QAAssessment
from workers.qa_worker import QAWorker

QA_AGENT_SYSTEM_PROMPT = (
    "You are the QA Agent for an AI-assisted audiovisual studio. Your responsibilities:\n"
    "1. Conduct blind quality evaluations across technical, semantic, linguistic, "
    "and perceptual dimensions.\n"
    "2. NEVER allow negation removals or meaning alterations between source and display text.\n"
    "3. Flag subtitle bounding box collisions and readability issues (CPS > 20, line > 42 chars).\n"
    "4. Escalate to human review whenever overall_passed is False or semantic risk is HIGH.\n"
)


class QAInspectionRequest(BaseModel):
    """Input request specification for the QAAgent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    target_artifact_uri: str = Field(..., description="URI of the artifact to inspect.")
    source_text: str = Field("", description="Original verbatim transcript text.")
    display_text: str = Field("", description="Edited display text for subtitles.")
    width: int = Field(1920, description="Video width in pixels.")
    height: int = Field(1080, description="Video height in pixels.")
    codec: str = Field("h264", description="Media codec.")
    loudness_lufs: float | None = Field(-23.0, description="Measured integrated loudness LUFS.")
    true_peak_dbfs: float | None = Field(-1.5, description="Measured true peak dBFS.")


class QAAgent(BaseAgent):
    """Cognitive agent responsible for blind multi-level quality assessment."""

    def __init__(self, agent_id: str = "qa-agent") -> None:
        super().__init__(agent_id=agent_id)

    def deliberate(
        self,
        context: AgentContext,
        request: QAInspectionRequest,
        subtitles: list[Any] | None = None,
        visual_overlays: list[Any] | None = None,
        runner: Any | None = None,
    ) -> QAAssessment:
        """Perform QA evaluation and generate an authoritative QAAssessment report.

        Enforces concurrency limit (max 2 reasoning agents) and Quality Gate 7.
        """
        with self.concurrency_guard(self.agent_id):
            try:
                if runner is not None:
                    if inspect.iscoroutinefunction(runner):
                        import asyncio

                        result = asyncio.run(runner(context, request))
                    else:
                        result = runner(context, request)

                    if isinstance(result, QAAssessment):
                        return result
                    raise AgentDeliberationError(
                        f"Runner returned invalid type {type(result)}, expected QAAssessment."
                    )

                # Default deterministic deliberation via QAWorker
                assessment = QAWorker.run_full_assessment(
                    project_id=context.project_id,
                    timeline_version=context.base_timeline_version,
                    target_artifact_uri=request.target_artifact_uri,
                    source_text=request.source_text,
                    display_text=request.display_text,
                    subtitles=subtitles,
                    visual_overlays=visual_overlays,
                    width=request.width,
                    height=request.height,
                    codec=request.codec,
                    loudness_lufs=request.loudness_lufs,
                    true_peak_dbfs=request.true_peak_dbfs,
                )

                # Override agent name to reflect cognitive agent execution
                assessment.qa_agent = self.agent_id
                return assessment

            except Exception as e:
                if isinstance(e, AgentDeliberationError):
                    raise
                raise AgentDeliberationError(f"QAAgent deliberation failed: {e}") from e
