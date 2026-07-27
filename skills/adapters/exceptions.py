"""Typed exception hierarchy for Upstream Skills Adapters (ADR 0003)."""


class AdapterError(Exception):
    """Base exception for all adapter errors in the skills layer."""

    def __init__(self, message: str, skill_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.skill_id = skill_id


class SkillNotAvailableError(AdapterError):
    """Raised when an upstream skill is not registered, not pinned, or disabled."""

    pass


class AdapterValidationError(AdapterError):
    """Raised when an operation violates security boundaries or immutability rules."""

    pass


class AdapterExecutionError(AdapterError):
    """Raised when an underlying CLI tool or subprocess execution fails or times out."""

    def __init__(
        self,
        message: str,
        skill_id: str | None = None,
        returncode: int | None = None,
        stderr: str | None = None,
    ) -> None:
        super().__init__(message, skill_id=skill_id)
        self.returncode = returncode
        self.stderr = stderr


class VideoUseAdapterError(AdapterError):
    """Base exception for Video Use adapter operations."""

    pass


class TranscriptionError(VideoUseAdapterError):
    """Raised when audio transcription (ASR) fails."""

    pass


class FrameExtractionError(VideoUseAdapterError):
    """Raised when deterministic frame extraction fails."""

    pass


class VideoEditError(VideoUseAdapterError):
    """Raised when deterministic video clip editing or trimming fails."""

    pass


class HyperFramesAdapterError(AdapterError):
    """Base exception for HyperFrames adapter operations."""

    pass


class HyperFramesValidationError(HyperFramesAdapterError):
    """Raised when HyperFrames operations violate text immutability or security rules."""

    pass


class HyperFramesRenderError(HyperFramesAdapterError):
    """Raised when HyperFrames CLI render fails."""

    pass


class RemotionAdapterError(AdapterError):
    """Base exception for Remotion adapter operations."""

    pass


class RemotionValidationError(RemotionAdapterError):
    """Raised when Remotion operations violate text immutability or security rules."""

    pass


class RemotionRenderError(RemotionAdapterError):
    """Raised when Remotion CLI render fails."""

    pass
