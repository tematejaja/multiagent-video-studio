"""Tests for visual rendering adapters (HyperFrames, Remotion, and Visual Router).

Verifies ADR 0003 compliance, deterministic composition generation,
and strict text immutability per Rule 12 and Quality Gate 5.
"""

import pytest

from skills.adapters.exceptions import (
    HyperFramesValidationError,
    RemotionValidationError,
    SkillNotAvailableError,
)
from skills.adapters.hyperframes_adapter import (
    HyperFramesAdapter,
    LowerThirdInput,
    OverlayInput,
    SubtitleOverlayInput,
)
from skills.adapters.remotion_adapter import (
    RemotionAdapter,
    RemotionRenderInput,
    RemotionTemplateInput,
)
from skills.adapters.visual_router import VisualSkillRouter, VisualTaskType


def test_hyperframes_availability_verification() -> None:
    """Verify official HyperFrames skill availability check against registry."""
    adapter = HyperFramesAdapter()
    assert adapter.verify_skill_availability("hyperframes-core") is True
    assert adapter.verify_skill_availability("hyperframes-creative") is True
    assert "hyperframes-core" in adapter.verified_skills

    with pytest.raises(SkillNotAvailableError):
        adapter.verify_skill_availability("non-existent-skill")


def test_hyperframes_overlay_generation() -> None:
    """Verify deterministic 2D overlay specification generation."""
    adapter = HyperFramesAdapter()
    input_data = OverlayInput(
        project_id="proj_vf_01",
        display_text="Texto oficial aprobado por editor",
        start_ms=1000,
        end_ms=4000,
        position="bottom",
        font_family="Outfit",
    )
    output = adapter.render_overlay(input_data)

    assert output.skill_id == "hyperframes-core"
    assert output.composition_id == "hf_overlay_proj_vf_01_1000"
    assert output.duration_ms == 3000
    assert output.is_verified_immutable is True
    assert "Texto oficial aprobado por editor" in output.html_spec
    assert "font-family: 'Outfit'" in output.html_spec


def test_hyperframes_lower_third_generation() -> None:
    """Verify lower-third graphic specification with primary and secondary texts."""
    adapter = HyperFramesAdapter()
    input_data = LowerThirdInput(
        project_id="proj_vf_02",
        primary_text="Dra. Elena Rostova",
        secondary_text="Directora de Investigación Audiovisual",
        start_ms=2000,
        end_ms=7000,
        style_preset="modern",
    )
    output = adapter.render_lower_third(input_data)

    assert output.composition_id == "hf_lower_third_proj_vf_02_2000"
    assert output.duration_ms == 5000
    assert "Dra. Elena Rostova" in output.html_spec
    assert "Directora de Investigación Audiovisual" in output.html_spec
    assert "style-modern" in output.html_spec


def test_hyperframes_subtitle_immutability_rule12_gate5() -> None:
    """Strict test for Quality Gate 5: display_text immutability in subtitles."""
    adapter = HyperFramesAdapter()
    sub_input = SubtitleOverlayInput(
        project_id="proj_vf_03",
        subtitle_id="sub_101",
        display_text="El ritmo visual debe ser constante.",
        start_ms=500,
        end_ms=2500,
        style_preset="clean-bottom",
    )
    output = adapter.render_subtitle_overlay(sub_input)
    assert output.display_text == "El ritmo visual debe ser constante."
    assert output.is_verified_immutable is True
    assert "El ritmo visual debe ser constante." in output.html_spec

    # Test tampering detection (Rule 12 enforcement)
    with pytest.raises(HyperFramesValidationError, match="Text immutability violation"):
        HyperFramesAdapter.verify_text_immutability(
            "El ritmo visual debe ser constante.",
            "<div class='sub'>El ritmo visual fue mutado ilícitamente.</div>",
        )

    # Test invalid empty text
    with pytest.raises(HyperFramesValidationError, match="display_text cannot be empty"):
        adapter.render_overlay(
            OverlayInput(
                project_id="p1",
                display_text="   ",
                start_ms=0,
                end_ms=1000,
            )
        )


def test_remotion_availability_verification() -> None:
    """Verify official Remotion skill availability check against registry."""
    adapter = RemotionAdapter()
    assert adapter.verify_skill_availability("remotion") is True
    assert adapter.verify_skill_availability("remotion-render") is True


def test_remotion_template_preparation() -> None:
    """Verify programmatic React template composition preparation in Remotion."""
    adapter = RemotionAdapter()
    props_payload = {
        "leftVideoUrl": "file:///workspace/proxy_a.mp4",
        "rightVideoUrl": "file:///workspace/proxy_b.mp4",
        "titleText": "Debate de Arquitectura 2026",
    }
    input_data = RemotionTemplateInput(
        project_id="proj_rem_01",
        template_name="SplitScreen",
        props=props_payload,
        fps=30,
        duration_in_frames=150,
        protected_texts=["Debate de Arquitectura 2026"],
    )
    output = adapter.prepare_template_composition(input_data)

    assert output.skill_id == "remotion"
    assert output.composition_id == "remotion_splitscreen_proj_rem_01"
    assert output.duration_ms == 5000  # 150 frames @ 30fps = 5s
    assert output.is_verified_immutable is True
    assert "Debate de Arquitectura 2026" in output.jsx_spec
    assert "SplitScreen" in output.jsx_spec


def test_remotion_immutability_rule12_gate5() -> None:
    """Strict test for Quality Gate 5: protected text verification in Remotion props."""
    adapter = RemotionAdapter()
    with pytest.raises(RemotionValidationError, match="Text immutability violation"):
        adapter.prepare_template_composition(
            RemotionTemplateInput(
                project_id="proj_rem_02",
                template_name="NarratorPiP",
                props={"title": "Título Modificado"},
                duration_in_frames=90,
                protected_texts=["Título Oficial Aprobado"],
            )
        )


def test_remotion_render_concurrency_guard() -> None:
    """Verify concurrency limit guard when rendering Remotion compositions."""
    adapter = RemotionAdapter()
    with pytest.raises(RemotionValidationError, match="concurrency_limit cannot exceed 4"):
        adapter.render_composition(
            RemotionRenderInput(
                project_id="proj_rem_03",
                composition_id="comp_999",
                concurrency_limit=8,
            )
        )

    # Valid concurrency should simulate cleanly
    valid_out = adapter.render_composition(
        RemotionRenderInput(
            project_id="proj_rem_03",
            composition_id="comp_001",
            concurrency_limit=2,
        )
    )
    assert valid_out.render_status == "simulated"
    assert "comp_001.mp4" in valid_out.output_path


def test_visual_skill_router_quality_gate_5() -> None:
    """Verify deterministic routing between Remotion and HyperFrames (Quality Gate 5)."""
    # Standard lightweight 2D graphics -> HyperFrames
    assert VisualSkillRouter.route_task(VisualTaskType.OVERLAY_CAPTION) == "hyperframes-adapter"
    assert VisualSkillRouter.route_task(VisualTaskType.LOWER_THIRD) == "hyperframes-adapter"
    assert VisualSkillRouter.route_task("simple_2d_graphic") == "hyperframes-adapter"

    # Complex React templates, split screens, multi-language series -> Remotion
    assert VisualSkillRouter.route_task(VisualTaskType.PARAMETRIC_TEMPLATE) == "remotion-adapter"
    assert VisualSkillRouter.route_task(VisualTaskType.SPLIT_SCREEN) == "remotion-adapter"
    assert VisualSkillRouter.route_task(VisualTaskType.MULTI_LANGUAGE_SERIES) == "remotion-adapter"
    assert (
        VisualSkillRouter.route_task("lower_third", is_data_driven_series=True)
        == "remotion-adapter"
    )
    assert (
        VisualSkillRouter.route_task("overlay_caption", is_multilingual=True) == "remotion-adapter"
    )
