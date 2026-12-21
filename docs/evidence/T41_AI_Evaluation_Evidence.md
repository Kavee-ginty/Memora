# T41 verification evidence

The T41 [Definition of Done](../project-management/Memora_Development_Task_Table.md#54-ai-pipeline)
requires a versioned dataset, approved thresholds, baseline reports, a failing
promotion check, and trace redaction and access checks. The local checks below
use synthetic data. The simulated mission verified trace privacy in LangSmith.
The live provider dispatch remains pending.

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

## Checks and remaining evidence

The offline report reproduced 25 passes across 28 cases, including one
deliberately critical failure. Ruff formatting and lint passed for the changed
Python files. The offline backend suite reported 775 passed and 218 skipped.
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

| DoD evidence | Local evidence | Remaining evidence |
| --- | --- | --- |
| Versioned dataset manifest | 28 synthetic Physics cases with source references and rubrics | Complete for Physics v1 |
| Approved thresholds | Draft quality, latency and cost limits checked by the gate | Record the approval against the measured baseline |
| Baseline reports | Reproducible 28-case rehearsal and a Memora carts mission using a simulated provider reply | Capture real non-production runs, including latency and cost |
| Failing promotion test | Rehearsal evidence, missing observations, absent approval and regressions all block promotion | Run the gate against the reviewed measured release record |
| Trace redaction and access checks | Automated checks cover metadata-only export, workspace and retention mismatches, and unauthorized and forbidden responses. The simulated mission verified redaction, anonymous access denial, and the 14-day base tier in the approved LangSmith project. | Verify the redacted trace for the single live grading dispatch |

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

The [live preflight update](https://github.com/Kavee-ginty/Memora/issues/89#issuecomment-7925448457)
records HTTP 200 readiness, an active `synthetic-eval-v1` grant for the
designated tester, Groq route eligibility, and the configured key's effective
zero data retention and disabled training. The dashboard confirmation for the
key's guardrail assignment and disabled prompt and response logging and data
sharing is pending. Zero live dispatches have been used.

Before the live dispatch, recheck the grant through the authenticated Memora
consent API and use a fresh mission attempt and operation ID. Record the
validated score, missing rubric claim, actual route, versions, usage, latency,
cost, deterministic replay result, and trace privacy. Record unavailable fields
as such. If the dispatch fails or falls back to local grading, record the
outcome and stop. Disable live grading after the attempt and post the redacted
result on Issue 89.

For the measured release record, T42 applies the gate to the integrated
workflows after the dependent graph work. Keep threshold approval and trace
verification with that release record.
