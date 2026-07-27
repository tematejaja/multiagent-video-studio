"""Subtitle domain models implementing the ADR 0004 dual-text model and lineage tracking."""

from pydantic import Field, model_validator

from domain.common import DomainBaseModel, ReasonCode, SemanticRisk


class SubtitleChange(DomainBaseModel):
    """Audit log entry recording a modification to a SubtitleUnit's display_text."""

    change_id: str = Field(..., description="Unique ID for this change record.")
    timestamp: str = Field(..., description="ISO 8601 timestamp of when the change occurred.")
    author_agent: str = Field(
        description="Identifier of author agent or user (e.g., subtitle-linguistic-editor).",
    )
    previous_display_text: str = Field(..., description="The display_text prior to this edit.")
    new_display_text: str = Field(..., description="The new display_text after this edit.")
    reason_code: ReasonCode = Field(..., description="Reason why the change was made.")
    semantic_risk: SemanticRisk = Field(
        ..., description="Assessed semantic risk level of this specific change."
    )


class SubtitleApproval(DomainBaseModel):
    """Record of formal approval granted to a SubtitleUnit."""

    approval_id: str = Field(..., description="Unique ID for this approval record.")
    approver: str = Field(
        ..., description="Identifier of the validator or human reviewer granting approval."
    )
    approved_at: str = Field(..., description="ISO 8601 timestamp of approval.")
    risk_level_approved: SemanticRisk = Field(
        ..., description="The semantic risk level that was approved."
    )
    notes: str | None = Field(None, description="Optional reviewer notes or comments.")


class SubtitleUnit(DomainBaseModel):
    """Represents a synchronized subtitle unit in the dual-text editorial model.

    Enforces ADR 0004:
    - source_text is frozen and represents the literal ASR transcription.
    - display_text is the edited version for screen display.
    - Canonical meaning and semantic risk track divergence between source and display.
    """

    unit_id: str = Field(..., description="Unique UUID for this subtitle unit.")
    project_id: str = Field(..., description="ID of the project this subtitle belongs to.")
    timeline_version: int = Field(
        ..., ge=1, description="Timeline version this subtitle is synchronized with."
    )
    source_word_ids: list[str] = Field(
        ...,
        frozen=True,
        min_length=1,
        description="Immutable list of TranscriptWord IDs referencing exact audio source words.",
    )
    start_ms: int = Field(..., ge=0, description="Start timestamp in milliseconds.")
    end_ms: int = Field(..., ge=0, description="End timestamp in milliseconds.")
    source_text: str = Field(
        ...,
        frozen=True,
        description="Immutable literal text exactly matching the underlying ASR transcript words.",
    )
    normalized_text: str = Field(
        ...,
        description="Cleaned text (e.g., filler words removed, standard grammar applied).",
    )
    display_text: str = Field(
        ...,
        description="Editorial text optimized for reading speed and visual display on screen.",
    )
    canonical_meaning: str = Field(
        ..., description="Semantic fingerprint used to verify meaning preservation."
    )
    semantic_risk: SemanticRisk = Field(
        SemanticRisk.LOW,
        description="Current semantic risk level comparing display_text against source_text.",
    )
    changes: list[SubtitleChange] = Field(
        default_factory=list,
        description="Chronological audit trail of all modifications made to display_text.",
    )
    approvals: list[SubtitleApproval] = Field(
        default_factory=list,
        description="List of formal QA or human approvals granted for this unit.",
    )

    @model_validator(mode="after")
    def validate_subtitle_timing(self) -> "SubtitleUnit":
        """Ensure end_ms is strictly greater than start_ms."""
        if self.end_ms <= self.start_ms:
            raise ValueError(
                f"end_ms ({self.end_ms}) must be greater than start_ms ({self.start_ms})."
            )
        return self

    @model_validator(mode="after")
    def validate_audit_trail_if_modified(self) -> "SubtitleUnit":
        """Ensure that if display_text differs from source_text, changes is not empty."""
        if self.display_text != self.source_text and not self.changes:
            raise ValueError(
                "display_text differs from source_text, but changes audit trail is empty! "
                "All modifications must be logged per ADR 0004."
            )
        return self
