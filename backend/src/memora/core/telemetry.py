"""Safe operational telemetry (metrics and OpenTelemetry spans) across TRD §17.1 signals."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import defaultdict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from fastapi import Request
from opentelemetry import metrics as otel_metrics
from opentelemetry import trace as otel_trace
from sqlalchemy import Engine, event

logger = logging.getLogger(__name__)

_TRACER = otel_trace.get_tracer("memora.telemetry", "0.1.0")
_METER = otel_metrics.get_meter("memora.telemetry", "0.1.0")

_OTEL_API_REQUESTS = _METER.create_counter(
    "memora_api_requests_total",
    description="Total API requests handled by route class and status.",
)
_OTEL_API_LATENCY = _METER.create_histogram(
    "memora_api_request_duration_ms",
    unit="ms",
    description="API request latency in milliseconds.",
)
_OTEL_JOBS = _METER.create_counter(
    "memora_worker_jobs_total",
    description="Background job transitions by type, state, and terminal reason.",
)
_OTEL_DB_QUERIES = _METER.create_counter(
    "memora_db_operations_total",
    description="Database operations by query class and outcome.",
)
_OTEL_AI_CALLS = _METER.create_counter(
    "memora_ai_operations_total",
    description="AI task calls by task, model, prompt version, and validation outcome.",
)
_OTEL_LEARNING_EVENTS = _METER.create_counter(
    "memora_learning_outcomes_total",
    description="Anonymized learning outcome bands by mission type and source class.",
)
_OTEL_SECURITY_EVENTS = _METER.create_counter(
    "memora_security_events_total",
    description="Security events (auth failures, rate limits, denials, breaker trips).",
)

_PROHIBITED_ATTR_KEYS: frozenset[str] = frozenset(
    {
        "user_id",
        "owner_user_id",
        "oidc_subject",
        "subject",
        "email",
        "authorization",
        "token",
        "access_token",
        "refresh_token",
        "push_token",
        "signed_url",
        "presigned_url",
        "manual_text",
        "note_text",
        "source_text",
        "source_excerpt",
        "answer_text",
        "submitted_answer",
        "prompt",
        "raw_response",
        "password",
        "secret",
        "api_key",
    }
)

_SAFE_VALUE_RE = re.compile(r"[^A-Za-z0-9_.:/\-]")


def sanitize_label_value(value: Any, *, default: str = "unknown", max_len: int = 80) -> str:
    """Normalize a low-cardinality telemetry label value safely."""
    if value is None:
        return default
    raw = str(value).strip()
    if not raw:
        return default
    cleaned = _SAFE_VALUE_RE.sub("_", raw)[:max_len]
    return cleaned or default


def sanitize_telemetry_attributes(
    attributes: Mapping[str, Any] | None,
) -> dict[str, str | int | float | bool]:
    """Filter out direct identifiers and prohibited content from span/metric attributes."""
    if not attributes:
        return {}
    safe: dict[str, str | int | float | bool] = {}
    for key, value in attributes.items():
        normalized_key = str(key).strip().lower()
        if not normalized_key or normalized_key in _PROHIBITED_ATTR_KEYS:
            continue
        if (
            any(
                bad in normalized_key
                for bad in (
                    "token",
                    "secret",
                    "password",
                    "answer",
                    "excerpt",
                    "manual_text",
                    "prompt",
                )
            )
            and normalized_key != "prompt_version"
        ):
            continue
        if isinstance(value, (bool, int, float)):
            safe[normalized_key] = value
        elif value is not None:
            safe[normalized_key] = sanitize_label_value(value, max_len=120)
    return safe


def normalize_route_class(request: Request) -> str:
    """Return the matched route template without raw resource identifiers."""
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    raw_path = request.url.path
    if isinstance(path, str) and path:
        if raw_path.startswith("/v1/") and not path.startswith("/v1/"):
            return "/v1" + path
        return path
    if raw_path in {"/health/live", "/health/ready"}:
        return raw_path
    if raw_path.startswith("/v1"):
        return "/v1/unmatched"
    return "/other"


_INCIDENT_TIMESTAMP = "memora_last_incident_timestamp_seconds"
_INCIDENT_TYPES = ("dead_lettered_job", "circuit_breaker_open", "ai_budget_exhausted")


class TelemetryRegistry:
    """Thread-safe in-process metrics store supporting Prometheus text export."""

    _LATENCY_BUCKETS_MS: tuple[float, ...] = (
        10.0,
        25.0,
        50.0,
        100.0,
        250.0,
        500.0,
        1000.0,
        2500.0,
        5000.0,
    )

    def bounds(self, name: str) -> tuple[float, ...]:
        if name == "memora_worker_job_queue_age_ms":
            return (1000.0, 5000.0, 30000.0, 60000.0, 120000.0, 180000.0, 300000.0, 900000.0)
        if name == "memora_worker_job_attempts":
            return (1.0, 2.0, 3.0, 5.0, 10.0)
        return self._LATENCY_BUCKETS_MS

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = (
            self._idle_incident_gauges()
        )
        self._histograms: dict[tuple[str, tuple[tuple[str, str], ...]], dict[str, Any]] = {}

    @staticmethod
    def _idle_incident_gauges() -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
        return {(_INCIDENT_TIMESTAMP, (("incident", kind),)): 0.0 for kind in _INCIDENT_TYPES}

    def record_incident(self, kind: str) -> None:
        """Publish a bounded wall-clock timestamp even before the first scrape."""
        if kind not in _INCIDENT_TYPES:
            raise ValueError("Unknown alert incident type")
        with self._lock:
            self._gauges[(_INCIDENT_TIMESTAMP, (("incident", kind),))] = time.time()

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._gauges.update(self._idle_incident_gauges())
            self._histograms.clear()

    def inc_counter(self, name: str, labels: Mapping[str, str], amount: float = 1.0) -> None:
        key = (name, tuple(sorted((str(k), str(v)) for k, v in labels.items())))
        with self._lock:
            self._counters[key] += amount

    def set_gauge(self, name: str, labels: Mapping[str, str], value: float) -> None:
        key = (name, tuple(sorted((str(k), str(v)) for k, v in labels.items())))
        with self._lock:
            self._gauges[key] = value

    def observe_histogram(self, name: str, labels: Mapping[str, str], value: float) -> None:
        key = (name, tuple(sorted((str(k), str(v)) for k, v in labels.items())))
        with self._lock:
            bucket_data = self._histograms.get(key)
            if bucket_data is None:
                bucket_data = {
                    "buckets": {b: 0 for b in self.bounds(name)},
                    "count": 0,
                    "sum": 0.0,
                }
                self._histograms[key] = bucket_data
            bucket_data["count"] += 1
            bucket_data["sum"] += max(0.0, float(value))
            for bound in self.bounds(name):
                if value <= bound:
                    bucket_data["buckets"][bound] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "counters": {
                    f"{name}|{dict(labels)}": value
                    for (name, labels), value in self._counters.items()
                },
                "gauges": {
                    f"{name}|{dict(labels)}": value
                    for (name, labels), value in self._gauges.items()
                },
                "histograms": {
                    f"{name}|{dict(labels)}": {
                        "count": data["count"],
                        "sum": data["sum"],
                        "buckets": dict(data["buckets"]),
                    }
                    for (name, labels), data in self._histograms.items()
                },
            }

    def counter_value(self, name: str, **labels: str) -> float:
        key = (name, tuple(sorted((str(k), str(v)) for k, v in labels.items())))
        with self._lock:
            return self._counters.get(key, 0.0)

    def render_prometheus_text(self) -> str:
        """Render all recorded metrics in Prometheus text exposition format."""
        lines: list[str] = []
        with self._lock:
            seen_types: set[str] = set()
            for (name, labels), value in sorted(self._counters.items()):
                if name not in seen_types:
                    lines.append(f"# TYPE {name} counter")
                    seen_types.add(name)
                label_str = _format_prom_labels(labels)
                lines.append(f"{name}{label_str} {value}")
            for (name, labels), value in sorted(self._gauges.items()):
                if name not in seen_types:
                    lines.append(f"# TYPE {name} gauge")
                    seen_types.add(name)
                label_str = _format_prom_labels(labels)
                lines.append(f"{name}{label_str} {value}")
            for (name, labels), data in sorted(self._histograms.items()):
                if name not in seen_types:
                    lines.append(f"# TYPE {name} histogram")
                    seen_types.add(name)
                base_labels = dict(labels)
                for bound in self.bounds(name):
                    bucket_labels = tuple(sorted({**base_labels, "le": str(bound)}.items()))
                    count_val = data["buckets"][bound]
                    lines.append(f"{name}_bucket{_format_prom_labels(bucket_labels)} {count_val}")
                inf_labels = tuple(sorted({**base_labels, "le": "+Inf"}.items()))
                lines.append(f"{name}_bucket{_format_prom_labels(inf_labels)} {data['count']}")
                lines.append(f"{name}_sum{_format_prom_labels(labels)} {data['sum']:.3f}")
                lines.append(f"{name}_count{_format_prom_labels(labels)} {data['count']}")
        return "\n".join(lines) + ("\n" if lines else "")


def _format_prom_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    encoded = ",".join(f'{k}="{v.replace(chr(34), "")}"' for k, v in labels)
    return f"{{{encoded}}}"


REGISTRY = TelemetryRegistry()


@contextmanager
def telemetry_span(name: str, **attributes: Any) -> Iterator[Any]:
    """Start an OpenTelemetry span with strictly sanitized safe attributes."""
    safe_attrs = sanitize_telemetry_attributes(attributes)
    from memora.core.export import publish_span

    start = time.time_ns()
    failed = True
    try:
        with _TRACER.start_as_current_span(
            name, attributes=safe_attrs, record_exception=False, set_status_on_exception=False
        ) as span:
            yield span
            failed = False
    finally:
        publish_span(name, start, time.time_ns(), failed, safe_attrs)


def safe_app_version(value: str | None) -> str:
    return (
        value
        if value and re.fullmatch(r"[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,3}", value)
        else "unspecified"
    )


def record_api_request(
    *,
    route_class: str,
    method: str,
    status_code: int,
    latency_ms: float,
    app_version: str | None = None,
    platform: str | None = None,
) -> None:
    """Record API signal dimensions required by TRD §17.1."""
    labels = {
        "route_class": sanitize_label_value(route_class),
        "method": sanitize_label_value(method.upper()),
        "status": str(status_code),
        "status_class": f"{status_code // 100}xx",
        "app_version": safe_app_version(app_version),
        "platform": platform if platform in {"android", "ios", "web"} else "unspecified",
    }
    REGISTRY.inc_counter("memora_api_requests_total", labels)
    REGISTRY.observe_histogram(
        "memora_api_request_duration_ms",
        {"route_class": labels["route_class"], "method": labels["method"]},
        latency_ms,
    )
    _OTEL_API_REQUESTS.add(1, labels)
    _OTEL_API_LATENCY.record(
        latency_ms, {"route_class": labels["route_class"], "method": labels["method"]}
    )


def record_job_event(
    *,
    job_type: str,
    state: str,
    attempt: int = 1,
    queue_age_seconds: float | None = None,
    terminal_reason: str | None = None,
) -> None:
    """Record durable worker signal dimensions required by TRD §17.1."""
    labels = {
        "job_type": sanitize_label_value(job_type),
        "state": sanitize_label_value(state),
        "terminal_reason": sanitize_label_value(terminal_reason, default="none"),
    }
    REGISTRY.inc_counter("memora_worker_jobs_total", labels)
    if state == "dead_lettered":
        REGISTRY.record_incident("dead_lettered_job")
    REGISTRY.observe_histogram(
        "memora_worker_job_attempts",
        {"job_type": labels["job_type"]},
        float(max(1, attempt)),
    )
    if queue_age_seconds is not None:
        REGISTRY.observe_histogram(
            "memora_worker_job_queue_age_ms",
            {"job_type": labels["job_type"]},
            max(0.0, queue_age_seconds) * 1000.0,
        )
    _OTEL_JOBS.add(1, {**labels, "attempt": attempt})


def record_db_event(
    *,
    operation: str,
    query_class: str,
    latency_ms: float,
    outcome: str = "ok",
    pool_checked_out: int | None = None,
) -> None:
    """Record database signal dimensions required by TRD §17.1."""
    labels = {
        "operation": sanitize_label_value(operation),
        "query_class": sanitize_label_value(query_class),
        "outcome": sanitize_label_value(outcome),
    }
    REGISTRY.inc_counter("memora_db_operations_total", labels)
    REGISTRY.observe_histogram(
        "memora_db_operation_duration_ms",
        {"operation": labels["operation"], "query_class": labels["query_class"]},
        latency_ms,
    )
    if pool_checked_out is not None:
        REGISTRY.set_gauge("memora_db_pool_checked_out", {}, float(pool_checked_out))
    _OTEL_DB_QUERIES.add(1, labels)


def record_ai_event(
    *,
    task: str,
    model: str,
    prompt_version: str,
    provider: str | None = None,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    validation_outcome: str = "ok",
    latency_ms: float = 0.0,
) -> None:
    """Record AI signal dimensions required by TRD §17.1 without prompt or user text."""
    labels = {
        "task": sanitize_label_value(task),
        "model": sanitize_label_value(model, max_len=64),
        "prompt_version": sanitize_label_value(prompt_version, max_len=32),
        "validation_outcome": sanitize_label_value(validation_outcome),
    }
    if provider is not None:
        labels["provider"] = sanitize_label_value(provider)
    REGISTRY.inc_counter("memora_ai_operations_total", labels)
    if tokens_in is not None and tokens_in > 0:
        REGISTRY.inc_counter(
            "memora_ai_tokens_total", {**labels, "direction": "in"}, float(tokens_in)
        )
    if tokens_out is not None and tokens_out > 0:
        REGISTRY.inc_counter(
            "memora_ai_tokens_total", {**labels, "direction": "out"}, float(tokens_out)
        )
    REGISTRY.observe_histogram(
        "memora_ai_operation_duration_ms",
        {"task": labels["task"], "model": labels["model"]},
        latency_ms,
    )
    _OTEL_AI_CALLS.add(1, labels)


def record_learning_event(
    *,
    mission_type: str,
    source_class: str,
    outcome_band: str,
) -> None:
    """Record anonymized learning outcome band per TRD §17.1–17.2."""
    labels = {
        "mission_type": sanitize_label_value(mission_type),
        "source_class": sanitize_label_value(source_class),
        "outcome_band": sanitize_label_value(outcome_band),
    }
    REGISTRY.inc_counter("memora_learning_outcomes_total", labels)
    _OTEL_LEARNING_EVENTS.add(1, labels)


def record_security_event(
    *,
    event_type: str,
    outcome: str,
    route_class: str | None = None,
    limit_category: str | None = None,
) -> None:
    """Record security signal dimensions required by TRD §17.1."""
    labels = {
        "event_type": sanitize_label_value(event_type),
        "outcome": sanitize_label_value(outcome),
        "route_class": sanitize_label_value(route_class, default="none"),
        "limit_category": sanitize_label_value(limit_category, default="none"),
    }
    REGISTRY.inc_counter("memora_security_events_total", labels)
    if event_type in {"circuit_breaker_open", "ai_budget_exhausted"}:
        REGISTRY.record_incident(event_type)
    _OTEL_SECURITY_EVENTS.add(1, labels)


def classify_sql_statement(statement: str) -> tuple[str, str]:
    """Return a low-cardinality (operation, query_class) pair without bind values."""
    normalized = statement.lstrip().upper()
    if normalized.startswith("SELECT"):
        op = "select"
    elif normalized.startswith("INSERT"):
        op = "insert"
    elif normalized.startswith("UPDATE"):
        op = "update"
    elif normalized.startswith("DELETE"):
        op = "delete"
    elif normalized.startswith("SET"):
        op = "session_scope"
    else:
        op = "other"

    lowered = statement.lower()
    for table_class in (
        "background_jobs",
        "outbox_events",
        "audit_events",
        "privacy_requests",
        "deletion_proofs",
        "learning_updates",
        "source_uploads",
        "missions",
        "attempts",
        "learner_concept_states",
        "memory_decisions",
        "xp_ledger",
        "users",
    ):
        if table_class in lowered:
            return op, table_class
    return op, "general"


_INSTRUMENTED_ENGINES: set[int] = set()


def instrument_database_engine(engine: Engine) -> None:
    """Attach safe SQL timing and error listeners to a SQLAlchemy engine once."""
    engine_id = id(engine)
    if engine_id in _INSTRUMENTED_ENGINES:
        return
    _INSTRUMENTED_ENGINES.add(engine_id)

    @event.listens_for(engine, "before_cursor_execute")
    def _before_execute(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        del conn, cursor, statement, parameters, executemany
        if context is not None:
            context._memora_query_start = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def _after_execute(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        del conn, cursor, parameters, executemany
        start = getattr(context, "_memora_query_start", None)
        latency_ms = ((time.perf_counter() - start) * 1000.0) if start is not None else 0.0
        op, query_class = classify_sql_statement(statement)
        checked_out = getattr(engine.pool, "checkedout", lambda: None)()
        record_db_event(
            operation=op,
            query_class=query_class,
            latency_ms=latency_ms,
            outcome="ok",
            pool_checked_out=checked_out if isinstance(checked_out, int) else None,
        )

    @event.listens_for(engine, "handle_error")
    def _handle_error(exception_context: Any) -> None:
        statement = getattr(exception_context, "statement", "") or ""
        op, query_class = classify_sql_statement(statement)
        record_db_event(
            operation=op,
            query_class=query_class,
            latency_ms=0.0,
            outcome="error",
        )
