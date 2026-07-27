"""Exceptions for deterministic media workers and services."""


class WorkerError(Exception):
    """Base exception for all media worker and service errors."""

    pass


class FFprobeError(WorkerError):
    """Raised when ffprobe inspection fails or returns invalid output."""

    pass


class FFmpegError(WorkerError):
    """Raised when ffmpeg media processing or normalization fails."""

    pass


class HashMismatchError(WorkerError):
    """Raised when the calculated SHA-256 hash does not match the expected hash."""

    pass


class AssetExistsError(WorkerError):
    """Raised when attempting to overwrite an existing immutable original asset."""

    pass


class TimeoutError(WorkerError):
    """Raised when a subprocess execution exceeds its configured timeout duration."""

    pass


class AudioProcessingError(WorkerError):
    """Raised when audio loudness analysis or audio finishing fails."""

    pass


class QAInspectionError(WorkerError):
    """Raised when QA inspection fails due to technical inspection errors or file access issues."""

    pass

