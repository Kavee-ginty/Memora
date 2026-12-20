"""Private embedding client and idempotent vector indexing (T35)."""

from memora.modules.embeddings.client import (
    DEFAULT_MODEL_KEY,
    EMBEDDING_DIMENSIONS,
    MAX_PRIVATE_FRAGMENT_CHARS,
    EmbeddingAccessError,
    EmbeddingClient,
    EmbeddingConfigError,
    EmbeddingModelMismatchError,
    EmbeddingValidationError,
    HttpxEmbeddingTransport,
    PrivateNemotronEmbeddingClient,
    content_hash,
    validate_vector,
)
from memora.modules.embeddings.indexer import (
    EmbeddingTarget,
    IndexCoverageReport,
    IndexItem,
    VectorIndexStore,
    index_items,
)

__all__ = [
    "DEFAULT_MODEL_KEY",
    "EMBEDDING_DIMENSIONS",
    "MAX_PRIVATE_FRAGMENT_CHARS",
    "EmbeddingAccessError",
    "EmbeddingClient",
    "EmbeddingConfigError",
    "EmbeddingModelMismatchError",
    "EmbeddingTarget",
    "EmbeddingValidationError",
    "HttpxEmbeddingTransport",
    "IndexCoverageReport",
    "IndexItem",
    "PrivateNemotronEmbeddingClient",
    "VectorIndexStore",
    "content_hash",
    "index_items",
    "validate_vector",
]
