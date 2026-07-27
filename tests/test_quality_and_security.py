"""Tests for Quality Gate 7, multi-level QA, privacy sanitization, and security scanning."""

import pytest

from agents.base import AgentContext
from agents.exceptions import AgentConcurrencyError
from agents.qa_agent import QAAgent, QAInspectionRequest
from domain.qa import QAAssessment
from observability.audit import AuditTrail
from observability.privacy import PrivacyGuard
from observability.tracing import Tracer, trace_span
from policies.security import SecurityScanner, SecurityViolationError
from workers.qa_worker import QAWorker


def test_quality_gate_7_negation_removal_detection() -> None:
    """Verify Quality Gate 7 detects and rejects negation removal in subtitles."""
    source_text = "El director anunció que la empresa no asistirá a la cumbre financiera."
    # Negation removed in display text:
    display_text = "El director anunció que la empresa asistirá a la cumbre de inversores."

    results = QAWorker.evaluate_semantic(source_text, display_text)
    assert isinstance(results, list) and len(results) > 0
    passed = all(r.passed for r in results)
    assert not passed, "Must fail semantic validation when negation is removed."
    neg_res = [r for r in results if r.metric_name == "negation_preservation"][0]
    assert not neg_res.passed
    assert "negat" in neg_res.message.lower() or "mean" in neg_res.message.lower()


def test_quality_gate_7_valid_semantic_editing() -> None:
    """Verify semantic QA passes when meaning and negations are preserved."""
    source_text = "El director anunció que la empresa no asistirá a la cumbre."
    display_text = "El director anunció que la empresa no va a asistir a la cumbre."

    results = QAWorker.evaluate_semantic(source_text, display_text)
    assert all(r.passed for r in results), f"Valid semantic editing should pass: {results}"


def test_qa_worker_multi_level_assessment() -> None:
    """Verify full multi-level assessment evaluates all 4 dimensions when inputs present."""
    dummy_subtitles = [
        {"display_text": "Hola mundo, esto es una prueba.", "start_ms": 0, "end_ms": 3000}
    ]
    dummy_overlays = [
        {"component_id": "c-1", "start_ms": 3500, "end_ms": 5000, "style_theme": "modern_dark"}
    ]

    assessment = QAWorker.run_full_assessment(
        project_id="proj-qa-1",
        timeline_version=1,
        target_artifact_uri="file:///media/out.mp4",
        source_text="Hola mundo, esto es una prueba.",
        display_text="Hola mundo, esto es una prueba.",
        subtitles=dummy_subtitles,
        visual_overlays=dummy_overlays,
        width=1920,
        height=1080,
        codec="h264",
        loudness_lufs=-23.0,
        true_peak_dbfs=-1.5,
    )

    assert isinstance(assessment, QAAssessment)
    assert assessment.overall_passed
    categories = {r.category for r in assessment.results}
    assert categories == {"technical", "semantic", "linguistic", "perceptual"}


def test_qa_agent_deliberation_and_concurrency() -> None:
    """Verify QAAgent produces authoritative assessment and respects concurrency guard."""
    agent = QAAgent(agent_id="test-qa-agent")
    req = QAInspectionRequest(
        target_artifact_uri="s3://studio/render.mp4",
        source_text="Prueba de calidad.",
        display_text="Prueba de calidad.",
    )
    ctx = AgentContext(
        project_id="p-1", base_timeline_version=1, video_duration_ms=10000, user_brief="Test brief"
    )

    assessment = agent.deliberate(context=ctx, request=req)
    assert assessment.qa_agent == "test-qa-agent"
    assert assessment.overall_passed

    # Test concurrency guard
    with (
        agent.concurrency_guard("a1"),
        agent.concurrency_guard("a2"),
        pytest.raises(AgentConcurrencyError),
        agent.concurrency_guard("a3"),
    ):
        pass


def test_privacy_guard_sanitization() -> None:
    """Verify PrivacyGuard redacts API keys, bearer tokens, and large verbatim text."""
    dirty_payload = {
        "api_key": "sk-secret1234567890",
        "authorization": "Bearer token_xyz",
        "verbatim_text": "Transcripción confidencial de la reunión " * 10,
        "clean_field": "public info",
    }

    clean = PrivacyGuard.sanitize_value(dirty_payload)
    assert clean["api_key"] == "[REDACTED_SECRET]"
    assert clean["authorization"] == "[REDACTED_SECRET]"
    assert str(clean["verbatim_text"]).startswith("[REDACTED_CONTENT")
    assert clean["clean_field"] == "public info"


def test_privacy_guard_verify_uri_only() -> None:
    """Verify uri_only checks reject raw content strings."""
    assert PrivacyGuard.verify_uri_only("s3://bucket/video.mp4")
    assert PrivacyGuard.verify_uri_only("file:///local/path.wav")
    assert not PrivacyGuard.verify_uri_only("Raw video data dumped into a string with line\nbreaks")


def test_tracing_automatic_sanitization() -> None:
    """Verify trace_span automatically redacts sensitive attributes."""
    Tracer.clear()
    with trace_span("inspect-video", attributes={"api_key": "super-secret", "status": "ok"}) as s:
        s.add_event("step-1", {"token": "12345"})

    spans = Tracer.get_completed_spans()
    assert len(spans) == 1
    assert spans[0].attributes["api_key"] == "[REDACTED_SECRET]"
    assert spans[0].attributes["status"] == "ok"
    assert spans[0].events[0].attributes["token"] == "[REDACTED_SECRET]"


def test_audit_trail_hashing_and_integrity() -> None:
    """Verify AuditTrail computes SHA-256 hashes and verifies integrity."""
    AuditTrail.clear()
    state_payload = {"status": "approved", "timestamp": 123456789}
    rec = AuditTrail.record(
        project_id="p-1",
        timeline_version=2,
        actor="qa-agent",
        action_type="qa_approved",
        target_artifact_uri="s3://video.mp4",
        state_payload=state_payload,
    )

    assert len(rec.state_hash) == 64  # SHA-256 hex length
    assert AuditTrail.verify_integrity(rec.record_id, state_payload)
    assert not AuditTrail.verify_integrity(rec.record_id, {"status": "tampered"})


def test_security_scanner_zero_secrets() -> None:
    """Verify SecurityScanner detects secrets and enforces Regla 19."""
    clean_dict = {"host": "localhost", "port": 5432, "user": "app"}
    assert SecurityScanner.verify_no_secrets(clean_dict)

    secret_dict = {"api_key": "sk-1234567890abcdefghijklmnopqrstuvwxyz"}
    with pytest.raises(SecurityViolationError) as exc_info:
        SecurityScanner.verify_no_secrets(secret_dict)
    assert "Regla 19" in str(exc_info.value)
