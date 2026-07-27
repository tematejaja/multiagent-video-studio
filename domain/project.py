"""Root project aggregate and configuration domain models."""

from pydantic import Field, field_validator

from domain.common import DomainBaseModel, JobStatus


class ProjectConfig(DomainBaseModel):
    """Configuration parameters governing media processing and agent limits for a project."""

    target_resolution: str = Field(
        "1920x1080", description="Target output video resolution (e.g., '1920x1080', '1080x1920')."
    )
    target_fps: float = Field(29.97, gt=0.0, description="Target output frame rate.")
    target_loudness_lufs: float = Field(
        -14.0, description="Target integrated loudness in LUFS (standard streaming is -14 LUFS)."
    )
    max_concurrent_agents: int = Field(
        2,
        ge=1,
        le=2,
        description="Enforces ADR 0001: Maximum concurrent reasoning agents allowed (max 2).",
    )
    language_code: str = Field("es", description="Primary ISO language code for the project.")
    enable_human_review_gateway: bool = Field(
        True, description="If True, high semantic risk edits or QA failures pause for human review."
    )

    @field_validator("target_resolution")
    @classmethod
    def validate_resolution_format(cls, v: str) -> str:
        """Ensure resolution matches WxH format (e.g., '1920x1080')."""
        if "x" not in v.lower():
            raise ValueError("target_resolution must be in WxH format (e.g., '1920x1080').")
        parts = v.lower().split("x")
        if len(parts) != 2 or not all(part.isdigit() and int(part) > 0 for part in parts):
            raise ValueError("target_resolution dimensions must be positive integers.")
        return v.lower()


class Project(DomainBaseModel):
    """Root aggregate representing an audiovisual editing project in the system."""

    project_id: str = Field(..., description="Unique UUID for this project.")
    title: str = Field(..., min_length=1, description="Human-readable project title.")
    status: JobStatus = Field(JobStatus.PENDING, description="Current workflow lifecycle status.")
    created_at: str = Field(..., description="ISO 8601 timestamp of project creation.")
    updated_at: str = Field(..., description="ISO 8601 timestamp of last modification.")
    config: ProjectConfig = Field(
        default_factory=ProjectConfig, description="Project configuration settings."
    )
    active_timeline_version: int = Field(
        1, ge=1, description="The currently active/approved timeline version number."
    )
    asset_ids: list[str] = Field(
        default_factory=list, description="List of VideoAsset IDs associated with this project."
    )
