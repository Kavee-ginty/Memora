"""T36 ranking and negative cases. No network or learner records."""

from uuid import uuid4

import pytest

from memora.modules.curriculum.retrieval import Catalog, Status


@pytest.fixture
def catalog():
    versions = {}
    for code in ("velocity", "acceleration", "momentum"):
        versions[uuid4()] = {
            "concept_id": uuid4(),
            "objective_id": uuid4(),
            "stable_code": code,
            "title": code.title(),
        }
    return Catalog([], versions, [])


def test_incomplete_and_uncertain(catalog):
    a, b, c = catalog.versions
    scores = {a: 0.91, b: 0.3, c: 0.22}
    assert catalog.resolve("rate of displacement", scores=scores).winner.version_id == a
    assert catalog.resolve("Velocity", uncertain=True).winner is None
    assert catalog.resolve("untrusted", scores=scores | {a: float("nan")}).winner is None
    assert catalog.resolve(" ", scores=scores).winner is None
    for values in [
        None,
        {a: 0.94, b: 0.5},
        scores | {b: 0.90},
        scores | {a: 0.44, b: 0.38},
        scores | {a: 0.349, b: 0.1},
    ]:
        assert catalog.resolve("rate of displacement", scores=values).status == Status.VERIFY
    assert catalog.resolve("  velocity ").winner.version_id == a
    assert catalog.resolve("not in catalog", scores={uuid4(): 1.0}).winner is None


def test_duplicate_alias_graph_context_and_contradiction(catalog):
    a, b, c = catalog.versions
    catalog.aliases = [{"alias_text": "term", "concept_version_id": v} for v in (a, b)]
    edge = {"src": a, "dst": c, "kind": "related_to", "id": uuid4()}
    catalog.edges = [edge]
    assert catalog.resolve("term").winner is None
    assert catalog.resolve("term", context={uuid4()}).winner is None
    result = catalog.resolve("term", context={c})
    assert result.winner.version_id == a
    assert result.evidence()["edges"] == [str(edge["id"])]
    catalog.edges = [edge | {"kind": "contradicts"}]
    assert catalog.resolve("Velocity", context={c}).reason == "contradiction"
    assert catalog.resolve("Velocity", context={c}).winner is None


def test_ids_are_not_authority(catalog):
    a, b, c = catalog.versions
    first = catalog.versions[a]["concept_id"]
    for pair in [(uuid4(), a), (first, b), (first, uuid4()), ("bad", None), (first, a)]:
        assert catalog.resolve("Acceleration", proposed=pair).status == Status.REJECTED


def test_symbol_without_context(catalog):
    catalog.aliases = [{"alias_text": "v", "concept_version_id": next(iter(catalog.versions))}]
    assert catalog.resolve("v").status == Status.VERIFY


def test_t36_evaluation_cases_and_release_thresholds():
    import json
    from pathlib import Path

    from memora.modules.curriculum.retrieval import MIN_MARGIN, MIN_SIMILARITY

    base = Path(__file__).resolve().parents[2] / "content/evaluations"
    labels = json.loads((base / "retrieval-v1.json").read_text("utf8"))
    cases = json.loads((base / "physics-v1.json").read_text("utf8"))["cases"]
    assert set(labels["evaluation"]) == {c["id"] for c in cases if c["area"] == "mapping"}
    assert not {c[0] for c in labels["calibration"]} & {c[0] for c in labels["holdout"]}
    assert labels["policy"] == {"min_similarity": MIN_SIMILARITY, "min_margin": MIN_MARGIN}


def test_embedding_dotenv_pipeline(tmp_path, monkeypatch):
    from unittest.mock import Mock

    import memora.worker.main as entrypoint
    from memora.core.config import Settings
    from memora.modules.embeddings.client import DEFAULT_MODEL_KEY, EmbeddingConfigError
    from memora.worker.main import build_pipeline

    monkeypatch.setattr(entrypoint, "build_worker", lambda settings: Mock())
    for suffix in ("ENDPOINT_URL", "API_TOKEN", "MODEL_KEY", "ALLOWED_HOSTS"):
        monkeypatch.delenv("MEMORA_EMBEDDING_" + suffix, raising=False)
    monkeypatch.delenv("MEMORA_OPENROUTER_API_KEY", raising=False)
    path = tmp_path / ".env"
    path.write_text(
        "MEMORA_OPENROUTER_API_KEY=synthetic-reference\n"
        "MEMORA_EMBEDDING_API_TOKEN=${MEMORA_OPENROUTER_API_KEY}\n"
        "MEMORA_EMBEDDING_ALLOWED_HOSTS=openrouter.ai\n"
        "MEMORA_EMBEDDING_ENDPOINT_URL=https://openrouter.ai/api/v1/embeddings\n"
        "MEMORA_EMBEDDING_MODEL_KEY=openai/text-embedding-3-large\n"
        "MEMORA_INGESTION_ENCRYPTION_KEY=\n"
    )
    settings = Settings(_env_file=path)
    assert settings.embedding_api_token.get_secret_value() == "synthetic-reference"
    assert "synthetic-reference" not in repr(settings)
    assert settings.ingestion_encryption_key is None
    worker, indexer = build_pipeline(settings)
    assert worker.embedding_client is indexer.client
    assert indexer.client.model_key == DEFAULT_MODEL_KEY
    monkeypatch.setenv("MEMORA_EMBEDDING_API_TOKEN", "synthetic-override")
    assert Settings(_env_file=path).embedding_api_token.get_secret_value() == "synthetic-override"
    monkeypatch.setenv("MEMORA_EMBEDDING_API_TOKEN", "")
    with pytest.raises(EmbeddingConfigError):
        build_pipeline(Settings(_env_file=path))
    assert build_pipeline(Settings(_env_file=None))[1] is None


def test_conflicting_semantic_matches_require_review_in_both_orders(catalog, monkeypatch):
    from unittest.mock import MagicMock, Mock

    from memora.modules.embeddings.client import DEFAULT_MODEL_KEY
    from memora.modules.ingestion.extraction import ExtractedCandidate
    from memora.worker.ingestion import IngestionWorker

    a, b, c = catalog.versions
    catalog.edges = [{"src": a, "dst": b, "kind": "contradicts", "id": uuid4()}]
    worker = Mock(engine=MagicMock())
    worker.embedding_client.model_key = DEFAULT_MODEL_KEY
    worker.embedding_client.embed.side_effect = lambda q: q
    monkeypatch.setattr(
        catalog,
        "similarities",
        lambda conn, q: {
            a: 0.95 if q == "first" else 0.1,
            b: 0.95 if q == "second" else 0.1,
            c: 0.2,
        },
    )
    items = [
        ExtractedCandidate("concept", {"title": q}, {"page": 1}, 0.99) for q in ("first", "second")
    ]
    for batch in (items, items[::-1]):
        results = IngestionWorker._resolve(
            worker, {"catalog": catalog, "update": {"user_id": uuid4()}}, batch
        )
        assert len(results) == 2
        for item in results:
            assert item.source_locator["mapping"]["reason"] == "contradiction"
            assert "concept_id" not in item.payload
