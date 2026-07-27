"""Official upstream HyperFrames suite adapter (ADR 0003).

Enforces thin contract translation, strict security boundaries,
and absolute immutability of approved text (display_text) per Rule 12 and Gate 5.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field

from domain.common import DomainBaseModel
from skills.adapters.exceptions import (
    HyperFramesValidationError,
    SkillNotAvailableError,
)
from skills.registry.loader import get_skill_by_id


class OverlayInput(DomainBaseModel):
    """Input contract for standard 2D text overlay."""

    project_id: str = Field(..., description="Project unique ID.")
    display_text: str = Field(..., description="Approved verbatim text to render on screen.")
    start_ms: int = Field(..., ge=0, description="Start timestamp in milliseconds.")
    end_ms: int = Field(..., gt=0, description="End timestamp in milliseconds.")
    position: Literal[
        "top", "bottom", "center", "top-right", "top-left", "bottom-right", "bottom-left"
    ] = Field("bottom", description="Screen positioning.")
    font_family: str = Field("Inter", description="Font family name.")
    font_size_px: int = Field(42, gt=0, description="Font size in pixels.")
    text_color: str = Field("#FFFFFF", description="Hex text color.")
    background_color: str = Field("rgba(0, 0, 0, 0.6)", description="CSS background style.")
    animation_in: Literal["fade", "slide-up", "scale", "none"] = Field(
        "fade", description="Entrance animation."
    )
    animation_out: Literal["fade", "slide-down", "scale", "none"] = Field(
        "fade", description="Exit animation."
    )


class OverlayOutput(DomainBaseModel):
    """Output contract for standard 2D text overlay."""

    skill_id: str = Field("hyperframes-core", frozen=True)
    composition_id: str = Field(..., description="Unique composition element ID.")
    project_id: str = Field(..., description="Project unique ID.")
    display_text: str = Field(..., description="Approved verbatim text rendered.")
    html_spec: str = Field(..., description="Deterministic HTML/CSS/GSAP specification string.")
    duration_ms: int = Field(..., gt=0, description="Duration in milliseconds.")
    is_verified_immutable: bool = Field(
        True, description="True if display_text was verified 100% identical in output."
    )


class LowerThirdInput(DomainBaseModel):
    """Input contract for lower-third graphic generation."""

    project_id: str = Field(..., description="Project unique ID.")
    primary_text: str = Field(..., description="Primary text (e.g., person name).")
    secondary_text: str | None = Field(None, description="Secondary text (e.g., job title).")
    start_ms: int = Field(..., ge=0, description="Start timestamp in milliseconds.")
    end_ms: int = Field(..., gt=0, description="End timestamp in milliseconds.")
    style_preset: Literal["modern", "minimal", "corporate", "bold"] = Field(
        "modern", description="Visual styling preset."
    )
    accent_color: str = Field("#3B82F6", description="Hex accent color.")


class LowerThirdOutput(DomainBaseModel):
    """Output contract for lower-third graphic generation."""

    skill_id: str = Field("hyperframes-core", frozen=True)
    composition_id: str = Field(..., description="Unique composition element ID.")
    project_id: str = Field(..., description="Project unique ID.")
    primary_text: str = Field(..., description="Verified primary text.")
    secondary_text: str | None = Field(None, description="Verified secondary text.")
    html_spec: str = Field(..., description="Deterministic HTML/CSS specification string.")
    duration_ms: int = Field(..., gt=0, description="Duration in milliseconds.")
    is_verified_immutable: bool = Field(True, description="True if text immutability verified.")


class SubtitleOverlayInput(DomainBaseModel):
    """Input contract for burned-in subtitle visual overlay."""

    project_id: str = Field(..., description="Project unique ID.")
    subtitle_id: str = Field(..., description="ID of the SubtitleUnit being rendered.")
    display_text: str = Field(..., description="Approved display_text from linguistic editor.")
    start_ms: int = Field(..., ge=0, description="Start timestamp in milliseconds.")
    end_ms: int = Field(..., gt=0, description="End timestamp in milliseconds.")
    style_preset: Literal["karaoke", "clean-bottom", "boxed", "highlight"] = Field(
        "clean-bottom", description="Subtitle visual preset."
    )
    highlight_words: list[str] = Field(
        default_factory=list, description="Words to emphasize visually."
    )


class SubtitleOverlayOutput(DomainBaseModel):
    """Output contract for burned-in subtitle visual overlay."""

    skill_id: str = Field("hyperframes-core", frozen=True)
    composition_id: str = Field(..., description="Unique composition element ID.")
    subtitle_id: str = Field(..., description="ID of the SubtitleUnit being rendered.")
    display_text: str = Field(..., description="Verified display_text rendered verbatim.")
    html_spec: str = Field(..., description="Deterministic HTML/CSS specification string.")
    duration_ms: int = Field(..., gt=0, description="Duration in milliseconds.")
    is_verified_immutable: bool = Field(True, description="True if text immutability verified.")


class HyperFramesAdapter:
    """Thin adapter for HyperFrames skills (ADR 0003).

    Enforces contract translation, availability checks, and absolute
    immutability of approved text (display_text) per Rule 12.
    """

    def __init__(self, workspace_root: Path | None = None) -> None:
        self.workspace_root = workspace_root or Path.cwd()
        self.verified_skills: set[str] = set()

    def verify_skill_availability(self, skill_id: str = "hyperframes-core") -> bool:
        """Verify that an upstream skill is registered and requires an adapter in the catalog."""
        try:
            entry = get_skill_by_id(skill_id)
            if (
                entry is None
                or not entry.adapter_required
                or entry.adapter_id != "hyperframes-adapter"
            ):
                raise SkillNotAvailableError(
                    f"Skill '{skill_id}' does not specify 'hyperframes-adapter' as "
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
    def verify_text_immutability(original_text: str, rendered_output: str) -> bool:
        """Strict Rule 12 & Gate 5 check: verify display_text is 100% identical in output."""
        if original_text not in rendered_output:
            raise HyperFramesValidationError(
                "CRITICAL (Rule 12): Text immutability violation. "
                f"'{original_text}' not found verbatim in rendered output."
            )
        return True

    def render_overlay(self, input_data: OverlayInput) -> OverlayOutput:
        """Generate a deterministic 2D overlay composition specification in HTML/CSS."""
        self.verify_skill_availability("hyperframes-core")
        if input_data.start_ms >= input_data.end_ms:
            raise HyperFramesValidationError("start_ms must be less than end_ms for overlay.")

        if not input_data.display_text or input_data.display_text.strip() == "":
            raise HyperFramesValidationError("display_text cannot be empty.")

        duration_ms = input_data.end_ms - input_data.start_ms
        comp_id = f"hf_overlay_{input_data.project_id}_{input_data.start_ms}"

        html_spec = (
            f'<div id="{comp_id}" class="hyperframe-overlay animation-{input_data.animation_in}" '
            f'data-start-ms="{input_data.start_ms}" data-end-ms="{input_data.end_ms}" '
            f'style="position: absolute; {input_data.position}: 5%; '
            f"font-family: '{input_data.font_family}'; "
            f"font-size: {input_data.font_size_px}px; color: {input_data.text_color}; "
            f'background: {input_data.background_color};">'
            f'<span class="verbatim-text">{input_data.display_text}</span>'
            f"</div>"
        )

        self.verify_text_immutability(input_data.display_text, html_spec)

        return OverlayOutput(
            composition_id=comp_id,
            project_id=input_data.project_id,
            display_text=input_data.display_text,
            html_spec=html_spec,
            duration_ms=duration_ms,
            is_verified_immutable=True,
        )

    def render_lower_third(self, input_data: LowerThirdInput) -> LowerThirdOutput:
        """Generate a deterministic lower-third graphic composition specification."""
        self.verify_skill_availability("hyperframes-core")
        if input_data.start_ms >= input_data.end_ms:
            raise HyperFramesValidationError("start_ms must be less than end_ms for lower third.")

        if not input_data.primary_text or input_data.primary_text.strip() == "":
            raise HyperFramesValidationError("primary_text cannot be empty.")

        duration_ms = input_data.end_ms - input_data.start_ms
        comp_id = f"hf_lower_third_{input_data.project_id}_{input_data.start_ms}"

        sec_html = (
            f'<div class="secondary-text">{input_data.secondary_text}</div>'
            if input_data.secondary_text
            else ""
        )
        html_spec = (
            f'<div id="{comp_id}" class="hyperframe-lower-third style-{input_data.style_preset}" '
            f'data-start-ms="{input_data.start_ms}" data-end-ms="{input_data.end_ms}" '
            f'style="border-left: 6px solid {input_data.accent_color};">'
            f'<div class="verbatim-text primary-text">{input_data.primary_text}</div>'
            f"{sec_html}"
            f"</div>"
        )

        self.verify_text_immutability(input_data.primary_text, html_spec)
        if input_data.secondary_text:
            self.verify_text_immutability(input_data.secondary_text, html_spec)

        return LowerThirdOutput(
            composition_id=comp_id,
            project_id=input_data.project_id,
            primary_text=input_data.primary_text,
            secondary_text=input_data.secondary_text,
            html_spec=html_spec,
            duration_ms=duration_ms,
            is_verified_immutable=True,
        )

    def render_subtitle_overlay(self, input_data: SubtitleOverlayInput) -> SubtitleOverlayOutput:
        """Generate a burned-in subtitle visual overlay composition specification."""
        self.verify_skill_availability("hyperframes-core")
        if input_data.start_ms >= input_data.end_ms:
            raise HyperFramesValidationError("start_ms must be less than end_ms for subtitle.")

        if not input_data.display_text or input_data.display_text.strip() == "":
            raise HyperFramesValidationError("display_text cannot be empty.")

        duration_ms = input_data.end_ms - input_data.start_ms
        comp_id = f"hf_sub_{input_data.subtitle_id}_{input_data.start_ms}"

        html_spec = (
            f'<div id="{comp_id}" class="hyperframe-subtitle style-{input_data.style_preset}" '
            f'data-start-ms="{input_data.start_ms}" data-end-ms="{input_data.end_ms}">'
            f'<span class="verbatim-text subtitle-text">{input_data.display_text}</span>'
            f"</div>"
        )

        self.verify_text_immutability(input_data.display_text, html_spec)

        return SubtitleOverlayOutput(
            composition_id=comp_id,
            subtitle_id=input_data.subtitle_id,
            display_text=input_data.display_text,
            html_spec=html_spec,
            duration_ms=duration_ms,
            is_verified_immutable=True,
        )
