"""Structured safe logging with context propagation and prohibited-data redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

REDACTED = "[REDACTED]"

_LOG_CONTEXT: ContextVar[dict[str, Any] | None] = ContextVar("memora_log_context", default=None)

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "authorization",
    "bearer",
    "token",
    "password",
    "passwd",
    "secret",
    "api_key",
    "apikey",
    "signed_url",
    "presigned_url",
    "download_url",
    "upload_url",
    "manual_text",
    "note_text",
    "source_text",
    "source_excerpt",
    "excerpt",
    "answer_text",
    "submitted_answer",
    "student_answer",
    "response_text",
    "prompt",
    "raw_response",
    "encryption_key",
    "fingerprint_key",
    "service_role",
    "fcm_service_account",
    "cookie",
    "set-cookie",
    "x-api-key",
    "ciphertext",
    "credential",
    "private_key",
)

_SAFE_ALLOWLISTED_KEYS: frozenset[str] = frozenset(
    {
        "correlation_id",
        "request_id",
        "job_id",
        "job_type",
        "route_class",
        "app_version",
        "actor_type",
        "error_code",
        "failure_code",
        "limit_category",
        "status_code",
        "attempt_count",
        "outcome",
        "event_type",
        "provider",
        "model",
        "task",
        "prompt_version",
        "worker_id",
    }
)

_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_API_KEY_RE = re.compile(r"\b(?:sk-or-v1-|sk-or-|sk-proj-|sk-live-|AIza)[A-Za-z0-9_-]{12,}\b")
_SIGNED_URL_RE = re.compile(
    r"https?://[^\s\"']+\?(?:[^\s\"']*(?:X-Amz-Signature|X-Amz-Credential|Signature|token|sig|key)=[^\s\"']+)",
    re.IGNORECASE,
)
_MEMORY_URL_RE = re.compile(r"memory://uploads/[^\s\"']+")
_DB_CREDENTIAL_RE = re.compile(r"(postgresql(?:\+[a-z0-9_]+)?://[^:\s/@]+:)([^@\s/]+)(@)")
_AUTH_HEADER_RE = re.compile(r"(?i)('?authorization'?\s*[:=]\s*['\"]?)([^'\",\s}]+)")


def current_log_context() -> dict[str, Any]:
    """Return a shallow copy of active structured log context fields."""
    return dict(_LOG_CONTEXT.get() or {})


@contextmanager
def log_context(**fields: Any) -> Iterator[None]:
    """Bind non-sensitive correlation/context fields for the active execution scope."""
    current = dict(_LOG_CONTEXT.get() or {})
    for key, value in fields.items():
        if value is not None:
            current[key] = redact_value(key, str(value) if not isinstance(value, str) else value)
    token = _LOG_CONTEXT.set(current)
    try:
        yield
    finally:
        _LOG_CONTEXT.reset(token)


def redact_text(value: str) -> str:
    """Scrub tokens, signed URLs, API keys, and DB passwords from text."""
    text = _BEARER_RE.sub(f"Bearer {REDACTED}", value)
    text = _JWT_RE.sub(REDACTED, text)
    text = _API_KEY_RE.sub(REDACTED, text)
    text = _SIGNED_URL_RE.sub(REDACTED, text)
    text = _MEMORY_URL_RE.sub(REDACTED, text)
    text = _DB_CREDENTIAL_RE.sub(rf"\1{REDACTED}\3", text)
    text = _AUTH_HEADER_RE.sub(rf"\1{REDACTED}", text)
    return text


def is_sensitive_key(key: str | None) -> bool:
    """Return True if a key name can carry secrets or prohibited user content."""
    if not key:
        return False
    normalized = key.strip().lower().replace("-", "_")
    if normalized in _SAFE_ALLOWLISTED_KEYS:
        return False
    if normalized == "url" or normalized.endswith("_url"):
        return True
    if normalized in {"input", "body", "payload", "headers", "raw_text", "text", "answer"}:
        return True
    return any(token in normalized for token in _SENSITIVE_KEY_TOKENS)


def redact_value(key: str | None, value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact sensitive keys and string secrets/URLs."""
    if is_sensitive_key(key):
        return REDACTED
    if _depth >= 6:
        return REDACTED
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {str(k): redact_value(str(k), v, _depth=_depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [redact_value(key, item, _depth=_depth + 1) for item in value]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact_text(str(value))


_STANDARD_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


class RedactingJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with prohibited content scrubbed."""

    def format(self, record: logging.LogRecord) -> str:
        raw_message = record.getMessage()
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(raw_message),
        }
        context = current_log_context()
        if context:
            for key, value in context.items():
                payload[key] = redact_value(key, value)

        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key.startswith("_"):
                continue
            payload[key] = redact_value(key, value)

        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        if record.stack_info:
            payload["stack"] = redact_text(self.formatStack(record.stack_info))

        return json.dumps(payload, default=str, separators=(",", ":"))


class RedactingFilter(logging.Filter):
    """Scrubs LogRecord args/msg before any handler formats them."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        if record.args:
            if isinstance(record.args, Mapping):
                record.args = {k: redact_value(str(k), v) for k, v in record.args.items()}
            elif isinstance(record.args, tuple):
                record.args = tuple(redact_value(None, item) for item in record.args)
        return True


def configure_logging(
    level: str = "INFO",
    *,
    force: bool = True,
    stream: Any = None,
) -> None:
    """Install structured redacting JSON logging for API and worker processes."""
    resolved_level = getattr(logging, level.upper(), logging.INFO)
    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.setFormatter(RedactingJsonFormatter())
    handler.addFilter(RedactingFilter())

    root = logging.getLogger()
    if force:
        root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(resolved_level)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access", "sqlalchemy.engine", "httpx"):
        target = logging.getLogger(logger_name)
        target.handlers.clear()
        target.propagate = True
        if logger_name == "uvicorn.access":
            # Avoid unredacted query string logging from raw ASGI access logs;
            # middleware emits structured API telemetry instead.
            target.setLevel(logging.WARNING)

    # Re-enable memora loggers in case logging.config.fileConfig (e.g. Alembic)
    # previously ran with disable_existing_loggers=True.
    for existing in logging.root.manager.loggerDict.values():
        if isinstance(existing, logging.Logger) and existing.name.startswith("memora"):
            existing.disabled = False


def correlation_id(payload: dict[str, Any] | None = None) -> str:
    """Carry only UUIDs across durable boundaries, including retry deliveries."""
    from uuid import UUID, uuid4

    source = current_log_context() if payload is None else payload
    try:
        return str(UUID(str(source.get("correlation_id"))))
    except ValueError:
        return str(uuid4())
