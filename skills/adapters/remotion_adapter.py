"""Official upstream Remotion suite adapter (ADR 0003).

Enforces thin contract translation, strict security boundaries,
and programmatic React composition patterns per Rule 13 and Gate 5.
"""

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from domain.common import DomainBaseModel
from skills.adapters.exceptions import (
    RemotionValidationError,
    SkillNotAvailableError,
)
from skills.registry.loader import get_skill_by_id


class RemotionTemplateInput(DomainBaseModel):
    """Input contract for programmatic React composition via Remotion."""

    project_id: str = Field(..., description="Project unique ID.")
    template_name: Literal[
        "SplitScreen", "NarratorPiP", "AnimatedBackground", "LogoWatermark", "TitleIntro"
    ] = Field(..., description="Name of the React composition template.")
    props: dict[str, Any] = Field(
        default_factory=dict, description="Data-driven props passed to the composition."
    )
    fps: int = Field(30, gt=0, le=120, description="Frames per second.")
    width: int = Field(1920, gt=0, description="Video width in pixels.")
    height: int = Field(1080, gt=0, description="Video height in pixels.")
    duration_in_frames: int = Field(..., gt=0, description="Total duration in frames.")
    protected_texts: list[str] = Field(
        default_factory=list,
        description="List of approved verbatim strings in props that must remain immutable.",
    )


class RemotionTemplateOutput(DomainBaseModel):
    """Output contract for prepared Remotion template specification."""

    skill_id: str = Field("remotion", frozen=True)
    composition_id: str = Field(..., description="Unique composition ID.")
    project_id: str = Field(..., description="Project unique ID.")
    template_name: str = Field(..., description="Template component name.")
    verified_props: dict[str, Any] = Field(..., description="Verified immutable props dictionary.")
    jsx_spec: str = Field(..., description="Serialized JSX/JSON composition specification.")
    duration_ms: int = Field(..., gt=0, description="Duration in milliseconds.")
    is_verified_immutable: bool = Field(True, description="True if text immutability verified.")


class RemotionRenderInput(DomainBaseModel):
    """Input contract for rendering a Remotion composition."""

    project_id: str = Field(..., description="Project unique ID.")
    composition_id: str = Field(..., description="ID of the prepared composition.")
    output_format: Literal["mp4", "webm", "prores", "png-sequence"] = Field(
        "mp4", description="Output container format."
    )
    concurrency_limit: int = Field(2, gt=0, description="CPU concurrency guard for local worker.")


class RemotionRenderOutput(DomainBaseModel):
    """Output contract after Remotion render execution."""

    skill_id: str = Field("remotion-render", frozen=True)
    composition_id: str = Field(..., description="Unique composition ID.")
    output_path: str = Field(..., description="Absolute or relative path to rendered file.")
    render_status: Literal["completed", "simulated"] = Field(
        "simulated", description="Status of the render job."
    )
    duration_ms: int = Field(..., ge=0, description="Execution duration in ms.")


class RemotionAdapter:
    """Thin adapter for Remotion skills (ADR 0003).

    Enforces contract translation, availability checks, and absolute
    immutability of approved text props per Rule 12 & Rule 13.
    """

    def __init__(self, workspace_root: Path | None = None) -> None:
        self.workspace_root = workspace_root or Path.cwd()
        self.verified_skills: set[str] = set()

    def verify_skill_availability(self, skill_id: str = "remotion") -> bool:
        """Verify that an upstream skill is registered and requires an adapter in the catalog."""
        try:
            entry = get_skill_by_id(skill_id)
            if (
                entry is None
                or not entry.adapter_required
                or entry.adapter_id != "remotion-adapter"
            ):
                raise SkillNotAvailableError(
                    f"Skill '{skill_id}' does not specify 'remotion-adapter' as "
                    "required or is not registered.",
                    skill_id=skill_id,
                )
            self.verified_skills.add(skill_id)
            return True
        except KeyError as exc:
            raise SkillNotAvailableError(
                f"Upstream skill '{skill_id}' is not registered in the catalog.",
                skill_id=skill_id,
            ) from exc

    @staticmethod
    def verify_text_props_immutability(protected_texts: list[str], props_json_str: str) -> bool:
        """Strict Rule 12 check: verify all protected texts are present verbatim in props."""
        for text in protected_texts:
            if text and text not in props_json_str:
                raise RemotionValidationError(
                    "CRITICAL (Rule 12): Text immutability violation. "
                    f"Protected text '{text}' not found verbatim in Remotion props."
                )
        return True

    def prepare_template_composition(
        self, input_data: RemotionTemplateInput
    ) -> RemotionTemplateOutput:
        """Prepare and validate a programmatic Remotion React composition specification."""
        self.verify_skill_availability("remotion")

        duration_ms = int((input_data.duration_in_frames / input_data.fps) * 1000)
        comp_id = f"remotion_{input_data.template_name.lower()}_{input_data.project_id}"

        # Serialize props to check immutability
        props_str = json.dumps(input_data.props, ensure_ascii=False)
        self.verify_text_props_immutability(input_data.protected_texts, props_str)

        jsx_spec = (
            f'<Composition id="{comp_id}" component={{{input_data.template_name}}} '
            f"durationInFrames={{{input_data.duration_in_frames}}} fps={{{input_data.fps}}} "
            f"width={{{input_data.width}}} height={{{input_data.height}}} "
            f"defaultProps={{{props_str}}} />"
        )

        return RemotionTemplateOutput(
            composition_id=comp_id,
            project_id=input_data.project_id,
            template_name=input_data.template_name,
            verified_props=input_data.props,
            jsx_spec=jsx_spec,
            duration_ms=duration_ms,
            is_verified_immutable=True,
        )

    def render_composition(self, input_data: RemotionRenderInput) -> RemotionRenderOutput:
        """Execute or simulate rendering of a prepared Remotion composition."""
        self.verify_skill_availability("remotion-render")

        # Enforce concurrency limit in local render workspace
        if input_data.concurrency_limit > 4:
            raise RemotionValidationError("concurrency_limit cannot exceed 4 for local rendering.")

        out_dir = self.workspace_root / ".media" / "renders" / input_data.project_id
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{input_data.composition_id}.{input_data.output_format}"

        # In a real environment without GUI/Node CLI we return a deterministic simulated result
        return RemotionRenderOutput(
            composition_id=input_data.composition_id,
            output_path=str(out_path.resolve()),
            render_status="simulated",
            duration_ms=500,
        )
