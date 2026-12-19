"""Exercise the reviewed v1 contract through the real ASGI authentication boundary."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from memora.api.v1.schemas.errors import ErrorEnvelope
from memora.main import create_app

SCHEMA = Path(__file__).resolve().parents[2] / "contracts/openapi/memora-v1.json"
PATHS = json.loads(SCHEMA.read_text(encoding="utf-8"))["paths"]


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as transport:
        yield transport


def test_served_openapi_matches_reviewed_contract(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json() == json.loads(SCHEMA.read_text(encoding="utf-8"))


# Select by path, not by security metadata. Dropping a bearer declaration must
# fail this test instead of silently removing that route from the matrix.
@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param(method, path, id=operation["operationId"])
        for path, methods in PATHS.items()
        if path.startswith("/v1/")
        for method, operation in methods.items()
        if method in {"get", "post", "patch", "put", "delete"}
    ],
)
def test_private_operation_requires_session(client: TestClient, method: str, path: str) -> None:
    operation = PATHS[path][method]
    assert {"bearerAuth": []} in operation["security"]
    contract = operation["responses"]["401"]
    assert contract["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorEnvelope"
    }
    correlation = str(uuid4())
    url = re.sub(r"{[^}]+}", lambda _: str(uuid4()), path)
    # Authentication must precede disclosure of validation details.
    response = client.request(
        method,
        url,
        headers={
            "X-Correlation-ID": correlation,
            "X-Client-Version": "1.0.0",
            "X-Platform": "android",
            "Idempotency-Key": str(uuid4()),
        },
        json={} if "requestBody" in operation else None,
        follow_redirects=False,
    )
    assert response.status_code == 401
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-correlation-id"] == correlation
    assert response.headers["content-type"].split(";")[0] == "application/json"
    payload = response.json()
    envelope = ErrorEnvelope.model_validate(payload, strict=True)
    assert envelope.model_dump(mode="json") == payload
    error = envelope.error
    assert error.request_id == response.headers["x-request-id"]
    assert error.code == "token_missing"
    assert error.action == "reauthenticate"
    assert not error.retryable
    assert error.retry_after_seconds is None
    assert error.field_errors == []
