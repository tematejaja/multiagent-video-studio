"""Pydantic schemas for validating the Upstream Skills Catalog."""

from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator


class RoutingRules(BaseModel):
    """Routing rules defining when and how a skill should be invoked."""

    primary_use_case: str = Field(
        ..., description="Description of the primary use case and routing criteria for this skill."
    )


class SkillEntry(BaseModel):
    """Represents a registered upstream skill in the catalog."""

    id: str = Field(..., description="Unique identifier for the skill (e.g., 'hyperframes-core').")
    name: str = Field(..., description="Human-readable name of the skill.")
    category: Literal[
        "analysis",
        "processing",
        "ingest",
        "asset_management",
        "composition_2d",
        "design_spec",
        "composition_react",
        "rendering",
        "subtitles_render",
        "guidance",
        "transcription",
        "audio_synthesis",
    ] = Field(..., description="Functional category of the skill.")
    upstream_owner: str = Field(
        ..., description="Organization or author maintaining the upstream skill."
    )
    repository_url: HttpUrl = Field(
        ..., description="URL to the official repository or documentation."
    )
    selected_version_or_commit: str = Field(
        ..., description="Pinned version tag, release, or git commit hash (e.g., 'v1.0.0-pinned')."
    )
    license: str = Field(..., description="Software license under which the skill is distributed.")
    adapter_required: bool = Field(
        True,
        description=(
            "Must be True for all upstream skills per ADR 0003. "
            "Direct invocation without adapter is forbidden."
        ),
    )
    adapter_id: str = Field(
        ..., description="Identifier of the internal adapter responsible for wrapping this skill."
    )
    capabilities: list[str] = Field(
        ..., min_length=1, description="List of key technical capabilities provided by this skill."
    )
    limitations: list[str] = Field(
        ..., min_length=1, description="List of technical limitations or forbidden operations."
    )
    security_considerations: list[str] = Field(
        ...,
        min_length=1,
        description="List of security guardrails, permissions, and threat mitigations.",
    )
    routing_rules: RoutingRules = Field(
        ..., description="Rules guiding agent and router dispatch decisions."
    )

    @field_validator("adapter_required")
    @classmethod
    def enforce_adapter_required(cls, v: bool) -> bool:
        """Enforce ADR 0003: All upstream skills must require an adapter."""
        if not v:
            raise ValueError(
                "ADR 0003 violation: adapter_required must be True for all registered "
                "upstream skills."
            )
        return v


class SkillCatalog(BaseModel):
    """Root schema for the skills registry catalog."""

    version: str = Field(..., description="Catalog schema version.")
    updated_at: str = Field(..., description="Date of last catalog modification (YYYY-MM-DD).")
    skills: list[SkillEntry] = Field(..., min_length=1, description="List of registered skills.")
