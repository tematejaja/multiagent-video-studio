"""Common definitions, base classes, and enumerations for the domain layer."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class SemanticRisk(StrEnum):
    """Semantic risk levels for editorial proposals and subtitle edits per ADR 0004."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class JobStatus(StrEnum):
    """Execution status of workflows, workers, or tasks in the system."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    WAITING_APPROVAL = "WAITING_APPROVAL"


class ReasonCode(StrEnum):
    """Reason codes explaining why an editorial operation or subtitle edit was proposed."""

    REMOVE_FILLER_WORD = "REMOVE_FILLER_WORD"
    REMOVE_SILENCE = "REMOVE_SILENCE"
    FIX_ASR_ERROR = "FIX_ASR_ERROR"
    TIGHTEN_PACING = "TIGHTEN_PACING"
    CENSOR_PROFANITY = "CENSOR_PROFANITY"
    LOCALIZE_IDIOM = "LOCALIZE_IDIOM"
    ADHERE_TO_DURATION = "ADHERE_TO_DURATION"
    CLARIFY_MEANING = "CLARIFY_MEANING"
    USER_REQUEST = "USER_REQUEST"


class DomainBaseModel(BaseModel):
    """Base class for all domain models enforcing strict validation and consistency."""

    model_config = ConfigDict(
        populate_by_name=True,
        validate_assignment=True,
        extra="forbid",
        str_strip_whitespace=True,
    )
