"""Idempotent vector indexing service with stale-version exclusion (T35)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from memora.modules.embeddings.client import (
    EmbeddingClient,
    bound_fragment,
    content_hash,
    validate_vector,
)


class EmbeddingTarget(StrEnum):
    CONCEPT = "concept"
    CLAIM = "claim"
    QUESTION = "question"


@dataclass(frozen=True, slots=True)
class IndexItem:
    target: EmbeddingTarget
    entity_id: UUID
    text: str
    is_approved: bool = True
    is_stale: bool = False


@dataclass(frozen=True, slots=True)
class IndexCoverageReport:
    model_key: str
    total_seen: int
    indexed: int
    skipped_unchanged: int
    excluded_stale_or_unapproved: int


class VectorIndexStore(Protocol):
    def get_content_hash(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
    ) -> str | None:
        pass

    def upsert_vector(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
        embedding: list[float],
        digest: str,
    ) -> None:
        pass

    def delete_vector(
        self,
        *,
        target: EmbeddingTarget,
        entity_id: UUID,
        model_key: str,
    ) -> bool:
        pass


def index_items(
    items: list[IndexItem],
    *,
    client: EmbeddingClient,
    store: VectorIndexStore,
) -> IndexCoverageReport:
    """Populate authorized concept, claim, and question vectors idempotently.

    - Excludes stale or unapproved versions.
    - Skips items whose (entity_id, model_key, content_hash) is already indexed.
    - Bounds private fragments and enforces 2048 finite dimensions before upsert.
    """
    indexed = 0
    skipped_unchanged = 0
    excluded = 0

    for item in items:
        if not item.is_approved or item.is_stale:
            # Actively revoke previously indexed vectors even if the embedding
            # provider is currently unreachable.
            store.delete_vector(
                target=item.target,
                entity_id=item.entity_id,
                model_key=client.model_key,
            )
            excluded += 1
            continue

        bounded = bound_fragment(item.text)
        digest = content_hash(bounded)
        existing_hash = store.get_content_hash(
            target=item.target,
            entity_id=item.entity_id,
            model_key=client.model_key,
        )
        if existing_hash == digest:
            skipped_unchanged += 1
            continue

        vector = validate_vector(client.embed(bounded))
        store.upsert_vector(
            target=item.target,
            entity_id=item.entity_id,
            model_key=client.model_key,
            embedding=vector,
            digest=digest,
        )
        indexed += 1

    return IndexCoverageReport(
        model_key=client.model_key,
        total_seen=len(items),
        indexed=indexed,
        skipped_unchanged=skipped_unchanged,
        excluded_stale_or_unapproved=excluded,
    )
