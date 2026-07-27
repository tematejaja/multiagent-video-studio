"""Unit tests for deterministic media workers and ingest services."""

import contextlib
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest

from domain import MediaTechnicalMetadata, VideoAsset
from workers import (
    AssetExistsError,
    AssetIngestService,
    FFmpegError,
    FFprobeError,
    FFprobeInspector,
    HashMismatchError,
    HashService,
    NormalizationWorker,
    ProxyWorker,
    TimeoutError,
    WorkerError,
)


def test_hash_service_compute_and_verify(tmp_path: Path) -> None:
    """Test SHA-256 calculation and verification."""
    file_path = tmp_path / "sample.txt"
    file_path.write_text("deterministic content for video studio", encoding="utf-8")

    expected_hash = "a628876b87722ffb3d4b797445b4e6f965994902811f6fc522844b4f3868b941"
    actual_hash = HashService.compute_sha256(file_path)
    assert actual_hash == expected_hash

    assert HashService.verify_hash(file_path, expected_hash)
    assert not HashService.verify_hash(file_path, "0" * 64, raise_on_mismatch=False)

    with pytest.raises(HashMismatchError):
        HashService.verify_hash(file_path, "0" * 64, raise_on_mismatch=True)


def test_hash_service_immutable_copy(tmp_path: Path) -> None:
    """Test storing immutable copy and idempotency."""
    source_file = tmp_path / "original.mp4"
    source_file.write_bytes(b"fake video binary data")

    dest_dir = tmp_path / "originals"
    stored_path = HashService.store_immutable_copy(source_file, dest_dir)
    assert stored_path.exists()
    assert stored_path.parent == dest_dir

    # Idempotency check: copying same file again returns same path without error
    stored_path_2 = HashService.store_immutable_copy(source_file, dest_dir)
    assert stored_path_2 == stored_path

    # Attempting to pass a mismatched sha256_hash arg should raise HashMismatchError
    conflict_file = tmp_path / "conflict.mp4"
    conflict_file.write_bytes(b"different binary data")
    sha256_hash = HashService.compute_sha256(source_file)
    with pytest.raises(HashMismatchError):
        HashService.store_immutable_copy(conflict_file, dest_dir, sha256_hash=sha256_hash)

    # Simulate existing destination file on disk having different contents -> AssetExistsError
    with contextlib.suppress(OSError):
        os.chmod(stored_path, stat.S_IWRITE | stat.S_IREAD)
    stored_path.write_bytes(b"corrupted or replaced contents in destination")
    with pytest.raises(AssetExistsError):
        HashService.store_immutable_copy(source_file, dest_dir)


def test_ffprobe_json_parsing() -> None:
    """Test parsing raw JSON from ffprobe into MediaTechnicalMetadata."""
    raw_data = {
        "format": {"duration": "12.345"},
        "streams": [
            {
                "codec_type": "video",
                "width": 1920,
                "height": 1080,
                "r_frame_rate": "24/1",
                "codec_name": "h264",
            },
            {
                "codec_type": "audio",
                "sample_rate": "48000",
                "channels": 2,
                "codec_name": "aac",
            },
        ],
    }

    meta = FFprobeInspector.parse_ffprobe_json(raw_data)
    assert meta.duration_ms == 12345
    assert meta.width == 1920
    assert meta.height == 1080
    assert meta.fps == 24.0
    assert meta.video_codec == "h264"
    assert meta.audio_codec == "aac"
    assert meta.audio_sample_rate == 48000
    assert meta.audio_channels == 2


def test_ffprobe_json_parsing_fallbacks() -> None:
    """Test fallback values in JSON parsing when stream info is missing/zero."""
    raw_data: dict[str, Any] = {"format": {}, "streams": []}
    meta = FFprobeInspector.parse_ffprobe_json(raw_data)
    assert meta.duration_ms == 1
    assert meta.width == 1
    assert meta.height == 1
    assert meta.fps == 24.0
    assert meta.video_codec == "unknown"
    assert meta.audio_codec == "none"
    assert meta.audio_sample_rate == 48000
    assert meta.audio_channels == 2


def test_ffprobe_inspect_mock(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test ffprobe execution enforcing shell=False and argument lists."""
    dummy_file = tmp_path / "test_vid.mp4"
    dummy_file.write_bytes(b"video")

    def mock_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False  # Enforce ADR 0006
        assert cmd[0] == "ffprobe"
        assert str(dummy_file) in cmd
        json_out = '{"format": {"duration": "5.0"}, "streams": [{"codec_type": "video", '
        json_out += '"width": 1280, "height": 720, "r_frame_rate": "30/1", "codec_name": "h264"}]}'
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout=json_out, stderr="")

    monkeypatch.setattr(subprocess, "run", mock_run)
    meta = FFprobeInspector.inspect(dummy_file)
    assert meta.duration_ms == 5000
    assert meta.width == 1280
    assert meta.fps == 30.0


def test_normalization_worker_mock(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test ffmpeg normalization command building and shell=False enforcement."""
    input_file = tmp_path / "input.mov"
    input_file.write_bytes(b"mov data")
    output_file = tmp_path / "output.mp4"

    def mock_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        assert cmd[0] == "ffmpeg"
        assert "-c:v" in cmd and "libx264" in cmd
        assert "-c:a" in cmd and "aac" in cmd
        # Simulate ffmpeg creating the output file
        output_file.write_bytes(b"normalized mp4 data")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", mock_run)
    result_path = NormalizationWorker.normalize(
        input_file, output_file, target_resolution="1280x720"
    )
    assert result_path == output_file
    assert output_file.exists()


def test_proxy_worker_mock(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test proxy generation command building and idempotency."""
    input_file = tmp_path / "source.mp4"
    input_file.write_bytes(b"source data")
    proxy_file = tmp_path / "proxy.mp4"

    def mock_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        assert "-preset" in cmd and "veryfast" in cmd
        assert "-g" in cmd and "30" in cmd
        proxy_file.write_bytes(b"proxy data")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", mock_run)
    result_path = ProxyWorker.generate_proxy(input_file, proxy_file)
    assert result_path == proxy_file

    # Test idempotency: if proxy already exists and inspect passes, skip subprocess call
    def mock_inspect(*args: Any, **kwargs: Any) -> MediaTechnicalMetadata:
        return MediaTechnicalMetadata(
            duration_ms=5000,
            width=1280,
            height=720,
            fps=24.0,
            video_codec="h264",
            audio_codec="aac",
            audio_sample_rate=48000,
            audio_channels=2,
        )

    monkeypatch.setattr(FFprobeInspector, "inspect", mock_inspect)

    # If it called subprocess again, mock_run would be called. Let's make run raise to prove skip
    def fail_run(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("Subprocess should not be called when valid proxy exists")

    monkeypatch.setattr(subprocess, "run", fail_run)
    assert ProxyWorker.generate_proxy(input_file, proxy_file) == proxy_file


def test_asset_ingest_service(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test full ingest orchestration creating immutable VideoAsset."""
    upload_file = tmp_path / "user_upload.mp4"
    upload_file.write_bytes(b"test binary content for video upload")
    storage_root = tmp_path / "storage"

    # Mock FFprobeInspector
    def mock_inspect(*args: Any, **kwargs: Any) -> MediaTechnicalMetadata:
        return MediaTechnicalMetadata(
            duration_ms=60000,
            width=1920,
            height=1080,
            fps=24.0,
            video_codec="h264",
            audio_codec="aac",
            audio_sample_rate=48000,
            audio_channels=2,
        )

    # Mock ProxyWorker
    def mock_proxy(in_p: Path, out_p: Path, **kwargs: Any) -> Path:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(b"fake proxy")
        return out_p

    monkeypatch.setattr(FFprobeInspector, "inspect", mock_inspect)
    monkeypatch.setattr(ProxyWorker, "generate_proxy", mock_proxy)

    asset = AssetIngestService.ingest_asset(
        upload_file, "proj-alpha", storage_root=storage_root, generate_proxy=True
    )
    assert isinstance(asset, VideoAsset)
    assert asset.project_id == "proj-alpha"
    assert asset.original_filename == "user_upload.mp4"
    assert asset.proxy_uri is not None and "proxy.mp4" in asset.proxy_uri
    assert asset.technical_metadata.width == 1920

    # Verify original file in storage exists and original uploaded file was NOT overwritten/deleted
    assert upload_file.exists()
    stored_original = Path(asset.storage_uri.replace("file://", ""))
    assert stored_original.exists()
    assert stored_original.parent == storage_root / "originals"
    assert stored_original != upload_file


def test_worker_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test error raising for workers."""
    dummy_file = tmp_path / "bad.mp4"
    dummy_file.write_bytes(b"bad")

    def mock_run_fail(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="error")

    monkeypatch.setattr(subprocess, "run", mock_run_fail)
    with pytest.raises(FFprobeError):
        FFprobeInspector.inspect(dummy_file)

    out_f = tmp_path / "out.mp4"
    with pytest.raises(FFmpegError):
        NormalizationWorker.normalize(dummy_file, out_f)
    with pytest.raises(FFmpegError):
        ProxyWorker.generate_proxy(dummy_file, out_f)

    with pytest.raises(WorkerError):
        NormalizationWorker.normalize(tmp_path / "missing.mp4", out_f)


def test_timeout_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test TimeoutError when subprocess times out."""
    dummy_file = tmp_path / "timeout.mp4"
    dummy_file.write_bytes(b"data")

    def mock_run_timeout(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=10.0)

    monkeypatch.setattr(subprocess, "run", mock_run_timeout)
    with pytest.raises(TimeoutError):
        FFprobeInspector.inspect(dummy_file)
