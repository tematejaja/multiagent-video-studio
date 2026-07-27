"""Deterministic multi-level QA worker for technical, semantic, linguistic, and perceptual checks.

Enforces Quality Gate 7 (automatic rejection of negation removal or high semantic risk).
"""

import inspect
import uuid
from datetime import UTC, datetime
from typing import Any

from domain.common import SemanticRisk
from domain.qa import QAAssessment, QAResult
from subtitles.validator import NEGATIONS, SemanticValidator
from workers.exceptions import QAInspectionError


class QAWorker:
    """Idempotent worker for evaluating media and editorial artifacts across quality metrics."""

    @classmethod
    def evaluate_technical(
        cls,
        width: int = 1920,
        height: int = 1080,
        codec: str = "h264",
        loudness_lufs: float | None = -23.0,
        true_peak_dbfs: float | None = -1.5,
    ) -> list[QAResult]:
        """Perform deterministic technical quality checks on video resolution, codecs, and audio."""
        results: list[QAResult] = []

        # 1. Resolution Check
        res_passed = width >= 720 and height >= 720
        results.append(
            QAResult(
                metric_name="video_resolution",
                category="technical",
                passed=res_passed,
                measured_value=f"{width}x{height}",
                threshold_value=">=720x720",
                message=(
                    f"Resolution {width}x{height} meets technical broadcast standards."
                    if res_passed
                    else f"Resolution {width}x{height} is below minimum 720x720 threshold."
                ),
            )
        )

        # 2. Codec Check
        allowed_codecs = {"h264", "h265", "hevc", "vp9", "prores", "aac", "wav", "mp3"}
        codec_passed = codec.lower() in allowed_codecs
        results.append(
            QAResult(
                metric_name="media_codec",
                category="technical",
                passed=codec_passed,
                measured_value=codec.lower(),
                threshold_value=str(allowed_codecs),
                message=(
                    f"Codec '{codec}' is supported for production delivery."
                    if codec_passed
                    else f"Codec '{codec}' is unsupported or non-standard."
                ),
            )
        )

        # 3. Audio Loudness Check
        if loudness_lufs is not None:
            # Broadcast EBU R128 tolerance [-24.0, -22.0] or short form [-17.0, -13.0]
            loudness_passed = (-25.0 <= loudness_lufs <= -21.0) or (
                -18.0 <= loudness_lufs <= -13.0
            )
            results.append(
                QAResult(
                    metric_name="audio_loudness_lufs",
                    category="technical",
                    passed=loudness_passed,
                    measured_value=loudness_lufs,
                    threshold_value="-23.0 LUFS (broadcast) or -16.0 LUFS (social)",
                    message=(
                        f"Loudness {loudness_lufs} LUFS is within standard EBU R128 targets."
                        if loudness_passed
                        else f"Loudness {loudness_lufs} LUFS falls outside allowed targets."
                    ),
                )
            )

        # 4. True Peak Check
        if true_peak_dbfs is not None:
            peak_passed = true_peak_dbfs <= -1.0
            results.append(
                QAResult(
                    metric_name="audio_true_peak",
                    category="technical",
                    passed=peak_passed,
                    measured_value=true_peak_dbfs,
                    threshold_value="<= -1.0 dBFS",
                    message=(
                        f"True Peak {true_peak_dbfs} dBFS avoids clipping and distortion."
                        if peak_passed
                        else f"True Peak {true_peak_dbfs} dBFS exceeds -1.0 dBFS limit."
                    ),
                )
            )

        return results

    @classmethod
    def evaluate_semantic(
        cls,
        source_text: str,
        display_text: str,
    ) -> list[QAResult]:
        """Evaluate semantic preservation between source text and display text.

        Enforces Quality Gate 7 by automatically rejecting negation removal or meaning mutation.
        """
        results: list[QAResult] = []

        # Identify negations in source and display
        source_protected = SemanticValidator.find_protected_elements(source_text)
        display_protected = SemanticValidator.find_protected_elements(display_text)

        source_negations = {word for word in source_protected if word.lower() in NEGATIONS}
        display_negations = {word for word in display_protected if word.lower() in NEGATIONS}

        # Check specifically for missing negations
        missing_negations = source_negations - display_negations
        negation_passed = len(missing_negations) == 0

        if not negation_passed:
            results.append(
                QAResult(
                    metric_name="negation_preservation",
                    category="semantic",
                    passed=False,
                    measured_value=sorted(list(missing_negations)),
                    threshold_value="All source negations must be preserved in display text",
                    message=(
                        f"CRITICAL SEMANTIC FAILURE: Negation removed from display text: "
                        f"{sorted(list(missing_negations))}. This alters canonical meaning."
                    ),
                )
            )
        else:
            results.append(
                QAResult(
                    metric_name="negation_preservation",
                    category="semantic",
                    passed=True,
                    measured_value="Negations preserved",
                    threshold_value="All source negations must be preserved in display text",
                    message="All negation elements in source text are correctly preserved.",
                )
            )

        # Evaluate overall semantic risk
        risk = SemanticValidator.evaluate_risk(source_text, display_text)
        risk_passed = risk != SemanticRisk.HIGH

        results.append(
            QAResult(
                metric_name="semantic_risk_evaluation",
                category="semantic",
                passed=risk_passed,
                measured_value=risk.value,
                threshold_value="LOW or MEDIUM risk",
                message=(
                    f"Semantic risk evaluated as {risk.value}. Meaning preservation verified."
                    if risk_passed
                    else f"Semantic risk evaluated as {risk.value}. High divergence detected."
                ),
            )
        )

        return results

    @classmethod
    def evaluate_linguistic(
        cls,
        subtitles: list[dict[str, Any]] | list[Any],
        max_line_length: int = 42,
        max_cps: float = 20.0,
    ) -> list[QAResult]:
        """Perform linguistic quality checks on line length, reading speed (CPS), and formatting."""
        results: list[QAResult] = []

        if not subtitles:
            return results

        max_measured_line = 0
        max_measured_cps = 0.0
        formatting_errors = 0

        for sub in subtitles:
            text = (
                sub.get("display_text", "")
                if isinstance(sub, dict)
                else getattr(sub, "display_text", "")
            )
            start_ms = (
                sub.get("start_ms", 0)
                if isinstance(sub, dict)
                else getattr(sub, "start_ms", 0)
            )
            end_ms = (
                sub.get("end_ms", 1000)
                if isinstance(sub, dict)
                else getattr(sub, "end_ms", 1000)
            )

            # Check line length
            lines = text.split("\n")
            for line in lines:
                if len(line) > max_measured_line:
                    max_measured_line = len(line)

            # Check CPS
            dur_sec = max(0.1, (end_ms - start_ms) / 1000.0)
            cps = len(text) / dur_sec
            if cps > max_measured_cps:
                max_measured_cps = cps

            # Check formatting heuristics (double spaces, leading/trailing space)
            if "  " in text or text != text.strip():
                formatting_errors += 1

        line_passed = max_measured_line <= max_line_length
        results.append(
            QAResult(
                metric_name="subtitle_line_length",
                category="linguistic",
                passed=line_passed,
                measured_value=max_measured_line,
                threshold_value=f"<={max_line_length} chars",
                message=(
                    f"Max line length {max_measured_line} is within {max_line_length} limit."
                    if line_passed
                    else f"Line length {max_measured_line} exceeds {max_line_length} limit."
                ),
            )
        )

        cps_passed = max_measured_cps <= max_cps
        results.append(
            QAResult(
                metric_name="reading_speed_cps",
                category="linguistic",
                passed=cps_passed,
                measured_value=round(max_measured_cps, 2),
                threshold_value=f"<={max_cps} chars/sec",
                message=(
                    f"Max reading speed {round(max_measured_cps, 2)} CPS is comfortable."
                    if cps_passed
                    else f"Reading speed {round(max_measured_cps, 2)} CPS is too fast."
                ),
            )
        )

        format_passed = formatting_errors == 0
        results.append(
            QAResult(
                metric_name="text_formatting_cleanliness",
                category="linguistic",
                passed=format_passed,
                measured_value=formatting_errors,
                threshold_value="0 formatting errors",
                message=(
                    "No formatting irregularities (double spaces or padding) detected."
                    if format_passed
                    else f"Detected {formatting_errors} formatting irregularity items."
                ),
            )
        )

        return results

    @classmethod
    def evaluate_perceptual(
        cls,
        subtitles: list[dict[str, Any]] | list[Any],
        visual_overlays: list[dict[str, Any]] | list[Any] | None = None,
    ) -> list[QAResult]:
        """Perform perceptual checks on visual comfort, pacing, and bounding box collisions."""
        results: list[QAResult] = []

        if not subtitles:
            return results

        min_duration_ms = 999999
        collisions_detected = 0

        for sub in subtitles:
            start_ms = (
                sub.get("start_ms", 0)
                if isinstance(sub, dict)
                else getattr(sub, "start_ms", 0)
            )
            end_ms = (
                sub.get("end_ms", 1000)
                if isinstance(sub, dict)
                else getattr(sub, "end_ms", 1000)
            )
            dur = end_ms - start_ms
            if dur < min_duration_ms:
                min_duration_ms = dur

            # Check collision with visual overlays if provided
            if visual_overlays:
                sub_pos = (
                    sub.get("position", "bottom")
                    if isinstance(sub, dict)
                    else getattr(sub, "position", "bottom")
                )
                for ov in visual_overlays:
                    ov_start = (
                        ov.get("start_ms", 0)
                        if isinstance(ov, dict)
                        else getattr(ov, "start_ms", 0)
                    )
                    ov_end = (
                        ov.get("end_ms", 0)
                        if isinstance(ov, dict)
                        else getattr(ov, "end_ms", 0)
                    )
                    ov_pos = (
                        ov.get("position", "bottom")
                        if isinstance(ov, dict)
                        else getattr(ov, "position", "bottom")
                    )

                    # Check time overlap and position collision
                    time_overlap = max(start_ms, ov_start) < min(end_ms, ov_end)
                    if time_overlap and sub_pos == ov_pos:
                        collisions_detected += 1

        rhythm_passed = min_duration_ms >= 400  # at least 400ms duration
        results.append(
            QAResult(
                metric_name="visual_rhythm_min_duration",
                category="perceptual",
                passed=rhythm_passed,
                measured_value=min_duration_ms,
                threshold_value=">= 400 ms",
                message=(
                    f"Min subtitle duration {min_duration_ms} ms avoids flash effect."
                    if rhythm_passed
                    else f"Subtitle flash detected: duration {min_duration_ms} ms < 400 ms."
                ),
            )
        )

        coll_passed = collisions_detected == 0
        results.append(
            QAResult(
                metric_name="bounding_box_collisions",
                category="perceptual",
                passed=coll_passed,
                measured_value=collisions_detected,
                threshold_value="0 collisions",
                message=(
                    "No visual overlap collisions between subtitles and overlays."
                    if coll_passed
                    else f"Detected {collisions_detected} bounding box collisions."
                ),
            )
        )

        return results

    @classmethod
    def run_full_assessment(
        cls,
        project_id: str,
        timeline_version: int,
        target_artifact_uri: str,
        source_text: str = "",
        display_text: str = "",
        subtitles: list[Any] | None = None,
        visual_overlays: list[Any] | None = None,
        width: int = 1920,
        height: int = 1080,
        codec: str = "h264",
        loudness_lufs: float | None = -23.0,
        true_peak_dbfs: float | None = -1.5,
    ) -> QAAssessment:
        """Run all applicable deterministic quality checks and construct a QAAssessment report."""
        try:
            all_results: list[QAResult] = []

            # 1. Technical
            all_results.extend(
                cls.evaluate_technical(
                    width=width,
                    height=height,
                    codec=codec,
                    loudness_lufs=loudness_lufs,
                    true_peak_dbfs=true_peak_dbfs,
                )
            )

            # 2. Semantic (if text provided)
            if source_text and display_text:
                all_results.extend(
                    cls.evaluate_semantic(source_text=source_text, display_text=display_text)
                )

            # 3. Linguistic (if subtitles provided)
            if subtitles is not None:
                all_results.extend(cls.evaluate_linguistic(subtitles=subtitles))

            # 4. Perceptual (if subtitles provided)
            if subtitles is not None:
                all_results.extend(
                    cls.evaluate_perceptual(subtitles=subtitles, visual_overlays=visual_overlays)
                )

            # Check if any metric failed
            overall_passed = all(r.passed for r in all_results)

            # Human review required if overall failed or any semantic check failed
            semantic_failed = any(
                not r.passed for r in all_results if r.category == "semantic"
            )
            human_review_required = not overall_passed or semantic_failed

            evaluated_categories = ", ".join(
                sorted({result.category for result in all_results})
            )
            summary = (
                f"All quality checks passed for evaluated categories: {evaluated_categories}."
                if overall_passed
                else "Quality checks failed or high semantic risk detected. Review required."
            )

            return QAAssessment(
                assessment_id=f"qa-{uuid.uuid4().hex[:8]}",
                project_id=project_id,
                timeline_version=timeline_version,
                target_artifact_uri=target_artifact_uri,
                qa_agent="deterministic-qa-worker",
                assessed_at=datetime.now(UTC).isoformat(),
                results=all_results,
                overall_passed=overall_passed,
                human_review_required=human_review_required,
                summary_notes=summary,
            )
        except Exception as e:
            if inspect.isclass(type(e)) and issubclass(type(e), QAInspectionError):
                raise
            raise QAInspectionError(f"Failed to complete QA inspection: {e}") from e
