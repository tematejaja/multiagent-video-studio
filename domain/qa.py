"""Multi-level QA assessment domain models (technical, semantic, linguistic, perceptual)."""

from typing import Any, Literal

from pydantic import Field

from domain.common import DomainBaseModel


class QAResult(DomainBaseModel):
    """Represents the evaluation result of a single quality metric."""

    metric_name: str = Field(
        ..., description="Name of the evaluated metric (e.g., 'loudness_lufs', 'spelling')."
    )
    category: Literal["technical", "semantic", "linguistic", "perceptual"] = Field(
        ..., description="Level or category of the quality assessment."
    )
    passed: bool = Field(
        ..., description="True if the metric met the required standards/thresholds."
    )
    measured_value: Any | None = Field(None, description="Actual value measured during inspection.")
    threshold_value: Any | None = Field(
        None, description="Target threshold or specification limit."
    )
    message: str = Field(..., description="Descriptive explanation of the assessment result.")


class QAAssessment(DomainBaseModel):
    """Represents a comprehensive multi-metric quality assessment report for an artifact."""

    assessment_id: str = Field(..., description="Unique UUID for this QA assessment report.")
    project_id: str = Field(..., description="ID of the project being evaluated.")
    timeline_version: int = Field(..., ge=1, description="Timeline version evaluated.")
    target_artifact_uri: str = Field(
        ..., description="URI of the evaluated artifact (video, audio, subtitles, or timeline)."
    )
    qa_agent: str = Field(
        ..., description="Identifier of QA worker or agent (e.g., technical-qa-worker)."
    )
    assessed_at: str = Field(
        ..., description="ISO 8601 timestamp of when the assessment completed."
    )
    results: list[QAResult] = Field(
        ..., min_length=1, description="List of individual metric evaluation results."
    )
    overall_passed: bool = Field(..., description="True if all critical mandatory metrics passed.")
    human_review_required: bool = Field(
        ..., description="True if high semantic risk or boundary failures require human escalation."
    )
    summary_notes: str | None = Field(None, description="Optional high-level summary notes.")
