"""Domain layer exporting core Pydantic v2 domain models for the Multiagent Video Studio."""

from domain.common import (
    DomainBaseModel,
    JobStatus,
    ReasonCode,
    SemanticRisk,
)
from domain.editorial import (
    EditorialOperation,
    EditorialProposal,
    TimelineVersion,
)
from domain.media import (
    MediaTechnicalMetadata,
    VideoAsset,
)
from domain.production import (
    CropWindow,
    FrameMode,
    IngestedProductionAsset,
    ProductionAssetInput,
    ProductionClip,
    ProductionJob,
)
from domain.project import (
    Project,
    ProjectConfig,
)
from domain.qa import (
    QAAssessment,
    QAResult,
)
from domain.subtitles import (
    SubtitleApproval,
    SubtitleChange,
    SubtitleUnit,
)
from domain.transcription import (
    Transcript,
    TranscriptWord,
)

__all__ = [
    "DomainBaseModel",
    "CropWindow",
    "EditorialOperation",
    "EditorialProposal",
    "FrameMode",
    "IngestedProductionAsset",
    "JobStatus",
    "MediaTechnicalMetadata",
    "Project",
    "ProjectConfig",
    "ProductionAssetInput",
    "ProductionClip",
    "ProductionJob",
    "QAAssessment",
    "QAResult",
    "ReasonCode",
    "SemanticRisk",
    "SubtitleApproval",
    "SubtitleChange",
    "SubtitleUnit",
    "TimelineVersion",
    "Transcript",
    "TranscriptWord",
    "VideoAsset",
]
