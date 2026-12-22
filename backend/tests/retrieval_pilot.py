"""Opt-in T36 measurement with public fixtures only. Never invoked by pytest."""

import json
import os
from pathlib import Path
from time import perf_counter
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from memora.modules.curriculum.retrieval import Catalog
from memora.modules.curriculum.seed_data import CONCEPTS_DATA
from memora.modules.embeddings.client import DEFAULT_MODEL_KEY
from memora.modules.embeddings.indexer import EmbeddingTarget, IndexItem, index_items
from memora.modules.embeddings.postgres_store import PostgresVectorIndexStore

FIXTURES = Path(__file__).resolve().parents[2] / "content/evaluations"
SCOPE = {
    "subject_id": "10000000-0000-0000-0000-000000000001",
    "curriculum_version_id": "20000000-0000-0000-0000-000000000001",
}


def measure(client, split):
    url = os.environ["MEMORA_TEST_DATABASE_URL"]
    if (
        not (make_url(url).database or "").endswith("_test")
        or client.model_key != DEFAULT_MODEL_KEY
    ):
        raise ValueError("Use a disposable test database and approved route")
    engine = create_engine(url, hide_parameters=True)
    items = [
        IndexItem(
            EmbeddingTarget.CONCEPT,
            UUID(c["version_id"]),
            c["title"] + ": " + c["definition"],
            True,
        )
        for c in CONCEPTS_DATA
    ]
    index_items(items, client=client, store=PostgresVectorIndexStore(engine))
    labels = json.loads((FIXTURES / "retrieval-v1.json").read_text("utf8"))
    cases = labels[split]
    if split == "evaluation":
        manifest = json.loads((FIXTURES / "physics-v1.json").read_text("utf8"))
        cases = [
            (c["id"], c["input"], labels["evaluation"][c["id"]])
            for c in manifest["cases"]
            if c["area"] == "mapping"
        ]
    with engine.connect() as con:
        catalog = Catalog.load(con, SCOPE)
    for key, phrase, expected in cases:
        started = perf_counter()
        vector = client.embed(phrase)
        with engine.connect() as con:
            scores = catalog.similarities(con, vector)
        if len(scores) != len(items):
            raise RuntimeError("Incomplete vector coverage")
        decision = catalog.resolve(phrase, scores=scores)
        print(
            json.dumps(
                dict(
                    case=key,
                    expected=expected,
                    decision=decision.status.value,
                    latency_ms=round((perf_counter() - started) * 1000),
                    ranking=[[m.code, round(m.similarity, 5)] for m in decision.ranked],
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    import argparse

    from memora.worker.embeddings import build_embedding_client

    parser = argparse.ArgumentParser()
    parser.add_argument("--live", choices=["calibration", "evaluation", "holdout"], required=True)
    measure(build_embedding_client(), parser.parse_args().live)
