"""Policy Engine and Execution Budgets for Control Plane (ADR 0001 / Phase 6).

Evaluates project complexity, enforces resource limits (tokens, agent calls,
concurrency, render minutes), and determines dynamic agent activation policies
to conserve compute budget (Quality Gate 6).
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ProjectComplexity(StrEnum):
    """Categorized project complexity levels."""

    SIMPLE_CUT = "simple_cut"
    STANDARD_EDIT = "standard_edit"
    COMPLEX_MULTILAYER = "complex_multilayer"


class ExecutionBudget(BaseModel):
    """Resource limits and budgets for a project workflow execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_reasoning_tokens: int = Field(
        100_000, gt=0, description="Maximum total LLM reasoning tokens."
    )
    max_agent_calls: int = Field(
        15, gt=0, description="Maximum number of agent deliberation invocations."
    )
    max_concurrent_agents: int = Field(
        2, le=2, gt=0, description="Strict limit on concurrent reasoning agents (ADR 0001)."
    )
    max_render_minutes: int = Field(
        30, gt=0, description="Maximum allowed media rendering CPU minutes."
    )


class AgentActivationPolicy(BaseModel):
    """Deterministic decision on which cognitive agents to activate for a task."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    complexity: ProjectComplexity = Field(..., description="Evaluated project complexity.")
    activate_narrative_editor: bool = Field(
        True, description="Whether to invoke NarrativeEditorAgent."
    )
    activate_subtitle_editor: bool = Field(
        True, description="Whether to invoke SubtitleLinguisticEditorAgent."
    )
    activate_visual_designer: bool = Field(
        True, description="Whether to invoke VisualDesignerAgent."
    )
    activate_audio_designer: bool = Field(True, description="Whether to invoke AudioDesignerAgent.")
    activate_qa_agent: bool = Field(True, description="Whether to invoke QAAgent for blind review.")
    activate_finishing_specialist: bool = Field(
        False, description="Whether to invoke FinishingSpecialistAgent for final polish."
    )
    rationale: str = Field(
        ..., description="Explanation of why certain agents were activated or skipped."
    )


class PolicyEngine:
    """Control Plane policy engine for budget checking and dynamic agent activation."""

    @staticmethod
    def evaluate_complexity(
        user_brief: str,
        has_graphics: bool = False,
        has_multitrack_audio: bool = False,
    ) -> ProjectComplexity:
        """Evaluate project complexity deterministically from brief and technical indicators."""
        brief_lower = user_brief.lower()

        # Check for explicit simple cut keywords or absence of graphics/multitrack
        if (
            not has_graphics
            and not has_multitrack_audio
            and any(
                keyword in brief_lower
                for keyword in (
                    "corte directo",
                    "simple cut",
                    "corte simple",
                    "sin gráficos",
                    "sin música",
                )
            )
        ):
            return ProjectComplexity.SIMPLE_CUT

        if (
            has_graphics
            and has_multitrack_audio
            or any(
                keyword in brief_lower
                for keyword in ("complej", "complex", "multicapa", "cinematic", "series")
            )
        ):
            return ProjectComplexity.COMPLEX_MULTILAYER

        return ProjectComplexity.STANDARD_EDIT

    @classmethod
    def get_activation_policy(cls, complexity: ProjectComplexity) -> AgentActivationPolicy:
        """Get the deterministic agent activation policy for a given complexity level.

        Satisfies Quality Gate 6: simple videos do not activate the full suite of agents.
        """
        if complexity == ProjectComplexity.SIMPLE_CUT:
            return AgentActivationPolicy(
                complexity=complexity,
                activate_narrative_editor=True,
                activate_subtitle_editor=True,
                activate_visual_designer=False,  # Skip visual graphics (conserve compute)
                activate_audio_designer=False,  # Skip complex audio mixing (conserve compute)
                activate_qa_agent=True,
                activate_finishing_specialist=False,
                rationale=(
                    "Simple video (direct cut without complex graphics or multitrack "
                    "audio): dynamically skipping Visual Designer and Audio Designer "
                    "agents to conserve compute budget (Quality Gate 6 / ADR 0001)."
                ),
            )
        elif complexity == ProjectComplexity.COMPLEX_MULTILAYER:
            return AgentActivationPolicy(
                complexity=complexity,
                activate_narrative_editor=True,
                activate_subtitle_editor=True,
                activate_visual_designer=True,
                activate_audio_designer=True,
                activate_qa_agent=True,
                activate_finishing_specialist=True,
                rationale=(
                    "Complex multilayer project: activating full suite of agents "
                    "including Finishing Specialist."
                ),
            )
        else:
            return AgentActivationPolicy(
                complexity=complexity,
                activate_narrative_editor=True,
                activate_subtitle_editor=True,
                activate_visual_designer=True,
                activate_audio_designer=True,
                activate_qa_agent=True,
                activate_finishing_specialist=False,
                rationale=(
                    "Standard edit project: activating primary editorial, visual, "
                    "audio, and QA agents."
                ),
            )
