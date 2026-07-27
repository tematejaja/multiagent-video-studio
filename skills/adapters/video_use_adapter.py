"""Official upstream Video Use suite adapter (ADR 0003).

Enforces thin contract translation, strict security checks (no shell=True,
no writing to originals/ directory), idempotency, and catalog verification.
"""

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from domain.common import DomainBaseModel
from domain.transcription import Transcript
from skills.adapters.exceptions import (
    AdapterError,
    AdapterValidationError,
    FrameExtractionError,
    SkillNotAvailableError,
    TranscriptionError,
    VideoEditError,
)
from skills.registry.loader import get_skill_by_id
from skills.registry.schema import SkillEntry


class FrameExtractionInput(DomainBaseModel):
    """Input contract for deterministic frame extraction."""

    input_path: Path = Field(..., description="Path to input video file.")
    output_dir: Path = Field(..., description="Directory where frames will be saved.")
    mode: Literal["scene", "keyframe", "interval"] = Field(
        "interval", description="Extraction mode."
    )
    interval_sec: float = Field(5.0, gt=0.0, description="Interval in seconds for interval mode.")
    timeout_sec: float = Field(120.0, gt=0.0, description="Timeout in seconds.")
    file_prefix: str = Field("frame", description="Prefix for generated frame files.")


class FrameExtractionOutput(DomainBaseModel):
    """Output contract for frame extraction."""

    skill_id: str = Field("video-understand", frozen=True)
    input_path: Path
    output_dir: Path
    extracted_frames: list[Path] = Field(default_factory=list)
    mode: str
    is_cached: bool = Field(False, description="True if frames were returned from cache.")


class AudioExtractionInput(DomainBaseModel):
    """Input contract for audio extraction."""

    input_path: Path = Field(..., description="Path to input video file.")
    output_path: Path = Field(..., description="Path for generated audio file.")
    audio_format: Literal["aac", "wav", "mp3"] = Field("aac", description="Target format.")
    sample_rate: int = Field(48000, gt=0, description="Sample rate in Hz.")
    channels: int = Field(2, gt=0, description="Number of audio channels.")
    timeout_sec: float = Field(60.0, gt=0.0, description="Timeout in seconds.")


class AudioExtractionOutput(DomainBaseModel):
    """Output contract for audio extraction."""

    skill_id: str = Field("video-edit", frozen=True)
    input_path: Path
    output_path: Path
    audio_format: str
    is_cached: bool = Field(False, description="True if output was returned from cache.")


class ClipTrimInput(DomainBaseModel):
    """Input contract for clip trimming."""

    input_path: Path = Field(..., description="Path to input video file.")
    output_path: Path = Field(..., description="Path for trimmed output file.")
    start_ms: int = Field(..., ge=0, description="Start timestamp in milliseconds.")
    end_ms: int = Field(..., ge=0, description="End timestamp in milliseconds.")
    reencode: bool = Field(
        True, description="If True re-encodes, if False uses stream copy (-c copy)."
    )
    timeout_sec: float = Field(120.0, gt=0.0, description="Timeout in seconds.")

    @model_validator(mode="after")
    def validate_timestamps(self) -> "ClipTrimInput":
        """Ensure end_ms is strictly greater than start_ms."""
        if self.end_ms <= self.start_ms:
            raise ValueError(
                f"end_ms ({self.end_ms}) must be strictly greater than start_ms ({self.start_ms})."
            )
        return self


class ClipTrimOutput(DomainBaseModel):
    """Output contract for clip trimming."""

    skill_id: str = Field("video-edit", frozen=True)
    input_path: Path
    output_path: Path
    start_ms: int
    end_ms: int
    reencoded: bool
    is_cached: bool = Field(False, description="True if output was returned from cache.")


class TranscriptionInput(DomainBaseModel):
    """Input contract for audio transcription."""

    input_path: Path = Field(..., description="Path to input video or audio file.")
    asset_id: str = Field(..., description="Target video asset ID.")
    language: str = Field("es", description="ISO language code.")
    model: str = Field("whisper-1", description="ASR model name.")
    timeout_sec: float = Field(300.0, gt=0.0, description="Timeout in seconds.")


class TranscriptionOutput(DomainBaseModel):
    """Output contract for audio transcription."""

    skill_id: str = Field("video-understand", frozen=True)
    transcript: Transcript
    is_cached: bool = Field(False, description="True if transcript was returned from cache.")


class VideoUseAdapter:
    """Official upstream Video Use suite adapter (ADR 0003).

    Enforces thin contract translation, strict security checks (no shell=True,
    no writing to originals/ directory), idempotency, and catalog verification.
    """

    def __init__(
        self,
        enabled: bool = True,
        asr_runner: Callable[[TranscriptionInput], Transcript] | None = None,
    ) -> None:
        self.enabled = enabled
        self.asr_runner = asr_runner

    def check_skill_availability(self, skill_id: str) -> SkillEntry:
        """Verify that the upstream skill is registered, pinned, and enabled."""
        if not self.enabled:
            raise SkillNotAvailableError(
                f"Video Use adapter is administratively disabled (attempted skill: {skill_id}).",
                skill_id=skill_id,
            )
        skill = get_skill_by_id(skill_id)
        if skill is None:
            raise SkillNotAvailableError(
                f"Skill '{skill_id}' is not registered in catalog.yaml.",
                skill_id=skill_id,
            )
        if not skill.adapter_required or skill.adapter_id != "video-use-adapter":
            raise AdapterValidationError(
                f"Skill '{skill_id}' does not require video-use-adapter per ADR 0003.",
                skill_id=skill_id,
            )
        return skill

    @staticmethod
    def _validate_paths(input_path: Path, output_path: Path) -> None:
        """Validate input exists and output does not violate immutability rules."""
        if not input_path.exists() or not input_path.is_file():
            raise AdapterValidationError(f"Input file does not exist: {input_path}")

        out_posix = output_path.resolve().as_posix().lower()
        if "/originals/" in out_posix or out_posix.rstrip("/") == "/originals":
            raise AdapterValidationError(
                "Immutability violation (ADR 0002/0005): Cannot write output to "
                f"originals directory: {output_path}"
            )
        if output_path.resolve() == input_path.resolve():
            raise AdapterValidationError(
                "Immutability violation: Output path cannot be identical to "
                f"input path: {output_path}"
            )

    @staticmethod
    def _run_command(
        cmd: list[str],
        timeout_sec: float,
        skill_id: str,
        error_cls: type[AdapterError],
    ) -> subprocess.CompletedProcess[str]:
        """Run a CLI subprocess deterministically with argument list and timeout (shell=False)."""
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=True,
                shell=False,
            )
            return result
        except subprocess.TimeoutExpired as exc:
            raise error_cls(
                f"Command timed out after {timeout_sec}s: {' '.join(cmd)}",
                skill_id=skill_id,
            ) from exc
        except subprocess.CalledProcessError as exc:
            raise error_cls(
                f"Command failed with return code {exc.returncode}: {exc.stderr}",
                skill_id=skill_id,
            ) from exc
        except Exception as exc:
            raise error_cls(
                f"Unexpected error executing command: {exc}",
                skill_id=skill_id,
            ) from exc

    def extract_frames(self, input_data: FrameExtractionInput) -> FrameExtractionOutput:
        """Extract frames deterministically from video using ffmpeg without shell."""
        self.check_skill_availability("video-understand")
        self._validate_paths(input_data.input_path, input_data.output_dir)

        input_data.output_dir.mkdir(parents=True, exist_ok=True)
        existing_frames = sorted(
            list(input_data.output_dir.glob(f"{input_data.file_prefix}_*.jpg"))
        )
        if existing_frames and all(f.stat().st_size > 0 for f in existing_frames):
            return FrameExtractionOutput(
                skill_id="video-understand",
                input_path=input_data.input_path,
                output_dir=input_data.output_dir,
                extracted_frames=existing_frames,
                mode=input_data.mode,
                is_cached=True,
            )

        vf_filter = ""
        if input_data.mode == "interval":
            vf_filter = f"fps=1/{input_data.interval_sec}"
        elif input_data.mode == "keyframe":
            vf_filter = "select='eq(pict_type,I)'"
        elif input_data.mode == "scene":
            vf_filter = "select='gt(scene,0.4)'"

        out_pattern = str(input_data.output_dir / f"{input_data.file_prefix}_%04d.jpg")
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_data.input_path),
            "-vf",
            vf_filter,
            "-vsync",
            "vfr",
            "-q:v",
            "2",
            out_pattern,
        ]

        self._run_command(
            cmd,
            timeout_sec=input_data.timeout_sec,
            skill_id="video-understand",
            error_cls=FrameExtractionError,
        )

        extracted = sorted(list(input_data.output_dir.glob(f"{input_data.file_prefix}_*.jpg")))
        return FrameExtractionOutput(
            skill_id="video-understand",
            input_path=input_data.input_path,
            output_dir=input_data.output_dir,
            extracted_frames=extracted,
            mode=input_data.mode,
            is_cached=False,
        )

    def extract_audio(self, input_data: AudioExtractionInput) -> AudioExtractionOutput:
        """Extract audio track from video deterministically using ffmpeg without shell."""
        self.check_skill_availability("video-edit")
        self._validate_paths(input_data.input_path, input_data.output_path)

        if input_data.output_path.exists() and input_data.output_path.stat().st_size > 0:
            return AudioExtractionOutput(
                skill_id="video-edit",
                input_path=input_data.input_path,
                output_path=input_data.output_path,
                audio_format=input_data.audio_format,
                is_cached=True,
            )

        input_data.output_path.parent.mkdir(parents=True, exist_ok=True)
        acodec = "pcm_s16le" if input_data.audio_format == "wav" else input_data.audio_format
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_data.input_path),
            "-vn",
            "-acodec",
            acodec,
            "-ar",
            str(input_data.sample_rate),
            "-ac",
            str(input_data.channels),
            str(input_data.output_path),
        ]

        self._run_command(
            cmd,
            timeout_sec=input_data.timeout_sec,
            skill_id="video-edit",
            error_cls=VideoEditError,
        )
        return AudioExtractionOutput(
            skill_id="video-edit",
            input_path=input_data.input_path,
            output_path=input_data.output_path,
            audio_format=input_data.audio_format,
            is_cached=False,
        )

    def trim_clip(self, input_data: ClipTrimInput) -> ClipTrimOutput:
        """Trim video clip deterministically by timestamps without shell."""
        self.check_skill_availability("video-edit")
        self._validate_paths(input_data.input_path, input_data.output_path)

        if input_data.output_path.exists() and input_data.output_path.stat().st_size > 0:
            return ClipTrimOutput(
                skill_id="video-edit",
                input_path=input_data.input_path,
                output_path=input_data.output_path,
                start_ms=input_data.start_ms,
                end_ms=input_data.end_ms,
                reencoded=input_data.reencode,
                is_cached=True,
            )

        input_data.output_path.parent.mkdir(parents=True, exist_ok=True)
        start_sec = input_data.start_ms / 1000.0
        duration_sec = (input_data.end_ms - input_data.start_ms) / 1000.0

        if input_data.reencode:
            cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                f"{start_sec:.3f}",
                "-i",
                str(input_data.input_path),
                "-t",
                f"{duration_sec:.3f}",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                str(input_data.output_path),
            ]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                f"{start_sec:.3f}",
                "-i",
                str(input_data.input_path),
                "-t",
                f"{duration_sec:.3f}",
                "-c",
                "copy",
                str(input_data.output_path),
            ]

        self._run_command(
            cmd,
            timeout_sec=input_data.timeout_sec,
            skill_id="video-edit",
            error_cls=VideoEditError,
        )
        return ClipTrimOutput(
            skill_id="video-edit",
            input_path=input_data.input_path,
            output_path=input_data.output_path,
            start_ms=input_data.start_ms,
            end_ms=input_data.end_ms,
            reencoded=input_data.reencode,
            is_cached=False,
        )

    def transcribe_audio(self, input_data: TranscriptionInput) -> TranscriptionOutput:
        """Transcribe audio into an immutable domain Transcript entity."""
        self.check_skill_availability("video-understand")
        if not input_data.input_path.exists() or not input_data.input_path.is_file():
            raise AdapterValidationError(f"Input file does not exist: {input_data.input_path}")

        if self.asr_runner is not None:
            transcript = self.asr_runner(input_data)
            return TranscriptionOutput(
                skill_id="video-understand",
                transcript=transcript,
                is_cached=False,
            )

        raise TranscriptionError(
            "ASR transcription provider is not configured. Inject an offline or "
            "online ASR runner into VideoUseAdapter.",
            skill_id="video-understand",
        )
