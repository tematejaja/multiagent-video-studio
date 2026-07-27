"""Production Temporal worker for the real Multiagent Video Studio workflow."""

import asyncio
import os

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker

from workflows import (
    ProductionWorkflow,
    VideoEditingWorkflow,
    agent_deliberation_activity,
    media_ingest_activity,
    production_run_activity,
    render_activity,
    timeline_commit_activity,
)


async def run_worker() -> None:
    """Connect to Temporal and serve only the production task queue."""
    temporal_address = os.getenv("TEMPORAL_ADDRESS", "127.0.0.1:7233")
    task_queue = os.getenv("TEMPORAL_TASK_QUEUE", "mavs-production")
    client = await Client.connect(temporal_address, data_converter=pydantic_data_converter)
    async with Worker(
        client,
        task_queue=task_queue,
        workflows=[VideoEditingWorkflow, ProductionWorkflow],
        activities=[
            media_ingest_activity,
            production_run_activity,
            agent_deliberation_activity,
            timeline_commit_activity,
            render_activity,
        ],
    ):
        await asyncio.Event().wait()


def main() -> None:
    """Run the long-lived worker process."""
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
