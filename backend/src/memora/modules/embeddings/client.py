"""Private authenticated client for NVIDIA Nemotron 3.5 Embed 1B (T35).

Security rules:
- Strictly private authenticated endpoint; public fallback is disabled.
- Enforce exact 2048 finite float dimensions on every returned vector.
- Require the approved ZDR route when using OpenRouter.
- Bound private fragment length before transmission.
- Never log raw input text, vectors, or bearer tokens.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Protocol
from urllib.parse import urlparse

DEFAULT_MODEL_KEY = "openai/text-embedding-3-large"
EMBEDDING_DIMENSIONS = 2048
MAX_PRIVATE_FRAGMENT_CHARS = 2_000
_DISALLOWED_PUBLIC_HOSTS = frozenset(
    {"api.openai.com", "api.cohere.ai", "api-inference.huggingface.co"}
)


class EmbeddingConfigError(ValueError):
    """Raised when the private embedding service configuration is missing or disallowed."""


class EmbeddingModelMismatchError(ValueError):
    """Raised when the service returns a vector from an unexpected model identity."""


class EmbeddingAccessError(PermissionError):
    """Raised when the private embedding service denies authentication/authorization."""


class EmbeddingValidationError(ValueError):
    """Raised when a returned embedding vector violates the 2048-dim finite contract."""


def content_hash(text: str) -> str:
    """Return a deterministic SHA-256 hex digest for idempotent reindexing."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bound_fragment(text: str, *, max_chars: int = MAX_PRIVATE_FRAGMENT_CHARS) -> str:
    """Bound text sent to the private embedding service."""
    return text.strip()[:max_chars]


def validate_vector(
    vector: list[float], *, expected_dim: int = EMBEDDING_DIMENSIONS
) -> list[float]:
    """Validate that an embedding has exact dimension and only finite floats."""
    if len(vector) != expected_dim:
        raise EmbeddingValidationError(
            f"Expected {expected_dim} embedding dimensions, got {len(vector)}."
        )
    out: list[float] = []
    for val in vector:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise EmbeddingValidationError("Embedding values must be numeric.")
        fval = float(val)
        if not math.isfinite(fval):
            raise EmbeddingValidationError("Embedding values must be finite.")
        out.append(fval)
    return out


class EmbeddingTransport(Protocol):
    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict[str, Any],
        timeout: float,
    ) -> tuple[int, dict[str, Any]]:
        pass


class EmbeddingClient(Protocol):
    model_key: str

    def embed(self, text: str) -> list[float]:
        pass


class HttpxEmbeddingTransport:
    """Concrete HTTPS transport that disables redirects outside the private boundary."""

    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict[str, Any],
        timeout: float,
    ) -> tuple[int, dict[str, Any]]:
        import httpx

        with httpx.Client(follow_redirects=False, timeout=timeout) as client:
            response = client.post(url, headers=headers, json=json_body)
        if 300 <= response.status_code < 400:
            raise EmbeddingAccessError("Redirects are forbidden for the private embedding service.")
        try:
            body = response.json()
        except ValueError:
            body = {}
        return response.status_code, body if isinstance(body, dict) else {}


class PrivateNemotronEmbeddingClient:
    """Authenticated client targeting a private Nemotron 3.5 Embed 1B service."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        api_token: str,
        transport: EmbeddingTransport | None = None,
        allowed_hosts: frozenset[str] | None = None,
        model_key: str = DEFAULT_MODEL_KEY,
        timeout_seconds: float = 15.0,
    ) -> None:
        if not endpoint_url or not endpoint_url.strip():
            raise EmbeddingConfigError("Private embedding endpoint URL is required.")
        if not api_token or not api_token.strip():
            raise EmbeddingConfigError("Private embedding authentication token is required.")

        parsed = urlparse(endpoint_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise EmbeddingConfigError("Private embedding endpoint must use HTTPS with TLS.")
        host = parsed.hostname.lower()
        if host in _DISALLOWED_PUBLIC_HOSTS:
            raise EmbeddingConfigError("Public embedding endpoints are disabled for Memora.")
        if not allowed_hosts:
            raise EmbeddingConfigError(
                "An approved private origin allowlist is required for Memora."
            )
        if host not in {h.lower() for h in allowed_hosts}:
            raise EmbeddingConfigError("Embedding endpoint host is not in the approved allowlist.")

        self._router = host == "openrouter.ai"
        if self._router and (
            endpoint_url.rstrip("/") != "https://openrouter.ai/api/v1/embeddings"
            or model_key != DEFAULT_MODEL_KEY
        ):
            raise EmbeddingConfigError("Unapproved OpenRouter embedding route.")
        self._endpoint_url = endpoint_url.rstrip("/")
        self._api_token = api_token
        self._transport = transport or HttpxEmbeddingTransport()
        self.model_key = model_key
        self._timeout = timeout_seconds

    def embed(self, text: str) -> list[float]:
        bounded = bound_fragment(text)
        if not bounded:
            raise EmbeddingValidationError("Cannot embed empty text.")

        headers = {
            "Authorization": f"Bearer {self._api_token}",
            "Content-Type": "application/json",
            "X-No-Retention": "true",
            "X-Data-Retention": "none",
        }
        body = {
            "model": self.model_key,
            "input": bounded,
            "dimensions": EMBEDDING_DIMENSIONS,
        }
        if self._router:
            body["provider"] = {
                "only": ["azure"],
                "allow_fallbacks": False,
                "data_collection": "deny",
                "zdr": True,
            }
        status, payload = self._transport.post(
            self._endpoint_url,
            headers=headers,
            json_body=body,
            timeout=self._timeout,
        )
        if status in {401, 403}:
            raise EmbeddingAccessError("Private embedding service denied access.")
        if status < 200 or status >= 300:
            raise EmbeddingValidationError(
                f"Private embedding service returned unexpected status {status}."
            )

        if self._router and payload.get("provider") != "Azure":
            raise EmbeddingAccessError("Unverified OpenRouter embedding provider.")
        returned_model = payload.get("model")
        accepted_models = {self.model_key}
        if "/" in self.model_key:
            accepted_models.add(self.model_key.split("/", 1)[1])
        if returned_model not in accepted_models:
            raise EmbeddingModelMismatchError(
                f"Expected model {self.model_key!r}, received {returned_model!r}."
            )

        data = payload.get("data")
        if not isinstance(data, list) or not data or not isinstance(data[0], dict):
            raise EmbeddingValidationError("Malformed embedding service response.")
        raw_vector = data[0].get("embedding")
        if not isinstance(raw_vector, list):
            raise EmbeddingValidationError("Embedding response is missing vector data.")
        return validate_vector(raw_vector)
