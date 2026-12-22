"""PostgreSQL + pgvector implementation of VectorIndexStore (T35)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Engine, text

from memora.modules.embeddings.client import bound_fragment, content_hash, validate_vector
from memora.modules.embeddings.indexer import EmbeddingTarget

_TARGET_TABLES: dict[EmbeddingTarget, tuple[str, str]] = {
    EmbeddingTarget.CONCEPT: ("concept_embeddings", "concept_version_id"),
    EmbeddingTarget.CLAIM: ("claim_embeddings", "knowledge_claim_id"),
    EmbeddingTarget.QUESTION: ("question_embeddings", "question_version_id"),
}


# Lock every row that authorizes publication until the upsert commits.
# A concurrent retirement either wins before this read or waits for this transaction.
_AUTHORIZED_SOURCE = {
    EmbeddingTarget.CONCEPT: """
        SELECT cv.title, cv.definition FROM concept_versions cv
        JOIN concepts c ON c.id=cv.concept_id
        WHERE cv.id=:id AND cv.content_status='approved' AND c.status='approved'
        FOR SHARE OF cv,c""",
    EmbeddingTarget.CLAIM: """
        SELECT kc.statement FROM knowledge_claims kc
        JOIN concept_versions cv ON cv.id=kc.concept_version_id
        JOIN concepts c ON c.id=cv.concept_id
        WHERE kc.id=:id AND kc.status='approved' AND cv.content_status='approved'
        AND c.status='approved' FOR SHARE OF kc,cv,c""",
    EmbeddingTarget.QUESTION: """
        SELECT qv.prompt, qv.explanation FROM question_versions qv
        JOIN questions q ON q.id=qv.question_id
        WHERE qv.id=:id AND qv.validation_status='approved' AND q.status='approved'
        FOR SHARE OF qv,q""",
}


def _vector_literal(embedding: list[float]) -> str:
    validated = validate_vector(embedding)
    return "[" + ",".join(repr(v) for v in validated) + "]"


class PostgresVectorIndexStore:
    """Durable pgvector-backed store for concept, claim, and question embeddings."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_content_hash(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
    ) -> str | None:
        table, id_col = _TARGET_TABLES[target]
        sql = text(
            f"SELECT content_hash FROM {table} WHERE {id_col} = :id AND model_key = :model_key"
        )
        with self._engine.connect() as conn:
            row = conn.scalar(sql, {"id": entity_id, "model_key": model_key})
        return str(row) if row is not None else None

    def upsert_vector(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
        embedding: list[float],
        digest: str,
    ) -> bool:
        table, id_col = _TARGET_TABLES[target]
        vec = _vector_literal(embedding)
        sql = text(
            f"""
            INSERT INTO {table} ({id_col}, model_key, embedding, content_hash)
            VALUES (:id, :model_key, CAST(:embedding AS vector), :digest)
            ON CONFLICT ({id_col}, model_key) DO UPDATE SET
                embedding = EXCLUDED.embedding,
                content_hash = EXCLUDED.content_hash
            WHERE {table}.content_hash IS DISTINCT FROM EXCLUDED.content_hash
            """
        )
        with self._engine.begin() as conn:
            source = conn.execute(text(_AUTHORIZED_SOURCE[target]), {"id": entity_id}).first()
            if source is None:
                conn.execute(
                    text(f"DELETE FROM {table} WHERE {id_col}=:id AND model_key=:model"),
                    {"id": entity_id, "model": model_key},
                )
                return False
            body = (
                source[0].strip()
                if len(source) == 1
                else f"{source[0]}: {source[1] or ''}".strip(": ")
            )
            if content_hash(bound_fragment(body)) != digest:
                return False
            conn.execute(
                sql,
                {"id": entity_id, "model_key": model_key, "embedding": vec, "digest": digest},
            )

        return True

    def delete_vector(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
    ) -> bool:
        table, id_col = _TARGET_TABLES[target]
        sql = text(f"DELETE FROM {table} WHERE {id_col} = :id AND model_key = :model_key")
        with self._engine.begin() as conn:
            result = conn.execute(sql, {"id": entity_id, "model_key": model_key})
        return bool(result.rowcount and result.rowcount > 0)
