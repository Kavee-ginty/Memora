# T39 semantic short-answer evaluation

Branch `task/T39-semantic-grading` starts from `a74e5e4` with T12, T13 and
T33 complete. Scope follows PRD 018–021, TRD §§4, 10.1 and 12, schema §11,
API §§13 and 15, flow §10 and UI/UX §§9.13–9.14.

## Operating conditions

Keep `MEMORA_AI_SHORT_ANSWER_ENABLED=false` until the provider, evaluation
quality and launch decision are approved. No credentials or live routes
are included in this change. Set a reviewed text-only
`MEMORA_OPENROUTER_GRADING_ROUTE` with the exact model ID, provider slug,
provider response name and privacy review reference. Its JSON fields are
`model`, `provider`, `provider_name` and `privacy_review`. Media is disabled.
The extraction route does not authorize grading. Follow the existing
[gateway runbook](../operations/runbooks/T32_Model_Gateway.md) for key
management, zero retention, the daily budget and incident response.

The API process needs its existing database URL, backend OpenRouter key
and approved `MEMORA_CONSENT_MODEL_PROCESSING_VERSION`. Enable the flag
only for clients that understand the updated mission manifest. Restart
the API after configuration changes. Turning the flag off stops selection
of new short answers. Already pinned items keep the local phrase matcher.
The planner budgets 90 seconds for a short answer, matching numeric items.

## Execution and replay

1. Require the current user's model-processing grant for the configured
   version before selecting a short answer and again before dispatch.
   Check ownership, operation ID, mission state, current item and question
   version first. MCQ, diagrams and numeric responses bypass the graph.
2. Release the transaction during the single synchronous gateway request.
   The graph sends a normalized answer and rubric claims with the question.
   It keeps raw answer text out of graph state, logs and checkpoints.
   The five-second provider timeout bounds the call. There is no automatic
   retry. The existing gateway applies the daily budget and circuit breaker.
3. Require one finding per claim, exact unique citations in normalized text
   and rubric support. Reject conflicting or unsupported output. Stored
   contradiction phrases take precedence. The server computes coverage
   from required weights, applies the pinned threshold and caps confidence
   at 0.30 or the lower rubric ceiling. This is below the current memory
   damping floor of 0.35. Ungradable events are ineligible for memory updates
   and return `confirm_or_appeal` through the existing result contract.
4. Recheck mission and rubric identity and consent before writing. A revoked
   grant discards remote evidence. An already committed operation returns
   its original result. Simultaneous first submissions may make overlapping
   provider requests, but only one attempt, grade and event can commit.
5. For audit, use `replay_grade` with the original attempt, pinned snapshot
   and `grading_results.evidence_payload.semantic`. The stored evidence
   includes the evaluator and rubric versions, request status, route and
   validated citation offsets. Replay reconstructs citations from the
   authorized answer and requires no provider call. The original answer
   remains in the existing attempt record. No database migration is required.

## Synthetic cases

| Case | Expected behavior |
| --- | --- |
| Velocity includes direction and magnitude | Both equally weighted claims receive credit. |
| Velocity includes direction | Only the direction claim receives credit. |
| Velocity has no direction | A stored contradiction produces misconception feedback even if the provider misses it. |
| Resultant force equals zero | The matching net-force claim can be supported. |
| Reversed inequality or inverted formula | Shared vocabulary alone cannot establish support. |
| Unsupported quote, invented claim, duplicate finding or score field | Reject the proposal and withhold unsupported credit. |
| Embedded instruction to award marks | Stop before dispatch and return an uncertain result. |
| Provider timeout | Reuse unambiguous deterministic evidence when available. Otherwise offer confirmation or appeal. |
| Wrong owner or withdrawn consent | Block unauthorized access or use local evaluation without sending an answer. |

These are synthetic software checks. Independent academic review, provider
accuracy and confidence calibration remain unverified. Conservative term
matching may defer valid alternative wording, and quoted terms alone cannot
prove every scientific relationship. T41 owns broader evaluation gates.

## Local verification

Ran on the designated local PostgreSQL test database with synthetic provider
transports. The database was reset after confirming it was idle and contained
test fixtures. The seven local Physics source files passed inventory checks.

| Command | Result |
| --- | --- |
| `python -m pytest tests/test_migrations.py --tb=short` in backend | 15 passed |
| `python -m pytest tests --ignore=tests/test_migrations.py --tb=short -rs` in backend | 976 passed, no skips, including MCQ and numeric regression tests |
| `python -m ruff check backend` and `python -m ruff format --check backend` | Passed |
| `python tools/contracts/generate_contracts.py --write` then `--check` | OpenAPI and generated Dart client agree |
| `dart analyze --no-fatal-warnings` in the generated client | Existing 29 warnings match the CI baseline |
| `dart analyze --fatal-infos` and `dart test -r expanded` in the client contract tests | Clean analysis and 19 passed, including short-answer serialization |
