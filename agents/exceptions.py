"""Typed exception hierarchy for the Cognitive Agent Layer (ADR 0001)."""


class AgentError(Exception):
    """Base exception for all agent operations in the cognitive plane."""

    def __init__(self, message: str, agent_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.agent_id = agent_id


class AgentConcurrencyError(AgentError):
    """Raised when an execution attempts to exceed the concurrency limit (max 2 agents)."""

    pass


class AgentDeliberationError(AgentError):
    """Raised when the cognitive model runner fails to generate valid deliberation output."""

    pass


class ProposalValidationError(AgentError):
    """Raised when a generated proposal violates domain contracts or temporal limits."""

    pass


class AutonomyViolationError(AgentError):
    """Raised when an agent attempts a prohibited action such as direct state mutation."""

    pass
