"""T35 tests: private Nemotron embedding client and idempotent vector indexing."""

from __future__ import annotations

import math
from typing import Any
from uuid import UUID, uuid4

import pytest

from memora.modules.embeddings import (
    DEFAULT_MODEL_KEY,
    EMBEDDING_DIMENSIONS,
    MAX_PRIVATE_FRAGMENT_CHARS,
    EmbeddingAccessError,
    EmbeddingConfigError,
    EmbeddingTarget,
    EmbeddingValidationError,
    IndexItem,
    PrivateNemotronEmbeddingClient,
    index_items,
    validate_vector,
)


class _StubTransport:
    def __init__(self, status: int = 200, vector: list[float] | None = None) -> None:
        self.status = status
        self.vector = vector if vector is not None else [0.01] * EMBEDDING_DIMENSIONS
        self.calls: list[dict[str, Any]] = []

    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict[str, Any],
        timeout: float,
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append({"url": url, "headers": headers, "body": json_body, "timeout": timeout})
        return self.status, {"data": [{"embedding": self.vector}]}


class _InMemoryVectorStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[EmbeddingTarget, UUID, str], tuple[list[float], str]] = {}

    def get_content_hash(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
    ) -> str | None:
        row = self.rows.get((target, entity_id, model_key))
        return row[1] if row is not None else None

    def upsert_vector(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
        embedding: list[float],
        digest: str,
    ) -> None:
        self.rows[(target, entity_id, model_key)] = (embedding, digest)


def test_private_client_sends_zero_retention_headers_and_bounds_fragment() -> None:
    transport = _StubTransport()
    client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=transport,
    )
    long_text = "x" * (MAX_PRIVATE_FRAGMENT_CHARS + 500)
    vec = client.embed(long_text)

    assert len(vec) == EMBEDDING_DIMENSIONS
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["headers"]["Authorization"] == "Bearer synthetic-token"
    assert call["headers"]["X-No-Retention"] == "true"
    assert call["headers"]["X-Data-Retention"] == "none"
    assert call["body"]["retain"] is False
    assert call["body"]["dimensions"] == EMBEDDING_DIMENSIONS
    assert call["body"]["model"] == DEFAULT_MODEL_KEY
    assert len(call["body"]["input"]) == MAX_PRIVATE_FRAGMENT_CHARS


def test_rejects_public_endpoints_and_missing_credentials() -> None:
    transport = _StubTransport()

    with pytest.raises(EmbeddingConfigError):
        PrivateNemotronEmbeddingClient(
            endpoint_url="https://api.openai.com/v1/embeddings",
            api_token="synthetic-token",
            transport=transport,
        )
    with pytest.raises(EmbeddingConfigError):
        PrivateNemotronEmbeddingClient(
            endpoint_url="",
            api_token="synthetic-token",
            transport=transport,
        )
    with pytest.raises(EmbeddingConfigError):
        PrivateNemotronEmbeddingClient(
            endpoint_url="https://embed.internal.memora.local/v1/embeddings",
            api_token="",
            transport=transport,
        )


def test_denied_access_raises_permission_error() -> None:
    for code in (401, 403):
        transport = _StubTransport(status=code)
        client = PrivateNemotronEmbeddingClient(
            endpoint_url="https://embed.internal.memora.local/v1/embeddings",
            api_token="bad-token",
            transport=transport,
        )
        with pytest.raises(EmbeddingAccessError):
            client.embed("Newton's second law")


def test_enforces_2048_finite_dimensions() -> None:
    with pytest.raises(EmbeddingValidationError):
        validate_vector([0.1] * 1024)
    with pytest.raises(EmbeddingValidationError):
        bad = [0.1] * EMBEDDING_DIMENSIONS
        bad[5] = math.nan
        validate_vector(bad)
    with pytest.raises(EmbeddingValidationError):
        bad = [0.1] * EMBEDDING_DIMENSIONS
        bad[0] = math.inf
        validate_vector(bad)


def test_idempotent_indexing_skips_unchanged_and_excludes_stale() -> None:
    transport = _StubTransport()
    client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=transport,
    )
    store = _InMemoryVectorStore()

    c_id = uuid4()
    cl_id = uuid4()
    q_stale = uuid4()
    q_unapproved = uuid4()

    items = [
        IndexItem(EmbeddingTarget.CONCEPT, c_id, "Force equals mass times acceleration"),
        IndexItem(EmbeddingTarget.CLAIM, cl_id, "SI unit of force is the newton"),
        IndexItem(EmbeddingTarget.QUESTION, q_stale, "Old question version", is_stale=True),
        IndexItem(EmbeddingTarget.QUESTION, q_unapproved, "Draft question", is_approved=False),
    ]

    r1 = index_items(items, client=client, store=store)
    assert r1.indexed == 2
    assert r1.skipped_unchanged == 0
    assert r1.excluded_stale_or_unapproved == 2

    # Rerun unchanged: idempotently skipped, no extra embedding calls.
    r2 = index_items(items, client=client, store=store)
    assert r2.indexed == 0
    assert r2.skipped_unchanged == 2
    assert r2.excluded_stale_or_unapproved == 2
    assert len(transport.calls) == 2

    # Changed content triggers reindex for only the changed item.
    updated = [
        IndexItem(EmbeddingTarget.CONCEPT, c_id, "Net force equals rate of change of momentum"),
        IndexItem(EmbeddingTarget.CLAIM, cl_id, "SI unit of force is the newton"),
    ]
    r3 = index_items(updated, client=client, store=store)
    assert r3.indexed == 1
    assert r3.skipped_unchanged == 1
    assert len(transport.calls) == 3
