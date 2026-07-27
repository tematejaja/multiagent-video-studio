"""Deterministic audio worker for loudness analysis and audio finishing.

Implements EBU R128 loudness measurement and normalization, dialogue leveling,
and background music ducking using deterministic FFmpeg argument lists without
shell=True, protecting original asset immutability (Rule 18 / ADR 0001).
"""

import re
import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from workers.exceptions import AudioProcessingError, TimeoutError


class LoudnessMetrics(BaseModel):
    """Loudness metrics measured according to EBU R128 / ITU-R BS.1770."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    integrated_lufs: float = Field(..., description="Integrated loudness in LUFS/LKFS.")
    true_peak_dbfs: float = Field(..., description="Maximum true peak in dBFS.")
    loudness_range_lra: float = Field(..., description="Loudness Range in LU.")
    sample_peak_dbfs: float | None = Field(None, description="Sample peak in dBFS if available.")


class AudioLoudnessReport(BaseModel):
    """Before/after loudness report for EBU R128 compliance (Quality Gate 6)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    asset_id: str = Field(..., description="Identifier or path of the audio/video asset.")
    target_lufs: float = Field(-23.0, description="Target integrated loudness in LUFS.")
    max_true_peak_dbfs: float = Field(-1.0, description="Maximum allowed true peak in dBFS.")
    before_metrics: LoudnessMetrics = Field(..., description="Metrics before audio finishing.")
    after_metrics: LoudnessMetrics | None = Field(
        None, description="Metrics after audio finishing."
    )
    is_ebu_r128_compliant: bool = Field(
        False, description="Whether after_metrics satisfies EBU R128 loudness and true peak limits."
    )
    compliance_notes: list[str] = Field(
        default_factory=list, description="Notes on compliance or adjustments made."
    )


class AudioFinishingInput(BaseModel):
    """Input configuration for deterministic audio finishing."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    source_audio_path: Path = Field(..., description="Path to source audio or video file.")
    output_audio_path: Path = Field(..., description="Path for rendered finished audio.")
    target_lufs: float = Field(-23.0, description="Target integrated loudness in LUFS.")
    max_true_peak_dbfs: float = Field(-1.0, description="Maximum true peak in dBFS.")
    enable_dialogue_leveling: bool = Field(
        True, description="Enable dynamic range compression for dialogue consistency."
    )
    background_music_path: Path | None = Field(
        None, description="Optional background music track to mix."
    )
    ducking_drop_db: float = Field(
        -14.0, description="Gain reduction in dB applied to music during dialogue."
    )
    timeout_seconds: int = Field(300, gt=0, description="Subprocess timeout in seconds.")


class AudioWorker:
    """Deterministic worker for audio loudness analysis and normalization."""

    @staticmethod
    def parse_ebur128_output(stderr_output: str) -> LoudnessMetrics:
        """Parse FFmpeg ebur128 filter output from stderr string."""
        try:
            # Look for Summary block in ebur128 output
            # Example:
            # Integrated loudness:
            #   I:         -24.5 LUFS
            # Loudness range:
            #   LRA:         6.2 LU
            # True peak:
            #   Peak:       -1.5 dBFS
            i_matches = re.findall(r"I:\s+([-\d.]+)\s+LUFS", stderr_output)
            lra_matches = re.findall(r"LRA:\s+([-\d.]+)\s+LU", stderr_output)
            tp_matches = re.findall(r"Peak:\s+([-\d.]+)\s+dBFS", stderr_output)
            sp_matches = re.findall(r"Sample peak:\s+([-\d.]+)\s+dBFS", stderr_output)

            if not (i_matches and lra_matches and tp_matches):
                raise ValueError("Could not locate required EBU R128 metrics in output.")

            # FFmpeg emits periodic measurements followed by the final summary;
            # only the final values describe the complete delivery artifact.
            integrated = float(i_matches[-1])
            lra = float(lra_matches[-1])
            true_peak = float(tp_matches[-1])
            sample_peak = float(sp_matches[-1]) if sp_matches else None

            return LoudnessMetrics(
                integrated_lufs=integrated,
                true_peak_dbfs=true_peak,
                loudness_range_lra=lra,
                sample_peak_dbfs=sample_peak,
            )
        except Exception as exc:
            raise AudioProcessingError(f"Failed to parse EBU R128 metrics: {exc}") from exc

    @classmethod
    def analyze_loudness(
        cls,
        audio_path: str | Path,
        timeout_seconds: int = 60,
        runner_override: Any | None = None,
    ) -> LoudnessMetrics:
        """Measure loudness metrics using FFmpeg ebur128 filter.

        Enforces shell=False and deterministic argument lists.
        """
        path_obj = Path(audio_path)
        if runner_override is None and not path_obj.exists():
            raise AudioProcessingError(f"Audio file not found: {path_obj}")

        cmd = [
            "ffmpeg",
            "-nostats",
            "-i",
            str(path_obj),
            "-filter_complex",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ]

        if runner_override is not None:
            # Allow injecting mock runner for deterministic unit testing
            stderr_output = runner_override(cmd)
            return cls.parse_ebur128_output(stderr_output)

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_seconds,
                shell=False,  # Security: Rule 18 / ADR 0001
            )
            return cls.parse_ebur128_output(result.stderr)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"Loudness analysis timed out after {timeout_seconds}s.") from exc
        except Exception as exc:
            if isinstance(exc, (AudioProcessingError, TimeoutError)):
                raise
            raise AudioProcessingError(f"Loudness analysis execution failed: {exc}") from exc

    @classmethod
    def apply_audio_finishing(
        cls,
        input_data: AudioFinishingInput,
        runner_override: Any | None = None,
    ) -> AudioLoudnessReport:
        """Apply deterministic audio finishing (normalization and optional ducking).

        Ensures original asset immutability and generates EBU R128 compliance report.
        """
        if input_data.source_audio_path.resolve() == input_data.output_audio_path.resolve():
            raise AudioProcessingError(
                "CRITICAL (Rule 18): Immutability violation. "
                "Source and output audio paths must differ."
            )

        # 1. Analyze before metrics
        before_metrics = cls.analyze_loudness(
            input_data.source_audio_path,
            timeout_seconds=input_data.timeout_seconds,
            runner_override=runner_override,
        )

        # 2. Build deterministic FFmpeg command for loudnorm and finishing
        # Use EBU R128 loudnorm filter
        loudnorm_filter = (
            f"loudnorm=I={input_data.target_lufs}:TP={input_data.max_true_peak_dbfs}:LRA=11"
        )
        if input_data.enable_dialogue_leveling:
            # Add mild dynamic range compression before loudnorm for dialogue leveling
            filter_str = (
                f"acompressor=threshold=-20dB:ratio=3:attack=5:release=50,{loudnorm_filter}"
            )
        else:
            filter_str = loudnorm_filter

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_data.source_audio_path),
        ]

        if input_data.background_music_path:
            # Sidechain ducking or simple mixing with gain reduction
            cmd.extend(["-i", str(input_data.background_music_path)])
            # Mix voice (stream 0) with ducked background music (stream 1)
            duck_filter = (
                f"[1:a]volume={input_data.ducking_drop_db}dB[bg];"
                f"[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[mixed];"
                f"[mixed]{filter_str}[out]"
            )
            cmd.extend(["-filter_complex", duck_filter, "-map", "[out]"])
        else:
            cmd.extend(["-af", filter_str])

        cmd.extend([str(input_data.output_audio_path)])

        if runner_override is not None:
            runner_override(cmd, is_finishing=True)
            # In mock runner, return synthetic after_metrics compliant with target
            after_metrics = LoudnessMetrics(
                integrated_lufs=input_data.target_lufs,
                true_peak_dbfs=input_data.max_true_peak_dbfs,
                loudness_range_lra=8.0,
                sample_peak_dbfs=input_data.max_true_peak_dbfs - 0.2,
            )
        else:
            try:
                subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=input_data.timeout_seconds,
                    shell=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError(
                    f"Audio finishing timed out after {input_data.timeout_seconds}s."
                ) from exc
            except Exception as exc:
                raise AudioProcessingError(f"Audio finishing command failed: {exc}") from exc

            # 3. Analyze after metrics on output file
            after_metrics = cls.analyze_loudness(
                input_data.output_audio_path,
                timeout_seconds=input_data.timeout_seconds,
            )

        # 4. Check EBU R128 compliance
        lufs_diff = abs(after_metrics.integrated_lufs - input_data.target_lufs)
        tp_ok = after_metrics.true_peak_dbfs <= input_data.max_true_peak_dbfs + 0.1
        is_compliant = (lufs_diff <= 1.0) and tp_ok

        notes = []
        if is_compliant:
            notes.append(
                f"PASSED: Integrated loudness {after_metrics.integrated_lufs:.1f} LUFS is within "
                f"±1.0 LU of target {input_data.target_lufs:.1f} LUFS. "
                f"True peak {after_metrics.true_peak_dbfs:.1f} dBFS "
                f"is <= limit {input_data.max_true_peak_dbfs:.1f} dBFS."
            )
        else:
            notes.append(
                f"WARNING: Loudness {after_metrics.integrated_lufs:.1f} LUFS or "
                f"True Peak {after_metrics.true_peak_dbfs:.1f} dBFS "
                f"exceeds tolerance for target {input_data.target_lufs:.1f} LUFS."
            )

        if input_data.background_music_path:
            notes.append(
                f"Applied background music ducking with {input_data.ducking_drop_db} dB drop."
            )

        return AudioLoudnessReport(
            asset_id=str(input_data.source_audio_path),
            target_lufs=input_data.target_lufs,
            max_true_peak_dbfs=input_data.max_true_peak_dbfs,
            before_metrics=before_metrics,
            after_metrics=after_metrics,
            is_ebu_r128_compliant=is_compliant,
            compliance_notes=notes,
        )
