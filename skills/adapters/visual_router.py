"""Deterministic visual skill router for Phase 5 / Gate 5.

Enforces deterministic selection between Remotion (structural, multi-language,
data-driven series) and HyperFrames (lightweight 2D overlays, captions, lower thirds)
based on business rules documented in docs/skills-audit.md.
"""

from enum import StrEnum
from typing import Literal


class VisualTaskType(StrEnum):
    """Categorized visual rendering task types."""

    OVERLAY_CAPTION = "overlay_caption"
    LOWER_THIRD = "lower_third"
    SIMPLE_2D_GRAPHIC = "simple_2d_graphic"
    TITLE_CARD = "title_card"
    PARAMETRIC_TEMPLATE = "parametric_template"
    SPLIT_SCREEN = "split_screen"
    MULTI_LANGUAGE_SERIES = "multi_language_series"
    INTRO_OUTRO_DYNAMIC = "intro_outro_dynamic"


class VisualSkillRouter:
    """Deterministic routing between visual render engines (Quality Gate 5).

    Rule: Never use model classification when deterministic business rules suffice.
    """

    @staticmethod
    def route_task(
        task_type: VisualTaskType | str,
        is_data_driven_series: bool = False,
        is_multilingual: bool = False,
    ) -> Literal["hyperframes-adapter", "remotion-adapter"]:
        """Select the appropriate visual adapter based on task complexity and requirements."""
        # Convert string to enum if applicable
        if isinstance(task_type, str):
            try:
                task_type_enum = VisualTaskType(task_type.lower())
            except ValueError:
                task_type_enum = None
        else:
            task_type_enum = task_type

        # Criterios de Remotion (alta complejidad, series de datos, multilingüe)
        if is_data_driven_series or is_multilingual:
            return "remotion-adapter"

        if task_type_enum in (
            VisualTaskType.PARAMETRIC_TEMPLATE,
            VisualTaskType.SPLIT_SCREEN,
            VisualTaskType.MULTI_LANGUAGE_SERIES,
            VisualTaskType.INTRO_OUTRO_DYNAMIC,
        ):
            return "remotion-adapter"

        # Criterios por defecto / ligereza local: HyperFrames (overlays, captions, lower thirds)
        return "hyperframes-adapter"
