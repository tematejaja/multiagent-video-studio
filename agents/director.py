"""Production Director Agent for Control Plane (ADR 0001 / Phase 6).

Top-level strategic agent that evaluates project goals, coordinates with
PolicyEngine to establish budgets and activation policies, and orchestrates
deliberation across cognitive agents via AgentRouter.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agents.base import AgentContext, BaseAgent
from agents.exceptions import AgentError
from agents.policy import PolicyEngine
from agents.router import AgentRouter, DeliberationResults


class DirectorDecision(BaseModel):
    """Strategic decision made by ProductionDirectorAgent on workflow orchestration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    project_id: str = Field(..., description="Project identifier.")
    complexity: str = Field(..., description="Evaluated project complexity.")
    policy_rationale: str = Field(..., description="Rationale for agent activation and budget.")
    activated_agents: list[str] = Field(
        default_factory=list, description="Agents approved for execution."
    )
    skipped_agents: list[str] = Field(
        default_factory=list, description="Agents dynamically skipped."
    )
    is_approved_for_render: bool = Field(
        True, description="Whether the resulting plan is approved for rendering."
    )


class ProductionPlan(BaseModel):
    """Master production plan aggregating strategic decisions and cognitive deliberations."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    project_id: str = Field(..., description="Project identifier.")
    timeline_version: str = Field(..., description="Base timeline version.")
    decision: DirectorDecision = Field(..., description="Strategic orchestration decision.")
    deliberations: DeliberationResults = Field(
        ..., description="Results from activated cognitive agents."
    )


DIRECTOR_SYSTEM_PROMPT = """You are the Production Director Agent in the Control Plane.
Your responsibilities:
1. Make strategic decisions regarding project tone, pacing, and required studio capabilities.
2. Coordinate with PolicyEngine to enforce execution budgets and prevent
   unnecessary compute expenditure.
3. Ensure that simple cuts skip heavy multi-agent deliberations (Quality Gate 6).
4. Review aggregated cognitive proposals before authorizing final rendering.
"""


class ProductionDirectorAgent(BaseAgent):
    """Control Plane master agent responsible for project orchestration and budget enforcement."""

    def __init__(
        self,
        agent_id: str = "production-director",
        router: AgentRouter | None = None,
    ) -> None:
        super().__init__(agent_id=agent_id)
        self.router = router or AgentRouter()

    async def orchestrate_production(
        self,
        context: AgentContext,
        has_graphics: bool = False,
        has_multitrack_audio: bool = False,
        runners: dict[str, Any] | None = None,
        target_subtitle_units: list[Any] | None = None,
    ) -> ProductionPlan:
        """Orchestrate the end-to-end cognitive deliberation for a project.

        1. Evaluates complexity via PolicyEngine.
        2. Obtains activation policy (skipping unneeded agents for simple projects).
        3. Dispatches tasks to cognitive agents via AgentRouter.
        4. Returns consolidated ProductionPlan.
        """
        try:
            # Step 1 & 2: Policy and complexity evaluation (deterministic Control Plane rule)
            complexity = PolicyEngine.evaluate_complexity(
                context.user_brief,
                has_graphics=has_graphics,
                has_multitrack_audio=has_multitrack_audio,
            )
            policy = PolicyEngine.get_activation_policy(complexity)

            # Step 3: Route and deliberate across cognitive plane
            deliberations = await self.router.route_and_deliberate(
                context,
                policy=policy,
                runners=runners,
                target_subtitle_units=target_subtitle_units,
            )

            # Step 4: Formulate strategic decision and plan
            decision = DirectorDecision(
                project_id=context.project_id,
                complexity=str(complexity),
                policy_rationale=policy.rationale,
                activated_agents=deliberations.activated_agents,
                skipped_agents=deliberations.skipped_agents,
                is_approved_for_render=True,
            )

            return ProductionPlan(
                project_id=context.project_id,
                timeline_version=str(context.base_timeline_version),
                decision=decision,
                deliberations=deliberations,
            )
        except Exception as exc:
            if isinstance(exc, AgentError):
                raise
            raise AgentError(f"ProductionDirector orchestration failed: {exc}") from exc
