# T41 verification evidence

The T41 [Definition of Done](../project-management/Memora_Development_Task_Table.md#54-ai-pipeline)
requires a versioned dataset, approved thresholds, baseline reports, a failing
promotion check, and trace redaction and access checks. The local checks below
use synthetic data. The live provider and LangSmith checks remain pending.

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

| DoD evidence | Local evidence | Remaining evidence |
| --- | --- | --- |
| Versioned dataset manifest | 28 synthetic Physics cases with source references and rubrics | Complete for Physics v1 |
| Approved thresholds | Draft quality, latency and cost limits checked by the gate | Record the approval against the measured baseline |
| Baseline reports | Reproducible 28-case rehearsal and a Memora carts mission using a simulated provider reply | Capture real non-production runs, including latency and cost |
| Failing promotion test | Rehearsal evidence, missing observations, absent approval and regressions all block promotion | Run the gate against the reviewed measured release record |
| Trace redaction and access checks | Metadata-only payload, foreign workspace, retention mismatch, unauthorized and forbidden responses covered offline | Verify the approved live project, separate workspace access and actual retention |

The workstation has a designated local test database. It does not have an
approved live OpenRouter grading or extraction route configured, or a LangSmith
workspace and credential configured. When available, rerun the carts mission
with the live test route first. For a complete measured release record, T42
applies the gate to the four integrated workflows after the dependent graph work.
Keep the threshold approval and trace access evidence with the release record.
