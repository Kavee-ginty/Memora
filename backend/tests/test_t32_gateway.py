"""T32 response contracts exercised without provider credentials or network access."""

import json
import traceback

import pytest

from memora.core.resilience import CIRCUIT_BREAKERS, CircuitBreaker
from memora.modules.ingestion.extraction import ExtractionUnavailable, OpenRouterExtractionProvider


@pytest.mark.parametrize(
    "case",
    [
        "tool_calls",
        "function_call",
        "refusal",
        "role",
        "error",
        "length",
        "multiple",
        "duplicate",
        "nan",
        "overflow",
    ],
)
def test_reject_unsafe_completion(case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    breaker = CircuitBreaker("openrouter")
    monkeypatch.setattr(CIRCUIT_BREAKERS, "get", lambda name: breaker)
    candidate = {
        "candidate_type": "concept",
        "payload": {"title": "synthetic-private-value"},
        "source_locator": {"kind": "page", "page": 1},
        "confidence": 0.8,
    }
    content = json.dumps({"candidates": [candidate]})
    message = {"content": content, "role": "assistant"}
    choice = {"message": message, "finish_reason": "stop"}
    response = {"choices": [choice]}
    if case == "multiple":
        response["choices"].append(choice)
    elif case == "error":
        response["error"] = {"message": "synthetic-private-value"}
    elif case == "length":
        choice["finish_reason"] = "length"
    elif case == "duplicate":
        message["content"] = content.replace('"confidence":', '"confidence": 0, "confidence":')
    elif case in ("nan", "overflow"):
        message["content"] = content.replace("0.8", "NaN" if case == "nan" else "1e999")
    elif case == "role":
        message["role"] = "system"
    else:
        message[case] = [{"name": "synthetic-private-value"}]

    provider = OpenRouterExtractionProvider(
        api_key="test-key", model="test/model", post_json=lambda *args: response
    )
    with pytest.raises(ExtractionUnavailable, match="invalid result") as caught:
        provider.extract(
            manual_text="Synthetic",
            file_bytes=None,
            media_type=None,
            declared_name=None,
            aliases=[],
        )
    assert "synthetic-private-value" not in "".join(traceback.format_exception(caught.value))
