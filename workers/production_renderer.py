"""Real FFmpeg renderer owned by the deterministic production worker."""

import json
import shutil
import subprocess
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from domain.production import FrameMode, ProductionClip
from timeline.otio_adapter import OTIOAdapter
from workers.exceptions import FFmpegError, FFprobeError, TimeoutError, WorkerError


class RenderedArtifact(BaseModel):
    """Verified artifact emitted by the production render worker."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    output_path: Path
    duration_ms: int = Field(..., gt=0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)
    fps: float = Field(..., gt=0.0)
    audio_present: bool


class ProductionRenderer:
    """Renders only committed OTIO clips through fixed, structured FFmpeg arguments."""

    def __init__(self, storage_root: Path, timeout_seconds: int = 600) -> None:
        self.storage_root = storage_root.resolve()
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _parse_resolution(value: str) -> tuple[int, int]:
        try:
            width_text, height_text = value.lower().split("x", maxsplit=1)
            width, height = int(width_text), int(height_text)
        except (AttributeError, ValueError) as exc:
            raise WorkerError(f"Invalid target resolution: {value}") from exc
        if width <= 0 or height <= 0:
            raise WorkerError(f"Invalid target resolution: {value}")
        return width, height

    @staticmethod
    def _seconds(milliseconds: int) -> str:
        return f"{milliseconds / 1000:.3f}"

    def _uri_to_safe_path(self, uri: str) -> Path:
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme != "file":
            raise WorkerError(f"Only file:// media URIs are supported by the local renderer: {uri}")
        path = Path(urllib.request.url2pathname(parsed.path)).resolve()
        originals = (self.storage_root / "originals").resolve()
        try:
            path.relative_to(originals)
        except ValueError as exc:
            message = f"Media URI resolves outside immutable originals storage: {path}"
            raise WorkerError(message) from exc
        if not path.is_file():
            raise WorkerError(f"Committed media source is missing: {path}")
        return path

    @staticmethod
    def _is_image(path: Path) -> bool:
        return path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}

    @staticmethod
    def _has_audio(path: Path) -> bool:
        command = [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            str(path),
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"Audio probe timed out for {path}") from exc
        if completed.returncode != 0:
            raise FFprobeError(completed.stderr.strip() or f"Could not inspect audio for {path}")
        data = json.loads(completed.stdout)
        return bool(data.get("streams"))

    @staticmethod
    def _video_filter(clip: ProductionClip, width: int, height: int, fps: float) -> str:
        fps_text = f"{fps:g}"
        if clip.frame_mode == FrameMode.PORTRAIT_CROP:
            if clip.crop is None:
                raise WorkerError("portrait_crop clip is missing its approved crop window")
            crop = clip.crop
            return (
                f"crop={crop.width}:{crop.height}:{crop.x}:{crop.y},"
                f"scale={width}:{height}:flags=lanczos,fps={fps_text},format=yuv420p"
            )
        if clip.frame_mode == FrameMode.COVER:
            return (
                f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={width}:{height},fps={fps_text},format=yuv420p"
            )
        if clip.frame_mode == FrameMode.FIT_BLUR:
            return (
                f"split=2[bgsrc][fgsrc];"
                f"[bgsrc]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},boxblur=20:1[bg];"
                f"[fgsrc]scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={fps_text},format=yuv420p[vout]"
            )
        raise WorkerError(f"Unsupported frame mode: {clip.frame_mode}")

    def build_segment_command(
        self,
        source_path: Path,
        output_path: Path,
        clip: ProductionClip,
        target_width: int,
        target_height: int,
        target_fps: float,
        is_image: bool,
        has_audio: bool,
    ) -> list[str]:
        """Build a shell-free command for one normalized source segment."""
        duration = self._seconds(clip.duration_ms)
        command = ["ffmpeg", "-y"]
        if is_image:
            command.extend(
                [
                    "-loop",
                    "1",
                    "-framerate",
                    f"{target_fps:g}",
                    "-t",
                    duration,
                    "-i",
                    str(source_path),
                ]
            )
        else:
            command.extend(
                [
                    "-ss",
                    self._seconds(clip.source_start_ms),
                    "-t",
                    duration,
                    "-i",
                    str(source_path),
                ]
            )

        use_audio = has_audio and clip.use_source_audio and not is_image
        if not use_audio:
            command.extend(["-f", "lavfi", "-t", duration, "-i", "anullsrc=r=48000:cl=stereo"])

        filter_value = self._video_filter(clip, target_width, target_height, target_fps)
        if clip.frame_mode == FrameMode.FIT_BLUR:
            command.extend(["-filter_complex", f"[0:v]{filter_value}", "-map", "[vout]"])
        else:
            command.extend(["-vf", filter_value, "-map", "0:v:0"])

        if use_audio:
            audio_filter = "aresample=48000,volume=0.65"
            command.extend(["-map", "0:a:0", "-af", audio_filter])
        else:
            command.extend(["-map", "1:a:0"])

        command.extend(
            [
                "-shortest",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
        )
        return command

    def _run_ffmpeg(self, command: list[str]) -> None:
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout_seconds,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"FFmpeg timed out after {self.timeout_seconds}s") from exc
        if completed.returncode != 0:
            raise FFmpegError(completed.stderr.strip() or "FFmpeg exited with an unknown error")

    @staticmethod
    def _read_render_metadata(otio_clip: Any) -> dict[str, Any]:
        clip_name = getattr(otio_clip, "name", "?")
        # OTIO materializes nested metadata as AnyDictionary, which behaves like
        # a mapping but is not a Python dict after a serialized round-trip.
        try:
            metadata = dict(getattr(otio_clip, "metadata", {})).get("mavs_render")
        except (TypeError, ValueError) as exc:
            raise WorkerError(f"Clip '{clip_name}' has unreadable render metadata") from exc
        if metadata is None:
            raise WorkerError(f"Clip '{clip_name}' lacks mavs_render metadata")
        try:
            return dict(metadata)
        except (TypeError, ValueError) as exc:
            raise WorkerError(f"Invalid committed render metadata: {exc}") from exc

    def read_clip_spec(self, otio_clip: Any) -> ProductionClip:
        """Read the approved render contract embedded in a committed OTIO clip."""
        try:
            clip_data = self._read_render_metadata(otio_clip)
            clip_data.pop("asset_kind", None)
            clip_data.pop("asset_sha256", None)
            clip_data.pop("production_contract_sha256", None)
            return ProductionClip.model_validate(clip_data)
        except (TypeError, ValueError) as exc:
            raise WorkerError(f"Invalid committed render metadata: {exc}") from exc

    def read_asset_identity(self, otio_clip: Any) -> tuple[str, str, str]:
        """Read immutable asset and approved contract identity from a committed clip."""
        metadata = self._read_render_metadata(otio_clip)
        asset_kind = metadata.get("asset_kind")
        asset_sha256 = metadata.get("asset_sha256")
        contract_sha256 = metadata.get("production_contract_sha256")
        if asset_kind not in {"video", "image"}:
            raise WorkerError("Committed render metadata has an invalid asset_kind")
        if not isinstance(asset_sha256, str) or len(asset_sha256) != 64:
            raise WorkerError("Committed render metadata has an invalid asset_sha256")
        if not isinstance(contract_sha256, str) or len(contract_sha256) != 64:
            raise WorkerError("Committed render metadata has an invalid production contract hash")
        return asset_kind, asset_sha256, contract_sha256

    def _write_ass(self, path: Path, clips: list[ProductionClip], transition_ms: int) -> bool:
        def escape(text: str) -> str:
            return (
                text.replace("\\", "\\\\")
                .replace("{", "\\{")
                .replace("}", "\\}")
                .replace("\n", "\\N")
            )

        events: list[str] = []
        cursor = 0
        for clip in clips:
            duration = clip.duration_ms
            end = min(duration - 250, 2500)
            if clip.headline and end > 300:
                start_time = self._ass_time(cursor + 300)
                end_time = self._ass_time(cursor + end)
                events.append(
                    f"Dialogue: 0,{start_time},{end_time},Header,,0,0,0,,{escape(clip.headline)}"
                )
            if clip.body and end > 550:
                start_time = self._ass_time(cursor + 500)
                end_time = self._ass_time(cursor + end)
                events.append(
                    f"Dialogue: 0,{start_time},{end_time},Body,,0,0,0,,{escape(clip.body)}"
                )
            cursor += duration - transition_ms

        if not events:
            return False
        path.write_text(
            "\n".join(
                [
                    "[Script Info]",
                    "ScriptType: v4.00+",
                    "PlayResX: 1080",
                    "PlayResY: 1920",
                    "ScaledBorderAndShadow: yes",
                    "",
                    "[V4+ Styles]",
                    (
                        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,"
                        "OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,"
                        "ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,"
                        "MarginL,MarginR,MarginV,Encoding"
                    ),
                    (
                        "Style: Header,Arial,46,&H00FFFFFF,&H000000FF,&H00000000,"
                        "&HA8183426,-1,0,0,0,100,100,0,0,3,10,0,7,64,64,190,1"
                    ),
                    (
                        "Style: Body,Arial,34,&H00FFFFFF,&H000000FF,&H00000000,"
                        "&H78000000,-1,0,0,0,100,100,0,0,3,8,0,1,64,64,240,1"
                    ),
                    "",
                    "[Events]",
                    "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
                    *events,
                    "",
                ]
            ),
            encoding="utf-8",
        )
        return True

    @staticmethod
    def _ass_time(milliseconds: int) -> str:
        total_centiseconds = max(0, milliseconds // 10)
        hours, remainder = divmod(total_centiseconds, 360_000)
        minutes, remainder = divmod(remainder, 6_000)
        seconds, centiseconds = divmod(remainder, 100)
        return f"{hours}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"

    def _build_assembly_command(
        self,
        segments: list[Path],
        durations_ms: list[int],
        transition_ms: int,
        output_path: Path,
    ) -> list[str]:
        command = ["ffmpeg", "-y"]
        for segment in segments:
            command.extend(["-i", str(segment)])
        if len(segments) == 1:
            return command + ["-c", "copy", str(output_path)]

        if transition_ms == 0:
            inputs = "".join(f"[{index}:v][{index}:a]" for index in range(len(segments)))
            filter_complex = f"{inputs}concat=n={len(segments)}:v=1:a=1[vout][aout]"
        else:
            transition_seconds = transition_ms / 1000.0
            current_video = "0:v"
            current_audio = "0:a"
            running_seconds = durations_ms[0] / 1000.0
            filters: list[str] = []
            for index in range(1, len(segments)):
                output_video = f"v{index}"
                output_audio = f"a{index}"
                offset = max(0.0, running_seconds - transition_seconds)
                filters.append(
                    f"[{current_video}][{index}:v]xfade=transition=fade:duration={transition_seconds:.3f}:offset={offset:.3f}[{output_video}]"
                )
                filters.append(
                    f"[{current_audio}][{index}:a]acrossfade=d={transition_seconds:.3f}:c1=tri:c2=tri[{output_audio}]"
                )
                current_video = output_video
                current_audio = output_audio
                running_seconds += durations_ms[index] / 1000.0 - transition_seconds
            filter_complex = ";".join(filters) + (
                f";[{current_video}]null[vout];[{current_audio}]anull[aout]"
            )
        return command + [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]

    def _inspect_output(self, output_path: Path) -> RenderedArtifact:
        command = [
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-show_entries",
            "format=duration:stream=codec_type,width,height,avg_frame_rate",
            str(output_path),
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"Output inspection timed out for {output_path}") from exc
        if completed.returncode != 0:
            message = completed.stderr.strip() or f"Could not inspect output {output_path}"
            raise FFprobeError(message)
        data = json.loads(completed.stdout)
        streams = data.get("streams", [])
        video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
        if video is None:
            raise FFprobeError("Rendered output does not contain a video stream")
        frame_rate = str(video.get("avg_frame_rate", "0/1"))
        fps_numerator, fps_denominator = frame_rate.split("/", maxsplit=1)
        fps = float(fps_numerator) / float(fps_denominator)
        duration_ms = int(round(float(data["format"]["duration"]) * 1000))
        return RenderedArtifact(
            output_path=output_path,
            duration_ms=duration_ms,
            width=int(video["width"]),
            height=int(video["height"]),
            fps=fps,
            audio_present=any(stream.get("codec_type") == "audio" for stream in streams),
        )

    def inspect_output(self, output_path: Path) -> RenderedArtifact:
        """Inspect an existing delivery artifact without invoking a new render."""
        return self._inspect_output(output_path)

    def render(
        self,
        *,
        project_id: str,
        timeline: Any,
        timeline_version: int,
        target_resolution: str,
        target_fps: float,
        transition_ms: int = 250,
    ) -> RenderedArtifact:
        """Render one committed timeline into a verified MP4 delivery artifact."""
        width, height = self._parse_resolution(target_resolution)
        track = OTIOAdapter.get_track_by_name(timeline, "video_0")
        if track is None or len(track) == 0:
            raise WorkerError("Cannot render an empty video_0 timeline track")

        render_id = uuid.uuid4().hex
        temp_dir = (
            self.storage_root
            / project_id
            / "tmp"
            / f"render_v{timeline_version}_{render_id}"
        )
        render_dir = self.storage_root / project_id / "renders"
        temp_dir.mkdir(parents=True, exist_ok=False)
        render_dir.mkdir(parents=True, exist_ok=True)
        final_path = render_dir / f"master_v{timeline_version}.mp4"
        staged_final_path = render_dir / f".master_v{timeline_version}_{render_id}.partial.mp4"
        try:
            segments: list[Path] = []
            clips: list[ProductionClip] = []
            durations: list[int] = []
            for index, otio_clip in enumerate(track):
                clip = self.read_clip_spec(otio_clip)
                reference = getattr(otio_clip, "media_reference", None)
                uri = getattr(reference, "target_url", None)
                if not isinstance(uri, str):
                    raise WorkerError(
                        f"Clip '{getattr(otio_clip, 'name', '?')}' has no media URI"
                    )
                source_path = self._uri_to_safe_path(uri)
                is_image = self._is_image(source_path)
                has_audio = False if is_image else self._has_audio(source_path)
                segment_path = temp_dir / f"segment_{index:03d}.mp4"
                self._run_ffmpeg(
                    self.build_segment_command(
                        source_path=source_path,
                        output_path=segment_path,
                        clip=clip,
                        target_width=width,
                        target_height=height,
                        target_fps=target_fps,
                        is_image=is_image,
                        has_audio=has_audio,
                    )
                )
                segments.append(segment_path)
                clips.append(clip)
                durations.append(clip.duration_ms)

            base_path = temp_dir / "assembled.mp4"
            assembly_command = self._build_assembly_command(
                segments,
                durations,
                transition_ms,
                base_path,
            )
            self._run_ffmpeg(assembly_command)

            ass_path = temp_dir / "overlays.ass"
            if self._write_ass(ass_path, clips, transition_ms):
                ffmpeg_ass_path = ass_path.resolve().as_posix().replace(":", r"\:")
                self._run_ffmpeg(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(base_path),
                        "-vf",
                        f"subtitles=filename='{ffmpeg_ass_path}'",
                        "-map",
                        "0:v:0",
                        "-map",
                        "0:a?",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "medium",
                        "-crf",
                        "20",
                        "-pix_fmt",
                        "yuv420p",
                        "-c:a",
                        "copy",
                        "-movflags",
                        "+faststart",
                        str(staged_final_path),
                    ]
                )
            else:
                shutil.copy2(base_path, staged_final_path)

            self._inspect_output(staged_final_path)
            self._run_ffmpeg(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    str(staged_final_path),
                    "-f",
                    "null",
                    "-",
                ]
            )
            staged_final_path.replace(final_path)
            return self._inspect_output(final_path)
        finally:
            staged_final_path.unlink(missing_ok=True)
            shutil.rmtree(temp_dir, ignore_errors=True)
