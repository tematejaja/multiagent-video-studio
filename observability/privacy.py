"""Privacy and data sanitization guardrails (ADR 0001 / Phase 7).

Enforces redaction of API keys, tokens, base64 payloads, and raw media contents in traces and logs.
"""

import hashlib
from typing import Any

SECRET_KEYS = {
    "api_key",
    "apikey",
    "secret",
    "token",
    "password",
    "authorization",
    "auth",
    "access_token",
    "private_key",
}

SENSITIVE_CONTENT_KEYS = {
    "verbatim_text",
    "source_text",
    "transcript",
    "audio_data",
    "video_data",
    "raw_payload",
}


class PrivacyGuard:
    """Enforces privacy and sanitization rules across traces and logs."""

    @classmethod
    def sanitize_value(cls, val: Any, key_name: str = "") -> Any:
        """Sanitize a value by redacting secrets, API keys, and truncating/hashing large PII."""
        if val is None:
            return None

        # Check key name against known secret keys
        lower_key = key_name.lower()
        if any(sk in lower_key for sk in SECRET_KEYS):
            return "[REDACTED_SECRET]"

        # Check key name against known sensitive content keys
        if any(sc in lower_key for sc in SENSITIVE_CONTENT_KEYS):
            if isinstance(val, str) and len(val) > 30:
                digest = hashlib.sha256(val.encode("utf-8")).hexdigest()[:12]
                return f"[REDACTED_CONTENT_HASH:{digest}]"
            return "[REDACTED_CONTENT]"

        if isinstance(val, dict):
            return {str(k): cls.sanitize_value(v, key_name=str(k)) for k, v in val.items()}

        if isinstance(val, list):
            return [cls.sanitize_value(item, key_name=key_name) for item in val]

        if isinstance(val, str):
            # Check for bearer tokens or sk- keys
            if "Bearer " in val or val.startswith("sk-") or "ghp_" in val or "glpat-" in val:
                return "[REDACTED_SECRET]"

            # Check for large base64 or raw dumps (>250 chars without spaces)
            if len(val) > 250 and " " not in val:
                digest = hashlib.sha256(val.encode("utf-8")).hexdigest()[:12]
                return f"[REDACTED_BASE64_HASH:{digest}]"

            # Check if text is excessively long for logs (>1000 chars)
            if len(val) > 1000:
                digest = hashlib.sha256(val.encode("utf-8")).hexdigest()[:12]
                return f"{val[:50]}...[TRUNCATED_HASH:{digest}]"

        return val

    @classmethod
    def verify_uri_only(cls, reference: str) -> bool:
        """Verify that a reference is a URI or hash identifier rather than raw content."""
        if not reference or not isinstance(reference, str):
            return False

        allowed_prefixes = (
            "s3://", "minio://", "file://", "sha256:", "http://", "https://", "urn:"
        )
        if any(reference.startswith(p) for p in allowed_prefixes):
            return True

        # Check if it looks like a hash or clean path without linebreaks or spaces
        return not (" " in reference or "\n" in reference or len(reference) > 256)
