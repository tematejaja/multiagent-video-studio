#!/usr/bin/env python3
"""Run the real Multiagent Video Studio production pipeline from a validated JSON job."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from domain.production import ProductionJob
from workflows.production_pipeline import ProductionPipeline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--job",
        required=True,
        type=Path,
        help="Validated production job JSON file.",
    )
    parser.add_argument(
        "--storage-root",
        required=True,
        type=Path,
        help="Isolated Multiagent Video Studio runtime storage directory.",
    )
    args = parser.parse_args()

    job_path: Path = args.job.resolve()
    if not job_path.is_file():
        parser.error(f"Job file not found: {job_path}")

    job = ProductionJob.model_validate_json(job_path.read_text(encoding="utf-8"))
    result = ProductionPipeline(storage_root=args.storage_root).run(job)
    payload = {
        "project_id": job.project_id,
        "timeline_version": result.timeline_version.version_id,
        "output_path": str(result.artifact.output_path),
        "duration_ms": result.artifact.duration_ms,
        "resolution": f"{result.artifact.width}x{result.artifact.height}",
        "fps": result.artifact.fps,
        "audio_present": result.artifact.audio_present,
        "qa_passed": result.qa_assessment.overall_passed,
        "qa_summary": result.qa_assessment.summary_notes,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if result.qa_assessment.overall_passed else 2


if __name__ == "__main__":
    sys.exit(main())
