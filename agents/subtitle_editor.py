"""Subtitle Linguistic Editor Agent enforcing readability and protected element rules."""

import inspect
import re
from collections.abc import Callable, Coroutine
from typing import Any

from agents.base import AgentContext, BaseAgent
from agents.exceptions import AgentDeliberationError
from domain.common import ReasonCode
from domain.subtitles import SubtitleUnit

SUBTITLE_EDITOR_SYSTEM_PROMPT = (
    "You are the Senior Linguistic Subtitle Editor (Editor Lingüístico de Subtítulos).\n"
    "Your role is to optimize subtitle readability on screen.\n\n"
    "Key Directives:\n"
    "1. Readability & Pacing: Remove filler words (e.g., 'ehm', 'este', 'uh', 'um').\n"
    "2. Immutability of Source: NEVER modify `source_text` or timestamps.\n"
    "3. Protected Elements: STRICT PROHIBITION against altering negations, numbers,\n"
    "   currencies, dates, or proper nouns.\n"
    "4. Output Format: Return a list of dicts with `unit_id`, `new_display_text`,\n"
    "   `reason_code`, and `rationale`."
)


class SubtitleLinguisticEditorAgent(BaseAgent):
    """Ephemeral agent that proposes linguistic optimizations for SubtitleUnits."""

    def __init__(self, agent_id: str = "subtitle-linguistic-editor") -> None:
        super().__init__(agent_id=agent_id)

    async def deliberate(
        self,
        context: AgentContext,
        target_units: list[SubtitleUnit],
        runner: (
            Callable[
                [AgentContext, list[SubtitleUnit], str],
                list[dict[str, Any]] | Coroutine[Any, Any, list[dict[str, Any]]],
            ]
            | None
        ) = None,
    ) -> list[dict[str, Any]]:
        """Execute cognitive linguistic review under concurrency guard."""
        with self.concurrency_guard(self.agent_id):
            if runner is not None:
                try:
                    res = runner(context, target_units, SUBTITLE_EDITOR_SYSTEM_PROMPT)
                    if inspect.isawaitable(res):
                        proposals = await res
                    else:
                        proposals = res
                except Exception as exc:
                    raise AgentDeliberationError(
                        f"Subtitle runner deliberation failed: {exc}",
                        agent_id=self.agent_id,
                    ) from exc
            else:
                proposals = self._default_deliberation(target_units)

            return proposals

    def _default_deliberation(self, target_units: list[SubtitleUnit]) -> list[dict[str, Any]]:
        """Fallback deterministic heuristic removing standard filler words."""
        fillers = {"ehm", "eh", "em", "este", "pues", "bueno", "uh", "um", "like"}
        proposals: list[dict[str, Any]] = []

        for unit in target_units:
            tokens = unit.display_text.split()
            cleaned_tokens: list[str] = []
            removed_any = False

            for token in tokens:
                clean_tok = re.sub(r"[^\w]", "", token).lower()
                if clean_tok in fillers:
                    removed_any = True
                else:
                    cleaned_tokens.append(token)

            if removed_any and cleaned_tokens:
                new_text = " ".join(cleaned_tokens)
                if new_text != unit.display_text:
                    proposals.append(
                        {
                            "unit_id": unit.unit_id,
                            "new_display_text": new_text,
                            "reason_code": ReasonCode.REMOVE_FILLER_WORD,
                            "rationale": "Removed filler word to improve reading speed.",
                        }
                    )

        return proposals
