"""Media asset domain models and technical inspection metadata."""

import re

from pydantic import Field, field_validator

from domain.common import DomainBaseModel

SHA256_PATTERN = re.compile(r"^[a-fA-F0-9]{64}$")


class MediaTechnicalMetadata(DomainBaseModel):
    """Technical properties of a media stream extracted via ffprobe inspector."""

    duration_ms: int = Field(..., gt=0, description="Duration of the media in milliseconds.")
    width: int = Field(..., gt=0, description="Video width in pixels.")
    height: int = Field(..., gt=0, description="Video height in pixels.")
    fps: float = Field(
        ..., gt=0.0, description="Frames per second (e.g., 23.976, 24.0, 29.97, 30.0, 60.0)."
    )
    video_codec: str = Field(..., description="Video codec name (e.g., 'h264', 'hevc', 'prores').")
    audio_codec: str = Field(..., description="Audio codec name (e.g., 'aac', 'pcm_s16le', 'mp3').")
    audio_sample_rate: int = Field(
        ..., gt=0, description="Audio sample rate in Hz (e.g., 48000, 44100)."
    )
    audio_channels: int = Field(
        ..., gt=0, description="Number of audio channels (e.g., 1 for mono, 2 for stereo)."
    )
    loudness_integrated_lufs: float | None = Field(
        None, description="Integrated loudness measured in LUFS per EBU R128."
    )
    true_peak_dbfs: float | None = Field(None, description="Maximum true peak measured in dBFS.")


class VideoAsset(DomainBaseModel):
    """Represents an ingested video asset in the system.

    Enforces ADR 0002 & ADR 0005: Originals are immutable and referenced strictly by SHA-256 hash.
    """

    asset_id: str = Field(..., description="Unique UUID for this video asset.")
    project_id: str = Field(..., description="ID of the project this asset belongs to.")
    original_filename: str = Field(..., description="Original filename uploaded by the user.")
    sha256_hash: str = Field(
        ...,
        frozen=True,
        description="Immutable SHA-256 cryptographic hash identifying the exact binary contents.",
    )
    storage_uri: str = Field(
        ...,
        frozen=True,
        description="Immutable URI pointing to the original read-only file in storage (s3:// or file://).",
    )
    proxy_uri: str | None = Field(
        None,
        description="URI pointing to the normalized lightweight editing proxy.",
    )
    technical_metadata: MediaTechnicalMetadata = Field(
        ..., description="Technical inspection metadata extracted upon ingest."
    )

    @field_validator("sha256_hash")
    @classmethod
    def validate_sha256(cls, v: str) -> str:
        """Ensure sha256_hash is a valid 64-character hexadecimal string."""
        if not SHA256_PATTERN.match(v):
            raise ValueError("sha256_hash must be a valid 64-character hexadecimal string.")
        return v.lower()
