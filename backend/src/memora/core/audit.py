"""Shared append-only audit event writer with prohibited-content scrubbing (Schema §13.4)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import Connection, text

from memora.core.config import Settings
from memora.core.logging import REDACTED, current_log_context, redact_text
from memora.db.runtime import database_engine

_ALLOWED_ACTOR_TYPES = frozenset({"user", "system", "admin", "reviewer"})
_ALLOWED_OUTCOMES = frozenset({"succeeded", "failed", "denied", "cancelled"})


def safe_code(value: Any) -> str:
    import re

    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_./:-]{1,100}", value):
        return redact_text(value)
    return REDACTED


def sanitize_audit_metadata(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    """Ensure audit_events.safe_metadata never stores text, answers, tokens, or prompts."""
    cleaned: dict[str, Any] = {"schema_version": "1"}
    allowed = {
        "policy_id",
        "policy_version",
        "accepted_scopes",
        "platform",
        "created",
        "report_type",
        "question_version_id",
        "role",
    }
    for key, value in (metadata or {}).items():
        if key == "schema_version":
            continue
        # No audit action accepts free-form structures. Never stringify them.
        if key not in allowed:
            cleaned[key] = REDACTED
        elif key == "accepted_scopes" and isinstance(value, (list, tuple)):
            cleaned[key] = [safe_code(item) for item in value[:20]]
        elif key == "created" and isinstance(value, bool):
            cleaned[key] = value
        else:
            cleaned[key] = safe_code(value)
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

    auth_ctx = sanitize_audit_metadata(
        {"role": authorization_context.get("role")} if authorization_context else {}
    )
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


def audit_policy_activation(settings: Settings, service: str) -> None:
    """Snapshot versions at each deployed startup, including rollbacks."""
    from memora.core.telemetry import record_security_event
    from memora.modules.engagement.constants import (
        REEF_POLICY_VERSION,
        STREAK_POLICY_VERSION,
        XP_POLICY_VERSION,
    )
    from memora.modules.memory.engine.config import POLICY_VERSION
    from memora.modules.missions.constants import MISSION_POLICY_VERSION

    role = {"api": "memora_api", "worker": "memora_worker"}[service]
    if not settings.database_url:
        raise RuntimeError("Policy audit requires PostgreSQL")
    versions = {
        "memory": POLICY_VERSION,
        "mission": MISSION_POLICY_VERSION,
        "reef": REEF_POLICY_VERSION,
        "streak": STREAK_POLICY_VERSION,
        "xp": XP_POLICY_VERSION,
        **settings.consent_policy_versions,
    }
    activation = uuid4()
    with database_engine(settings.database_url).begin() as conn:
        conn.execute(text(f"SET LOCAL ROLE {role}"))
        for policy, version in versions.items():
            record_audit_event(
                conn,
                actor_type="system",
                actor_id=service,
                action="policy.activated",
                resource_type="policy",
                resource_id=uuid5(NAMESPACE_URL, "memora/policy/" + policy),
                authorization_context={"role": role},
                request_id=activation,
                correlation_id=activation,
                safe_metadata={"policy_id": policy, "policy_version": version},
            )
    record_security_event(event_type="policy_activated", outcome="succeeded", route_class=service)
