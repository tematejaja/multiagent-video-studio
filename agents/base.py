"""Base classes and input contracts for Cognitive Agents (ADR 0001)."""

from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import Field

from agents.exceptions import AgentConcurrencyError
from domain.common import DomainBaseModel
from domain.transcription import Transcript


class AgentContext(DomainBaseModel):
    """Immutable input contract for cognitive agents."""

    project_id: str = Field(..., description="Target project ID.")
    base_timeline_version: int = Field(
        ..., ge=1, description="Base timeline version number being deliberated against."
    )
    video_duration_ms: int = Field(
        ..., gt=0, description="Total duration of the target video asset in milliseconds."
    )
    user_brief: str = Field(..., description="User editing brief and narrative directives.")
    transcript: Transcript | None = Field(
        None, description="Word-level transcript of the audio, if available."
    )
    keyframe_paths: list[str] = Field(
        default_factory=list, description="Paths or URIs to extracted keyframe images."
    )


class BaseAgent:
    """Abstract base class for ephemeral cognitive agents (ADR 0001).

    Enforces:
    - Ephemeral execution (no state retention across runs).
    - Global concurrency limit (max 2 concurrent reasoning agents across the runtime).
    - Autonomy limits (prohibition of direct timeline or original asset mutation).
    """

    _active_agents: int = 0
    MAX_CONCURRENT_AGENTS: int = 2

    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id

    @classmethod
    @contextmanager
    def concurrency_guard(cls, agent_id: str) -> Iterator[None]:
        """Enforce maximum 2 concurrent reasoning agents across the system."""
        if cls._active_agents >= cls.MAX_CONCURRENT_AGENTS:
            raise AgentConcurrencyError(
                f"Maximum concurrent reasoning agents limit ({cls.MAX_CONCURRENT_AGENTS}) "
                f"reached. Cannot execute agent '{agent_id}'.",
                agent_id=agent_id,
            )
        cls._active_agents += 1
        try:
            yield
        finally:
            cls._active_agents -= 1

    @classmethod
    def reset_concurrency(cls) -> None:
        """Reset the active agent counter (used primarily for test isolation)."""
        cls._active_agents = 0
