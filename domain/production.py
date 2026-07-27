"""Typed production-plan contracts for the real multiasset rendering pipeline."""

import hashlib
import json
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator

from domain.common import DomainBaseModel


class FrameMode(StrEnum):
    """Allowed deterministic strategies for adapting media to the delivery frame."""

    COVER = "cover"
    FIT_BLUR = "fit_blur"
    PORTRAIT_CROP = "portrait_crop"


class CropWindow(DomainBaseModel):
    """An explicit pixel crop chosen by the visual-planning agent."""

    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)
    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)


class ProductionAssetInput(DomainBaseModel):
    """A user-supplied source that must enter the system through immutable ingest."""

    asset_key: str = Field(..., min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    source_path: str = Field(..., min_length=1)
    kind: Literal["video", "image"]
    required_headline: str | None = Field(None, min_length=1, max_length=90)
    required_body: str | None = Field(None, min_length=1, max_length=180)

    @field_validator("source_path")
    @classmethod
    def require_existing_source(cls, value: str) -> str:
        path = Path(value)
        if not path.exists() or not path.is_file():
            raise ValueError(f"source_path does not exist or is not a file: {path}")
        return str(path.resolve())


class ProductionClip(DomainBaseModel):
    """A renderable timeline segment proposed by the narrative and visual agents."""

    asset_key: str = Field(..., min_length=1)
    source_start_ms: int = Field(0, ge=0)
    duration_ms: int = Field(..., gt=0)
    frame_mode: FrameMode = FrameMode.COVER
    crop: CropWindow | None = None
    headline: str | None = Field(None, max_length=90)
    body: str | None = Field(None, max_length=180)
    use_source_audio: bool = True

    @model_validator(mode="after")
    def validate_crop_requirement(self) -> "ProductionClip":
        if self.frame_mode == FrameMode.PORTRAIT_CROP and self.crop is None:
            raise ValueError("portrait_crop requires a crop window")
        if self.frame_mode != FrameMode.PORTRAIT_CROP and self.crop is not None:
            raise ValueError("crop is only valid when frame_mode is portrait_crop")
        return self


class ProductionJob(DomainBaseModel):
    """End-to-end job request accepted by the production workflow."""

    project_id: str = Field(..., min_length=1, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    title: str = Field(..., min_length=1, max_length=160)
    target_resolution: str = Field("1080x1920", pattern=r"^[1-9][0-9]*x[1-9][0-9]*$")
    target_fps: float = Field(30.0, gt=0.0, le=60.0)
    assets: list[ProductionAssetInput] = Field(..., min_length=1)
    clips: list[ProductionClip] = Field(..., min_length=1)
    user_brief: str = Field(..., min_length=1, max_length=4000)
    transition_ms: int = Field(250, ge=0, le=1000)

    def contract_sha256(self) -> str:
        """Return the stable digest binding an approved job to OTIO render data."""
        canonical_json = json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

    @model_validator(mode="after")
    def validate_asset_references(self) -> "ProductionJob":
        keys = [asset.asset_key for asset in self.assets]
        if len(keys) != len(set(keys)):
            raise ValueError("asset_key values must be unique")
        known = set(keys)
        assets_by_key = {asset.asset_key: asset for asset in self.assets}
        for clip in self.clips:
            if clip.asset_key not in known:
                raise ValueError(f"clip references unknown asset_key: {clip.asset_key}")
            asset = assets_by_key[clip.asset_key]
            if asset.required_headline and clip.headline != asset.required_headline:
                raise ValueError(
                    f"clip for '{asset.asset_key}' must use its required_headline exactly"
                )
            if asset.required_body and clip.body != asset.required_body:
                raise ValueError(f"clip for '{asset.asset_key}' must use its required_body exactly")
        if self.transition_ms and len(self.clips) == 1:
            raise ValueError("transition_ms must be 0 when a job has only one clip")
        if self.transition_ms and any(
            clip.duration_ms <= self.transition_ms for clip in self.clips
        ):
            raise ValueError("transition_ms must be shorter than every production clip")
        return self


class IngestedProductionAsset(DomainBaseModel):
    """Immutable media reference available to planning and rendering workers."""

    asset_key: str
    kind: Literal["video", "image"]
    sha256_hash: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    storage_uri: str
    has_audio: bool
    duration_ms: int | None = Field(None, gt=0)
