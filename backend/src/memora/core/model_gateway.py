"""Backend-only structured completions. No tools, implicit retries or tracing callbacks."""

from __future__ import annotations

import http.client
import json
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar
from uuid import uuid4

from langchain_core.runnables import Runnable, RunnableConfig
from pydantic import BaseModel, SecretStr

from memora.core.config import ExtractionRoute
from memora.core.resilience import (
    CIRCUIT_BREAKERS,
    CircuitOpenError,
    DailyTokenBudget,
    PostgresBudget,
)
from memora.core.telemetry import record_ai_event, record_security_event

Output = TypeVar("Output", bound=BaseModel)
Transport = Callable[[str, dict[str, Any], str, int], dict[str, Any]]
_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
_MAX_RESPONSE = 256 * 1024
_MAX_OUTPUT = 1200


class GatewayUnavailable(RuntimeError):
    """A transient failure. The durable worker owns bounded retries."""


class GatewayRejected(GatewayUnavailable):
    """A policy or validation failure that must not be automatically replayed."""


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return fields


def _finite_number(raw: str) -> float:
    number = float(raw)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


def _decode_json(raw: str) -> Any:
    return json.loads(
        raw,
        object_pairs_hook=_unique_fields,
        parse_constant=_finite_number,
        parse_float=_finite_number,
    )


def _completion_content(response: Any) -> Any:
    """Accept one text completion. Never interpret tool output as evidence."""
    if not isinstance(response, dict) or response.get("error") is not None:
        raise ValueError("Invalid response")
    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError("Expected one completion")
    choice = choices[0]
    if (
        not isinstance(choice, dict)
        or choice.get("finish_reason") != "stop"
        or choice.get("error") is not None
    ):
        raise ValueError("Incomplete completion")
    message = choice.get("message")
    if (
        not isinstance(message, dict)
        or message.get("role") != "assistant"
        or message.get("tool_calls") not in (None, [])
        or message.get("function_call") is not None
        or message.get("refusal") is not None
        or not isinstance(message.get("content"), str)
    ):
        raise ValueError("Expected assistant text")
    return _decode_json(message["content"])


def _post_json(url: str, payload: dict[str, Any], api_key: str, timeout: int) -> dict[str, Any]:
    # A fixed TLS origin with no redirect handler keeps credentials and notes on this route.
    if url != _ENDPOINT:
        raise GatewayRejected("Unexpected model endpoint.")
    connection = http.client.HTTPSConnection("openrouter.ai", timeout=timeout)
    try:
        connection.request(
            "POST",
            "/api/v1/chat/completions",
            body=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status in {502, 503, 504}:
            raise GatewayUnavailable("Temporary provider outage.")
        if response.status != 200:
            raise GatewayRejected("Provider request refused.")
        body = response.read(_MAX_RESPONSE + 1)
        if len(body) > _MAX_RESPONSE:
            raise ValueError("Response too large")
        return _decode_json(body.decode())
    finally:
        connection.close()


@dataclass(frozen=True)
class ModelRequest:
    messages: list[dict[str, Any]] = field(repr=False)
    text_length: int
    encoded_media_length: int


class OpenRouterGateway(Runnable[ModelRequest, Output]):
    """A single approved structured-output route. Only the extraction task is registered."""

    def __init__(
        self,
        *,
        route: ExtractionRoute,
        api_key: SecretStr,
        timeout: int,
        schema: type[Output],
        schema_name: str,
        prompt_version: str,
        budget: PostgresBudget | DailyTokenBudget,
        post_json: Transport | None = None,
    ) -> None:
        if not api_key.get_secret_value().strip() or not 5 <= timeout <= 90:
            raise ValueError("Invalid model gateway configuration")
        self.route = route
        self._key = api_key
        self.timeout = timeout
        self.schema = schema
        self.prompt_version = prompt_version
        self.budget = budget
        self._post = post_json or _post_json
        self._format = {
            "type": "json_schema",
            "json_schema": {
                "strict": True,
                "name": schema_name,
                "schema": schema.model_json_schema(),
            },
        }

    def invoke(
        self, input: ModelRequest, config: RunnableConfig | None = None, **kwargs: Any
    ) -> Output:
        # Do not pass private messages into LangChain's callback/tracing machinery.
        if config or kwargs:
            raise GatewayRejected("Runtime route overrides are disabled.")
        route = self.route
        payload = {
            "model": route.model,
            "provider": {
                "only": [route.provider],
                "allow_fallbacks": False,
                "require_parameters": True,
                "data_collection": "deny",
                "zdr": True,
            },
            "response_format": self._format,
            "temperature": 0,
            "max_tokens": _MAX_OUTPUT,
            "messages": input.messages,
        }
        for part in input.messages[1]["content"]:
            if part["type"] == "file":
                if not route.allow_pdf:
                    raise GatewayRejected("PDF extraction is not approved for this route.")
                # Prevent implicit routing through an external OCR processor.
                payload["plugins"] = [{"id": "file-parser", "pdf": {"engine": "native"}}]
            elif part["type"] == "image_url" and not route.allow_images:
                raise GatewayRejected("Image extraction is not approved for this route.")
        # Count JSON prompt bytes conservatively, replacing inline media with its allowance.
        estimate = len(json.dumps(payload).encode()) + _MAX_OUTPUT
        if input.encoded_media_length:
            estimate += 128000 - input.encoded_media_length
        started = time.perf_counter()
        tokens_in = tokens_out = 0
        outcome = "budget_exhausted"
        provider = model = "unverified"
        reservation = uuid4()
        breaker = CIRCUIT_BREAKERS.get("openrouter")
        try:
            if not self.budget.check_and_reserve(
                estimated_tokens=estimate, reservation=reservation
            ):
                record_security_event(
                    event_type="ai_budget_exhausted", outcome="throttled", route_class="openrouter"
                )
                raise GatewayRejected("The daily AI extraction budget has been reached.")
            try:
                breaker.before_call()
            except CircuitOpenError:
                self.budget.record_actual(0, estimated_reserved=estimate, reservation=reservation)
                outcome = "circuit_open"
                raise GatewayUnavailable("The extraction provider is temporarily paused.") from None

            outcome = "invalid_response"
            try:
                response = self._post(
                    _ENDPOINT, payload, self._key.get_secret_value(), self.timeout
                )
                if time.perf_counter() - started > self.timeout:
                    raise TimeoutError
                if (
                    not isinstance(response, dict)
                    or response.get("model") != route.model
                    or response.get("provider") != route.provider_name
                ):
                    raise ValueError("Unapproved response route")
                model, provider = response["model"], response["provider"]
                usage = response.get("usage")
                if isinstance(usage, dict):
                    incoming, outgoing = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    if (
                        type(incoming) is int
                        and type(outgoing) is int
                        and 0 < incoming <= 2**31 - 1
                        and 0 < outgoing <= 2**31 - 1 - incoming
                    ):
                        tokens_in, tokens_out = incoming, outgoing
                        self.budget.record_actual(
                            incoming + outgoing,
                            estimated_reserved=estimate,
                            reservation=reservation,
                        )
                        if outgoing > _MAX_OUTPUT or incoming + outgoing > estimate:
                            raise ValueError("Usage exceeded reservation")
                    else:
                        raise ValueError("Invalid usage metadata")
                elif usage is not None:
                    raise ValueError("Invalid usage metadata")
                parsed = _completion_content(response)
                outcome = "schema_rejected"
                result = self.schema.model_validate(parsed, strict=True, context=input)
            except (ValueError, TypeError, RecursionError, GatewayRejected):
                breaker.record_failure()
                raise GatewayRejected(
                    "The extraction provider returned an invalid result."
                ) from None
            except (OSError, http.client.HTTPException, GatewayUnavailable):
                breaker.record_failure()
                outcome = "unavailable"
                raise GatewayUnavailable("The extraction provider is unavailable.") from None
            breaker.record_success()
            outcome = "ok"
            return result
        finally:
            record_ai_event(
                task="extraction",
                model=model,
                provider=provider,
                prompt_version=self.prompt_version,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                validation_outcome=outcome,
                latency_ms=(time.perf_counter() - started) * 1000,
            )
