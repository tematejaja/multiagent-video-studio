"""Complete local production workflow built only from Multiagent Video Studio services."""

import json
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from agents.production_planner import ProductionPlannerAgent
from domain.editorial import TimelineVersion
from domain.production import IngestedProductionAsset, ProductionAssetInput, ProductionJob
from domain.qa import QAAssessment
from timeline.commit_service import TimelineCommitService
from timeline.exceptions import TimelineError, TimelineNotFoundError
from timeline.otio_adapter import OTIOAdapter
from workers.audio_worker import AudioWorker
from workers.hash_service import HashService
from workers.ingest_service import AssetIngestService
from workers.production_renderer import ProductionRenderer, RenderedArtifact
from workers.qa_worker import QAWorker


class ProductionRunResult:
    """Result aggregate exposed by the production workflow service."""

    def __init__(
        self,
        *,
        assets: list[IngestedProductionAsset],
        commit_service: TimelineCommitService,
        timeline_version: TimelineVersion,
        artifact: RenderedArtifact,
        qa_assessment: QAAssessment,
    ) -> None:
        self.assets = assets
        self.commit_service = commit_service
        self.timeline_version = timeline_version
        self.artifact = artifact
        self.qa_assessment = qa_assessment


class ProductionPipeline:
    """Orchestrates immutable ingest -> agent proposal -> OTIO commit -> render -> QA."""

    def __init__(self, storage_root: Path) -> None:
        self.storage_root = storage_root.resolve()
        self.planner = ProductionPlannerAgent()
        self.renderer = ProductionRenderer(storage_root=self.storage_root)

    def _ingest_image(self, asset: ProductionAssetInput) -> IngestedProductionAsset:
        source = Path(asset.source_path)
        sha256_hash = HashService.compute_sha256(source)
        stored = HashService.store_immutable_copy(
            source,
            self.storage_root / "originals",
            sha256_hash=sha256_hash,
        )
        return IngestedProductionAsset(
            asset_key=asset.asset_key,
            kind="image",
            sha256_hash=sha256_hash,
            storage_uri=stored.resolve().as_uri(),
            has_audio=False,
            duration_ms=None,
        )

    def _ingest_assets(self, job: ProductionJob) -> list[IngestedProductionAsset]:
        assets: list[IngestedProductionAsset] = []
        for asset in job.assets:
            if asset.kind == "image":
                assets.append(self._ingest_image(asset))
                continue
            video = AssetIngestService.ingest_asset(
                original_path=Path(asset.source_path),
                project_id=job.project_id,
                storage_root=self.storage_root,
                generate_proxy=False,
            )
            assets.append(
                IngestedProductionAsset(
                    asset_key=asset.asset_key,
                    kind="video",
                    sha256_hash=video.sha256_hash,
                    storage_uri=video.storage_uri,
                    has_audio=video.technical_metadata.audio_codec.lower() not in {"", "none"},
                    duration_ms=video.technical_metadata.duration_ms,
                )
            )
        manifest = self.storage_root / job.project_id / "assets" / "manifest.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            json.dumps([asset.model_dump(mode="json") for asset in assets], indent=2),
            encoding="utf-8",
        )
        return assets

    def _write_approved_job(self, job: ProductionJob) -> None:
        job_path = self.storage_root / job.project_id / "production_job.json"
        job_path.parent.mkdir(parents=True, exist_ok=True)
        job_path.write_text(
            json.dumps(job.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _validate_approved_job(self, job: ProductionJob) -> None:
        job_path = self.storage_root / job.project_id / "production_job.json"
        if not job_path.is_file():
            self._write_approved_job(job)
            return
        try:
            committed_job = json.loads(job_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise TimelineError(
                f"Approved production job is unreadable for '{job.project_id}': {exc}"
            ) from exc
        if committed_job != job.model_dump(mode="json"):
            raise TimelineError(
                "The requested job differs from the approved immutable production plan; "
                "refusing retry."
            )

    def load_committed_assets(self, job: ProductionJob) -> list[IngestedProductionAsset]:
        """Load and hash-verify the immutable assets of an approved production."""
        manifest = self.storage_root / job.project_id / "assets" / "manifest.json"
        try:
            raw_assets = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(raw_assets, list):
                raise TypeError("asset manifest must be a list")
            assets = [IngestedProductionAsset.model_validate(item) for item in raw_assets]
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise TimelineError(
                f"Committed production assets are unavailable for '{job.project_id}': {exc}"
            ) from exc

        requested_keys = {asset.asset_key for asset in job.assets}
        stored_keys = {asset.asset_key for asset in assets}
        if requested_keys != stored_keys:
            raise TimelineError(
                "The requested assets do not match the immutable assets "
                "of the committed production."
            )
        for asset in assets:
            parsed = urlparse(asset.storage_uri)
            if parsed.scheme != "file":
                raise TimelineError(
                    "The local production retry only supports immutable file:// asset storage."
                )
            immutable_path = Path(url2pathname(parsed.path)).resolve()
            actual_hash = HashService.compute_sha256(immutable_path)
            if actual_hash != asset.sha256_hash:
                raise TimelineError(
                    f"Immutable asset hash mismatch for '{asset.asset_key}'; refusing retry."
                )
        return assets

    @staticmethod
    def _validate_source_ranges(
        job: ProductionJob,
        assets: list[IngestedProductionAsset],
    ) -> None:
        duration_by_key = {asset.asset_key: asset.duration_ms for asset in assets}
        for clip in job.clips:
            source_duration_ms = duration_by_key[clip.asset_key]
            if source_duration_ms is None:
                continue
            if clip.source_start_ms + clip.duration_ms > source_duration_ms:
                raise TimelineError(
                    f"Clip '{clip.asset_key}' exceeds its immutable source duration."
                )

    def validate_committed_plan(
        self,
        timeline: object,
        job: ProductionJob,
        assets: list[IngestedProductionAsset],
    ) -> None:
        """Verify clips, media URIs, asset hashes, and contract digest against OTIO."""
        track = OTIOAdapter.get_track_by_name(timeline, "video_0")
        if track is None or len(track) != len(job.clips):
            raise TimelineError(
                "The committed timeline does not match the requested production plan; "
                "refusing retry."
            )
        committed_clips = [self.renderer.read_clip_spec(clip) for clip in track]
        expected = [clip.model_dump(mode="json") for clip in job.clips]
        actual = [clip.model_dump(mode="json") for clip in committed_clips]
        if actual != expected:
            raise TimelineError(
                "The committed timeline content differs from the requested production plan; "
                "refusing retry."
            )
        assets_by_key = {asset.asset_key: asset for asset in assets}
        for requested_clip, otio_clip in zip(job.clips, track, strict=True):
            expected_asset = assets_by_key[requested_clip.asset_key]
            asset_kind, asset_sha256, contract_sha256 = self.renderer.read_asset_identity(
                otio_clip
            )
            reference = getattr(otio_clip, "media_reference", None)
            media_uri = getattr(reference, "target_url", None)
            if (
                media_uri != expected_asset.storage_uri
                or asset_kind != expected_asset.kind
                or asset_sha256 != expected_asset.sha256_hash
                or contract_sha256 != job.contract_sha256()
            ):
                raise TimelineError(
                    "Committed OTIO asset identity differs from the approved production contract; "
                    "refusing retry."
                )

    def _prepare_committed_production(
        self,
        commit_service: TimelineCommitService,
        job: ProductionJob,
    ) -> tuple[list[IngestedProductionAsset], TimelineVersion, object]:
        try:
            latest = commit_service.get_latest_version(job.project_id)
        except TimelineNotFoundError:
            commit_service.init_project_timeline(
                project_id=job.project_id,
                commit_message=f"Initialized production project: {job.title}",
                committed_by="production-pipeline",
            )
            latest = commit_service.get_latest_version(job.project_id)

        if latest.version_id == 1:
            self._validate_approved_job(job)
            assets = self._ingest_assets(job)
            self._validate_source_ranges(job, assets)
            asset_map = {asset.asset_key: asset for asset in assets}
            proposal = self.planner.deliberate(job, asset_map, base_timeline_version=1)
            latest = commit_service.commit_proposal(proposal)
            timeline = commit_service.get_otio_timeline(job.project_id, latest.version_id)
            self.validate_committed_plan(timeline, job, assets)
            return assets, latest, timeline

        if latest.version_id < 2:
            raise TimelineError(
                f"Project '{job.project_id}' has no committed production plan to render."
            )
        assets = self.load_committed_assets(job)
        self._validate_source_ranges(job, assets)
        timeline = commit_service.get_otio_timeline(job.project_id, latest.version_id)
        self.validate_committed_plan(timeline, job, assets)
        self._validate_approved_job(job)
        return assets, latest, timeline

    def run(self, job: ProductionJob) -> ProductionRunResult:
        self.storage_root.mkdir(parents=True, exist_ok=True)
        commit_service = TimelineCommitService(storage_root=self.storage_root)
        assets, timeline_version, timeline = self._prepare_committed_production(
            commit_service,
            job,
        )
        artifact = self.renderer.render(
            project_id=job.project_id,
            timeline=timeline,
            timeline_version=timeline_version.version_id,
            target_resolution=job.target_resolution,
            target_fps=job.target_fps,
            transition_ms=job.transition_ms,
        )
        loudness = (
            AudioWorker.analyze_loudness(artifact.output_path)
            if artifact.audio_present
            else None
        )
        qa_assessment = QAWorker.run_full_assessment(
            project_id=job.project_id,
            timeline_version=timeline_version.version_id,
            target_artifact_uri=artifact.output_path.resolve().as_uri(),
            width=artifact.width,
            height=artifact.height,
            codec="h264",
            loudness_lufs=loudness.integrated_lufs if loudness else None,
            true_peak_dbfs=loudness.true_peak_dbfs if loudness else None,
        )
        return ProductionRunResult(
            assets=assets,
            commit_service=commit_service,
            timeline_version=timeline_version,
            artifact=artifact,
            qa_assessment=qa_assessment,
        )
