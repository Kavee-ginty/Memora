# T41 AI evaluation and tracing

## Offline evaluation

The [Physics v1 manifest](../../../content/evaluations/physics-v1.json) has 28
synthetic cases for extraction, curriculum mapping, question generation, short-answer
grading, and explanations. Each case records a reference and the judgments to make
about the result. References to T24 use pilot item IDs and original examples.
Keep source exam files, learner data, and credentials out of evaluation artifacts.

Run from the repository root with the locked backend dependencies installed.

```powershell
$env:PYTHONPATH = "backend/src"
python -m memora.ai_evaluation case explain-energy
python -m memora.ai_evaluation report content/evaluations/rehearsal-v1.json
python -m memora.ai_evaluation report content/evaluations/offline-baseline-v1.json
```

For a manual check, use `case` to open the input and rubric. Send only the input
to the designated test implementation. Compare the response against the reference
and mark every check true or false. Record a separate critical error if the response
has a serious Physics or grounding failure the named checks miss. Store the marks
under that case ID in a local run JSON using the rehearsal file as an example. The
report shows partial credit, missing checks, failed cases, and coverage. For a new
manual question, make a local copy of the manifest, add a case with its own ID and
original question, reference, and checks, then use `--dataset` for both commands. Use
the digest printed by `case` in that trial's run JSON.

For measured runs, record the exact workflow, model, and prompt evaluated for
each area. Record elapsed wall time in integer milliseconds and total cost per
case in integer USD millionths, including retries. Attach a review reference to
the observations. Human judgment can supply scores for equivalent wording,
grounding, answerability, and ambiguity. A test adapter can supply the same named
checks when the result is deterministic. Run the same frozen cases and rubric
for each candidate model or prompt. Preserve model responses separately only
where authorized for the synthetic evaluation workspace. Reports publish scores
and safe metadata.

If the evaluated workflows produce separate case batches, combine them under
one review reference before reporting or gating. Preserve the individual run
files with the review record. The combiner rejects duplicate cases, different
dataset versions, a mixture of rehearsal and measured runs, and conflicting
model, prompt, or workflow versions for an area.

```powershell
python -m memora.ai_evaluation combine --review-ref BASELINE-REVIEW-ID extraction.json mapping.json generation.json grading.json explanations.json | Set-Content combined-baseline.json -Encoding utf8
python -m memora.ai_evaluation report combined-baseline.json
```

### Rehearsal baseline

The [worked observations](../../../content/evaluations/rehearsal-v1.json) give
the scorer a repeatable baseline for its first run. The fixture selects one case
per area and uses the following evaluated answers.

| Case | Worked observation | Report |
| --- | --- | --- |
| `extract-energy` | Energy 24 J, time 3 s, average power 8 W, and P = E/t | 2/2 |
| `map-ambiguous` | Ask what the word “period” refers to | 1/1 |
| `generate-power` | An LED uses 18 J in 6 s. What is its average power in W? Key 3 W, from E/t. | 2/2 |
| `grade-force-partial` | 1/2 for the mutual interaction. The answer omits the direction. | 2/2 rubric checks |
| `explain-energy` | Option 5. A coulomb times a volt is a joule. | 2/3. The step from J/s to W is missing. |

The report has four passing cases, one incomplete explanation, and 23 unmeasured
cases. Latency and cost are blank. Measured baseline and candidate runs on the
complete suite are required for release.

The [full offline baseline](../../../content/evaluations/offline-baseline-v1.json)
exercises all 28 checks using authored responses. Its scores validate reporting
and rubric mechanics. Provider quality, latency and pricing require separate
measured evidence. See the [T41 verification record](../../evidence/T41_AI_Evaluation_Evidence.md)
for the results and the evidence needed to close the task.

## Promotion gate

The [approved pilot policy](../../../content/evaluations/thresholds-v1.json) uses a
90% fully passing case floor per area and zero critical errors. With five or six
cases per area, the floor requires every case to pass. The [pilot approval](../../evidence/T41_AI_Evaluation_Evidence.md#t41-pilot-approval-v1)
covers these limits for Physics v1. T42 collects the complete measured baseline
and records its review before release. The gate
rejects a previously passing case failure and a p95 latency or mean unit cost
increase above 10% from the approved baseline. Latency uses nearest-rank p95 and
the displayed mean cost rounds up to integer USD millionths. The regression
check compares exact cost totals across the same complete set of cases.

Before changing the promoted model, prompt, or workflow version, run the frozen
suite against the designated non-production implementation. Record and approve
the numeric limits for the manifest digest, the measured baseline run digest,
and the candidate digest and route versions. Policy and release JSON files must
come from the approved release record. The command checks their bindings and
thresholds. The approval references identify external decisions.

```powershell
python -m memora.ai_evaluation gate --policy approved-policy.json --baseline baseline.json --candidate candidate.json --release release.json
```

For another approved dataset version, pass the same `--dataset` path to
`case`, `report`, `combine`, and `gate`. The default is Physics v1. A different
manifest requires matching policy and run digests.

The release JSON has `approval_ref`, `candidate_digest` and `routes`. It uses the
candidate's `run_digest` and exact `routes` from its report. The gate must return
exit code 0 before release. Exit 1 indicates a failed gate. Exit 2 indicates
missing or invalid input. T42 supplies integrated graph evidence.

## LangSmith access and retention

Export defaults to disabled. Obtain a recorded trace data, access, and retention
approval for the target environment before enabling it. Use separate LangSmith
workspaces and credentials for production and non-production. Provision a private
project named `memora-<environment>` for the exact Memora environment. Give
each runtime key only the permissions needed to inspect its own project and
write runs in its own workspace. Confirm a non-production credential cannot
read or write the production project. Use the approved explicit project trace
TTL and disable sharing and settings that could extend it beyond approval.
[LangSmith workspace access](https://docs.langchain.com/langsmith/administration-overview).
[LangSmith project retention fields](https://docs.langchain.com/langsmith/smith-api/sessions/create-a-project-or-experiment).

Set `MEMORA_LANGSMITH_TRACE` to JSON with `workspace_id`, `project_id`, `region`
(`us` or `eu`), `retention_days`, and `approval_ref`. Inject
`MEMORA_LANGSMITH_API_KEY` from the environment's secret manager. The exporter
checks the workspace, project ID, environment-specific name, and explicit project
retention before use and refreshes the check at most 60 seconds after a successful
verification when runs are pending. The provider enforces the configured TTL.
Leave ambient LangChain and LangSmith instrumentation disabled.

For a reviewed LangSmith agent using the 14-day Cloud base tier, add
`agent_id` to `MEMORA_LANGSMITH_TRACE` and set `retention_days` to 14. Use the
UUID of the tracing project resolved for that agent's exact runtime environment
as `project_id`. The exporter resolves the agent and checks that its project
matches the configured workspace and UUID and still uses the short-lived tier.
Keep sharing and retention-extending features disabled.
[LangSmith address resolution](https://reference.langchain.com/go/langsmith/SessionService/Resolve).
[LangSmith Cloud trace retention](https://docs.langchain.com/langsmith/fleet/essentials#traces).

Each grading attempt generates a random correlation ID shared by the provider
and validation runs. Use this metadata field to match the two records. Missing
provider token counts appear as null. Local validation uses zero tokens.

Exporter failures pause delivery for 60 seconds, with safe warnings. A full queue
drops traces so feedback and ingestion can continue. Verify with synthetic input
that runs contain only approved operational fields and the workspace does not make
them public. If settings drift or access is withdrawn, remove the opt-in setting,
restart the service, and review the private project. The application leaves
LangSmith permissions and retention changes to the operator.
