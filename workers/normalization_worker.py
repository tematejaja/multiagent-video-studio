"""Deterministic FFmpeg normalization worker."""

import subprocess
from pathlib import Path

from workers.exceptions import FFmpegError, TimeoutError, WorkerError
from workers.ffprobe_inspector import FFprobeInspector


class NormalizationWorker:
    """Worker for normalizing media streams deterministically.

    Enforces ADR 0002 / ADR 0006: Strictly uses argument lists with timeouts,
    never shell=True. Idempotent: skips if target already exists and is valid.
    """

    @classmethod
    def normalize(
        cls,
        input_path: Path,
        output_path: Path,
        target_resolution: str | None = None,
        target_fps: float | None = None,
        timeout: float = 300.0,
    ) -> Path:
        """Normalize audiovisual streams to standard production format (MP4/H.264/AAC)."""
        if not input_path.exists() or not input_path.is_file():
            raise WorkerError(f"Input file not found: {input_path}")

        # Idempotency check
        if output_path.exists() and output_path.stat().st_size > 0:
            try:
                # If output can be inspected cleanly, consider it already normalized
                FFprobeInspector.inspect(output_path, timeout=10.0)
                return output_path
            except Exception:
                pass  # Re-encode if existing file is corrupted or invalid

        output_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
        ]

        vf_filters = []
        if target_resolution:
            # Format expected like "1920x1080" or "1280x720"
            parts = target_resolution.split("x")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                vf_filters.append(f"scale={parts[0]}:{parts[1]}")
        if target_fps and target_fps > 0:
            vf_filters.append(f"fps={target_fps}")

        if vf_filters:
            cmd.extend(["-vf", ",".join(vf_filters)])

        cmd.append(str(output_path))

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
                f"ffmpeg normalization timed out after {timeout}s on {input_path}"
            ) from e
        except OSError as e:
            raise FFmpegError(f"Failed to execute ffmpeg binary: {e}") from e

        if result.returncode != 0:
            err = result.stderr.strip()
            raise FFmpegError(f"ffmpeg normalization exited with code {result.returncode}: {err}")

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise FFmpegError(
                f"ffmpeg completed but output file is empty or missing: {output_path}"
            )

        return output_path
