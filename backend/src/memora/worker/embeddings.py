"""Worker entry point for idempotent private Nemotron embedding indexing (T35)."""

from __future__ import annotations

import logging
import os
from uuid import UUID

from sqlalchemy import Engine, text

from memora.modules.embeddings.client import (
    DEFAULT_MODEL_KEY,
    EmbeddingConfigError,
    PrivateNemotronEmbeddingClient,
)
from memora.modules.embeddings.indexer import (
    EmbeddingTarget,
    IndexCoverageReport,
    IndexItem,
    index_items,
)
from memora.modules.embeddings.postgres_store import PostgresVectorIndexStore

logger = logging.getLogger(__name__)


def load_authoritative_items(engine: Engine) -> list[IndexItem]:
    """Derive embedding eligibility directly from authoritative DB records."""
    items: list[IndexItem] = []
    with engine.begin() as connection:
        concept_rows = connection.execute(
            text("""
                SELECT cv.id, cv.title, cv.definition,
                       (c.status = 'approved' AND cv.content_status = 'approved') AS is_approved,
                       (cv.content_status IN ('superseded', 'stale', 'rejected', 'archived'))
                           AS is_stale
                FROM concept_versions cv
                JOIN concepts c ON c.id = cv.concept_id
                """)
        ).mappings()
        for row in concept_rows:
            body = f"{row['title']}: {row['definition']}".strip(": ")
            items.append(
                IndexItem(
                    target=EmbeddingTarget.CONCEPT,
                    entity_id=UUID(str(row["id"])),
                    text=body,
                    is_approved=bool(row["is_approved"]),
                    is_stale=bool(row["is_stale"]),
                )
            )
    return items


class EmbeddingWorker:
    """Runs idempotent vector indexing against PostgreSQL and a private Nemotron endpoint."""

    def __init__(
        self,
        engine: Engine,
        client: PrivateNemotronEmbeddingClient,
        store: PostgresVectorIndexStore | None = None,
    ) -> None:
        self.engine = engine
        self.client = client
        self.store = store or PostgresVectorIndexStore(engine)

    def run_once(self) -> IndexCoverageReport:
        items = load_authoritative_items(self.engine)
        report = index_items(items, client=self.client, store=self.store)
        logger.info(
            "embeddings.indexed model=%s total=%d indexed=%d skipped=%d excluded=%d",
            report.model_key,
            report.total_seen,
            report.indexed,
            report.skipped_unchanged,
            report.excluded_stale_or_unapproved,
        )
        return report


def build_embedding_worker(engine: Engine) -> EmbeddingWorker:
    """Build an EmbeddingWorker from environment configuration (fails closed)."""
    endpoint = os.environ.get("MEMORA_EMBEDDING_ENDPOINT_URL", "").strip()
    token = os.environ.get("MEMORA_EMBEDDING_API_TOKEN", "").strip()
    raw_hosts = os.environ.get("MEMORA_EMBEDDING_ALLOWED_HOSTS", "").strip()
    allowed_hosts = frozenset(h.strip() for h in raw_hosts.split(",") if h.strip())
    model_key = os.environ.get("MEMORA_EMBEDDING_MODEL_KEY", DEFAULT_MODEL_KEY).strip()
    if not endpoint or not token or not allowed_hosts:
        raise EmbeddingConfigError(
            "MEMORA_EMBEDDING_ENDPOINT_URL, MEMORA_EMBEDDING_API_TOKEN, and "
            "MEMORA_EMBEDDING_ALLOWED_HOSTS are required."
        )
    client = PrivateNemotronEmbeddingClient(
        endpoint_url=endpoint,
        api_token=token,
        allowed_hosts=allowed_hosts,
        model_key=model_key,
    )
    return EmbeddingWorker(engine=engine, client=client)


__all__ = ["EmbeddingWorker", "build_embedding_worker", "load_authoritative_items"]
