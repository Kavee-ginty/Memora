"""T32 response contracts exercised without provider credentials or network access."""

import json
import traceback

import pytest
from pydantic import ValidationError

from gateway_fixtures import ROUTE, candidate, completion, provider_for
from memora.core.config import ExtractionRoute, Settings
from memora.core.model_gateway import GatewayRejected, ModelRequest
from memora.core.resilience import CIRCUIT_BREAKERS, CircuitBreaker, DailyTokenBudget
from memora.core.telemetry import REGISTRY
from memora.modules.ingestion.extraction import (
    DeterministicExtractionProvider,
    ExtractionUnavailable,
    build_extraction_provider,
)

SETTINGS = dict(
    extraction_provider="openrouter",
    openrouter_api_key="test-key",
    openrouter_model=ROUTE.model,
    openrouter_extraction_route=ROUTE,
)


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
def test_reject_unsafe_completion(case: str) -> None:
    candidate = {
        "candidate_type": "concept",
        "payload": {"title": "synthetic-private-value", "definition": None},
        "source_locator": {"kind": "text_range", "start": 0, "end": 1},
        "confidence": 0.8,
    }
    content = json.dumps({"candidates": [candidate]})
    message = {"content": content, "role": "assistant"}
    choice = {"message": message, "finish_reason": "stop"}
    response = {"choices": [choice], "model": ROUTE.model, "provider": ROUTE.provider_name}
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

    provider = provider_for(lambda *args: response)
    with pytest.raises(ExtractionUnavailable, match="invalid result") as caught:
        provider.extract(
            manual_text="Synthetic",
            file_bytes=None,
            media_type=None,
            declared_name=None,
            aliases=[],
        )
    assert "synthetic-private-value" not in "".join(traceback.format_exception(caught.value))


@pytest.fixture(autouse=True)
def isolated_breaker(monkeypatch: pytest.MonkeyPatch) -> None:
    breaker = CircuitBreaker("openrouter")
    monkeypatch.setattr(CIRCUIT_BREAKERS, "get", lambda name: breaker)


def extract(provider):
    return provider.extract(
        manual_text="Synthetic", file_bytes=None, media_type=None, declared_name=None, aliases=[]
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"openrouter_api_key": None},
        {"openrouter_model": None},
        {"openrouter_extraction_route": None},
        {"openrouter_model": "test/not-approved"},
        {"openrouter_timeout_seconds": 0},
        {"openrouter_timeout_seconds": 121},
    ],
)
def test_reject_unapproved_configuration(changes):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(SETTINGS | changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"model": "openrouter/auto"},
        {"model": "test/model:free"},
        {"model": "test/*"},
        {"provider": "*"},
        {"provider_name": ""},
        {"privacy_review": ""},
        {"zdr": False},
        {"allow_fallbacks": True},
        {"data_collection": "allow"},
    ],
)
def test_route_policy_is_closed(changes):
    with pytest.raises(ValidationError):
        ExtractionRoute.model_validate(ROUTE.model_dump() | changes)


def test_route_and_kill_switch(monkeypatch):
    monkeypatch.setenv("MEMORA_OPENROUTER_EXTRACTION_ROUTE", ROUTE.model_dump_json())
    enabled = Settings(
        _env_file=None,
        extraction_provider="openrouter",
        openrouter_model=ROUTE.model,
        openrouter_api_key="test-key",
    )
    assert build_extraction_provider(enabled).model_key == ROUTE.model
    disabled = Settings(
        _env_file=None, extraction_provider="openrouter", ai_extraction_enabled=False
    )
    assert isinstance(build_extraction_provider(disabled), DeterministicExtractionProvider)


@pytest.mark.parametrize(
    "field,value",
    [
        ("model", "test/other"),
        ("provider", "unapproved-service"),
        ("provider", None),
        ("model", None),
    ],
)
def test_route_mismatch_is_terminal_and_redacted(field, value):
    response = completion(candidate())
    response[field] = value
    with pytest.raises(GatewayRejected):
        extract(provider_for(lambda *args: response))
    assert "unapproved-service" not in REGISTRY.render_prometheus_text()


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_type": "unsupported_type"},
        {"confidence": 1.5},
        {"confidence": -1},
        {"confidence": True},
        {"confidence": "0.7"},
        {"payload": {"title": " ", "definition": None}},
        {"source_locator": None},
        {"source_locator": {"kind": "page", "page": 1}},
        {"source_locator": {"kind": "text_range", "start": 0, "end": 10}},
        {"source_locator": {"kind": "text_range", "start": 1, "end": 1}},
        {"tool_calls": []},
        {"source_locator": {"kind": "text_range", "start": 0, "end": 1, "xp": 1}},
    ],
)
def test_reject_whole_malformed_batch(changes):
    response = completion(candidate(), candidate() | changes)
    with pytest.raises(GatewayRejected):
        extract(provider_for(lambda *args: response))


@pytest.mark.parametrize(
    "key",
    [
        "concept_id",
        "concept_version_id",
        "due_at",
        "grade",
        "xp",
        "streak",
        "reef_health",
        "consent",
        "account_status",
        "deletion_state",
        "role",
        "tool_calls",
    ],
)
def test_model_cannot_supply_authority(key):
    item = candidate()
    item["payload"][key] = "unauthorized"
    with pytest.raises(GatewayRejected):
        extract(provider_for(lambda *args: completion(item)))


def test_request_contract_and_redacted_usage(caplog):
    payloads = []

    def post(url, payload, key, timeout):
        assert url == "https://openrouter.ai/api/v1/chat/completions"
        assert timeout == 60
        payloads.append(payload)
        return completion(candidate("private-candidate"))

    provider = provider_for(post)
    REGISTRY.reset()
    assert extract(provider)[0].payload["title"] == "private-candidate"
    [payload] = payloads
    assert payload["provider"] == {
        "only": [ROUTE.provider],
        "zdr": True,
        "data_collection": "deny",
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    assert payload["model"] == ROUTE.model and payload["max_tokens"] == 1200
    assert not {"tools", "plugins", "models", "functions"}.intersection(payload)
    fmt = payload["response_format"]["json_schema"]
    assert fmt["name"] == "extraction_v1" and fmt["strict"]
    schema = fmt["schema"]
    for obj in [schema, *schema["$defs"].values()]:
        assert obj["additionalProperties"] is False
        assert set(obj["properties"]) == set(obj["required"])
    metrics = REGISTRY.render_prometheus_text()
    for label in [ROUTE.model, "Test_Host", "ingestion-openrouter-v3", "memora_ai_tokens_total"]:
        assert label in metrics
    for private in ["Synthetic", "private-candidate", "test-key", "privacy_review"]:
        assert private not in metrics + caplog.text + repr(provider.gateway)


def test_budget_and_overrides_block_calls():
    blocked = provider_for(
        lambda *args: pytest.fail("unexpected transport"),
        budget=DailyTokenBudget(max_daily_tokens=1000),
    )
    with pytest.raises(GatewayRejected, match="budget"):
        extract(blocked)
    with pytest.raises(GatewayRejected, match="overrides"):
        blocked.gateway.invoke(
            ModelRequest(system="test", instructions="test", text_length=0), tools=["write"]
        )


@pytest.mark.parametrize("key", ["messages", "encoded_media_length", "tools"])
def test_adapter_cannot_override_provider_payload_or_accounting(key):
    with pytest.raises(ValidationError):
        ModelRequest(system="test", instructions="test", text_length=0, **{key: 100000})


@pytest.mark.parametrize("media", ["image/png", "image/jpeg"])
def test_inline_image_uses_gateway_budget_and_format(media):
    item = candidate()
    item["source_locator"] = {"kind": "page", "page": 1}

    def post(url, payload, key, timeout):
        assert "plugins" not in payload
        assert payload["messages"][1]["content"][-1] == {
            "type": "image_url",
            "image_url": {"url": f"data:{media};base64,YWJj"},
        }
        return completion(item)

    request = ModelRequest(
        system="test", instructions="test", text_length=0, file_bytes=b"abc", media_type=media
    )
    assert provider_for(post).gateway.invoke(request).candidates
    blocked = provider_for(
        lambda *args: pytest.fail("unexpected transport"),
        budget=DailyTokenBudget(max_daily_tokens=128000),
    )
    with pytest.raises(GatewayRejected, match="budget"):
        blocked.gateway.invoke(request)


@pytest.mark.parametrize(
    "media,data",
    [("image/svg+xml", b"abc"), (None, b"abc"), ("image/png", None), ("application/pdf", b"")],
)
def test_invalid_attachment_stops_before_transport(media, data):
    gateway = provider_for(lambda *args: pytest.fail("unexpected transport")).gateway
    with pytest.raises(GatewayRejected):
        gateway.invoke(
            ModelRequest(
                system="test", instructions="test", text_length=0, media_type=media, file_bytes=data
            )
        )


def test_over_budget_usage_and_missing_usage():
    response = completion(candidate())
    response["usage"]["completion_tokens"] = 1201
    with pytest.raises(GatewayRejected):
        extract(provider_for(lambda *args: response))
    response.pop("usage")
    budget = DailyTokenBudget(max_daily_tokens=10000)
    extract(provider_for(lambda *args: response, budget=budget))
    assert not budget.check_and_reserve(9999)


def test_timeout_and_no_hidden_replay():
    calls = []

    def timeout(*args):
        calls.append(args[-1])
        raise TimeoutError("secret-provider-message")

    with pytest.raises(ExtractionUnavailable) as caught:
        extract(provider_for(timeout))
    assert not isinstance(caught.value, GatewayRejected)
    assert calls == [60]
    assert "secret-provider-message" not in "".join(traceback.format_exception(caught.value))


def test_file_request_omits_original_name():
    item = candidate()
    item["source_locator"] = {"kind": "page", "page": 1}

    def post(url, payload, key, timeout):
        assert "student-name" not in json.dumps(payload)
        assert payload["plugins"] == [{"id": "file-parser", "pdf": {"engine": "native"}}]
        return completion(item)

    result = provider_for(post).extract(
        manual_text=None,
        file_bytes=b"%PDF-synthetic",
        media_type="application/pdf",
        declared_name="student-name.pdf",
        aliases=[],
    )
    assert result[0].source_locator["page"] == 1


@pytest.mark.parametrize("media", ["image/png", "application/pdf"])
def test_media_requires_separate_approval(media):
    from pydantic import SecretStr

    from memora.modules.ingestion.extraction import OpenRouterExtractionProvider

    route = ExtractionRoute.model_validate(ROUTE.model_dump(exclude={"allow_pdf", "allow_images"}))
    provider = OpenRouterExtractionProvider(
        route=route,
        api_key=SecretStr("synthetic"),
        budget=DailyTokenBudget(),
        post_json=lambda *args: pytest.fail("unapproved media sent"),
    )
    with pytest.raises(GatewayRejected, match="not approved"):
        provider.extract(
            manual_text=None,
            file_bytes=b"synthetic",
            media_type=media,
            declared_name="private-file",
            aliases=[],
        )


@pytest.mark.parametrize("status", [301, 400, 401, 403, 429, 502, 503, 504])
def test_transport_failure_policy(monkeypatch, status):
    from unittest.mock import Mock

    from memora.core import model_gateway

    connection = Mock()
    response = connection.getresponse.return_value
    response.status = status
    monkeypatch.setattr(
        model_gateway.http.client, "HTTPSConnection", lambda *args, **kwargs: connection
    )
    with pytest.raises(ExtractionUnavailable) as caught:
        extract(provider_for(model_gateway._post_json))
    assert isinstance(caught.value, GatewayRejected) == (status not in {502, 503, 504})
    response.read.assert_not_called()
    connection.request.assert_called_once()
    connection.close.assert_called_once()


@pytest.mark.parametrize(
    "usage",
    [
        {"prompt_tokens": 1, "completion_tokens": False},
        {"prompt_tokens": -1, "completion_tokens": 1},
        "bad",
    ],
)
def test_invalid_accounting_is_rejected(usage):
    with pytest.raises(GatewayRejected):
        extract(provider_for(lambda *args: completion(candidate()) | {"usage": usage}))


def test_transport_caps_body_and_rejects_duplicate_fields(monkeypatch):
    from unittest.mock import Mock

    from memora.core import model_gateway

    connection = Mock()
    response = connection.getresponse.return_value
    response.status = 200
    monkeypatch.setattr(
        model_gateway.http.client, "HTTPSConnection", lambda *args, **kwargs: connection
    )
    for content in [b"x" * (256 * 1024 + 1), b'{"model":"one","model":"two"}']:
        response.read.return_value = content
        with pytest.raises(GatewayRejected):
            extract(provider_for(model_gateway._post_json))
        response.read.assert_called_with(256 * 1024 + 1)


@pytest.mark.parametrize(
    "partial", [b"HTTP/1.1 200 OK\r\n", b"HTTP/1.1 200 OK\r\nContent-Length: 200\r\n\r\n{"]
)
@pytest.mark.parametrize("drip", [False, True])
def test_transport_interrupts_slow_response(monkeypatch, partial, drip):
    import socket
    import threading
    import time

    from memora.core import model_gateway

    client, server = socket.socketpair()
    with client, server:
        client.settimeout(3)
        server.sendall(partial)
        monkeypatch.setattr(
            model_gateway.http.client.HTTPSConnection,
            "connect",
            lambda connection: setattr(connection, "sock", client),
        )
        stop = threading.Event()

        def trickle():
            for _ in range(60 if drip else 0):
                if stop.wait(0.05):
                    return
                try:
                    server.sendall(b" ")
                except OSError:
                    return

        sender = threading.Thread(target=trickle)
        sender.start()
        try:
            started = time.monotonic()
            with pytest.raises(TimeoutError):
                model_gateway._post_json(model_gateway._ENDPOINT, {}, "synthetic", 0.2)
            assert time.monotonic() - started < 1
        finally:
            stop.set()
            sender.join()
