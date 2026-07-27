"""Deterministic FFmpeg proxy generator worker."""

import subprocess
from pathlib import Path

from workers.exceptions import FFmpegError, TimeoutError, WorkerError
from workers.ffprobe_inspector import FFprobeInspector


class ProxyWorker:
    """Worker for generating lightweight editable proxy videos deterministically.

    Enforces ADR 0002 / ADR 0006: Strictly uses argument lists with timeouts,
    never shell=True. Idempotent: skips if proxy already exists and is valid.
    """

    @classmethod
    def generate_proxy(
        cls,
        input_path: Path,
        output_path: Path,
        resolution: str = "1280x720",
        crf: int = 28,
        preset: str = "veryfast",
        keyframe_interval: int = 30,
        timeout: float = 300.0,
    ) -> Path:
        """Generate a lightweight proxy video optimized for agent scrubbing and preview."""
        if not input_path.exists() or not input_path.is_file():
            raise WorkerError(f"Input file not found: {input_path}")

        # Idempotency check
        if output_path.exists() and output_path.stat().st_size > 0:
            try:
                FFprobeInspector.inspect(output_path, timeout=10.0)
                return output_path
            except Exception:
                pass  # Re-encode if existing proxy is invalid

        output_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            str(crf),
            "-g",
            str(keyframe_interval),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
        ]

        parts = resolution.split("x")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            cmd.extend(["-vf", f"scale={parts[0]}:{parts[1]}"])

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
                f"ffmpeg proxy generation timed out after {timeout}s on {input_path}"
            ) from e
        except OSError as e:
            raise FFmpegError(f"Failed to execute ffmpeg binary: {e}") from e

        if result.returncode != 0:
            err = result.stderr.strip()
            raise FFmpegError(
                f"ffmpeg proxy generation exited with code {result.returncode}: {err}"
            )

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise FFmpegError(f"ffmpeg completed but proxy file is empty or missing: {output_path}")

        return output_path
