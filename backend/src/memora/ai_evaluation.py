"""Local reporting and promotion checks for reviewed AI evaluation observations."""

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

Area = Literal["extraction", "mapping", "generation", "grading", "explanations"]
AREAS: tuple[Area, ...] = ("extraction", "mapping", "generation", "grading", "explanations")
EVALUATOR = "memora-ai-evaluation-v1"
CATALOG = Path(__file__).resolve().parents[3] / "content" / "evaluations"
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,95}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]
NonNegative = Annotated[int, Field(ge=0, le=2**53 - 1)]


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Check(Document):
    description: Text
    critical: bool = False


class Case(Document):
    id: Identifier
    area: Area
    source: Identifier
    input: Text
    reference: Text
    checks: dict[Identifier, Check] = Field(min_length=1)


class Dataset(Document):
    version: Identifier
    cases: list[Case] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self) -> "Dataset":
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("duplicate case IDs")
        return self


class Route(Document):
    model: Identifier
    prompt: Identifier
    workflow: Identifier


class Mark(Document):
    checks: dict[Identifier, bool]
    critical_error: bool
    latency_ms: NonNegative | None = None
    cost_microusd: NonNegative | None = None


class Run(Document):
    dataset_digest: Identifier
    evaluator: Literal["memora-ai-evaluation-v1"]
    mode: Literal["rehearsal", "measured"]
    review_ref: Identifier
    routes: dict[Area, Route]
    observations: dict[Identifier, Mark] = Field(min_length=1)


class Limits(Document):
    min_quality_percent: int = Field(gt=0, le=100)
    max_p95_ms: int = Field(gt=0)
    max_mean_cost_microusd: NonNegative


class Policy(Document):
    version: Identifier
    dataset_digest: Identifier
    evaluator: Literal["memora-ai-evaluation-v1"]
    approval_ref: Identifier | None = None
    baseline_digest: Identifier | None = None
    limits: dict[Area, Limits]


class Release(Document):
    approval_ref: Identifier
    routes: dict[Area, Route]
    candidate_digest: Identifier


def digest(document: Document) -> str:
    data = json.dumps(
        document.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(data.encode()).hexdigest()


def report(dataset: Dataset, run: Run) -> dict:
    if run.dataset_digest != digest(dataset):
        raise ValueError("run does not identify this dataset version")
    cases = {case.id: case for case in dataset.cases}
    if run.observations.keys() - cases.keys():
        raise ValueError("run has unknown cases")

    results = {}
    for case_id, mark in sorted(run.observations.items()):
        case = cases[case_id]
        if mark.checks.keys() != case.checks.keys() or case.area not in run.routes:
            raise ValueError("case is missing rubric marks or route metadata")
        failed = [name for name, passed in sorted(mark.checks.items()) if not passed]
        results[case_id] = {
            "area": case.area,
            "passed": not failed and not mark.critical_error,
            "marks_earned": len(mark.checks) - len(failed),
            "marks_available": len(mark.checks),
            "failed_checks": failed,
            "critical_error": mark.critical_error
            or any(case.checks[name].critical for name in failed),
        }

    summary = {}
    for area in AREAS:
        area_ids = [case_id for case_id, result in results.items() if result["area"] == area]
        count = len(area_ids)
        if not count:
            continue
        marks = [run.observations[case_id] for case_id in area_ids]
        times = sorted(mark.latency_ms for mark in marks if mark.latency_ms is not None)
        costs = [mark.cost_microusd for mark in marks if mark.cost_microusd is not None]
        passed = sum(results[case_id]["passed"] for case_id in area_ids)
        summary[area] = {
            "count": count,
            "passed": passed,
            "quality_percent": passed * 100 / count,
            "critical_errors": sum(results[case_id]["critical_error"] for case_id in area_ids),
            "p95_ms": times[(95 * count + 99) // 100 - 1] if len(times) == count else None,
            "total_cost_microusd": sum(costs) if len(costs) == count else None,
            "mean_cost_microusd": (
                (sum(costs) + count - 1) // count if len(costs) == count else None
            ),
        }
    return {
        "dataset_version": dataset.version,
        "dataset_digest": run.dataset_digest,
        "run_digest": digest(run),
        "evaluator": run.evaluator,
        "mode": run.mode,
        "review_ref": run.review_ref,
        "routes": {area: route.model_dump() for area, route in run.routes.items()},
        "missing_cases": sorted(cases.keys() - results.keys()),
        "summary": summary,
        "cases": results,
    }


def combine_runs(dataset: Dataset, runs: Sequence[Run], review_ref: str) -> Run:
    """Build one consistently versioned evaluation from separately reviewed case batches."""
    if not runs:
        raise ValueError("at least one run is required")
    case_areas = {case.id: case.area for case in dataset.cases}
    first = runs[0]
    routes = {}
    observations = {}
    for run in runs:
        report(dataset, run)
        if run.mode != first.mode:
            raise ValueError("measured and rehearsal runs cannot be combined")
        if run.observations.keys() & observations.keys():
            raise ValueError("a case was recorded in multiple runs")
        for area in {case_areas[case_id] for case_id in run.observations}:
            route = run.routes[area]
            if area in routes and routes[area] != route:
                raise ValueError("an area has conflicting model, prompt or workflow versions")
            routes[area] = route
        observations.update(run.observations)
    return Run(
        dataset_digest=first.dataset_digest,
        evaluator=first.evaluator,
        mode=first.mode,
        review_ref=review_ref,
        routes=routes,
        observations=observations,
    )


def promotion_failures(
    dataset: Dataset, policy: Policy, baseline: Run, candidate: Run, target: Release
) -> list[str]:
    if not policy.approval_ref or policy.dataset_digest != digest(dataset):
        return ["missing approval for thresholds on this dataset"]
    if policy.baseline_digest != digest(baseline):
        return ["missing approved baseline"]
    if target.candidate_digest != digest(candidate) or target.routes != candidate.routes:
        return ["release approval does not match candidate evidence"]
    if set(policy.limits) != set(AREAS):
        return ["missing task thresholds"]

    baseline_report = report(dataset, baseline)
    candidate_report = report(dataset, candidate)
    for label, run_report in (("baseline", baseline_report), ("candidate", candidate_report)):
        if (
            run_report["mode"] != "measured"
            or run_report["missing_cases"]
            or set(run_report["summary"]) != set(AREAS)
        ):
            return [f"{label} is missing measured evidence for the complete dataset"]

    failures = []
    for case_id, previous_case in baseline_report["cases"].items():
        if previous_case["passed"] and not candidate_report["cases"][case_id]["passed"]:
            failures.append(f"{case_id}: previously passing case failed")
    for area in AREAS:
        limits = policy.limits[area]
        previous = baseline_report["summary"][area]
        current = candidate_report["summary"][area]
        for label, metrics in (("baseline", previous), ("candidate", current)):
            if metrics["p95_ms"] is None or metrics["mean_cost_microusd"] is None:
                failures.append(f"{area}: missing {label} latency or cost")
                continue
            if metrics["critical_errors"]:
                failures.append(f"{area}: {label} has critical errors")
            if label == "candidate":
                if metrics["quality_percent"] < limits.min_quality_percent:
                    failures.append(f"{area}: below quality floor")
                if metrics["p95_ms"] > limits.max_p95_ms:
                    failures.append(f"{area}: above latency limit")
                if metrics["mean_cost_microusd"] > limits.max_mean_cost_microusd:
                    failures.append(f"{area}: above cost limit")

        if current["passed"] < previous["passed"]:
            failures.append(f"{area}: quality regression")
        # Both runs cover the same cases, so totals compare the exact means.
        for metric, field in (("p95_ms", "p95_ms"), ("mean_cost_microusd", "total_cost_microusd")):
            old_value, new_value = previous[field], current[field]
            if old_value is not None and new_value is not None and new_value * 10 > old_value * 11:
                failures.append(f"{area}: {metric} regressed more than 10%")
    return failures


def _read[T: Document](model: type[T], path: Path) -> T:
    def unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate document field")
        return result

    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_pairs)
    return model.model_validate(data)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    case_parser = commands.add_parser("case", help="Show an evaluation case and its marking points")
    case_parser.add_argument("id")
    report_parser = commands.add_parser("report", help="Score recorded observations offline")
    report_parser.add_argument("run", type=Path)
    combine = commands.add_parser("combine", help="Combine separately recorded case batches")
    combine.add_argument("--review-ref", required=True)
    combine.add_argument("runs", nargs="+", type=Path)
    for command in (case_parser, report_parser, combine):
        command.add_argument("--dataset", type=Path, default=CATALOG / "physics-v1.json")
    gate = commands.add_parser("gate", help="Fail unless the full reviewed promotion gate passes")
    gate.add_argument("--policy", type=Path, default=CATALOG / "thresholds-v1.json")
    gate.add_argument("--baseline", type=Path, required=True)
    gate.add_argument("--candidate", type=Path, required=True)
    gate.add_argument("--release", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        dataset = _read(Dataset, getattr(args, "dataset", CATALOG / "physics-v1.json"))
        if args.command == "case":
            case = next((case for case in dataset.cases if case.id == args.id), None)
            if case is None:
                parser.exit(2, "Unknown evaluation case.\n")
            output = {
                "case": case.model_dump(),
                "dataset_digest": digest(dataset),
                "evaluator": EVALUATOR,
            }
        elif args.command == "report":
            output = report(dataset, _read(Run, args.run))
        elif args.command == "combine":
            output = combine_runs(
                dataset, [_read(Run, path) for path in args.runs], args.review_ref
            ).model_dump(mode="json")
        else:
            failures = promotion_failures(
                dataset,
                _read(Policy, args.policy),
                _read(Run, args.baseline),
                _read(Run, args.candidate),
                _read(Release, args.release),
            )
            print(json.dumps({"passed": not failures, "failures": failures}, indent=2))
            return int(bool(failures))
    except (OSError, ValueError, ValidationError, RecursionError):
        parser.exit(
            2, "Evaluation evidence is missing, malformed, or does not match the dataset.\n"
        )
    print(json.dumps(output, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
