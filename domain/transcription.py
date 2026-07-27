"""ASR transcription domain models enforcing ADR 0004 literal text immutability."""

from typing import Literal

from pydantic import Field, model_validator

from domain.common import DomainBaseModel


class TranscriptWord(DomainBaseModel):
    """Represents a single word or audio event from the ASR transcription."""

    word_id: str = Field(..., description="Unique identifier for this word index (e.g., 'w_001').")
    text: str = Field(
        ..., description="Literal string text of the word or audio event description."
    )
    start_ms: int = Field(..., ge=0, description="Start timestamp in milliseconds.")
    end_ms: int = Field(..., ge=0, description="End timestamp in milliseconds.")
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="ASR confidence score between 0.0 and 1.0."
    )
    speaker_id: str | None = Field(
        None, description="Diarized speaker identifier (e.g., 'speaker_0')."
    )
    word_type: Literal["word", "spacing", "audio_event"] = Field(
        "word", description="Type of token produced by Scribe v2."
    )

    @model_validator(mode="after")
    def validate_timing(self) -> "TranscriptWord":
        """Ensure end_ms is strictly greater than start_ms for spoken words."""
        if self.word_type == "word" and self.end_ms <= self.start_ms:
            raise ValueError(
                f"end_ms ({self.end_ms}) must be greater than start_ms ({self.start_ms}) for words."
            )
        return self


class Transcript(DomainBaseModel):
    """Represents the complete immutable ASR transcription of a video asset.

    Per ADR 0004, the literal transcript generated during ingest is immutable.
    It serves as the ground truth source for all subtitle units and narrative editing proposals.
    """

    transcript_id: str = Field(..., description="Unique UUID for this transcript document.")
    asset_id: str = Field(
        ..., frozen=True, description="ID of the VideoAsset this transcript belongs to."
    )
    language_code: str = Field(..., description="ISO language code (e.g., 'es', 'en', 'fr').")
    words: list[TranscriptWord] = Field(
        ...,
        frozen=True,
        min_length=1,
        description="Immutable list of word-level timestamp tokens.",
    )
    full_text: str = Field(
        ...,
        frozen=True,
        description="Immutable full literal transcript string concatenated from words.",
    )
