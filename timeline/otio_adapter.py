"""OpenTimelineIO adapter for serialization, deserialization, and manipulation."""

from pathlib import Path
from typing import Any

import opentimelineio as otio

from timeline.exceptions import InvalidOperationError, TimelineValidationError


class OTIOAdapter:
    """Thin adapter over OpenTimelineIO providing type-safe methods and error wrapping."""

    @staticmethod
    def serialize_to_string(timeline: Any) -> str:
        """Serialize an OpenTimelineIO timeline object to an OTIO JSON string."""
        try:
            res: str = otio.adapters.write_to_string(timeline, "otio_json")
            return res
        except Exception as exc:
            raise TimelineValidationError(
                f"Failed to serialize timeline to string: {exc}", details=[str(exc)]
            ) from exc

    @staticmethod
    def serialize_to_file(timeline: Any, path: Path) -> Path:
        """Serialize an OpenTimelineIO timeline object directly to a file."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            otio.adapters.write_to_file(timeline, str(path), "otio_json")
            return path
        except Exception as exc:
            raise TimelineValidationError(
                f"Failed to serialize timeline to file '{path}': {exc}", details=[str(exc)]
            ) from exc

    @staticmethod
    def deserialize_from_string(otio_str: str) -> Any:
        """Deserialize an OpenTimelineIO timeline object from an OTIO JSON string."""
        try:
            res: Any = otio.adapters.read_from_string(otio_str, "otio_json")
            return res
        except Exception as exc:
            raise TimelineValidationError(
                f"Failed to deserialize timeline from string: {exc}", details=[str(exc)]
            ) from exc

    @staticmethod
    def deserialize_from_file(path: Path) -> Any:
        """Deserialize an OpenTimelineIO timeline object from a file path."""
        if not path.exists():
            raise FileNotFoundError(f"Timeline file not found: {path}")
        try:
            res: Any = otio.adapters.read_from_file(str(path), "otio_json")
            return res
        except Exception as exc:
            raise TimelineValidationError(
                f"Failed to deserialize timeline from file '{path}': {exc}", details=[str(exc)]
            ) from exc

    @staticmethod
    def create_base_timeline(project_id: str, title: str = "Master Timeline") -> Any:
        """Create a new base OTIO timeline with standard video, audio, and subtitle tracks."""
        timeline = otio.schema.Timeline(name=f"{project_id}_{title}")
        video_track = otio.schema.Track(name="video_0", kind=otio.schema.TrackKind.Video)
        audio_track = otio.schema.Track(name="audio_0", kind=otio.schema.TrackKind.Audio)
        sub_track = otio.schema.Track(name="subtitles_0", kind="Subtitles")

        timeline.tracks.append(video_track)
        timeline.tracks.append(audio_track)
        timeline.tracks.append(sub_track)
        return timeline

    @staticmethod
    def get_track_by_name(timeline: Any, track_name: str) -> Any | None:
        """Retrieve a track from the timeline by its exact name."""
        for track in timeline.tracks:
            if getattr(track, "name", None) == track_name:
                return track
        return None

    @classmethod
    def add_clip_to_track(
        cls,
        timeline: Any,
        track_name: str,
        clip_name: str,
        media_uri: str,
        start_ms: int,
        duration_ms: int,
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        """Add a media clip with external reference and timing to the specified track."""
        track = cls.get_track_by_name(timeline, track_name)
        if track is None:
            raise InvalidOperationError(
                op_id="add_clip",
                operation_type="insert",
                target_track=track_name,
                reason=f"Track '{track_name}' not found in timeline.",
            )
        if duration_ms <= 0:
            raise InvalidOperationError(
                op_id="add_clip",
                operation_type="insert",
                target_track=track_name,
                reason=f"Duration must be positive (got {duration_ms} ms).",
            )

        rt_start = otio.opentime.RationalTime(value=float(start_ms), rate=1000.0)
        rt_duration = otio.opentime.RationalTime(value=float(duration_ms), rate=1000.0)
        time_range = otio.opentime.TimeRange(start_time=rt_start, duration=rt_duration)

        ref = otio.schema.ExternalReference(target_url=media_uri, available_range=time_range)
        clip = otio.schema.Clip(name=clip_name, media_reference=ref, source_range=time_range)
        if metadata:
            clip.metadata["mavs_render"] = metadata
        track.append(clip)
        return clip

    @classmethod
    def remove_clip_from_track(cls, timeline: Any, track_name: str, clip_index: int) -> Any:
        """Remove and return a clip by its index from the specified track."""
        track = cls.get_track_by_name(timeline, track_name)
        if track is None:
            raise InvalidOperationError(
                op_id="remove_clip",
                operation_type="remove",
                target_track=track_name,
                reason=f"Track '{track_name}' not found in timeline.",
            )
        if clip_index < 0 or clip_index >= len(track):
            raise InvalidOperationError(
                op_id="remove_clip",
                operation_type="remove",
                target_track=track_name,
                reason=f"Index {clip_index} out of bounds for '{track_name}' (len {len(track)}).",
            )
        clip: Any = track.pop(clip_index)
        return clip

    @classmethod
    def get_clip_count(cls, timeline: Any, track_name: str) -> int:
        """Return the number of clips present on the specified track."""
        track = cls.get_track_by_name(timeline, track_name)
        if track is None:
            return 0
        return len(track)
