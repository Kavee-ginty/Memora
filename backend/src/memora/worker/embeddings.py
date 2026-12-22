"""Worker entry point for idempotent private Nemotron embedding indexing (T35)."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy import Engine, text

from memora.core.config import Settings, get_settings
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

        claim_rows = connection.execute(
            text("""
                SELECT kc.id, kc.statement,
                       (c.status = 'approved'
                        AND cv.content_status = 'approved'
                        AND kc.status = 'approved') AS is_approved,
                       (cv.content_status IN ('superseded', 'stale', 'rejected', 'archived')
                        OR kc.status IN ('disputed', 'retired')) AS is_stale
                FROM knowledge_claims kc
                JOIN concept_versions cv ON cv.id = kc.concept_version_id
                JOIN concepts c ON c.id = cv.concept_id
                """)
        ).mappings()
        for row in claim_rows:
            items.append(
                IndexItem(
                    target=EmbeddingTarget.CLAIM,
                    entity_id=UUID(str(row["id"])),
                    text=str(row["statement"] or "").strip(),
                    is_approved=bool(row["is_approved"]),
                    is_stale=bool(row["is_stale"]),
                )
            )

        question_rows = connection.execute(
            text("""
                SELECT qv.id, qv.prompt, qv.explanation,
                       (q.status = 'approved'
                        AND qv.validation_status = 'approved') AS is_approved,
                       (q.status IN ('retired', 'archived', 'rejected')
                        OR qv.validation_status IN ('superseded', 'stale', 'rejected', 'archived'))
                           AS is_stale
                FROM question_versions qv
                JOIN questions q ON q.id = qv.question_id
                """)
        ).mappings()
        for row in question_rows:
            body = f"{row['prompt']}: {row['explanation'] or ''}".strip(": ")
            items.append(
                IndexItem(
                    target=EmbeddingTarget.QUESTION,
                    entity_id=UUID(str(row["id"])),
                    text=body,
                    is_approved=bool(row["is_approved"]),
                    is_stale=bool(row["is_stale"]),
                )
            )
    return items


def is_item_eligible(engine: Engine, target: EmbeddingTarget, entity_id: UUID) -> bool:
    """Re-check authoritative DB eligibility immediately before publishing a vector."""
    if target == EmbeddingTarget.CONCEPT:
        sql = text("""
            SELECT (c.status = 'approved' AND cv.content_status = 'approved') AS eligible
            FROM concept_versions cv
            JOIN concepts c ON c.id = cv.concept_id
            WHERE cv.id = :id
            """)
    elif target == EmbeddingTarget.CLAIM:
        sql = text("""
            SELECT (c.status = 'approved'
                    AND cv.content_status = 'approved'
                    AND kc.status = 'approved') AS eligible
            FROM knowledge_claims kc
            JOIN concept_versions cv ON cv.id = kc.concept_version_id
            JOIN concepts c ON c.id = cv.concept_id
            WHERE kc.id = :id
            """)
    else:
        sql = text("""
            SELECT (q.status = 'approved'
                    AND qv.validation_status = 'approved') AS eligible
            FROM question_versions qv
            JOIN questions q ON q.id = qv.question_id
            WHERE qv.id = :id
            """)
    with engine.connect() as connection:
        row = connection.scalar(sql, {"id": entity_id})
    return bool(row)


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
        report = index_items(
            items,
            client=self.client,
            store=self.store,
            eligibility_checker=lambda target, entity_id: is_item_eligible(
                self.engine, target, entity_id
            ),
        )
        logger.info(
            "embeddings.indexed model=%s total=%d indexed=%d skipped=%d excluded=%d",
            report.model_key,
            report.total_seen,
            report.indexed,
            report.skipped_unchanged,
            report.excluded_stale_or_unapproved,
        )
        return report


def build_embedding_client(settings: Settings | None = None) -> PrivateNemotronEmbeddingClient:
    """Use the same resolved environment and dotenv settings as the ingestion worker."""
    settings = settings or get_settings()
    endpoint = settings.embedding_endpoint_url.strip()
    token = (
        settings.embedding_api_token.get_secret_value().strip()
        if settings.embedding_api_token
        else ""
    )
    allowed_hosts = frozenset(
        h.strip() for h in settings.embedding_allowed_hosts.split(",") if h.strip()
    )
    model_key = settings.embedding_model_key.strip() or DEFAULT_MODEL_KEY
    if not endpoint or not token or not allowed_hosts:
        raise EmbeddingConfigError(
            "MEMORA_EMBEDDING_ENDPOINT_URL, MEMORA_EMBEDDING_API_TOKEN, and "
            "MEMORA_EMBEDDING_ALLOWED_HOSTS are required."
        )
    return PrivateNemotronEmbeddingClient(
        endpoint_url=endpoint,
        api_token=token,
        allowed_hosts=allowed_hosts,
        model_key=model_key,
    )


def build_embedding_worker(engine: Engine, settings: Settings | None = None) -> EmbeddingWorker:
    return EmbeddingWorker(engine=engine, client=build_embedding_client(settings))


__all__ = [
    "EmbeddingWorker",
    "build_embedding_worker",
    "is_item_eligible",
    "load_authoritative_items",
]
