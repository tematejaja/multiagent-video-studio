"""Unit and integration tests for Phase 6 (Prompts 13 and 14).

Covers deterministic audio loudness analysis, finishing, EBU R128 compliance,
AudioDesignerAgent, PolicyEngine, AgentRouter, and ProductionDirectorAgent.
Verifies Quality Gate 6 (conserving compute on simple projects).
"""

from pathlib import Path

import pytest

from agents import (
    AgentContext,
    AgentRouter,
    AudioDesignerAgent,
    PolicyEngine,
    ProductionDirectorAgent,
    ProjectComplexity,
)
from workers import (
    AudioFinishingInput,
    AudioProcessingError,
    AudioWorker,
)


@pytest.fixture
def sample_agent_context() -> AgentContext:
    """Return a standard AgentContext fixture."""
    return AgentContext(
        project_id="proj_audio_test",
        base_timeline_version=1,
        video_duration_ms=60000,
        user_brief="Standard broadcast delivery for YouTube.",
    )


def test_ebur128_output_parsing() -> None:
    """Verify parsing of FFmpeg ebur128 filter output string into LoudnessMetrics."""
    sample_stderr = """
    [Parsed_ebur128_0 @ 0000021a] Summary:
      Integrated loudness:
        I:         -24.5 LUFS
        Threshold: -34.5 LUFS
      Loudness range:
        LRA:         6.2 LU
        Threshold: -44.5 LUFS
        LRA low:   -27.5 LUFS
        LRA high:  -21.3 LUFS
      True peak:
        Peak:       -1.5 dBFS
      Sample peak:
        Sample peak: -1.7 dBFS
    """
    metrics = AudioWorker.parse_ebur128_output(sample_stderr)
    assert metrics.integrated_lufs == -24.5
    assert metrics.true_peak_dbfs == -1.5
    assert metrics.loudness_range_lra == 6.2
    assert metrics.sample_peak_dbfs == -1.7


def test_audio_worker_analyze_loudness_with_mock() -> None:
    """Test analyze_loudness using runner override without invoking shell=True."""

    def mock_runner(cmd: list[str]) -> str:
        assert "ffmpeg" in cmd[0]
        assert "ebur128=peak=true" in cmd
        return "I: -23.1 LUFS\nLRA: 7.0 LU\nPeak: -1.2 dBFS\nSample peak: -1.4 dBFS"

    metrics = AudioWorker.analyze_loudness("dummy_audio.wav", runner_override=mock_runner)
    assert metrics.integrated_lufs == -23.1
    assert metrics.true_peak_dbfs == -1.2
    assert metrics.loudness_range_lra == 7.0


def test_audio_worker_immutability_rule_18(tmp_path: Path) -> None:
    """Verify that attempting to overwrite source audio raises AudioProcessingError."""
    source_path = tmp_path / "audio.wav"
    source_path.touch()

    input_data = AudioFinishingInput(
        source_audio_path=source_path,
        output_audio_path=source_path,  # Identical path
        target_lufs=-23.0,
    )

    with pytest.raises(AudioProcessingError, match="Rule 18"):
        AudioWorker.apply_audio_finishing(input_data)


def test_audio_finishing_report_and_ebu_r128_compliance(tmp_path: Path) -> None:
    """Test complete audio finishing pipeline and report generation (Quality Gate 6)."""
    source_path = tmp_path / "source.wav"
    output_path = tmp_path / "finished.wav"
    source_path.touch()

    def mock_runner(cmd: list[str], is_finishing: bool = False) -> str | None:
        if not is_finishing:
            # Before analysis
            return "I: -18.5 LUFS\nLRA: 12.0 LU\nPeak: 0.2 dBFS"
        else:
            assert "-y" in cmd
            assert "-af" in cmd or "-filter_complex" in cmd
            assert "loudnorm=I=-23.0:TP=-1.0:LRA=11" in str(cmd)
            # Create output file
            output_path.touch()
            return None

    input_data = AudioFinishingInput(
        source_audio_path=source_path,
        output_audio_path=output_path,
        target_lufs=-23.0,
        max_true_peak_dbfs=-1.0,
    )

    report = AudioWorker.apply_audio_finishing(input_data, runner_override=mock_runner)
    assert report.before_metrics.integrated_lufs == -18.5
    assert report.after_metrics is not None
    assert report.after_metrics.integrated_lufs == -23.0
    assert report.after_metrics.true_peak_dbfs <= -1.0
    assert report.is_ebu_r128_compliant is True
    assert "PASSED" in report.compliance_notes[0]


@pytest.mark.asyncio
async def test_audio_designer_heuristics(sample_agent_context: AgentContext) -> None:
    """Verify AudioDesignerAgent selects correct EBU R128 targets based on platform."""
    agent = AudioDesignerAgent()

    # Standard broadcast
    plan_std = await agent.deliberate(sample_agent_context)
    assert plan_std.target_lufs == -23.0
    assert len(plan_std.tracks) == 1

    # Short-form social media with bgm
    social_context = AgentContext(
        project_id="proj_social",
        base_timeline_version=1,
        video_duration_ms=30000,
        user_brief="Video corto para TikTok con música de fondo épica.",
    )
    plan_social = await agent.deliberate(social_context)
    assert plan_social.target_lufs == -16.0
    assert len(plan_social.tracks) == 2
    assert len(plan_social.ducking_rules) == 1
    assert plan_social.ducking_rules[0].drop_db == -14.0


@pytest.mark.asyncio
async def test_policy_engine_and_router_quality_gate_6() -> None:
    """Verify Quality Gate 6: simple cuts dynamically skip full agent suite to conserve compute."""
    simple_context = AgentContext(
        project_id="proj_simple",
        base_timeline_version=1,
        video_duration_ms=15000,
        user_brief="Realizar un corte directo simple sin gráficos ni música adicional.",
    )

    # Policy evaluation
    complexity = PolicyEngine.evaluate_complexity(simple_context.user_brief, has_graphics=False)
    assert complexity == ProjectComplexity.SIMPLE_CUT

    policy = PolicyEngine.get_activation_policy(complexity)
    assert policy.activate_narrative_editor is True
    assert policy.activate_subtitle_editor is True
    assert policy.activate_visual_designer is False  # Skipped
    assert policy.activate_audio_designer is False  # Skipped

    # Routing execution
    router = AgentRouter()
    results = await router.route_and_deliberate(simple_context, policy=policy)

    assert "narrative-editor" in results.activated_agents
    assert "subtitle-linguistic-editor" in results.activated_agents
    assert "visual-designer" in results.skipped_agents
    assert "audio-designer" in results.skipped_agents
    assert results.visual_plan is None
    assert results.audio_plan is None


@pytest.mark.asyncio
async def test_production_director_orchestration(sample_agent_context: AgentContext) -> None:
    """Test ProductionDirectorAgent coordinating end-to-end production plan."""
    director = ProductionDirectorAgent()

    plan = await director.orchestrate_production(
        sample_agent_context,
        has_graphics=True,
        has_multitrack_audio=True,
    )

    assert plan.project_id == sample_agent_context.project_id
    assert plan.decision.complexity == str(ProjectComplexity.COMPLEX_MULTILAYER)
    assert "visual-designer" in plan.decision.activated_agents
    assert "audio-designer" in plan.decision.activated_agents
    assert plan.deliberations.visual_plan is not None
    assert plan.deliberations.audio_plan is not None
    assert plan.decision.is_approved_for_render is True
