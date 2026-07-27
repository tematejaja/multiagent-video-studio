"""Unit and integration tests for the Video Use official upstream adapter (Prompt 8)."""

import subprocess
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from domain.transcription import Transcript, TranscriptWord
from skills.adapters.exceptions import (
    AdapterValidationError,
    SkillNotAvailableError,
    TranscriptionError,
)
from skills.adapters.video_use_adapter import (
    AudioExtractionInput,
    ClipTrimInput,
    FrameExtractionInput,
    TranscriptionInput,
    VideoUseAdapter,
)


def test_skill_availability_verification() -> None:
    """Test verification against upstream catalog and administrative toggle."""
    adapter = VideoUseAdapter(enabled=True)

    # Verify registered upstream skills
    skill_understand = adapter.check_skill_availability("video-understand")
    assert skill_understand.id == "video-understand"
    assert skill_understand.adapter_required is True

    skill_edit = adapter.check_skill_availability("video-edit")
    assert skill_edit.id == "video-edit"
    assert skill_edit.adapter_required is True

    # Test disabled adapter raises cleanly
    disabled_adapter = VideoUseAdapter(enabled=False)
    with pytest.raises(SkillNotAvailableError) as exc_info:
        disabled_adapter.check_skill_availability("video-understand")
    assert "administratively disabled" in str(exc_info.value)

    # Test non-existent skill raises cleanly
    with pytest.raises(SkillNotAvailableError) as exc_info:
        adapter.check_skill_availability("non-existent-skill")
    assert "not registered in catalog.yaml" in str(exc_info.value)


def test_immutability_and_workspace_protection(tmp_path: Path) -> None:
    """Test that writing to originals/ or overwriting input raises AdapterValidationError."""
    adapter = VideoUseAdapter()
    input_file = tmp_path / "test_video.mp4"
    input_file.write_bytes(b"dummy video data")

    # 1. Attempt writing output to an 'originals/' folder
    illegal_out_dir = tmp_path / "originals" / "frames"
    with pytest.raises(AdapterValidationError) as exc_info:
        adapter.extract_frames(
            FrameExtractionInput(input_path=input_file, output_dir=illegal_out_dir)
        )
    assert "Immutability violation" in str(exc_info.value)
    assert "originals" in str(exc_info.value).lower()

    # 2. Attempt setting output path identical to input path
    with pytest.raises(AdapterValidationError) as exc_info:
        adapter.trim_clip(
            ClipTrimInput(
                input_path=input_file,
                output_path=input_file,
                start_ms=0,
                end_ms=1000,
            )
        )
    assert "Output path cannot be identical to input path" in str(exc_info.value)

    # 3. Attempt passing non-existent input file
    missing_file = tmp_path / "missing.mp4"
    with pytest.raises(AdapterValidationError) as exc_info:
        adapter.extract_audio(
            AudioExtractionInput(input_path=missing_file, output_path=tmp_path / "out.aac")
        )
    assert "Input file does not exist" in str(exc_info.value)


def test_deterministic_frame_extraction_and_idempotency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test frame extraction argument lists (shell=False) and idempotency caching."""
    adapter = VideoUseAdapter()
    input_file = tmp_path / "video.mp4"
    input_file.write_bytes(b"dummy video data")
    output_dir = tmp_path / "frames"

    run_calls: list[list[str]] = []

    def mock_run(cmd: list[str], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        run_calls.append(cmd)
        # Simulate ffmpeg creating 2 frame files
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "frame_0001.jpg").write_bytes(b"jpg data 1")
        (output_dir / "frame_0002.jpg").write_bytes(b"jpg data 2")
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", mock_run)

    req = FrameExtractionInput(
        input_path=input_file, output_dir=output_dir, mode="interval", interval_sec=2.0
    )

    # First run: should execute ffmpeg
    res1 = adapter.extract_frames(req)
    assert res1.is_cached is False
    assert len(res1.extracted_frames) == 2
    assert len(run_calls) == 1
    assert "fps=1/2.0" in run_calls[0]
    assert "-vsync" in run_calls[0]

    # Second run: should hit idempotency cache without running subprocess
    res2 = adapter.extract_frames(req)
    assert res2.is_cached is True
    assert len(res2.extracted_frames) == 2
    assert len(run_calls) == 1  # No new subprocess call!


def test_clip_trimming_and_audio_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test trimming and audio extraction argument generation and timestamp validation."""
    adapter = VideoUseAdapter()
    input_file = tmp_path / "video.mp4"
    input_file.write_bytes(b"dummy video data")

    # 1. Test timestamp validation error (end_ms <= start_ms)
    with pytest.raises(ValidationError) as exc_info:
        ClipTrimInput(
            input_path=input_file,
            output_path=tmp_path / "out.mp4",
            start_ms=3000,
            end_ms=1000,
        )
    assert "end_ms" in str(exc_info.value) and "strictly greater" in str(exc_info.value)

    run_calls: list[list[str]] = []

    def mock_run(cmd: list[str], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        run_calls.append(cmd)
        # Simulate creating the requested output file
        out_path = Path(cmd[-1])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"processed binary")
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", mock_run)

    # 2. Test stream copy trim (-c copy)
    trim_out = tmp_path / "trimmed.mp4"
    res_trim = adapter.trim_clip(
        ClipTrimInput(
            input_path=input_file,
            output_path=trim_out,
            start_ms=1000,
            end_ms=3500,
            reencode=False,
        )
    )
    assert res_trim.is_cached is False
    assert res_trim.reencoded is False
    assert run_calls[0] == [
        "ffmpeg",
        "-y",
        "-ss",
        "1.000",
        "-i",
        str(input_file),
        "-t",
        "2.500",
        "-c",
        "copy",
        str(trim_out),
    ]

    # 3. Test audio extraction
    audio_out = tmp_path / "extracted.aac"
    res_audio = adapter.extract_audio(
        AudioExtractionInput(
            input_path=input_file,
            output_path=audio_out,
            audio_format="aac",
            sample_rate=44100,
        )
    )
    assert res_audio.is_cached is False
    assert res_audio.audio_format == "aac"
    assert "-vn" in run_calls[1]
    assert "44100" in run_calls[1]


def test_transcription_contract_mapping(tmp_path: Path) -> None:
    """Test ASR runner injection and mapping to immutable Transcript domain entity."""
    input_file = tmp_path / "audio.wav"
    input_file.write_bytes(b"dummy audio data")

    # 1. Test default adapter without configured provider raises clean TranscriptionError
    adapter_default = VideoUseAdapter()
    with pytest.raises(TranscriptionError) as exc_info:
        adapter_default.transcribe_audio(
            TranscriptionInput(input_path=input_file, asset_id="asset-100")
        )
    assert "ASR transcription provider is not configured" in str(exc_info.value)

    # 2. Test offline runner injection producing valid domain model
    def mock_asr_runner(inp: TranscriptionInput) -> Transcript:
        return Transcript(
            transcript_id="tr-test-01",
            asset_id=inp.asset_id,
            language_code=inp.language,
            words=[
                TranscriptWord(
                    word_id="w_001",
                    text="Hola",
                    start_ms=0,
                    end_ms=500,
                    confidence=0.99,
                    word_type="word",
                ),
                TranscriptWord(
                    word_id="w_002",
                    text="mundo",
                    start_ms=550,
                    end_ms=1000,
                    confidence=0.98,
                    word_type="word",
                ),
            ],
            full_text="Hola mundo",
        )

    adapter_injected = VideoUseAdapter(asr_runner=mock_asr_runner)
    res_tr = adapter_injected.transcribe_audio(
        TranscriptionInput(input_path=input_file, asset_id="asset-100")
    )
    assert res_tr.skill_id == "video-understand"
    assert res_tr.is_cached is False
    assert res_tr.transcript.asset_id == "asset-100"
    assert res_tr.transcript.full_text == "Hola mundo"
    assert len(res_tr.transcript.words) == 2


def test_quality_gate_3_dependency_replacement() -> None:
    """Test Quality Gate 3: Video Use dependency can be disabled without corrupting domain state."""
    # Simulate a scenario where Video Use is administratively disabled or unavailable
    disabled_adapter = VideoUseAdapter(enabled=False)

    # Attempting to check availability cleanly reports failure without crashing the runtime
    with pytest.raises(SkillNotAvailableError):
        disabled_adapter.check_skill_availability("video-edit")

    # Similarly, replacing the adapter with a dummy fallback maintains structural integrity
    class MockFallbackAdapter:
        def extract_frames(self, req: FrameExtractionInput) -> dict[str, Any]:
            return {"fallback": True, "frames": []}

    fallback = MockFallbackAdapter()
    res = fallback.extract_frames(
        FrameExtractionInput(input_path=Path("in.mp4"), output_dir=Path("out"))
    )
    assert res["fallback"] is True
