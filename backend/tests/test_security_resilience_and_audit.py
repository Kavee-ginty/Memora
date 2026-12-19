"""Tests for T23 circuit breakers, outage degradation, secret config, and audit safety."""

from __future__ import annotations

import json
import os
import urllib.error
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from memora.api.errors import ApiError
from memora.core.audit import record_audit_event, sanitize_audit_metadata
from memora.core.config import Settings
from memora.core.logging import REDACTED
from memora.core.resilience import (
    AI_TOKEN_BUDGET,
    CIRCUIT_BREAKERS,
    CircuitBreaker,
    CircuitOpenError,
    DailyTokenBudget,
)
from memora.main import create_app
from memora.modules.identity.service import SupabaseAuthClient
from memora.modules.ingestion.extraction import (
    DeterministicExtractionProvider,
    ExtractionUnavailable,
    OpenRouterExtractionProvider,
    build_extraction_provider,
)
from memora.modules.ingestion.storage import S3ObjectStorage, StorageUnavailable
from memora.modules.notifications.constants import CATEGORY_MISSION_READY
from memora.modules.notifications.payload import build_payload
from memora.modules.notifications.providers import (
    PROVIDER_OUTCOME_RETRYABLE,
    DisabledNotificationProvider,
    FcmNotificationProvider,
    FcmTransportError,
    build_provider,
)
from memora.modules.privacy.provider import AuthProviderError, SupabaseAuthProvider

MANAGED_DATABASE_URL = "postgresql+psycopg://memora:managed-secret@db.staging.example:5432/memora"
DEPLOYED_IDENTITY_SETTINGS = {
    "supabase_url": "https://example.supabase.co",
    "supabase_publishable_key": "synthetic-publishable-key",
    "supabase_service_role_key": "synthetic-service-role-key",
    "device_encryption_key": "YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE=",
    "device_fingerprint_key": "YmJiYmJiYmJiYmJiYmJiYmJiYmJiYmJiYmJiYmJiYmI=",
    "consent_terms_version": "test-v1",
    "consent_privacy_version": "test-v1",
    "consent_material_processing_version": "test-v1",
    "consent_model_processing_version": "test-v1",
    "consent_notifications_version": "test-v1",
    "object_storage_provider": "s3",
    "object_storage_endpoint": "https://storage.example.com",
    "object_storage_bucket": "memora-private",
    "object_storage_access_key": "synthetic-storage-access-key",
    "object_storage_secret_key": "synthetic-storage-secret-key",
}


@pytest.fixture(autouse=True)
def reset_breakers_and_budget() -> None:
    CIRCUIT_BREAKERS.reset_all()
    AI_TOKEN_BUDGET.reset()


def test_circuit_breaker_state_machine_recovers_after_cooldown() -> None:
    now = [100.0]
    breaker = CircuitBreaker(
        "test_svc",
        failure_threshold=2,
        recovery_timeout_seconds=10.0,
        clock=lambda: now[0],
    )
    assert breaker.state == "closed"

    breaker.record_failure()
    assert breaker.state == "closed"
    breaker.record_failure()
    assert breaker.state == "open"

    with pytest.raises(CircuitOpenError):
        breaker.before_call()

    now[0] = 111.0
    assert breaker.state == "half_open"
    breaker.before_call()
    breaker.record_success()
    assert breaker.state == "closed"


def test_openrouter_outage_trips_circuit_and_enforces_token_budget() -> None:
    calls = 0

    def failing_post(url: str, payload: dict, api_key: str, timeout: int) -> dict:
        nonlocal calls
        del url, payload, api_key, timeout
        calls += 1
        raise TimeoutError("upstream timeout")

    provider = OpenRouterExtractionProvider(
        api_key="sk-or-test-key",
        model="google/gemini-2.5-flash",
        post_json=failing_post,
    )
    for _ in range(5):
        with pytest.raises(ExtractionUnavailable):
            provider.extract(
                manual_text="F = ma",
                file_bytes=None,
                media_type=None,
                declared_name=None,
                aliases=[],
            )
    assert calls == 5
    assert CIRCUIT_BREAKERS.get("openrouter").state == "open"

    # Subsequent calls fail fast without hitting upstream transport.
    with pytest.raises(ExtractionUnavailable, match="temporarily paused"):
        provider.extract(
            manual_text="F = ma",
            file_bytes=None,
            media_type=None,
            declared_name=None,
            aliases=[],
        )
    assert calls == 5

    # Kill-switch forces safe deterministic fallback.
    disabled = Settings(
        _env_file=None,
        environment="local",
        extraction_provider="openrouter",
        openrouter_api_key="sk-or-test-key",
        openrouter_model="google/gemini-2.5-flash",
        ai_extraction_enabled=False,
    )
    assert isinstance(build_extraction_provider(disabled), DeterministicExtractionProvider)

    # Daily budget exhaustion stops runaway model spend.
    budget = DailyTokenBudget(max_daily_tokens=2000)
    assert budget.check_and_reserve(1500) is True
    assert budget.check_and_reserve(1500) is False


def test_fcm_outage_and_kill_switch_degrade_safely() -> None:
    class BrokenTransport:
        calls = 0

        def post(self, url, *, headers, body, timeout):  # noqa: ANN001, ANN201
            del url, headers, body, timeout
            self.calls += 1
            raise FcmTransportError("network unreachable")

    transport = BrokenTransport()
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    sa_json = json.dumps(
        {
            "project_id": "memora-test",
            "client_email": "memora-test@example.iam.gserviceaccount.com",
            "private_key": pem,
        }
    )
    provider = FcmNotificationProvider(
        service_account_json=sa_json,
        transport=transport,
    )
    provider._cached_token = "fake-oauth-token"
    provider._token_expires_at = float("inf")

    payload = build_payload(
        category=CATEGORY_MISSION_READY,
        resource_id=str(uuid4()),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        notification_id=str(uuid4()),
    )
    for _ in range(5):
        res = provider.send(payload, "device-token-1")
        assert res.outcome == PROVIDER_OUTCOME_RETRYABLE
    assert transport.calls == 5
    assert CIRCUIT_BREAKERS.get("fcm").state == "open"

    # Sixth call short-circuits cleanly.
    res_open = provider.send(payload, "device-token-1")
    assert res_open.outcome == PROVIDER_OUTCOME_RETRYABLE
    assert transport.calls == 5

    # Disabled pushes must never consume a successful reminder allowance.
    disabled = Settings(
        _env_file=None,
        environment="local",
        notification_provider="fcm",
        notifications_enabled=False,
    )
    off = build_provider(disabled)
    assert isinstance(off, DisabledNotificationProvider)
    result = off.send(payload, "synthetic")
    assert result.outcome == "permanent_failure"
    assert result.reason_code == "provider_disabled"
    assert transport.calls == 5


def test_s3_and_supabase_breakers_fail_closed_when_open(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_urlopen(req, timeout=10):  # noqa: ANN001, ANN201
        del req, timeout
        raise urllib.error.URLError("down")

    monkeypatch.setattr("urllib.request.urlopen", fail_urlopen)

    storage = S3ObjectStorage(
        endpoint="https://storage.example.com",
        region="us-east-1",
        bucket="memora-test",
        access_key="ak",
        secret_key="sk",
    )
    for _ in range(5):
        with pytest.raises(StorageUnavailable):
            storage.head_object("uploads/test.pdf")
    assert CIRCUIT_BREAKERS.get("object_storage").state == "open"
    with pytest.raises(StorageUnavailable, match="temporarily paused"):
        storage.delete_object("uploads/test.pdf")

    client = SupabaseAuthClient("https://example.supabase.co", "pk")
    for _ in range(5):
        with pytest.raises(ApiError) as err:
            client.revoke("access-token", "current")
        assert err.value.status_code == 503
    assert CIRCUIT_BREAKERS.get("supabase_auth").state == "open"

    admin = SupabaseAuthProvider(
        Settings(
            _env_file=None,
            environment="local",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role-secret",
        )
    )
    with pytest.raises(AuthProviderError, match="circuit open"):
        admin.delete_user(uuid4(), "sub-1")


@pytest.mark.asyncio
async def test_core_health_continues_while_external_provider_breakers_are_open() -> None:
    CIRCUIT_BREAKERS.get("openrouter").before_call()
    for _ in range(5):
        CIRCUIT_BREAKERS.get("openrouter").record_failure()
    assert CIRCUIT_BREAKERS.get("openrouter").state == "open"

    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/health/live")
    assert res.status_code == 200


def test_config_hardening_rejects_invalid_keys_provider_gaps_and_unsafe_cors() -> None:
    with pytest.raises(ValidationError, match="decode to exactly 32 bytes"):
        Settings(
            _env_file=None,
            environment="staging",
            database_url=MANAGED_DATABASE_URL,
            **DEPLOYED_IDENTITY_SETTINGS,
            ingestion_encryption_key="c2hvcnQ=",
        )

    with pytest.raises(ValidationError, match="MEMORA_OPENROUTER_API_KEY"):
        Settings(
            _env_file=None,
            environment="production",
            database_url=MANAGED_DATABASE_URL,
            **DEPLOYED_IDENTITY_SETTINGS,
            extraction_provider="openrouter",
        )

    with pytest.raises(ValidationError, match="MEMORA_FCM_PROJECT_ID"):
        Settings(
            _env_file=None,
            environment="staging",
            database_url=MANAGED_DATABASE_URL,
            **DEPLOYED_IDENTITY_SETTINGS,
            notification_provider="fcm",
        )

    with pytest.raises(ValidationError, match="Wildcard CORS"):
        Settings(
            _env_file=None,
            environment="production",
            database_url=MANAGED_DATABASE_URL,
            **DEPLOYED_IDENTITY_SETTINGS,
            cors_allowed_origins=["*"],
        )

    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(
            _env_file=None,
            environment="staging",
            database_url=MANAGED_DATABASE_URL,
            **DEPLOYED_IDENTITY_SETTINGS,
            cors_allowed_origins=["http://app.example.com"],
        )

    safe_settings = Settings(
        _env_file=None,
        environment="production",
        database_url=MANAGED_DATABASE_URL,
        **DEPLOYED_IDENTITY_SETTINGS,
        ingestion_encryption_key="YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE=",
        openrouter_api_key="sk-or-super-secret-token-value",
        cors_allowed_origins=["https://app.memora.lk"],
    )
    rendered = repr(safe_settings)
    assert "sk-or-super-secret-token-value" not in rendered
    assert "managed-secret" not in rendered
    assert "synthetic-service-role-key" not in rendered


def test_nested_audit_content_is_never_stringified():
    nested = [{"answer_text": "SYNTHETIC_CANARY"}]
    result = sanitize_audit_metadata(
        {"items": nested, "accepted_scopes": nested, "policy_id": {"a": nested}}
    )
    assert "SYNTHETIC_CANARY" not in str(result)


def test_audit_metadata_sanitizer_blocks_prohibited_fields() -> None:
    cleaned = sanitize_audit_metadata(
        {
            "manual_text": "Private notes on thermodynamics",
            "answer_text": "42 J",
            "token": "Bearer secret",
            "signed_url": "https://s3.example.com/file?X-Amz-Signature=abc",
            "description": "Student report free text",
            "prompt": "LLM prompt",
            "report_type": "incorrect_answer",
            "policy_version": "v1",
        }
    )
    assert cleaned["manual_text"] == REDACTED
    assert cleaned["answer_text"] == REDACTED
    assert cleaned["token"] == REDACTED
    assert cleaned["signed_url"] == REDACTED
    assert cleaned["description"] == REDACTED
    assert cleaned["prompt"] == REDACTED
    assert cleaned["report_type"] == "incorrect_answer"
    assert cleaned["policy_version"] == "v1"


def test_audit_events_db_append_only_and_redacted_when_postgres_configured() -> None:
    database_url = os.getenv("MEMORA_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("MEMORA_TEST_DATABASE_URL is not configured")

    engine = create_engine(database_url)
    target_id = uuid4()
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE memora_api"))
        record_audit_event(
            connection,
            actor_type="user",
            actor_id=str(uuid4()),
            action="consent.accepted",
            resource_type="consent_record",
            resource_id=target_id,
            authorization_context={
                "role": "authenticated",
                "details": [{"answer": "MUST_BE_SCRUBBED"}],
            },
            outcome="succeeded",
            safe_metadata={
                "policy_id": "terms",
                "manual_text": "MUST_BE_SCRUBBED",
            },
        )

    # Least privilege: memora_api can append audit_events, not read or mutate them.
    with pytest.raises(ProgrammingError), engine.begin() as denied_conn:
        denied_conn.execute(text("SET LOCAL ROLE memora_api"))
        denied_conn.execute(
            text("SELECT action FROM audit_events WHERE resource_id = :rid"),
            {"rid": target_id},
        )

    with engine.connect() as owner_conn:
        row = (
            owner_conn.execute(
                text(
                    "SELECT action, safe_metadata, authorization_context "
                    "FROM audit_events WHERE resource_id = :rid"
                ),
                {"rid": target_id},
            )
            .mappings()
            .one()
        )
        assert "MUST_BE_SCRUBBED" not in str(row)
        assert row["action"] == "consent.accepted"
        assert row["safe_metadata"]["manual_text"] == REDACTED
        assert row["safe_metadata"]["policy_id"] == "terms"


def test_budget_reservations_are_atomic_and_reconciled():
    from concurrent.futures import ThreadPoolExecutor

    budget = DailyTokenBudget(max_daily_tokens=2000)
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(budget.check_and_reserve, [500] * 20)) == 4
    budget.record_actual(100, estimated_reserved=500)
    assert budget.check_and_reserve(400)
    assert not budget.check_and_reserve(1)
