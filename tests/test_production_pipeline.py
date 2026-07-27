"""Tests for the real, auditable multiasset production pipeline."""

from pathlib import Path
from typing import Any

import pytest

from domain.production import (
    CropWindow,
    FrameMode,
    ProductionAssetInput,
    ProductionClip,
    ProductionJob,
)
from workers.audio_worker import AudioWorker, LoudnessMetrics
from workers.production_renderer import ProductionRenderer, RenderedArtifact
from workflows.production_pipeline import ProductionPipeline


def _job(source_video: Path, source_image: Path) -> ProductionJob:
    return ProductionJob(
        project_id="video-2",
        title="Antes de las casas",
        target_resolution="1080x1920",
        target_fps=30.0,
        assets=[
            ProductionAssetInput(asset_key="nico", source_path=str(source_video), kind="video"),
            ProductionAssetInput(asset_key="plan", source_path=str(source_image), kind="image"),
        ],
        clips=[
            ProductionClip(
                asset_key="nico",
                source_start_ms=1000,
                duration_ms=3000,
                frame_mode=FrameMode.PORTRAIT_CROP,
                crop=CropWindow(width=405, height=720, x=437, y=0),
                headline="Antes de las casas",
                use_source_audio=True,
            ),
            ProductionClip(
                asset_key="plan",
                duration_ms=4000,
                frame_mode=FrameMode.FIT_BLUR,
                headline="Planeación",
                use_source_audio=False,
            ),
        ],
        user_brief="Edición comunitaria sobria, sin efectos llamativos.",
    )


def test_production_pipeline_ingests_commits_and_delegates_render(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """All assets must be ingested before the planner commits a renderable OTIO timeline."""
    source_video = tmp_path / "source.mp4"
    source_image = tmp_path / "plan.jpg"
    source_video.write_bytes(b"video source")
    source_image.write_bytes(b"image source")

    def fake_video_ingest(*args: Any, **kwargs: Any) -> Any:
        from domain.media import MediaTechnicalMetadata, VideoAsset
        from workers.hash_service import HashService

        immutable_video = tmp_path / "storage" / "originals" / "nico.mp4"
        immutable_video.parent.mkdir(parents=True, exist_ok=True)
        immutable_video.write_bytes(source_video.read_bytes())

        return VideoAsset(
            asset_id="asset-nico",
            project_id="video-2",
            original_filename="source.mp4",
            sha256_hash=HashService.compute_sha256(immutable_video),
            storage_uri=immutable_video.resolve().as_uri(),
            proxy_uri=None,
            technical_metadata=MediaTechnicalMetadata(
                duration_ms=10_000,
                width=1280,
                height=720,
                fps=30.0,
                video_codec="h264",
                audio_codec="aac",
                audio_sample_rate=48_000,
                audio_channels=2,
            ),
        )

    def fake_render(self: ProductionRenderer, **kwargs: Any) -> RenderedArtifact:
        output = tmp_path / "storage" / "video-2" / "renders" / "master_v2.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"real-render-placeholder-for-unit-test")
        return RenderedArtifact(
            output_path=output,
            duration_ms=6750,
            width=1080,
            height=1920,
            fps=30.0,
            audio_present=True,
        )

    monkeypatch.setattr(
        "workflows.production_pipeline.AssetIngestService.ingest_asset", fake_video_ingest
    )
    monkeypatch.setattr(ProductionRenderer, "render", fake_render)
    monkeypatch.setattr(
        AudioWorker,
        "analyze_loudness",
        lambda *args, **kwargs: LoudnessMetrics(
            integrated_lufs=-16.0,
            true_peak_dbfs=-1.5,
            loudness_range_lra=6.0,
        ),
    )

    pipeline = ProductionPipeline(storage_root=tmp_path / "storage")
    result = pipeline.run(_job(source_video, source_image))

    assert result.timeline_version.version_id == 2
    assert result.artifact.output_path.exists()
    assert len(result.assets) == 2
    timeline = result.commit_service.get_otio_timeline("video-2", 2)
    assert len(timeline.tracks[0]) == 2
    assert timeline.tracks[0][0].metadata["mavs_render"]["frame_mode"] == "portrait_crop"
    assert timeline.tracks[0][1].metadata["mavs_render"]["frame_mode"] == "fit_blur"
    # OTIO stores metadata in AnyDictionary after a commit/read round-trip; the
    # renderer must treat it as mapping data rather than reject it as a plain dict.
    recovered = pipeline.renderer.read_clip_spec(timeline.tracks[0][0])
    assert recovered.asset_key == "nico"
    assert recovered.frame_mode == FrameMode.PORTRAIT_CROP

    # A transient renderer failure must be retriable from the immutable
    # committed plan; it must not create a duplicate timeline version.
    rerun = pipeline.run(_job(source_video, source_image))
    assert rerun.timeline_version.version_id == 2
    assert (tmp_path / "storage" / "video-2" / "production_job.json").is_file()


def test_renderer_builds_structured_commands_without_shell_filters(tmp_path: Path) -> None:
    """The renderer only accepts structured crop/layout data and emits argument lists."""
    renderer = ProductionRenderer(storage_root=tmp_path)
    command = renderer.build_segment_command(
        source_path=tmp_path / "source.mp4",
        output_path=tmp_path / "segment.mp4",
        clip=ProductionClip(
            asset_key="source",
            source_start_ms=250,
            duration_ms=1000,
            frame_mode=FrameMode.PORTRAIT_CROP,
            crop=CropWindow(width=405, height=720, x=437, y=0),
        ),
        target_width=1080,
        target_height=1920,
        target_fps=30.0,
        is_image=False,
        has_audio=True,
    )

    assert command[0] == "ffmpeg"
    assert "-ss" in command and "0.250" in command
    assert "crop=405:720:437:0" in command[command.index("-vf") + 1]
    assert all("shell" not in item.lower() for item in command)


def test_production_job_rejects_unknown_clip_asset(tmp_path: Path) -> None:
    """A production request cannot produce an untraceable clip."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")

    with pytest.raises(ValueError, match="unknown asset_key"):
        ProductionJob(
            project_id="p",
            title="t",
            assets=[ProductionAssetInput(asset_key="known", source_path=str(source), kind="video")],
            clips=[ProductionClip(asset_key="missing", duration_ms=1000)],
            user_brief="brief",
        )


def test_production_job_enforces_restricted_asset_context(tmp_path: Path) -> None:
    """A restricted photo cannot be placed with a different on-screen identification."""
    source = tmp_path / "artifices.jpg"
    source.write_bytes(b"image source")

    with pytest.raises(ValueError, match="required_body"):
        ProductionJob(
            project_id="p",
            title="t",
            assets=[
                ProductionAssetInput(
                    asset_key="artifices",
                    source_path=str(source),
                    kind="image",
                    required_body="Artífices del proyecto",
                )
            ],
            clips=[
                ProductionClip(
                    asset_key="artifices",
                    duration_ms=1_000,
                    frame_mode=FrameMode.FIT_BLUR,
                    body="Otra mención",
                    use_source_audio=False,
                )
            ],
            user_brief="brief",
            transition_ms=0,
        )
