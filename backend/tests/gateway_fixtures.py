"""Synthetic model route, never connected to an external network."""

import json
from typing import Any

from pydantic import SecretStr

from memora.core.config import ExtractionRoute
from memora.core.model_gateway import Transport
from memora.core.resilience import DailyTokenBudget
from memora.modules.ingestion.extraction import OpenRouterExtractionProvider

ROUTE = ExtractionRoute(
    model="test/model-v1",
    provider="test-host",
    provider_name="Test Host",
    privacy_review="synthetic-1",
    allow_pdf=True,
    allow_images=True,
)


def provider_for(
    post: Transport, *, budget: DailyTokenBudget | None = None
) -> OpenRouterExtractionProvider:
    return OpenRouterExtractionProvider(
        route=ROUTE,
        api_key=SecretStr("test-key"),
        post_json=post,
        budget=budget or DailyTokenBudget(),
    )


def candidate(title: str = "Synthetic") -> dict[str, Any]:
    return {
        "candidate_type": "concept",
        "payload": {"title": title, "definition": None},
        "source_locator": {"kind": "text_range", "start": 0, "end": 1},
        "confidence": 0.95,
    }


def completion(*items: dict[str, Any]) -> dict[str, Any]:
    return {
        "provider": ROUTE.provider_name,
        "model": ROUTE.model,
        "usage": {"prompt_tokens": 50, "completion_tokens": 20},
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": json.dumps({"candidates": list(items)}),
                },
            }
        ],
    }
