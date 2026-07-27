"""Workflow and Activity exception hierarchy enforcing ADR 0006 error classification."""

from typing import Any

from temporalio.exceptions import ApplicationError


class WorkflowError(Exception):
    """Base exception for workflow and activity operations in Multiagent Video Studio."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class TransientWorkflowError(WorkflowError):
    """Transient, retryable workflow error (e.g., temporary lock, rate limit, network drop).

    Activities throwing this error will be automatically retried by Temporal according
    to the configured exponential backoff RetryPolicy.
    """


class PermanentWorkflowError(ApplicationError):
    """Permanent, non-retryable workflow error (e.g., corrupt file or invalid schema).

    Activities throwing this error will immediately fail without retry, bringing the
    workflow to an immediate failed state (ADR 0006 Rule 5).
    """

    def __init__(self, message: str, type: str | None = None, *args: object) -> None:
        super().__init__(message, *args, type=type, non_retryable=True)
