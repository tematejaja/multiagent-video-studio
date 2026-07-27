"""Exception hierarchy for the subtitle domain and Subtitle Authority Service."""


class SubtitleError(Exception):
    """Base exception for all subtitle domain and authority service errors."""

    def __init__(self, message: str, details: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class SubtitleSecurityError(SubtitleError):
    """Raised when an operation violates immutability rules or authority constraints.

    For example, attempting to overwrite source_text or source_word_ids in a SubtitleUnit,
    or attempting to modify subtitle tracks directly without passing through authority service.
    """


class SubtitleReviewRequiredError(SubtitleError):
    """Raised when committing subtitles that require human review per ADR 0004.

    Triggered when a SubtitleUnit has semantic_risk == HIGH and lacks formal approval
    in its approvals audit list.
    """


class SubtitleLineageError(SubtitleError):
    """Raised when word-by-word lineage mapping with the original transcript is broken."""
