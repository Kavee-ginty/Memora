import json
from uuid import UUID, uuid4

import pytest
from langsmith import get_tracing_context, tracing_context
from pydantic import SecretStr, ValidationError

from gateway_fixtures import ROUTE, candidate, completion, provider_for
from memora.ai_evaluation import (
    AREAS,
    CATALOG,
    Dataset,
    Mark,
    Policy,
    Release,
    Route,
    Run,
    combine_runs,
    digest,
    main,
    promotion_failures,
    report,
)
from memora.core.ai_tracing import LangSmithExporter
from memora.core.config import LangSmithTraceSettings, Settings
from memora.core.model_gateway import GatewayRejected, ModelRequest
from memora.worker.workflows import run_ingestion


@pytest.fixture
def exporter():
    config = LangSmithTraceSettings(
        workspace_id=uuid4(), project_id=uuid4(), retention_days=30, approval_ref="test-review-1"
    )
    return LangSmithExporter("development", config, SecretStr("synthetic-fixture"))


def project_response(exporter):
    return {
        "id": str(exporter.config.project_id),
        "tenant_id": str(exporter.config.workspace_id),
        "name": "memora-development",
        "type": "PROJECT",
        "trace_tier": "LONG_LIVED",
        "longlived_ttl_days": 30,
    }


def test_grading_pairs_have_fresh_private_correlation_ids(exporter):
    from memora.core.resilience import DailyTokenBudget
    from memora.modules.questions.models import ShortAnswerText
    from memora.modules.questions.semantic import SemanticGrader
    from test_questions_grading import short_answer_snapshot
    from test_t39_semantic import CONFIG, DIRECTION, finding, reply

    payloads = []

    def post(url, payload, key, timeout):
        payloads.append(payload)
        return reply(finding("direction", DIRECTION), finding("magnitude"))

    grader = SemanticGrader(Settings(**CONFIG), None, post_json=post)
    grader.gateway.traces = exporter
    grader.gateway.budget = DailyTokenBudget()
    ids = set()
    for _ in range(2):
        grader.grade(short_answer_snapshot(), ShortAnswerText(type="short_answer", text=DIRECTION))
        provider = exporter._queue.get_nowait()
        validation = exporter._queue.get_nowait()
        assert (provider["name"], validation["name"]) == ("short_answer", "grading_validation")
        correlation = provider["extra"]["metadata"]["correlation_id"]
        assert UUID(correlation).version == 4
        assert validation["extra"]["metadata"]["correlation_id"] == correlation
        assert correlation not in json.dumps(payloads)
        assert DIRECTION not in json.dumps([provider, validation])
        ids.add(correlation)
    assert len(ids) == 2


def test_missing_usage_is_distinct_from_reported_zero(exporter):
    response = completion(candidate())
    response.pop("usage")
    gateway = provider_for(lambda *_: response).gateway
    gateway.traces = exporter
    request = ModelRequest(system="fixture", instructions="fixture", text_length=7)
    gateway.invoke(request)
    missing = exporter._queue.get_nowait()["extra"]["metadata"]
    assert missing["tokens_in"] is None and missing["tokens_out"] is None

    # A zero count is still rejected by the gateway's accounting policy.
    response["usage"] = {"prompt_tokens": 0, "completion_tokens": 0}
    with pytest.raises(GatewayRejected):
        gateway.invoke(request)
    zero = exporter._queue.get_nowait()["extra"]["metadata"]
    assert zero["tokens_in"] == zero["tokens_out"] == 0


def test_gateway_exports_allowlisted_metadata_on_success_and_rejection(exporter, monkeypatch):
    requests = []

    def transport(method, path, body=None):
        requests.append((method, path, body))
        return json.dumps({"items": [project_response(exporter)]}).encode()

    monkeypatch.setattr(exporter, "_request", transport)
    model_request = ModelRequest(
        system="synthetic-system-prompt",
        instructions="synthetic-instructions",
        notes="synthetic-private-notes",
        text_length=23,
        file_bytes=b"synthetic-private-upload",
        media_type="application/pdf",
    )
    safe = provider_for(lambda *_: completion(candidate("synthetic-private-output"))).gateway
    safe.traces = exporter
    safe.invoke(model_request)
    invalid = provider_for(lambda *_: {"error": {"message": "private-provider-body"}}).gateway
    invalid.traces = exporter
    with pytest.raises(GatewayRejected):
        invalid.invoke(model_request)
    exporter._send(exporter._queue.get_nowait())
    exporter._send(exporter._queue.get_nowait())

    assert [(method, path) for method, path, _ in requests] == [
        ("GET", f"/api/v2/sessions?id={exporter.config.project_id}"),
        ("POST", "/api/v1/runs"),
        ("POST", "/api/v1/runs"),
    ]
    ok, rejected = (call[2] for call in requests[1:])
    assert set(ok) == {
        "id",
        "trace_id",
        "dotted_order",
        "session_id",
        "name",
        "run_type",
        "start_time",
        "end_time",
        "inputs",
        "outputs",
        "error",
        "extra",
    }
    assert ok["name"] == "extraction"
    assert ok["inputs"] == ok["outputs"] == {}
    assert ok["error"] is None
    metadata = ok["extra"]["metadata"]
    assert set(metadata) == {
        "environment",
        "correlation_id",
        "model",
        "prompt_version",
        "tokens_in",
        "tokens_out",
        "latency_ms",
        "validation_outcome",
    }
    assert metadata["model"] == ROUTE.model
    assert metadata["tokens_in"] == 50 and metadata["tokens_out"] == 20
    assert metadata["validation_outcome"] == "ok"
    assert rejected["error"] == "response"
    assert "private-provider-body" not in json.dumps(requests)
    assert "synthetic-fixture" not in json.dumps(requests)
    assert "synthetic-private" not in json.dumps(requests)
    assert "synthetic-system-prompt" not in json.dumps(requests)


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": "memora-production"},
        {"tenant_id": "foreign-workspace"},
        {"trace_tier": "SHORT_LIVED"},
        {"longlived_ttl_days": 90},
    ],
)
def test_trace_export_requires_matching_environment_workspace_and_retention(
    exporter, overrides, monkeypatch
):
    def transport(method, path, body=None):
        assert method == "GET"
        return json.dumps({"items": [project_response(exporter) | overrides]}).encode()

    monkeypatch.setattr(exporter, "_request", transport)
    with pytest.raises(ValueError, match="reviewed settings"):
        exporter._send({})


@pytest.mark.parametrize("status", [401, 403])
def test_unauthorized_langsmith_key_cannot_send_a_run(exporter, status, monkeypatch):
    requests = []

    class DeniedResponse:
        def __init__(self):
            self.status = status

        def read(self, size):
            pytest.fail("The exporter must discard an unauthorized response body")

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.smith.langchain.com"

        def request(self, method, path, *, body, headers):
            requests.append((method, path))
            assert body is None
            assert headers["X-Tenant-Id"] == str(exporter.config.workspace_id)

        def getresponse(self):
            return DeniedResponse()

        def close(self):
            pass

    monkeypatch.setattr("memora.core.ai_tracing.http.client.HTTPSConnection", Connection)
    with pytest.raises(ValueError, match="^LangSmith request failed$"):
        exporter._send({})
    assert requests == [("GET", f"/api/v2/sessions?id={exporter.config.project_id}")]


@pytest.mark.parametrize(
    "mismatch",
    [None, "agent project", "workspace", "retention"],
)
def test_agent_trace_requires_an_exact_environment_and_base_retention(mismatch, monkeypatch):
    config = LangSmithTraceSettings(
        workspace_id=uuid4(),
        project_id=uuid4(),
        agent_id="memora-t41-dev",
        retention_days=14,
        approval_ref="synthetic-base-approval",
    )
    exporter = LangSmithExporter("local", config, SecretStr("synthetic-fixture"))
    requests = []
    project = {
        "id": str(config.project_id),
        "tenant_id": str(uuid4() if mismatch == "workspace" else config.workspace_id),
        "type": "AGENT",
        "trace_tier": "LONG_LIVED" if mismatch == "retention" else "SHORT_LIVED",
    }

    def request(method, path, body=None):
        requests.append((method, path))
        if path.startswith("/api/v1/sessions/resolutions?"):
            assert path.endswith("kind=AGENT&id=memora-t41-dev&environment=LOCAL")
            return json.dumps(
                {"session_id": str(uuid4() if mismatch == "agent project" else config.project_id)}
            ).encode()
        if path == f"/api/v2/sessions/{config.project_id}":
            return json.dumps(project).encode()
        return b""

    monkeypatch.setattr(exporter, "_request", request)
    if mismatch:
        with pytest.raises(ValueError, match="reviewed"):
            exporter._send({})
        assert all(method == "GET" for method, _ in requests)
    else:
        exporter._send({})
        assert requests[-1] == ("POST", "/api/v1/runs")


@pytest.mark.parametrize("timeout", [False, True])
def test_grading_disables_ambient_tracing_and_restores_caller_context(timeout):
    from memora.core.resilience import DailyTokenBudget
    from memora.modules.questions.models import ShortAnswerText
    from memora.modules.questions.semantic import SemanticGrader
    from test_questions_grading import short_answer_snapshot
    from test_t39_semantic import CONFIG, DIRECTION, finding, reply

    observed = []

    def post(url, payload, key, request_timeout):
        observed.append(get_tracing_context()["enabled"])
        if timeout:
            raise TimeoutError("synthetic provider timeout")
        return reply(finding("direction", DIRECTION), finding("magnitude"))

    grader = SemanticGrader(Settings(**CONFIG), None, post_json=post)
    grader.gateway.budget = DailyTokenBudget()
    with tracing_context(enabled=True):
        grader.grade(short_answer_snapshot(), ShortAnswerText(type="short_answer", text=DIRECTION))
        assert get_tracing_context()["enabled"] is True
    assert observed == [False]


def test_ambient_tracing_is_disabled_inside_ingestion():
    def extract():
        assert get_tracing_context()["enabled"] is False

    with tracing_context(enabled=True):
        run_ingestion(restore=lambda: "extract", extract=extract, resume=lambda: None)
        assert get_tracing_context()["enabled"] is True


def test_trace_key_is_required_for_opt_in_and_hidden(exporter):
    with pytest.raises(ValidationError, match="MEMORA_LANGSMITH_API_KEY") as error:
        Settings(_env_file=None, langsmith_trace=exporter.config, openrouter_api_key="hidden-value")
    assert "hidden-value" not in str(error.value)


@pytest.fixture
def release_evidence():
    dataset = Dataset.model_validate_json((CATALOG / "physics-v1.json").read_bytes())
    run = Run(
        dataset_digest=digest(dataset),
        evaluator="memora-ai-evaluation-v1",
        mode="measured",
        review_ref="synthetic-marks",
        routes={
            area: Route(model="synthetic/v1", prompt="demo-v1", workflow="v1") for area in AREAS
        },
        observations={
            case.id: Mark(
                checks=dict.fromkeys(case.checks, True),
                critical_error=False,
                latency_ms=1000,
                cost_microusd=1000,
            )
            for case in dataset.cases
        },
    )
    proposal = Policy.model_validate_json((CATALOG / "thresholds-v1.json").read_bytes())
    assert proposal.dataset_digest == digest(dataset)
    policy = proposal.model_copy(
        update={"approval_ref": "test-approval", "baseline_digest": digest(run)}
    )
    return dataset, policy, run


def test_gate_uses_the_reviewed_manifest(tmp_path, release_evidence, capsys):
    dataset, policy, run = release_evidence
    dataset = dataset.model_copy(update={"version": "synthetic-v2"})
    run = run.model_copy(update={"dataset_digest": digest(dataset)})
    policy = policy.model_copy(
        update={"dataset_digest": digest(dataset), "baseline_digest": digest(run)}
    )
    target = Release(approval_ref="test-only", routes=run.routes, candidate_digest=digest(run))
    args = ["gate"]
    for name, document in [
        ("policy", policy),
        ("baseline", run),
        ("candidate", run),
        ("release", target),
        ("dataset", dataset),
    ]:
        path = tmp_path / f"{name}.json"
        path.write_text(document.model_dump_json(), encoding="utf8")
        args.extend([f"--{name}", str(path)])
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["passed"]
    assert main(args[:-2]) == 1
    assert "missing approval for thresholds on this dataset" in capsys.readouterr().out


def test_gate_fails_for_missing_evidence_and_regressions(release_evidence):
    dataset, policy, baseline = release_evidence

    def evaluate(run, policy=policy):
        target = Release(
            approval_ref="test-approval", routes=run.routes, candidate_digest=digest(run)
        )
        return promotion_failures(dataset, policy, baseline, run, target)

    assert evaluate(baseline) == []
    assert evaluate(baseline, policy.model_copy(update={"approval_ref": None}))
    assert evaluate(baseline.model_copy(update={"mode": "rehearsal"}))
    observations = dict(baseline.observations)
    observations.pop("explain-energy")
    assert evaluate(baseline.model_copy(update={"observations": observations}))
    mark = baseline.observations["explain-energy"]
    observations["explain-energy"] = mark.model_copy(
        update={"checks": mark.checks | {"power": False}, "latency_ms": 1200, "cost_microusd": None}
    )
    failures = evaluate(baseline.model_copy(update={"observations": observations}))
    assert "explain-energy: previously passing case failed" in failures
    assert "explanations: missing candidate latency or cost" in failures
    observations["explain-energy"] = mark.model_copy(update={"cost_microusd": 10000})
    assert "explanations: mean_cost_microusd regressed more than 10%" in evaluate(
        baseline.model_copy(update={"observations": observations})
    )


@pytest.mark.parametrize("extra_cost, blocked", [(500, False), (501, True)])
def test_gate_compares_exact_cost_before_rounding(release_evidence, extra_cost, blocked):
    dataset, policy, run = release_evidence

    # Five explanation cases. A baseline total of 5001 allows 5501 but rejects 5502.
    def with_extra_cost(extra):
        observations = run.observations.copy()
        observations["explain-energy"] = observations["explain-energy"].model_copy(
            update={"cost_microusd": 1001 + extra}
        )
        return run.model_copy(update={"observations": observations})

    baseline = with_extra_cost(0)
    candidate = with_extra_cost(extra_cost)
    policy = policy.model_copy(update={"baseline_digest": digest(baseline)})
    target = Release(
        approval_ref="test-approval", routes=candidate.routes, candidate_digest=digest(candidate)
    )
    failures = promotion_failures(dataset, policy, baseline, candidate, target)
    assert ("explanations: mean_cost_microusd regressed more than 10%" in failures) is blocked


def test_manual_marking_is_reproducible_and_partial_credit_is_visible(capsys, release_evidence):
    dataset, _, _ = release_evidence
    source = CATALOG / "rehearsal-v1.json"
    run = Run.model_validate_json(source.read_bytes())
    result = report(dataset, run)["cases"]["explain-energy"]
    assert result["marks_earned"] == 2 and result["marks_available"] == 3
    assert result["failed_checks"] == ["power"]
    assert main(["report", str(source)]) == 0
    first = capsys.readouterr().out
    assert main(["report", str(source)]) == 0
    assert first == capsys.readouterr().out


def test_pilot_policy_blocks_promotion_of_the_single_live_observation(tmp_path, capsys):
    source = CATALOG / "measured-carts-v1.json"
    assert main(["report", str(source)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "measured"
    assert result["cases"]["grade-force-partial"]["passed"]
    assert len(result["missing_cases"]) == 27
    run = Run.model_validate_json(source.read_bytes())
    release = Release(approval_ref="test-only", routes=run.routes, candidate_digest=digest(run))
    path = tmp_path / "release.json"
    path.write_text(release.model_dump_json(), encoding="utf8")
    args = ["gate", "--baseline", str(source), "--candidate", str(source), "--release", str(path)]
    assert main(args) == 1
    assert json.loads(capsys.readouterr().out)["failures"] == ["missing approved baseline"]

    # Even a policy bound to this partial run must fail the coverage check.
    policy = Policy.model_validate_json((CATALOG / "thresholds-v1.json").read_bytes())
    bound = policy.model_copy(update={"baseline_digest": digest(run)})
    policy_path = tmp_path / "test-policy.json"
    policy_path.write_text(bound.model_dump_json(), encoding="utf8")
    assert main([*args, "--policy", str(policy_path)]) == 1
    assert json.loads(capsys.readouterr().out)["failures"] == [
        "baseline is missing measured evidence for the complete dataset"
    ]


def test_full_rehearsal_scores_all_cases_and_cannot_pass_the_release_gate(release_evidence):
    dataset, policy, baseline = release_evidence
    rehearsal = Run.model_validate_json((CATALOG / "offline-baseline-v1.json").read_bytes())
    results = report(dataset, rehearsal)
    assert results["missing_cases"] == []
    assert sum(area["passed"] for area in results["summary"].values()) == 25
    assert results["cases"]["generate-period"]["critical_error"] is True
    assert all(area["p95_ms"] is None for area in results["summary"].values())
    release = Release(
        approval_ref="test-approval", candidate_digest=digest(rehearsal), routes=rehearsal.routes
    )
    assert promotion_failures(dataset, policy, baseline, rehearsal, release) == [
        "candidate is missing measured evidence for the complete dataset"
    ]


def test_combine_runs_rejects_duplicates_and_incompatible_evidence(release_evidence):
    dataset, _, run = release_evidence

    def batch(case_id):
        return run.model_copy(update={"observations": {case_id: run.observations[case_id]}})

    partial = batch("grade-force-partial")
    full = batch("grade-force-full")
    combined = combine_runs(dataset, [partial, full], "grading-batch-review")
    assert combined.observations == partial.observations | full.observations
    assert combined.routes == {"grading": run.routes["grading"]}
    with pytest.raises(ValueError, match="multiple runs"):
        combine_runs(dataset, [partial, partial], "review")
    with pytest.raises(ValueError, match="rehearsal"):
        combine_runs(dataset, [partial, full.model_copy(update={"mode": "rehearsal"})], "review")
    alternate = Route(model="alternative/v1", prompt="demo-v1", workflow="v1")
    with pytest.raises(ValueError, match="conflicting"):
        combine_runs(
            dataset, [partial, full.model_copy(update={"routes": {"grading": alternate}})], "review"
        )
