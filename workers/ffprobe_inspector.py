"""Deterministic FFprobe inspector for media technical metadata extraction."""

import contextlib
import json
import subprocess
from pathlib import Path
from typing import Any

from domain import MediaTechnicalMetadata
from workers.exceptions import FFprobeError, TimeoutError, WorkerError


class FFprobeInspector:
    """Inspector class that runs ffprobe deterministically without shell execution.

    Enforces ADR 0002 / ADR 0006: Strictly uses argument lists with timeouts,
    never shell=True.
    """

    @classmethod
    def inspect(cls, file_path: Path, timeout: float = 30.0) -> MediaTechnicalMetadata:
        """Inspect a media file and return typed MediaTechnicalMetadata."""
        if not file_path.exists() or not file_path.is_file():
            raise WorkerError(f"File not found or not a regular file: {file_path}")

        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(file_path),
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                shell=False,  # Enforce ADR 0006
                check=False,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as e:
            raise TimeoutError(
                f"ffprobe inspection timed out after {timeout} seconds on {file_path}"
            ) from e
        except OSError as e:
            raise FFprobeError(f"Failed to execute ffprobe binary: {e}") from e

        if result.returncode != 0:
            raise FFprobeError(
                f"ffprobe exited with code {result.returncode}: {result.stderr.strip()}"
            )

        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as e:
            raise FFprobeError(f"Failed to parse ffprobe JSON output: {e}") from e

        return cls.parse_ffprobe_json(data)

    @staticmethod
    def _parse_fps(rate_str: str | None) -> float:
        """Parse frame rate string like '24/1' or '30000/1001' into float."""
        if not rate_str or rate_str == "0/0":
            return 0.0
        try:
            if "/" in rate_str:
                num_str, den_str = rate_str.split("/")
                num, den = float(num_str), float(den_str)
                return round(num / den, 3) if den != 0 else 0.0
            return round(float(rate_str), 3)
        except (ValueError, ZeroDivisionError):
            return 0.0

    @classmethod
    def parse_ffprobe_json(cls, data: dict[str, Any]) -> MediaTechnicalMetadata:
        """Parse raw ffprobe JSON dictionary into MediaTechnicalMetadata."""
        streams = data.get("streams", [])
        fmt = data.get("format", {})

        video_stream: dict[str, Any] | None = None
        audio_stream: dict[str, Any] | None = None

        for stream in streams:
            codec_type = stream.get("codec_type")
            if codec_type == "video" and video_stream is None:
                video_stream = stream
            elif codec_type == "audio" and audio_stream is None:
                audio_stream = stream

        # Extract duration
        duration_sec = 0.0
        if "duration" in fmt:
            with contextlib.suppress(ValueError, TypeError):
                duration_sec = float(fmt["duration"])
        elif video_stream and "duration" in video_stream:
            with contextlib.suppress(ValueError, TypeError):
                duration_sec = float(video_stream["duration"])
        elif audio_stream and "duration" in audio_stream:
            with contextlib.suppress(ValueError, TypeError):
                duration_sec = float(audio_stream["duration"])

        duration_ms = max(0, int(round(duration_sec * 1000)))

        # Video attributes
        width = 0
        height = 0
        fps = 0.0
        video_codec = None
        if video_stream:
            width = int(video_stream.get("width", 0))
            height = int(video_stream.get("height", 0))
            fps = cls._parse_fps(
                video_stream.get("r_frame_rate") or video_stream.get("avg_frame_rate")
            )
            video_codec = video_stream.get("codec_name")

        # Audio attributes
        audio_codec = None
        audio_sample_rate = None
        audio_channels = None
        if audio_stream:
            audio_codec = audio_stream.get("codec_name")
            try:
                audio_sample_rate = int(audio_stream.get("sample_rate", 0))
            except (ValueError, TypeError):
                audio_sample_rate = None
            try:
                audio_channels = int(audio_stream.get("channels", 0))
            except (ValueError, TypeError):
                audio_channels = None

        return MediaTechnicalMetadata(
            duration_ms=max(1, duration_ms),
            width=max(1, width),
            height=max(1, height),
            fps=fps if fps > 0 else 24.0,
            video_codec=video_codec or "unknown",
            audio_codec=audio_codec or "none",
            audio_sample_rate=max(1, audio_sample_rate or 48000),
            audio_channels=max(1, audio_channels or 2),
            loudness_integrated_lufs=None,
        )
