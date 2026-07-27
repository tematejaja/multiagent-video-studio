"""Security scanning and credential protection policies (Regla 19 / Phase 7).

Enforces zero secrets in repositories, logs, and environment dumps.
"""

import re
from typing import Any


class SecurityViolationError(Exception):
    """Raised when a security policy violation or exposed secret is detected."""

    pass


class SecurityScanner:
    """Scans payloads, environment dumps, and manifests for exposed secrets."""

    SECRET_KEY_PATTERNS = {
        "api_key",
        "apikey",
        "secret",
        "token",
        "password",
        "authorization",
        "private_key",
        "client_secret",
        "access_token",
    }

    # Regex patterns for common secret formats
    TOKEN_REGEXES = [
        re.compile(r"sk-[a-zA-Z0-9]{20,}"),  # OpenAI-style key
        re.compile(r"ghp_[a-zA-Z0-9]{30,}"),  # GitHub PAT
        re.compile(r"glpat-[a-zA-Z0-9]{20,}"),  # GitLab PAT
        re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS Access Key
        re.compile(r"[a-zA-Z0-9_-]*:[a-zA-Z0-9_-]+@"),  # Embedded basic auth in URLs
    ]

    @classmethod
    def scan_string(cls, content: str) -> list[str]:
        """Scan string content for known secret token regex patterns."""
        violations: list[str] = []
        if not content or not isinstance(content, str):
            return violations

        for regex in cls.TOKEN_REGEXES:
            matches = regex.findall(content)
            if matches:
                for m in matches:
                    masked = f"{m[:4]}...[EXPOSED_SECRET]" if len(m) > 4 else "[EXPOSED]"
                    violations.append(f"Detected potential secret matching pattern: {masked}")
        return violations

    @classmethod
    def scan_dict(cls, data: dict[str, Any], path: str = "") -> list[str]:
        """Recursively scan dictionary keys and values for exposed secrets."""
        violations: list[str] = []
        if not isinstance(data, dict):
            return violations

        for k, v in data.items():
            curr_path = f"{path}.{k}" if path else str(k)
            lower_k = str(k).lower()

            # Check if key implies secret and value is non-empty string not already redacted
            if (
                any(sk in lower_k for sk in cls.SECRET_KEY_PATTERNS)
                and isinstance(v, str)
                and len(v) > 0
                and not v.startswith("[REDACTED")
            ):
                violations.append(
                    f"Unredacted secret key exposed at '{curr_path}': value must be redacted."
                )

            if isinstance(v, str):
                str_violations = cls.scan_string(v)
                for sv in str_violations:
                    violations.append(f"At '{curr_path}': {sv}")
            elif isinstance(v, dict):
                violations.extend(cls.scan_dict(v, path=curr_path))
            elif isinstance(v, list):
                for idx, item in enumerate(v):
                    item_path = f"{curr_path}[{idx}]"
                    if isinstance(item, str):
                        str_violations = cls.scan_string(item)
                        for sv in str_violations:
                            violations.append(f"At '{item_path}': {sv}")
                    elif isinstance(item, dict):
                        violations.extend(cls.scan_dict(item, path=item_path))

        return violations

    @classmethod
    def verify_no_secrets(cls, payload: dict[str, Any] | str) -> bool:
        """Verify payload has zero secrets, raising SecurityViolationError if any found."""
        violations = []
        if isinstance(payload, str):
            violations = cls.scan_string(payload)
        elif isinstance(payload, dict):
            violations = cls.scan_dict(payload)

        if violations:
            msg = "; ".join(violations)
            raise SecurityViolationError(f"Security Policy Violation (Regla 19): {msg}")

        return True
