#!/usr/bin/env python3
"""Script to export Pydantic v2 domain models as JSON Schema documents."""

import json
from pathlib import Path
from typing import Any

from domain import (
    EditorialOperation,
    EditorialProposal,
    MediaTechnicalMetadata,
    Project,
    ProjectConfig,
    QAAssessment,
    QAResult,
    SubtitleApproval,
    SubtitleChange,
    SubtitleUnit,
    TimelineVersion,
    Transcript,
    TranscriptWord,
    VideoAsset,
)

MODELS_TO_EXPORT: list[Any] = [
    Project,
    ProjectConfig,
    VideoAsset,
    MediaTechnicalMetadata,
    Transcript,
    TranscriptWord,
    SubtitleUnit,
    SubtitleChange,
    SubtitleApproval,
    EditorialProposal,
    EditorialOperation,
    TimelineVersion,
    QAAssessment,
    QAResult,
]


def export_schemas(output_dir: Path) -> int:
    """Export all registered domain models as standalone JSON Schema files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for model_cls in MODELS_TO_EXPORT:
        schema_dict = model_cls.model_json_schema()
        schema_filename = f"{model_cls.__name__}.json"
        schema_path = output_dir / schema_filename
        with open(schema_path, "w", encoding="utf-8") as f:
            json.dump(schema_dict, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"Exported: {schema_path} ({len(json.dumps(schema_dict))} bytes)")
        count += 1
    return count


if __name__ == "__main__":
    repo_root = Path(__file__).resolve().parent.parent
    target_dir = repo_root / "schemas" / "json"
    exported_count = export_schemas(target_dir)
    print(f"Successfully exported {exported_count} JSON schemas to {target_dir}")
