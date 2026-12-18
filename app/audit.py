"""Structured, sanitized audit records for tool policy and execution."""

from __future__ import annotations

import json
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Any

_METADATA = frozenset({
    "request_id", "tool_name", "risk_level", "policy_decision", "confirmation_required",
    "confirmation_result", "execution_result", "provider", "duration", "reason", "action",
    "http_status", "playback_checks", "timestamp",
})


class AuditLogger:
    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._logger = logger or logging.getLogger("jarvis.audit")
        self.records: deque[dict[str, Any]] = deque(maxlen=1000)

    def record(self, **record: Any) -> None:
        safe = {key: self._sanitize(value, key) for key, value in record.items() if key in _METADATA}
        if record.get("chosen_target") in ("app", "brave"):
            safe["chosen_target"] = record["chosen_target"]
        if "arguments" in record:
            safe["arguments"] = "[REDACTED]"
        safe.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        self.records.append(safe)
        self._logger.info("tool_audit %s", json.dumps(safe, sort_keys=True, default=str))

    @classmethod
    def _sanitize(cls, value: Any, key: str = "") -> Any:
        lowered = key.lower()
        if any(word in lowered for word in ("password", "secret", "token", "api_key", "authorization")):
            return "[REDACTED]"
        if isinstance(value, dict):
            return {str(k): cls._sanitize(v, str(k)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [cls._sanitize(item, key) for item in value]
        if isinstance(value, str) and len(value) > 4096:
            return value[:4096] + "...[TRUNCATED]"
        return value
