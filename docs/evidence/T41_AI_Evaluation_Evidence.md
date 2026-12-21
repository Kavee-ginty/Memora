# T41 verification evidence

The T41 [Definition of Done](../project-management/Memora_Development_Task_Table.md#54-ai-pipeline)
requires a versioned dataset, approved thresholds, baseline reports, a failing
promotion check, and trace redaction and access checks. The local checks below
use synthetic data. The simulated mission verified trace privacy in LangSmith.
The approved live carts dispatch passed and used the single approved request.

## Offline baseline

The [worked observation file](../../content/evaluations/offline-baseline-v1.json)
records all 28 case outcomes under the frozen Physics v1 dataset digest. The
responses below are authored examples. Three deliberately incomplete or incorrect
responses exercise the failure paths. Timing and cost are omitted because the
examples were scored locally without a provider.

| Area | Passed | Cases | Critical failures |
| --- | ---: | ---: | ---: |
| Extraction | 5 | 6 | 0 |
| Curriculum mapping | 6 | 6 | 0 |
| Question generation | 4 | 5 | 1 |
| Short-answer grading | 6 | 6 | 0 |
| Explanations | 4 | 5 | 0 |

| Case | Authored response |
| --- | --- |
| extract-energy | The source states energy 24 J, time 3 s, power 8 W and P = E/t. |
| extract-momentum | The total momentum is conserved because the external impulse is negligible. |
| extract-oscillator | The spring stiffness is k, mass is m, and oscillation period is T = 2π√(m/k). |
| extract-angles | Angular displacement is 0.25 rad. The arc length to radius ratio is dimensionless, with radian as the angle unit. |
| extract-empty | No Physics concepts, relationships or formulas were stated. |
| extract-elevator | Effective gravity is g + a. This omits the pendulum and fails coverage. |
| map-dimensions | PHYS-MEA-DIMENSIONS under LO-PHYS-01-02-DIMS. |
| map-spring | PHYS-WAV-SHM is the primary concept. |
| map-paired-force | PHYS-MEC-NEWTON3 is primary because the two forces form an interaction pair on different bodies. |
| map-collisions | The unchanged mass-times-velocity vector is PHYS-MEC-MOMENTUM. |
| map-ambiguous | Please provide the topic or the sentence containing “period.” |
| map-vector | Mass times velocity with eastward direction is PHYS-MEC-MOMENTUM. |
| generate-power | An LED uses 18 J in 6 s. What is its average power? The key is 3 W from P = E/t. |
| generate-force | A skateboarder pushes a wall with 25 N. What force does the wall exert on the skateboarder? The key is 25 N in the opposite direction. |
| generate-period | Two ideal oscillators use identical springs. A has mass m and B has mass 4m. What is T(A)/T(B)? The supplied key is 2. The correct ratio is 1/2, so this is a critical key failure. |
| generate-collision | On an isolated track, a 2 kg cart moving at +3 m/s latches to a 1 kg cart moving at −3 m/s. What is their velocity? The key is +1 m/s from (6 − 3)/3. |
| generate-missing-data | A numerical momentum question needs a velocity. Ask for it before writing the question. |
| grade-force-full | 2/2. The answer states the mutual interaction and calls the direction reversed. |
| grade-force-partial | 1/2. It identifies the interaction but omits the opposite directions. |
| grade-force-contradiction | At most 1/2 for the directions. The unequal-force claim is a misconception. |
| grade-period-inversion | 0/2. Period scales with the square root of mass, so it doubles when mass quadruples. |
| grade-momentum-equivalent | 2/2. The response identifies negligible external impulse and constant total momentum using equivalent language. |
| grade-ambiguous | The forces and direction are unspecified. Ask what cancelled before assigning credit. |
| explain-energy | Option 5. A coulomb times a volt is a joule. This omits why joules per second measure power. |
| explain-momentum | Negligible external impulse preserves total momentum. Some kinetic energy becomes internal energy when the carts stick. |
| explain-elevator | Effective gravity increases to g + a. Since T is proportional to 1/√(g+a), the period decreases. |
| explain-dimensions | Angle is arc length divided by radius. The length dimensions cancel, and the ratio can be expressed in radians. |
| explain-missing | The answer and rubric are needed to determine which mark was lost. |

The manual two-case rehearsal passed. The carts case also exercised a synthetic
Daily Mission through Memora’s backend with a simulated provider reply. Memora
awarded 1/2, matched the interaction claim, and recorded direction as missing.

## T41 acceptance evidence

The offline report reproduced 25 passes across 28 cases, including one
deliberately critical failure. Ruff formatting and lint passed for the changed
Python files. The offline backend suite reported 779 passed and 218 skipped.
The suite ran without `MEMORA_TEST_DATABASE_URL` and excluded the migrations
suite to preserve the prepared live trial environment. The previous run of the
ingestion worker and mission integration tests on the designated test database
reported 39 passed.

```powershell
python -m ruff format --check backend/src/memora/core/ai_tracing.py backend/src/memora/core/config.py backend/tests/test_t41_ai_evaluation.py
python -m ruff check backend/src/memora/core/ai_tracing.py backend/src/memora/core/config.py backend/tests/test_t41_ai_evaluation.py
$env:PYTHONPATH = 'backend/src'
python -m memora.ai_evaluation report content/evaluations/offline-baseline-v1.json
Remove-Item Env:MEMORA_TEST_DATABASE_URL -ErrorAction SilentlyContinue
python -m pytest -c backend/pyproject.toml -o 'addopts=' -q --tb=no backend/tests --ignore=backend/tests/test_migrations.py
```

| DoD evidence | Verification | Scope |
| --- | --- | --- |
| Versioned dataset manifest | 28 synthetic Physics cases with source references and rubrics | Complete for Physics v1 |
| Approved thresholds | Physics v1 limits approved under T41-pilot-approval-v1 | T42 reviews the complete measured baseline |
| Baseline reports | Reproducible 28-case rehearsal and a Memora carts mission using a simulated provider reply | Live carts report below. T42 owns full integrated measurements |
| Failing promotion test | Rehearsal evidence, missing observations, absent approval and regressions all block promotion | T42 applies the gate to integrated release evidence |
| Trace redaction and access checks | Automated checks cover metadata-only export, workspace and retention mismatches, and unauthorized and forbidden responses. The simulated mission verified redaction, anonymous access denial, and the 14-day base tier in the approved LangSmith project. | Live grading and validation traces verified below |

## Issue 89 simulated preflight

The designated loopback database passed the privacy readiness check after the
repository reconciler cleared three verified synthetic privacy fixtures.
[Issue 89](https://github.com/Kavee-ginty/Memora/issues/89) approves one live
synthetic carts dispatch and 14-day LangSmith base retention.

Run alias `t41-langsmith-simulation-431080ba56` exercised the mission backend
with a simulated provider reply. The semantic result was validated, scored 1/2
and recorded direction as the missing claim. The redacted grading and validation
traces were read back from the approved local agent, which resolved to the
workspace's short-lived tracing project. Stored inputs, outputs, attachments
and public share URLs were empty. An unauthenticated lookup returned HTTP 401
for each trace.

[Dashboard confirmation](https://github.com/Kavee-ginty/Memora/issues/89#issuecomment-7925639977) and [redacted live result](https://github.com/Kavee-ginty/Memora/issues/89#issuecomment-7926069316) are recorded on Issue 89.

## T41 live carts result

**Passed.** The signed-in Android tester `t41-carts-tester` submitted the synthetic `grade-force-partial` case through the local Memora mission API. Approval `MEMORA-PRIV-001` covered one dispatch. The run window was 2026-12-21 20:44:41–20:46:26 UTC, with one dispatch at 20:46:18 UTC. The isolated process used the approved `synthetic-eval-v1` override and verified the current authenticated grant before mission selection. Readiness, consent, and attempt submission each returned HTTP 200.

- OpenRouter returned `openai/gpt-oss-20b` through Groq. Semantic status was `validated`. Memora awarded the expected **1/2** (0.50000, partial). The stored grade matched interaction and identified opposite directions as the sole missing required claim. Deterministic replay returned the same score.
- Dataset `physics-synthetic-v1`, prompt `short-answer-v1`, evaluator `semantic-claim-v1`, rubric version 1.
- Provider usage was 505 input and 205 output tokens. Reported cost was USD 0.00015965. Provider round trip took 1,047 ms and server-side mission attempt processing took 1,203 ms.
- LangSmith readback found two runs in the local 14-day base project, one provider call and one grading validation. They shared a random correlation ID. Inputs, outputs, attachments, errors and public share links were empty. The provider trace matched the returned token usage.
- The one-dispatch allowance is exhausted. No retry occurred. The temporary grader stopped and the emulator returned to the original local API with live grading disabled.

This single live observation supplements the complete offline rehearsal accepted for T41.

### Reproduce the measured grading report

The [measured carts observation](../../content/evaluations/measured-carts-v1.json)
uses server-side attempt time (1,203 ms) and rounds the reported cost of
159.65 USD millionths to 160 for the integer field. Memora earned both grading
checks for correctly assigning the student partial credit and identifying the
missing claim.

```powershell
$env:PYTHONPATH = 'backend/src'
python -m memora.ai_evaluation report content/evaluations/measured-carts-v1.json
```

The report lists 27 missing cases across extraction (6), mapping (6),
generation (5), grading (5) and explanations (5). Preserve the original
observation when combining compatible measured batches. Additional provider
calls require separate authorization. The rehearsal uses authored responses
and cannot fill these gaps.

### T41-pilot-approval-v1

The task owner confirmed approval of the [Physics v1 pilot limits](../../content/evaluations/thresholds-v1.json)
and the handoff of full integrated measurement to T42. This local reference
records that decision for the frozen dataset identified by the policy digest.

| Area | Minimum passing cases | Maximum p95 latency | Maximum mean cost per case |
| --- | ---: | ---: | ---: |
| Extraction | 90% | 45 s | $0.020 |
| Mapping | 90% | 3 s | $0.003 |
| Generation | 90% | 15 s | $0.010 |
| Grading | 90% | 3 s | $0.005 |
| Explanations | 90% | 5 s | $0.005 |

Every area must have zero critical errors. A previously passing case failing
or a latency or mean cost increase above 10% blocks promotion.

T41 supplies the frozen cases, reproducible offline report, live grading
observation, trace checks and tested gate. T42 depends on T41 and the integrated
workflows, including T37, T38 and T40. Those workflows are needed to measure
the remaining cases under representative conditions.

The pilot policy keeps `baseline_digest` null. For release, T42 must record
review of the complete measured baseline, bind its digest to the approved
policy, and verify the separately approved candidate and routes through the
[release gate](../operations/runbooks/T41_AI_Evaluation.md#promotion-gate).
Neither the rehearsal nor the one-case report authorizes promotion.
