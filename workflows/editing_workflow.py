"""Durable Temporal workflow definition for Multiagent Video Studio enforcing ADR 0006."""

from datetime import timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict
from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from workflows.activities import (
        AgentDeliberationInput,
        MediaIngestInput,
        RenderInput,
        TimelineCommitInput,
        agent_deliberation_activity,
        media_ingest_activity,
        render_activity,
        timeline_commit_activity,
    )


class WorkflowInput(BaseModel):
    """Input parameters for the video editing workflow."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    project_id: str
    original_path: str
    storage_root: str
    generate_proxy: bool = True
    normalize_original: bool = False


class ApprovalSignal(BaseModel):
    """Signal payload for human-in-the-loop approval gates."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    approved: bool
    reviewer: str
    comment: str | None = None


class WorkflowStatus(BaseModel):
    """Queryable status snapshot of the video editing workflow."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    project_id: str
    state: str
    timeline_version: int
    last_checkpoint: str
    is_approved: bool
    is_cancelled: bool
    error_message: str | None = None


@workflow.defn
class VideoEditingWorkflow:
    """Durable workflow orchestrating video editing, QA, and human review gates."""

    def __init__(self) -> None:
        self._state = "CREATED"
        self._timeline_version = 0
        self._last_checkpoint = "Workflow Initialized"
        self._is_approved = False
        self._is_cancelled = False
        self._error_message: str | None = None
        self._project_id = ""

    @workflow.query
    def get_status(self) -> WorkflowStatus:
        """Query the current state and progress of the workflow."""
        return WorkflowStatus(
            project_id=self._project_id,
            state=self._state,
            timeline_version=self._timeline_version,
            last_checkpoint=self._last_checkpoint,
            is_approved=self._is_approved,
            is_cancelled=self._is_cancelled,
            error_message=self._error_message,
        )

    @workflow.signal
    def approve_step(self, signal: ApprovalSignal) -> None:
        """Receive human approval or rejection signal."""
        if signal.approved:
            self._is_approved = True
            self._last_checkpoint = f"Approved by {signal.reviewer}"
        else:
            self._error_message = f"Rejected by {signal.reviewer}: {signal.comment}"
            self._state = "FAILED_PERMANENT"

    @workflow.signal
    def cancel_workflow(self, reason: str) -> None:
        """Cancel the workflow execution."""
        self._is_cancelled = True
        self._error_message = f"Cancelled: {reason}"
        self._state = "CANCELLED"

    @workflow.run
    async def run(self, input_data: WorkflowInput) -> WorkflowStatus:
        """Execute the durable video editing workflow."""
        self._project_id = input_data.project_id
        retry_policy = RetryPolicy(
            initial_interval=timedelta(seconds=1),
            backoff_coefficient=2.0,
            maximum_interval=timedelta(seconds=10),
            maximum_attempts=3,
        )
        activity_opts: dict[str, Any] = {
            "schedule_to_close_timeout": timedelta(minutes=5),
            "retry_policy": retry_policy,
        }
        render_activity_opts: dict[str, Any] = {
            "start_to_close_timeout": timedelta(minutes=15),
            "schedule_to_close_timeout": timedelta(minutes=15),
            # A timed-out FFmpeg process must not be retried concurrently.
            # The immutable committed plan can be resumed with a new workflow.
            "retry_policy": RetryPolicy(maximum_attempts=1),
        }

        try:
            # Step 1: Ingesting
            self._state = "INGESTING"
            self._last_checkpoint = "Starting Media Ingest"
            if self._is_cancelled:
                return self.get_status()

            ingest_out = await workflow.execute_activity(
                media_ingest_activity,
                MediaIngestInput(
                    original_path=input_data.original_path,
                    project_id=input_data.project_id,
                    storage_root=input_data.storage_root,
                    generate_proxy=input_data.generate_proxy,
                    normalize_original=input_data.normalize_original,
                ),
                **activity_opts,
            )
            self._state = "MEDIA_VALIDATED"
            self._last_checkpoint = f"Ingested asset SHA: {ingest_out.asset.sha256_hash[:8]}"

            # Step 2: Editorial Planning
            self._state = "EDITORIAL_PLANNING"
            self._last_checkpoint = "Deliberating editorial proposal"
            if self._is_cancelled:
                return self.get_status()

            self._timeline_version = 1
            proposal = await workflow.execute_activity(
                agent_deliberation_activity,
                AgentDeliberationInput(
                    project_id=input_data.project_id,
                    base_timeline_version=self._timeline_version,
                    prompt="Initial rough cut pacing",
                    asset=ingest_out.asset,
                ),
                **activity_opts,
            )
            self._last_checkpoint = f"Generated proposal {proposal.proposal_id}"

            # Step 3: Human Review Gate (ADR 0006 Rule 6)
            self._state = "WAITING_HUMAN"
            self._last_checkpoint = "Waiting for human approval signal"

            await workflow.wait_condition(
                lambda: self._is_approved or self._is_cancelled or self._state == "FAILED_PERMANENT"
            )

            if self._is_cancelled or self._state == "FAILED_PERMANENT":
                return self.get_status()

            # Step 4: Timeline Commit
            self._state = "COMMITTING_TIMELINE"
            self._last_checkpoint = f"Committing proposal {proposal.proposal_id}"
            new_version = await workflow.execute_activity(
                timeline_commit_activity,
                TimelineCommitInput(
                    storage_root=input_data.storage_root,
                    proposal=proposal,
                ),
                **activity_opts,
            )
            self._timeline_version = new_version.version_id
            self._last_checkpoint = f"Committed timeline v{self._timeline_version}"

            # Step 5: Master Rendering
            self._state = "DELIVERY_RENDERING"
            self._last_checkpoint = "Rendering master output"
            render_out = await workflow.execute_activity(
                render_activity,
                RenderInput(
                    project_id=input_data.project_id,
                    timeline_version=self._timeline_version,
                    storage_root=input_data.storage_root,
                ),
                **render_activity_opts,
            )
            self._state = "DELIVERED"
            self._last_checkpoint = f"Delivered: {render_out.output_uri}"

            return self.get_status()

        except Exception as exc:
            err_to_check = getattr(exc, "cause", exc)
            if isinstance(err_to_check, ApplicationError) and err_to_check.non_retryable:
                self._state = "FAILED_PERMANENT"
                self._error_message = f"Permanent Failure: {err_to_check}"
            elif isinstance(err_to_check, ApplicationError):
                self._state = "FAILED_RETRYABLE"
                self._error_message = f"Retryable Failure: {err_to_check}"
            else:
                self._state = "FAILED_PERMANENT"
                self._error_message = str(exc)
            raise exc
