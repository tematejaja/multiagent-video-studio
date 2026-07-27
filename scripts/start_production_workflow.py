"""Dispatch an approved multiasset job to the durable Temporal production workflow."""

import argparse
import asyncio
import json
from pathlib import Path

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter

from domain.production import ProductionJob
from workflows.production_dispatch import prepare_container_job
from workflows.production_workflow import ProductionWorkflow, ProductionWorkflowInput


async def _dispatch(args: argparse.Namespace) -> None:
    job_path = Path(args.job).resolve()
    job = ProductionJob.model_validate_json(job_path.read_text(encoding="utf-8"))
    storage_root = Path(args.storage_root).resolve()
    workflow_id = args.workflow_id or f"production-{job.project_id}-{job.contract_sha256()[:12]}"
    job_json = (
        prepare_container_job(job, storage_root, args.container_storage_root)
        if args.container_storage_root
        else job.model_dump_json()
    )
    workflow_storage_root = args.container_storage_root or str(storage_root)
    client = await Client.connect(args.temporal_address, data_converter=pydantic_data_converter)
    handle = await client.start_workflow(
        ProductionWorkflow.run,
        ProductionWorkflowInput(
            job_json=job_json,
            storage_root=workflow_storage_root,
        ),
        id=workflow_id,
        task_queue=args.task_queue,
    )
    print(
        json.dumps(
            {
                "workflow_id": handle.id,
                "run_id": handle.run_id,
                "project_id": job.project_id,
                "task_queue": args.task_queue,
                "container_storage_root": args.container_storage_root,
            },
            ensure_ascii=False,
        )
    )


def main() -> None:
    """Parse dispatch arguments and start the durable production workflow."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, help="Approved ProductionJob JSON file.")
    parser.add_argument("--storage-root", required=True, help="Shared production storage root.")
    parser.add_argument(
        "--container-storage-root",
        help="Container-visible mount for storage-root, e.g. /workspace/runtime.",
    )
    parser.add_argument("--temporal-address", default="127.0.0.1:7233")
    parser.add_argument("--task-queue", default="mavs-production")
    parser.add_argument("--workflow-id", help="Optional deterministic Temporal workflow ID.")
    args = parser.parse_args()
    asyncio.run(_dispatch(args))


if __name__ == "__main__":
    main()
