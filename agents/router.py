"""Agent Deliberation Router for Control Plane (ADR 0001 / Phase 6).

Routes tasks to appropriate cognitive agents based on the AgentActivationPolicy
produced by PolicyEngine, dynamically skipping unneeded agents to conserve
compute budget (Quality Gate 6).
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agents.audio_designer import AudioDesignerAgent
from agents.base import AgentContext
from agents.exceptions import AgentError
from agents.narrative_editor import NarrativeEditorAgent
from agents.policy import AgentActivationPolicy
from agents.subtitle_editor import SubtitleLinguisticEditorAgent
from agents.visual_designer import VisualDesignerAgent
from domain.subtitles import SubtitleUnit


class DeliberationResults(BaseModel):
    """Aggregated outputs from cognitive agent deliberations."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    project_id: str = Field(..., description="Project identifier.")
    timeline_version: str = Field(..., description="Base timeline version.")
    narrative_proposal: Any | None = Field(None, description="Proposal from NarrativeEditorAgent.")
    subtitle_proposal: Any | None = Field(
        None, description="Proposal from SubtitleLinguisticEditorAgent."
    )
    visual_plan: Any | None = Field(None, description="Plan from VisualDesignerAgent.")
    audio_plan: Any | None = Field(None, description="Plan from AudioDesignerAgent.")
    activated_agents: list[str] = Field(default_factory=list, description="List of agents run.")
    skipped_agents: list[str] = Field(default_factory=list, description="List of agents skipped.")


class AgentRouter:
    """Dispatches tasks to cognitive agents based on activation policy."""

    def __init__(
        self,
        narrative_editor: NarrativeEditorAgent | None = None,
        subtitle_editor: SubtitleLinguisticEditorAgent | None = None,
        visual_designer: VisualDesignerAgent | None = None,
        audio_designer: AudioDesignerAgent | None = None,
    ) -> None:
        self.narrative_editor = narrative_editor or NarrativeEditorAgent()
        self.subtitle_editor = subtitle_editor or SubtitleLinguisticEditorAgent()
        self.visual_designer = visual_designer or VisualDesignerAgent()
        self.audio_designer = audio_designer or AudioDesignerAgent()

    async def route_and_deliberate(
        self,
        context: AgentContext,
        policy: AgentActivationPolicy,
        runners: dict[str, Any] | None = None,
        target_subtitle_units: list[SubtitleUnit] | None = None,
    ) -> DeliberationResults:
        """Execute agent deliberations sequentially or within concurrency limits based on policy.

        Dynamically skips agents not enabled in policy to conserve compute (Quality Gate 6).
        """
        runners = runners or {}
        target_subtitle_units = target_subtitle_units or []
        activated = []
        skipped = []

        narrative_res = None
        subtitle_res = None
        visual_res = None
        audio_res = None

        try:
            # 1. Narrative Editor
            if policy.activate_narrative_editor:
                activated.append("narrative-editor")
                narrative_res = await self.narrative_editor.deliberate(
                    context, runner=runners.get("narrative-editor")
                )
            else:
                skipped.append("narrative-editor")

            # 2. Subtitle Editor
            if policy.activate_subtitle_editor:
                activated.append("subtitle-linguistic-editor")
                subtitle_res = await self.subtitle_editor.deliberate(
                    context,
                    target_subtitle_units,
                    runner=runners.get("subtitle-linguistic-editor"),
                )
            else:
                skipped.append("subtitle-linguistic-editor")

            # 3. Visual Designer (skipped for simple cut projects)
            if policy.activate_visual_designer:
                activated.append("visual-designer")
                visual_res = await self.visual_designer.deliberate(
                    context, runner=runners.get("visual-designer")
                )
            else:
                skipped.append("visual-designer")

            # 4. Audio Designer (skipped for simple cut projects)
            if policy.activate_audio_designer:
                activated.append("audio-designer")
                audio_res = await self.audio_designer.deliberate(
                    context, runner=runners.get("audio-designer")
                )
            else:
                skipped.append("audio-designer")

            return DeliberationResults(
                project_id=context.project_id,
                timeline_version=str(context.base_timeline_version),
                narrative_proposal=narrative_res,
                subtitle_proposal=subtitle_res,
                visual_plan=visual_res,
                audio_plan=audio_res,
                activated_agents=activated,
                skipped_agents=skipped,
            )
        except Exception as exc:
            if isinstance(exc, AgentError):
                raise
            raise AgentError(f"AgentRouter dispatch failed: {exc}") from exc
