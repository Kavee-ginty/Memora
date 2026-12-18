"""Shared append-only audit event writer with prohibited-content scrubbing (Schema §13.4)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from memora.core.logging import REDACTED, current_log_context, is_sensitive_key, redact_text

_ALLOWED_ACTOR_TYPES = frozenset({"user", "system", "admin", "reviewer"})
_ALLOWED_OUTCOMES = frozenset({"succeeded", "failed", "denied", "cancelled"})


def sanitize_audit_metadata(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    """Ensure audit_events.safe_metadata never stores text, answers, tokens, or prompts."""
    cleaned: dict[str, Any] = {"schema_version": "1"}
    if not metadata:
        return cleaned
    for raw_key, value in metadata.items():
        key = str(raw_key).strip()
        if not key:
            continue
        if is_sensitive_key(key) or key.lower() in {
            "description",
            "explanation",
            "notes",
            "email",
            "phone",
            "user_agent",
        }:
            cleaned[key] = REDACTED
            continue
        if isinstance(value, str):
            cleaned[key] = redact_text(value)[:200]
        elif isinstance(value, (bool, int, float)) or value is None:
            cleaned[key] = value
        elif isinstance(value, UUID):
            cleaned[key] = str(value)
        elif isinstance(value, Mapping):
            cleaned[key] = {
                str(k): REDACTED if is_sensitive_key(str(k)) else redact_text(str(v))[:120]
                for k, v in value.items()
            }
        elif isinstance(value, (list, tuple)):
            cleaned[key] = [redact_text(str(item))[:120] for item in list(value)[:20]]
        else:
            cleaned[key] = redact_text(str(value))[:120]
    return cleaned


def _parse_optional_uuid(raw: Any) -> UUID | None:
    if isinstance(raw, UUID):
        return raw
    if isinstance(raw, str) and raw:
        try:
            return UUID(raw)
        except ValueError:
            return None
    return None


def record_audit_event(
    connection: Connection,
    *,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: UUID | None = None,
    authorization_context: Mapping[str, Any] | None = None,
    outcome: str = "succeeded",
    request_id: UUID | None = None,
    correlation_id: UUID | None = None,
    safe_metadata: Mapping[str, Any] | None = None,
) -> None:
    """Append an immutable, redacted audit row to audit_events."""
    if actor_type not in _ALLOWED_ACTOR_TYPES:
        raise ValueError(f"Unsupported audit actor_type: {actor_type}")
    if outcome not in _ALLOWED_OUTCOMES:
        raise ValueError(f"Unsupported audit outcome: {outcome}")

    ctx = current_log_context()
    resolved_request_id = request_id or _parse_optional_uuid(ctx.get("request_id"))
    resolved_correlation_id = correlation_id or _parse_optional_uuid(ctx.get("correlation_id"))

    auth_ctx = {
        "schema_version": "1",
        **(dict(authorization_context) if authorization_context else {}),
    }
    cleaned_metadata = sanitize_audit_metadata(safe_metadata)

    connection.execute(
        text(
            """
            INSERT INTO audit_events(
                actor_type, actor_id, action, resource_type, resource_id,
                authorization_context, outcome, request_id, correlation_id, safe_metadata
            ) VALUES (
                :actor_type, :actor_id, :action, :resource_type, :resource_id,
                CAST(:authorization_context AS jsonb), :outcome,
                :request_id, :correlation_id, CAST(:safe_metadata AS jsonb)
            )
            """
        ),
        {
            "actor_type": actor_type,
            "actor_id": str(actor_id),
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "authorization_context": json.dumps(auth_ctx),
            "outcome": outcome,
            "request_id": resolved_request_id,
            "correlation_id": resolved_correlation_id,
            "safe_metadata": json.dumps(cleaned_metadata),
        },
    )
