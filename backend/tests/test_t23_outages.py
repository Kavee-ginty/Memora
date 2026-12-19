"""Database outage regression through real ASGI exception handlers."""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError, TimeoutError

from memora.core.telemetry import REGISTRY
from memora.main import create_app


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [OperationalError("SELECT CANARY", {}, Exception("CANARY")), TimeoutError("CANARY")]
)
async def test_database_failure_is_safe_retryable_and_recovers(failure, caplog):
    app = create_app()
    available = False
    REGISTRY.reset()

    @app.get("/v1/test-db")
    def db_operation():
        if not available:
            raise failure
        return {"ok": True}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/v1/test-db")
        assert response.status_code == 503
        assert response.headers["Retry-After"] == "5"
        assert response.json()["error"]["retryable"]
        assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
        assert (
            REGISTRY.counter_value(
                "memora_db_operations_total",
                operation="api_query",
                query_class="unknown",
                outcome="error",
            )
            == 1
        )
        assert "CANARY" not in response.text + caplog.text + REGISTRY.render_prometheus_text()
        assert (await client.get("/health/live")).status_code == 200
        available = True
        assert (await client.get("/v1/test-db")).status_code == 200
