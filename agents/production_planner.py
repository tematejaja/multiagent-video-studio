"""Evidence-bound planner that turns an approved production job into an OTIO proposal."""

import uuid

from agents.base import BaseAgent
from agents.exceptions import ProposalValidationError
from domain.common import ReasonCode, SemanticRisk
from domain.editorial import EditorialOperation, EditorialProposal
from domain.production import IngestedProductionAsset, ProductionJob


class ProductionPlannerAgent(BaseAgent):
    """Creates timeline proposals without ever writing the timeline itself."""

    def __init__(self, agent_id: str = "production-planner") -> None:
        super().__init__(agent_id)

    def deliberate(
        self,
        job: ProductionJob,
        assets: dict[str, IngestedProductionAsset],
        base_timeline_version: int,
    ) -> EditorialProposal:
        """Convert a validated, human-approved production brief into atomic insert operations."""
        with self.concurrency_guard(self.agent_id):
            missing = {clip.asset_key for clip in job.clips} - set(assets)
            if missing:
                raise ProposalValidationError(
                    f"No ingested asset available for keys: {sorted(missing)}",
                    agent_id=self.agent_id,
                )

            cursor = 0
            operations: list[EditorialOperation] = []
            evidence_refs: list[str] = []
            for sequence, clip in enumerate(job.clips):
                asset = assets[clip.asset_key]
                end_ms = cursor + clip.duration_ms
                render_metadata = clip.model_dump(mode="json")
                render_metadata["asset_kind"] = asset.kind
                render_metadata["asset_sha256"] = asset.sha256_hash
                render_metadata["production_contract_sha256"] = job.contract_sha256()
                operations.append(
                    EditorialOperation(
                        op_id=f"insert_{sequence}_{uuid.uuid4().hex[:8]}",
                        operation_type="insert",
                        target_track="video_0",
                        start_ms=cursor,
                        end_ms=end_ms,
                        parameters={
                            "clip_name": f"{sequence:02d}_{clip.asset_key}",
                            "media_uri": asset.storage_uri,
                            "source_start_ms": clip.source_start_ms,
                            "mavs_render": render_metadata,
                        },
                    )
                )
                evidence_refs.append(f"asset:{clip.asset_key}:{asset.sha256_hash[:12]}")
                cursor = end_ms

            return EditorialProposal(
                proposal_id=f"production_{uuid.uuid4().hex[:12]}",
                project_id=job.project_id,
                base_timeline_version=base_timeline_version,
                scope_start_ms=0,
                scope_end_ms=cursor,
                operations=operations,
                reason_code=ReasonCode.USER_REQUEST,
                evidence_refs=evidence_refs,
                confidence=0.9,
                semantic_risk=SemanticRisk.LOW,
                invalidated_dependencies=["subtitles", "audio_mix", "render"],
                idempotency_key=f"production:{job.project_id}:v{base_timeline_version}",
            )
