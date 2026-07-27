"""Immutable audit trail and cryptographic state hashing (ADR 0001 / Phase 7).

Provides verifiable ledger records for all agent deliberations and state transitions.
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from observability.privacy import PrivacyGuard


class AuditRecord(BaseModel):
    """Immutable record of a system action or state transition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: str = Field(..., description="Unique UUID for this audit record.")
    timestamp: str = Field(..., description="ISO 8601 timestamp.")
    project_id: str = Field(..., description="Associated project ID.")
    timeline_version: int = Field(..., ge=1, description="Associated timeline version.")
    actor: str = Field(..., description="Agent or worker performing the action.")
    action_type: str = Field(..., description="Type of action performed.")
    target_artifact_uri: str = Field(..., description="URI or hash of target artifact.")
    state_hash: str = Field(..., description="SHA-256 cryptographic hash of state.")
    details: dict[str, Any] = Field(default_factory=dict, description="Sanitized action details.")


class AuditTrail:
    """In-memory immutable audit ledger for tracing and verification."""

    _records: list[AuditRecord] = []

    @classmethod
    def compute_state_hash(cls, payload: Any) -> str:
        """Compute a deterministic SHA-256 hash of any state payload or model."""
        if payload is None:
            raw_str = "null"
        elif isinstance(payload, BaseModel):
            raw_str = payload.model_dump_json(by_alias=True)
        elif isinstance(payload, dict | list):
            raw_str = json.dumps(payload, sort_keys=True, default=str)
        else:
            raw_str = str(payload)

        return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()

    @classmethod
    def record(
        cls,
        project_id: str,
        timeline_version: int,
        actor: str,
        action_type: str,
        target_artifact_uri: str,
        details: dict[str, Any] | None = None,
        state_payload: Any = None,
    ) -> AuditRecord:
        """Create and append an immutable audit record with sanitized details."""
        clean_details = PrivacyGuard.sanitize_value(details or {})
        if not isinstance(clean_details, dict):
            clean_details = {"info": clean_details}

        hash_payload = state_payload if state_payload is not None else target_artifact_uri
        state_hash = cls.compute_state_hash(hash_payload)

        record = AuditRecord(
            record_id=f"audit-{uuid.uuid4().hex[:12]}",
            timestamp=datetime.now(UTC).isoformat(),
            project_id=project_id,
            timeline_version=timeline_version,
            actor=actor,
            action_type=action_type,
            target_artifact_uri=target_artifact_uri,
            state_hash=state_hash,
            details=clean_details,
        )
        cls._records.append(record)
        return record

    @classmethod
    def verify_integrity(cls, record_id: str, expected_payload: Any) -> bool:
        """Verify that an expected payload matches the stored state hash of a record."""
        for rec in cls._records:
            if rec.record_id == record_id:
                expected_hash = cls.compute_state_hash(expected_payload)
                return rec.state_hash == expected_hash
        return False

    @classmethod
    def get_records(
        cls, project_id: str | None = None, actor: str | None = None
    ) -> list[AuditRecord]:
        """Retrieve audit records, optionally filtered by project or actor."""
        res = cls._records
        if project_id:
            res = [r for r in res if r.project_id == project_id]
        if actor:
            res = [r for r in res if r.actor == actor]
        return list(res)

    @classmethod
    def clear(cls) -> None:
        """Clear all audit records for test isolation."""
        cls._records.clear()
