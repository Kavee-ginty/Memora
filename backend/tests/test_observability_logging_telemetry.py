"""Tests for T23 structured safe logging, prohibited-data redaction, and telemetry."""

from __future__ import annotations

import io
import json
import logging
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from memora.api.errors import ApiError, install_error_handlers
from memora.core.logging import (
    REDACTED,
    RedactingFilter,
    RedactingJsonFormatter,
    configure_logging,
    log_context,
    redact_text,
    redact_value,
)
from memora.core.telemetry import (
    REGISTRY,
    classify_sql_statement,
    record_ai_event,
    record_api_request,
    record_db_event,
    record_job_event,
    record_learning_event,
    record_security_event,
    sanitize_telemetry_attributes,
    telemetry_span,
)
from memora.main import create_app


def _make_captured_logger(name: str) -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(RedactingJsonFormatter())
    handler.addFilter(RedactingFilter())
    target = logging.getLogger(name)
    target.handlers = [handler]
    target.setLevel(logging.INFO)
    target.propagate = False
    return target, stream


def test_redact_text_scrubs_tokens_urls_and_db_passwords() -> None:
    jwt = ".".join(
        [
            "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9",
            "eyJzdWIiOiIxMjM0NTY3ODkwIn0",
            "sigValue12345",
        ]
    )
    signed_url = "https://s3.example.com/bucket/uploads/file.pdf?X-Amz-Signature=deadbeef&X-Amz-Credential=abc"
    synthetic_api_key = "sk-or-v1-" + "secretkey1234567890"
    raw = (
        f"Authorization: Bearer {jwt} api_key={synthetic_api_key} "
        f"url={signed_url} mem=memory://uploads/abc/file.pdf "
        "db=postgresql+psycopg://memora:SuperSecretPW@postgres:5432/memora"
    )
    scrubbed = redact_text(raw)
    assert jwt not in scrubbed
    assert synthetic_api_key not in scrubbed
    assert "deadbeef" not in scrubbed
    assert "memory://uploads/abc/file.pdf" not in scrubbed
    assert "SuperSecretPW" not in scrubbed
    assert REDACTED in scrubbed


def test_redact_value_scrubs_sensitive_keys_recursively() -> None:
    payload = {
        "correlation_id": "11111111-1111-1111-1111-111111111111",
        "manual_text": "Newton second law F = ma private student notes",
        "submitted_answer": "9.81 m/s^2",
        "push_token": "fcm-device-secret-token",
        "signed_url": "https://storage.example/upload?token=xyz",
        "nested": {
            "prompt": "System prompt secret",
            "raw_response": '{"choices": []}',
            "error_code": "validation_failed",
        },
    }
    sanitized = redact_value(None, payload)
    assert sanitized["correlation_id"] == "11111111-1111-1111-1111-111111111111"
    assert sanitized["manual_text"] == REDACTED
    assert sanitized["submitted_answer"] == REDACTED
    assert sanitized["push_token"] == REDACTED
    assert sanitized["signed_url"] == REDACTED
    assert sanitized["nested"]["prompt"] == REDACTED
    assert sanitized["nested"]["raw_response"] == REDACTED
    assert sanitized["nested"]["error_code"] == "validation_failed"


def test_structured_json_logger_propagates_context_and_redacts_exceptions() -> None:
    target, stream = _make_captured_logger("memora.test.redaction")
    cid = str(uuid4())
    rid = str(uuid4())
    jid = str(uuid4())

    with log_context(correlation_id=cid, request_id=rid, job_id=jid, job_type="privacy.export"):
        synthetic_bearer = ".".join(
            [
                "eyJhbGciOiJIUzI1NiJ9",
                "eyJzdWIiOiJ1MSJ9",
                "abc12345",
            ]
        )
        try:
            raise RuntimeError(
                "Failed calling https://s3.example.com/a?X-Amz-Signature=topsecret999 "
                f"with Bearer {synthetic_bearer}"
            )
        except RuntimeError:
            target.exception(
                "job error for %s",
                "Bearer mysecrettokenvalue",
                extra={"manual_text": "private student note text", "error_code": "storage_error"},
            )

    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["correlation_id"] == cid
    assert record["request_id"] == rid
    assert record["job_id"] == jid
    assert record["job_type"] == "privacy.export"
    assert record["error_code"] == "storage_error"
    assert record["manual_text"] == REDACTED
    assert "private student note text" not in lines[0]
    assert "topsecret999" not in lines[0]
    assert "mysecrettokenvalue" not in lines[0]
    assert "eyJhbGciOiJIUzI1NiJ9" not in lines[0]


def test_configure_logging_outputs_json_and_silences_raw_access_log() -> None:
    stream = io.StringIO()
    configure_logging("INFO", force=True, stream=stream)
    logging.getLogger("memora.test.configure").info("hello safe log")
    logging.getLogger("uvicorn.access").info("GET /v1/items?token=secret 200")
    output = stream.getvalue()
    assert "token=secret" not in output
    parsed = json.loads(output.strip().splitlines()[0])
    assert parsed["message"] == "hello safe log"


@pytest.mark.asyncio
async def test_validation_error_telemetry_does_not_log_submitted_values() -> None:
    test_app = FastAPI()
    install_error_handlers(test_app)

    class Body(BaseModel):
        answer_text: str
        count: int

    @test_app.post("/v1/sample")
    def _sample(body: Body) -> dict[str, str]:
        return {"answer": body.answer_text}

    @test_app.get("/v1/fail")
    def _fail() -> None:
        raise ApiError(403, "consent_required", "Consent required.", "accept_consent")

    stream = io.StringIO()
    configure_logging("INFO", force=True, stream=stream)
    REGISTRY.reset()

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        secret_note = "PRIVATE_STUDENT_ANSWER_DO_NOT_LOG_98765"
        res = await client.post("/v1/sample", json={"answer_text": secret_note, "count": "bad-int"})
        assert res.status_code == 422
        res2 = await client.get("/v1/fail")
        assert res2.status_code == 403

    logs = stream.getvalue()
    assert secret_note not in logs
    assert "bad-int" not in logs
    assert "request validation failed" in logs
    assert (
        REGISTRY.counter_value(
            "memora_security_events_total",
            event_type="consent_required",
            outcome="denied",
            route_class="/v1/fail",
            limit_category="none",
        )
        == 1.0
    )


@pytest.mark.asyncio
async def test_main_app_middleware_emits_api_telemetry_and_correlation_headers() -> None:
    REGISTRY.reset()
    app = create_app()
    cid = str(uuid4())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/health/live",
            headers={
                "X-Correlation-ID": cid,
                "X-Client-Version": "1.2.3",
                "X-Platform": "android",
            },
        )
    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == cid
    assert response.headers["X-Request-ID"]
    assert (
        REGISTRY.counter_value(
            "memora_api_requests_total",
            route_class="/health/live",
            method="GET",
            status="200",
            status_class="2xx",
            app_version="1.2.3",
            platform="android",
        )
        == 1.0
    )


def test_telemetry_signals_cover_all_six_domains_and_strip_prohibited_attributes() -> None:
    REGISTRY.reset()
    record_api_request(
        route_class="/v1/missions/today",
        method="GET",
        status_code=200,
        latency_ms=18.5,
        app_version="1.0.0",
        platform="ios",
    )
    record_job_event(
        job_type="memory.process_event",
        state="succeeded",
        attempt=1,
        queue_age_seconds=0.4,
        terminal_reason="none",
    )
    record_db_event(
        operation="select",
        query_class="missions",
        latency_ms=4.2,
        outcome="ok",
        pool_checked_out=2,
    )
    record_ai_event(
        task="extraction",
        model="google/gemini-2.5-flash",
        prompt_version="extract-v1",
        tokens_in=120,
        tokens_out=45,
        validation_outcome="ok",
        latency_ms=310.0,
    )
    record_learning_event(
        mission_type="protect",
        source_class="verified",
        outcome_band="recalled",
    )
    record_security_event(
        event_type="rate_limited",
        outcome="throttled",
        route_class="/v1/privacy/exports",
        limit_category="privacy_export",
    )

    prom = REGISTRY.render_prometheus_text()
    assert "memora_api_requests_total" in prom
    assert "memora_worker_jobs_total" in prom
    assert "memora_db_operations_total" in prom
    assert "memora_ai_operations_total" in prom
    assert "memora_ai_tokens_total" in prom
    assert "memora_learning_outcomes_total" in prom
    assert "memora_security_events_total" in prom
    assert "memora_db_pool_checked_out" in prom

    sanitized = sanitize_telemetry_attributes(
        {
            "user_id": "11111111-1111-1111-1111-111111111111",
            "manual_text": "secret student note",
            "answer_text": "secret answer",
            "prompt": "raw prompt",
            "prompt_version": "v1",
            "route_class": "/v1/missions/today",
            "token": "Bearer secret",
        }
    )
    assert sanitized == {"prompt_version": "v1", "route_class": "/v1/missions/today"}

    with telemetry_span("test.span", user_id="secret-uid", route_class="/v1/home"):
        pass

    assert classify_sql_statement("SELECT * FROM background_jobs WHERE id = :id") == (
        "select",
        "background_jobs",
    )


def test_worker_histogram_observes_both_sides_of_alert_threshold():
    from memora.core.telemetry import TelemetryRegistry

    registry = TelemetryRegistry()
    for age in (90000, 160000):
        registry.observe_histogram("memora_worker_job_queue_age_ms", {}, age)
    output = registry.render_prometheus_text()
    assert 'le="120000.0"} 1' in output
    assert 'le="180000.0"} 2' in output


def test_job_correlation_keeps_request_uuid_across_retries():
    from uuid import UUID, uuid4

    from memora.core.logging import correlation_id, log_context

    original = str(uuid4())
    with log_context(correlation_id=original):
        job = {"correlation_id": correlation_id()}
    for _ in range(2):
        with log_context(correlation_id=correlation_id(job)):
            assert correlation_id() == original
    assert UUID(correlation_id({"correlation_id": "not-a-uuid"}))
