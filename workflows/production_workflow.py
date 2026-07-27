"""Durable Temporal workflow for the approved multiasset production contract."""

from datetime import timedelta

from pydantic import BaseModel, ConfigDict
from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from workflows.activities import (
        ProductionRunInput,
        ProductionRunOutput,
        production_run_activity,
    )


class ProductionWorkflowInput(BaseModel):
    """Approved multiasset job and isolated storage location for a durable run."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    job_json: str
    storage_root: str


@workflow.defn
class ProductionWorkflow:
    """Runs a resumable, idempotent multiasset production activity from an approved job."""

    @workflow.run
    async def run(self, input_data: ProductionWorkflowInput) -> ProductionRunOutput:
        """Render exactly the OTIO plan represented by the approved production job."""
        return await workflow.execute_activity(
            production_run_activity,
            ProductionRunInput(job_json=input_data.job_json, storage_root=input_data.storage_root),
            start_to_close_timeout=timedelta(minutes=20),
            schedule_to_close_timeout=timedelta(minutes=20),
            retry_policy=RetryPolicy(
                initial_interval=timedelta(seconds=5),
                maximum_attempts=2,
            ),
        )
