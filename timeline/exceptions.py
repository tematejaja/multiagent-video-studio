"""Typed exceptions for timeline editorial and commit operations."""

from typing import Any


class TimelineError(Exception):
    """Base exception for all timeline and OpenTimelineIO related errors."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class StaleVersionError(TimelineError):
    """Raised when a proposal's base_timeline_version does not match the current timeline version.

    Enforces optimistic concurrency control under ADR 0005.
    """

    def __init__(self, project_id: str, base_version: int, current_version: int) -> None:
        message = (
            f"Proposal base version ({base_version}) is stale for project '{project_id}'. "
            f"Current timeline version is ({current_version}). Re-read required."
        )
        super().__init__(message)
        self.project_id = project_id
        self.base_version = base_version
        self.current_version = current_version


class TimelineValidationError(TimelineError):
    """Raised when an OpenTimelineIO structure fails syntactic or semantic validation."""

    def __init__(self, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.details = details or []


class TimelineNotFoundError(TimelineError):
    """Raised when a requested timeline or specific version cannot be found in storage."""

    def __init__(self, project_id: str, version_id: int | None = None) -> None:
        version_str = f"version {version_id}" if version_id is not None else "latest version"
        message = f"Timeline {version_str} not found for project '{project_id}'."
        super().__init__(message)
        self.project_id = project_id
        self.version_id = version_id


class InvalidOperationError(TimelineError):
    """Raised when an atomic editorial operation cannot be applied to the target track."""

    def __init__(
        self, op_id: str, operation_type: str, target_track: str, reason: str, details: Any = None
    ) -> None:
        msg = f"Failed to execute '{op_id}' ({operation_type}) on '{target_track}': {reason}"
        super().__init__(msg)
        self.op_id = op_id
        self.operation_type = operation_type
        self.target_track = target_track
        self.reason = reason
        self.details = details
