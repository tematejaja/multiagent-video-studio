"""Cognitive Agent Layer package (ADR 0001)."""

from agents.audio_designer import (
    AUDIO_DESIGNER_SYSTEM_PROMPT,
    AudioDesignerAgent,
    AudioDesignPlan,
    AudioTrackSpec,
    DuckingRule,
)
from agents.base import AgentContext, BaseAgent
from agents.director import (
    DIRECTOR_SYSTEM_PROMPT,
    DirectorDecision,
    ProductionDirectorAgent,
    ProductionPlan,
)
from agents.exceptions import (
    AgentConcurrencyError,
    AgentDeliberationError,
    AgentError,
    AutonomyViolationError,
    ProposalValidationError,
)
from agents.narrative_editor import NARRATIVE_EDITOR_SYSTEM_PROMPT, NarrativeEditorAgent
from agents.policy import (
    AgentActivationPolicy,
    ExecutionBudget,
    PolicyEngine,
    ProjectComplexity,
)
from agents.qa_agent import QA_AGENT_SYSTEM_PROMPT, QAAgent, QAInspectionRequest
from agents.router import AgentRouter, DeliberationResults
from agents.subtitle_editor import SUBTITLE_EDITOR_SYSTEM_PROMPT, SubtitleLinguisticEditorAgent
from agents.visual_designer import (
    VISUAL_DESIGNER_SYSTEM_PROMPT,
    VisualComponentSpec,
    VisualDesignerAgent,
    VisualDesignPlan,
)

__all__ = [
    "AUDIO_DESIGNER_SYSTEM_PROMPT",
    "AgentActivationPolicy",
    "AgentConcurrencyError",
    "AgentContext",
    "AgentDeliberationError",
    "AgentError",
    "AgentRouter",
    "AudioDesignPlan",
    "AudioDesignerAgent",
    "AudioTrackSpec",
    "AutonomyViolationError",
    "BaseAgent",
    "DIRECTOR_SYSTEM_PROMPT",
    "DeliberationResults",
    "DirectorDecision",
    "DuckingRule",
    "ExecutionBudget",
    "NARRATIVE_EDITOR_SYSTEM_PROMPT",
    "NarrativeEditorAgent",
    "PolicyEngine",
    "ProductionDirectorAgent",
    "ProductionPlan",
    "ProjectComplexity",
    "ProposalValidationError",
    "QA_AGENT_SYSTEM_PROMPT",
    "QAAgent",
    "QAInspectionRequest",
    "SUBTITLE_EDITOR_SYSTEM_PROMPT",
    "SubtitleLinguisticEditorAgent",
    "VISUAL_DESIGNER_SYSTEM_PROMPT",
    "VisualComponentSpec",
    "VisualDesignPlan",
    "VisualDesignerAgent",
]
