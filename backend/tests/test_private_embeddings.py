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
    EmbeddingModelMismatchError,
    EmbeddingTarget,
    EmbeddingValidationError,
    IndexItem,
    PrivateNemotronEmbeddingClient,
    index_items,
    validate_vector,
)


class _StubTransport:
    def __init__(
        self,
        status: int = 200,
        vector: list[float] | None = None,
        model: str | None = DEFAULT_MODEL_KEY,
    ) -> None:
        self.provider = "Azure"
        self.status = status
        self.vector = vector if vector is not None else [0.01] * EMBEDDING_DIMENSIONS
        self.model = model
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
        body: dict[str, Any] = {"data": [{"embedding": self.vector}]}
        if self.model is not None:
            body["model"] = self.model
        body["provider"] = self.provider
        return self.status, body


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

    def delete_vector(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
    ) -> bool:
        return self.rows.pop((target, entity_id, model_key), None) is not None


_APPROVED_HOSTS = frozenset({"embed.internal.memora.local"})


def test_private_client_sends_zero_retention_headers_and_bounds_fragment() -> None:
    transport = _StubTransport()
    client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=transport,
        allowed_hosts=_APPROVED_HOSTS,
    )
    long_text = "x" * (MAX_PRIVATE_FRAGMENT_CHARS + 500)
    vec = client.embed(long_text)

    assert len(vec) == EMBEDDING_DIMENSIONS
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["headers"]["Authorization"] == "Bearer synthetic-token"
    assert call["headers"]["X-No-Retention"] == "true"
    assert call["headers"]["X-Data-Retention"] == "none"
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
            allowed_hosts=_APPROVED_HOSTS,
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
        allowed_hosts=_APPROVED_HOSTS,
    )
    store = _InMemoryVectorStore()

    c_id = uuid4()
    cl_id = uuid4()
    q_stale = uuid4()
    q_unapproved = uuid4()

    items = [
        IndexItem(
            EmbeddingTarget.CONCEPT, c_id, "Force equals mass times acceleration", is_approved=True
        ),
        IndexItem(EmbeddingTarget.CLAIM, cl_id, "SI unit of force is the newton", is_approved=True),
        IndexItem(
            EmbeddingTarget.QUESTION,
            q_stale,
            "Old question version",
            is_approved=True,
            is_stale=True,
        ),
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
        IndexItem(
            EmbeddingTarget.CONCEPT,
            c_id,
            "Net force equals rate of change of momentum",
            is_approved=True,
        ),
        IndexItem(EmbeddingTarget.CLAIM, cl_id, "SI unit of force is the newton", is_approved=True),
    ]
    r3 = index_items(updated, client=client, store=store)
    assert r3.indexed == 1
    assert r3.skipped_unchanged == 1
    assert len(transport.calls) == 3


def test_enforces_https_allowlist_and_model_identity() -> None:
    transport = _StubTransport()

    # Plaintext HTTP is rejected (TLS required).
    with pytest.raises(EmbeddingConfigError):
        PrivateNemotronEmbeddingClient(
            endpoint_url="http://embed.internal.memora.local/v1/embeddings",
            api_token="synthetic-token",
            transport=transport,
        )

    # Host outside approved allowlist is rejected.
    with pytest.raises(EmbeddingConfigError):
        PrivateNemotronEmbeddingClient(
            endpoint_url="https://unapproved.example.com/v1/embeddings",
            api_token="synthetic-token",
            transport=transport,
            allowed_hosts=frozenset({"embed.internal.memora.local"}),
        )

    # Omitting allowed_hosts fails closed.
    with pytest.raises(EmbeddingConfigError):
        PrivateNemotronEmbeddingClient(
            endpoint_url="https://embed.internal.memora.local/v1/embeddings",
            api_token="synthetic-token",
            transport=transport,
        )

    # Missing model field in response fails closed.
    missing_model_client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=_StubTransport(model=None),
        allowed_hosts=_APPROVED_HOSTS,
    )
    with pytest.raises(EmbeddingModelMismatchError):
        missing_model_client.embed("Momentum conservation")

    # Mismatched returned model identity is rejected.
    mismatch_transport = _StubTransport(model="some-other-model")
    client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=mismatch_transport,
        allowed_hosts=_APPROVED_HOSTS,
    )
    with pytest.raises(EmbeddingModelMismatchError):
        client.embed("Momentum conservation")


def test_stale_transition_revokes_existing_vector_even_during_outage() -> None:
    ok_transport = _StubTransport()
    client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=ok_transport,
        allowed_hosts=_APPROVED_HOSTS,
    )
    store = _InMemoryVectorStore()
    new_a = uuid4()
    stale_b = uuid4()

    # Initially B is approved and indexed.
    r1 = index_items(
        [
            IndexItem(
                EmbeddingTarget.CONCEPT,
                stale_b,
                "Work done equals force times displacement",
                is_approved=True,
            )
        ],
        client=client,
        store=store,
    )
    assert r1.indexed == 1
    assert (
        store.get_content_hash(
            target=EmbeddingTarget.CONCEPT, entity_id=stale_b, model_key=DEFAULT_MODEL_KEY
        )
        is not None
    )

    # Mixed batch [new A, stale B] while provider is down (503):
    # B must still be revoked even though embedding A raises.
    outage_client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=_StubTransport(status=503),
        allowed_hosts=_APPROVED_HOSTS,
    )
    with pytest.raises(EmbeddingValidationError):
        index_items(
            [
                IndexItem(
                    EmbeddingTarget.CONCEPT,
                    new_a,
                    "Kinetic energy equals half m v squared",
                    is_approved=True,
                ),
                IndexItem(
                    EmbeddingTarget.CONCEPT,
                    stale_b,
                    "Work done equals force times displacement",
                    is_approved=True,
                    is_stale=True,
                ),
            ],
            client=outage_client,
            store=store,
        )
    assert (
        store.get_content_hash(
            target=EmbeddingTarget.CONCEPT, entity_id=stale_b, model_key=DEFAULT_MODEL_KEY
        )
        is None
    )


@pytest.mark.parametrize("stale_first", [False, True])
def test_conflicting_entries_for_same_id_stay_revoked_in_both_orders(stale_first: bool) -> None:
    transport = _StubTransport()
    client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=transport,
        allowed_hosts=_APPROVED_HOSTS,
    )
    store = _InMemoryVectorStore()
    c_id = uuid4()

    approved = IndexItem(
        EmbeddingTarget.CONCEPT, c_id, "Force equals mass times acceleration", is_approved=True
    )
    stale = IndexItem(
        EmbeddingTarget.CONCEPT,
        c_id,
        "Force equals mass times acceleration",
        is_approved=True,
        is_stale=True,
    )
    batch = [stale, approved] if stale_first else [approved, stale]

    report = index_items(batch, client=client, store=store)
    assert report.indexed == 0
    assert report.excluded_stale_or_unapproved == 2
    assert transport.calls == []
    assert (
        store.get_content_hash(
            target=EmbeddingTarget.CONCEPT, entity_id=c_id, model_key=DEFAULT_MODEL_KEY
        )
        is None
    )


def test_rejects_unapproved_routes_and_accepts_allowlisted_openrouter() -> None:
    transport = _StubTransport()

    # Unapproved public hosts are rejected even if placed in allowlist.
    for public_url in (
        "https://api.openai.com/v1/embeddings",
        "https://api.cohere.ai/v1/embeddings",
        "https://api-inference.huggingface.co/models/test",
    ):
        with pytest.raises(EmbeddingConfigError):
            PrivateNemotronEmbeddingClient(
                endpoint_url=public_url,
                api_token="synthetic-token",
                transport=transport,
                allowed_hosts=frozenset(
                    {"api.openai.com", "api.cohere.ai", "api-inference.huggingface.co"}
                ),
            )

    # OpenRouter is rejected unless explicitly allowlisted.
    with pytest.raises(EmbeddingConfigError):
        PrivateNemotronEmbeddingClient(
            endpoint_url="https://openrouter.ai/api/v1/embeddings",
            api_token="synthetic-token",
            transport=transport,
            allowed_hosts=_APPROVED_HOSTS,
        )

    # Explicitly allowlisted OpenRouter route succeeds with provider-stripped model name.
    or_transport = _StubTransport(model="text-embedding-3-large")
    or_client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://openrouter.ai/api/v1/embeddings",
        api_token="synthetic-token",
        transport=or_transport,
        allowed_hosts=frozenset({"openrouter.ai"}),
    )
    vec = or_client.embed("Newton's third law")
    assert len(vec) == EMBEDDING_DIMENSIONS
    assert or_transport.calls[0]["headers"]["X-No-Retention"] == "true"
    assert or_transport.calls[0]["headers"]["X-Data-Retention"] == "none"
    assert or_transport.calls[0]["body"]["provider"] == {
        "only": ["azure"],
        "data_collection": "deny",
        "zdr": True,
        "allow_fallbacks": False,
    }
    or_transport.provider = "other"
    with pytest.raises(EmbeddingAccessError):
        or_client.embed("Synthetic")


def test_version_revoked_during_embedding_call_is_not_published() -> None:
    store = _InMemoryVectorStore()
    c_id = uuid4()
    eligible = True

    class _RevokingTransport(_StubTransport):
        def post(
            self,
            url: str,
            *,
            headers: dict[str, str],
            json_body: dict[str, Any],
            timeout: float,
        ) -> tuple[int, dict[str, Any]]:
            nonlocal eligible
            # Simulate authoritative revocation happening mid-flight during embed call.
            eligible = False
            return super().post(url, headers=headers, json_body=json_body, timeout=timeout)

    client = PrivateNemotronEmbeddingClient(
        endpoint_url="https://embed.internal.memora.local/v1/embeddings",
        api_token="synthetic-token",
        transport=_RevokingTransport(),
        allowed_hosts=_APPROVED_HOSTS,
    )
    report = index_items(
        [
            IndexItem(
                EmbeddingTarget.CONCEPT,
                c_id,
                "Conservation of angular momentum",
                is_approved=True,
            )
        ],
        client=client,
        store=store,
        eligibility_checker=lambda _target, _entity_id: eligible,
    )
    assert report.indexed == 0
    assert report.excluded_stale_or_unapproved == 1
    assert (
        store.get_content_hash(
            target=EmbeddingTarget.CONCEPT, entity_id=c_id, model_key=DEFAULT_MODEL_KEY
        )
        is None
    )


def test_load_authoritative_items_covers_concepts_claims_and_questions() -> None:
    from memora.worker.embeddings import load_authoritative_items

    c_id, cl_id, q_id = uuid4(), uuid4(), uuid4()

    class _FakeMappings:
        def __init__(self, rows: list[dict[str, Any]]) -> None:
            self._rows = rows

        def mappings(self) -> list[dict[str, Any]]:
            return self._rows

    class _FakeConnection:
        def __init__(self) -> None:
            self._call = 0

        def execute(self, _sql: Any) -> _FakeMappings:
            self._call += 1
            if self._call == 1:
                return _FakeMappings(
                    [
                        {
                            "id": c_id,
                            "title": "Force",
                            "definition": "Mass times acceleration",
                            "is_approved": True,
                            "is_stale": False,
                        }
                    ]
                )
            if self._call == 2:
                return _FakeMappings(
                    [
                        {
                            "id": cl_id,
                            "statement": "SI unit is newton",
                            "is_approved": True,
                            "is_stale": False,
                        }
                    ]
                )
            return _FakeMappings(
                [
                    {
                        "id": q_id,
                        "prompt": "What is the SI unit of force?",
                        "explanation": "Newton",
                        "is_approved": True,
                        "is_stale": False,
                    }
                ]
            )

    class _FakeBegin:
        def __enter__(self) -> _FakeConnection:
            return _FakeConnection()

        def __exit__(self, *_args: object) -> bool:
            return False

    class _FakeEngine:
        def begin(self) -> _FakeBegin:
            return _FakeBegin()

    items = load_authoritative_items(_FakeEngine())  # type: ignore[arg-type]
    assert [i.target for i in items] == [
        EmbeddingTarget.CONCEPT,
        EmbeddingTarget.CLAIM,
        EmbeddingTarget.QUESTION,
    ]
    assert [i.entity_id for i in items] == [c_id, cl_id, q_id]


def test_worker_retries_without_blocking_ingestion():
    from unittest.mock import Mock

    import httpx

    from memora.modules.embeddings.client import EmbeddingValidationError
    from memora.worker.main import build_cycle_callback

    ingestion = Mock()
    ingestion.run_once.return_value = False
    embedding = Mock()
    embedding.run_once.side_effect = [
        EmbeddingValidationError("503"),
        httpx.ReadTimeout("timeout"),
        Mock(indexed=1),
    ]
    now = 0
    cycle = build_cycle_callback(ingestion, embedding, lambda: now)
    assert not cycle()
    assert not cycle()
    now = 1
    assert not cycle()
    now = 2
    assert not cycle()
    now = 3
    assert cycle()
    assert embedding.run_once.call_count == 3
    assert ingestion.run_once.call_count == 5
