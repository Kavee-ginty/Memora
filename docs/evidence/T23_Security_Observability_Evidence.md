# T23 Security & Observability Evidence

**Task:** T23 — Observability and security hardening  
**Branch:** `task/T23-security-observability`  
**Owner:** Dima

## 1. Threat-Model Control Mapping (TRD §14.4)

| Threat | Implemented Control | Evidence |
| --- | --- | --- |
| Cross-user data access | Server-derived `AuthContext`, `memora_api`/`memora_worker` RLS scoping, `audit_events` ownership logging | `test_identity.py`, `test_privacy_api.py`, `test_migrations.py` |
| Malicious document | Magic bytes, SHA-256, PDF active-content (`/JS`, `/Launch`, `/OpenAction`, `/Encrypt`), page count, zlib bomb, PNG/JPEG dimension bounds | `test_security_rate_limit_and_uploads.py`, `test_ingestion_validation.py` |
| Prompt injection | Control-byte stripping, `<untrusted_student_notes>` framing, strict schema key allowlist, rubric phrase grounding | `test_security_rate_limit_and_uploads.py`, `test_questions_grading.py` |
| Question poisoning | Versioned provenance hashes, expert and teacher precedence, immutable report provenance | `test_questions_models.py`, `test_question_db_contracts.py`, `test_pilot_content_validation.py` |
| Token / secret theft | `RedactingJsonFormatter`, `RedactingFilter`, `SecretStr(repr=False)`, validation telemetry input omission, HTTPS/CORS enforcement | `test_observability_logging_telemetry.py`, `test_security_resilience_and_audit.py`, `test_config.py` |
| Silent retention | `privacy/storage.py` absence verification, `audit_events` append-only records, stuck-deletion alert rule | `alerts.yml`, `T23_Operational_Runbooks.md`, `test_privacy_api.py` |
| Cost denial | Operation-cost rate limiting (`429` + `Retry-After`), `DailyTokenBudget`, OpenRouter/FCM/S3/Supabase circuit breakers & kill-switches | `test_security_rate_limit_and_uploads.py`, `test_security_resilience_and_audit.py` |

## 2. Telemetry & Operations Artifacts (TRD §17.1, DoD §5.3)

* Signals implemented in `backend/src/memora/core/telemetry.py`: API, Jobs, Database, AI, Learning (anonymized bands), Security.
* Alert rules: `infra/observability/alerts.yml`.
* Dashboard definition: `infra/observability/dashboard.json`.
* Runbooks: `docs/operations/runbooks/T23_Operational_Runbooks.md`.
* Study note: `docs/learning/T23_Study_Note.md`.

## 3. Original PR verification before the follow-up changes

* `python -m ruff format --check backend` & `python -m ruff check backend`: passed (`183` files clean).
* `pytest backend/tests --ignore=backend/tests/test_migrations.py`: **573 passed, 200 skipped** (without `MEMORA_TEST_DATABASE_URL`).
* PostgreSQL migration & DB contract suite (`MEMORA_TEST_DATABASE_URL` against `pgvector/pgvector:pg16`, fresh `memora_migration_test`): **107 passed** (`test_migrations.py`, `test_question_db_contracts.py`, `test_profile_preferences.py`, `test_privacy_db_contracts.py`, `test_security_resilience_and_audit.py`, `test_observability_logging_telemetry.py`, `test_security_rate_limit_and_uploads.py`, `test_ingestion_updates.py`, `test_ingestion_commit.py`, `test_ingestion_worker.py`, `test_ingestion_integration.py`).
* All T23-specific tests (`test_observability_logging_telemetry.py`, `test_security_rate_limit_and_uploads.py`, `test_security_resilience_and_audit.py` with `MEMORA_TEST_DATABASE_URL`): **22 passed**.
* `pytest backend/tests/test_openapi_artifact.py backend/tests/test_openapi_contract.py`: **39 passed** (no OpenAPI contract drift).
* `docker compose --env-file .env.example -f infra/compose.yaml config --quiet`: valid.
* `docker build -t memora-backend:t23-check backend`: succeeded.
* `pip-audit` (`requirements.lock` and `requirements-dev.lock` with `--require-hashes --strict`): **No known vulnerabilities found**.
* `gitleaks dir --redact` across T23 source, tests, observability configs, and docs: **no leaks found**.
* `trivy fs` on `backend` (`vuln,secret`, `HIGH,CRITICAL`, `--ignore-unfixed`) and `trivy image` on `memora-backend:t23-check`: **0 vulnerabilities, 0 secrets**.
* Note on existing suite isolation: in `test_notification_service.py`, `test_restore_reconciles_delivery_rows_without_other_learner_data` passes in isolation and fails (`2 == 1`) when run in the same session after an earlier test that leaves a deleted user row; left untouched as outside the T23 boundary.


## 4. PR 72 follow-up verification

The follow-up uses the T23 branch with develop through `d62e075`. These local checks
supplement the original CI run. The status remains In Progress pending review and merge.

| Gate | Reproducible evidence |
| --- | --- |
| API §§18–19, TRD §14 | `test_security_rate_limit_and_uploads.py` exercises matched operation categories, independent validated identities and 429 headers. `test_api_journey.py` verifies the normal multi-user journey. |
| TRD §§14,16, Schema §§13,16–17 | `test_security_resilience_and_audit.py` covers nested metadata rejection, persisted redaction and disabled dispatch. `test_migrations.py` covers reservation and settlement replay, role checks and migration reversal on empty history. |
| Upload boundaries | `test_t23_screen.py` exercises a simulated ClamAV stream, malformed inputs, timeout and unavailable scanner. Linux requires the real socket described in the runbook. |
| TRD §17 | `test_t23_export.py` scrapes loopback metrics, receives an OTLP JSON span at a test HTTP receiver and checks UUID correlation and redaction. Database aggregate sampling has a synthetic result test and a real PostgreSQL query check. |
| Failure handling | `test_t23_outages.py` injects SQLAlchemy disconnect and pool timeout errors through ASGI, checks 503 retry metadata and recovery. `test_privacy_db_contracts.py` covers worker retry and reconciliation. |
| TRD §18 | Public routes and generated client stayed unchanged. Apply `20261219_0016` before enabling model-backed extraction. See runbook §5 for process and monitoring configuration. |

### Local commands

- `python -m ruff check backend` and `python -m ruff format --check backend` passed (191 files).
- `python tools/contracts/generate_contracts.py --check` passed.
- `python -m pytest backend/tests --ignore=backend/tests/test_migrations.py -q` without a DB passed 643 tests and skipped 202.
- From `backend`, ran `python -m alembic upgrade head` on a temporary pgvector PostgreSQL 16 test container.
- `python -m pytest tests/test_migrations.py tests/test_security_resilience_and_audit.py tests/test_t23_outages.py tests/test_security_rate_limit_and_uploads.py tests/test_observability_logging_telemetry.py` passed 49 tests with the test DB.
- `python -m pytest tests/test_api_journey.py tests/test_missions_integration.py tests/test_question_db_contracts.py tests/test_profile_preferences.py tests/test_privacy_db_contracts.py tests/test_ingestion_updates.py tests/test_ingestion_commit.py tests/test_ingestion_worker.py tests/test_ingestion_integration.py tests/test_notification_service.py` passed 113 tests on rerun. This includes the notification reconciliation case referenced above. The first run exposed a shadowed correlation helper and a misclassified anonymous quota. Both were corrected without changing the journey or privacy assertions.

- `docker compose --env-file .env.example -f infra/compose.yaml config --quiet` and `docker build -q backend` passed. The built Linux image ran the isolated upload subprocess on a synthetic PNG with a simulated Unix socket. Clean, rejected and unavailable scanner responses produced success, 422 and 503 respectively.
- In `infra/observability`, Prometheus v3.5.0 `promtool check config prometheus.yml` validated all 16 rules. `promtool test rules alerts.test.yml` passed synthetic cases for low-volume API errors, security throttling, worker queue delay, loss and restoration of worker telemetry, and sustained and cleared database lock waits.
- A combined database run revealed the API journey left one synthetic export eligible for a later global expiry check. The journey now removes only its own test archive, verifies absence and records cleanup through the worker function. The expiry test still requires exactly one archive.

### Final database rerun

On a fresh temporary pgvector PostgreSQL 16 container with both database URLs set
to the designated test database, ran from `backend`:

- `python -m alembic upgrade head` succeeded at `20261219_0016`.
- `python -m pytest tests/test_migrations.py -q -rs --tb=short --show-capture=no -o addopts=""` passed all 14 checks.
- `python -m pytest tests --ignore=tests/test_migrations.py -q -rs --tb=short --show-capture=no -o addopts=""` passed 838 checks. Seven pilot evidence checks skipped because local Physics PDFs were absent. Starlette emitted one TestClient deprecation warning.

The temporary container was stopped and automatically removed.

## 5. Live local verification on 2026-12-19

Tested PR head `90fc9c8` on a fresh, temporary Docker stack with synthetic inputs.
[All nine CI checks passed](https://github.com/Kavee-ginty/Memora/actions/runs/50457017480),
including the [dependency and secret scan job](https://github.com/Kavee-ginty/Memora/actions/runs/50457017480/job/155687765962).
The [test fixtures](../../infra/observability/verification/README.md) describe the setup.
The test containers, database, network and scanner socket volume were removed.

| Check | Observation |
| --- | --- |
| Upload validation | ClamAV 1.5.5 with packaged database 28210 accepted a clean synthetic PNG. The otherwise equivalent PNG with a harmless custom test signature returned validation error 422. The live daemon logged `MemoraSynthetic.UNOFFICIAL FOUND`. This checks scanner integration, not detection rates or staging signature freshness. |
| Scraping and dashboard | Prometheus 3.5.0 reported both API and worker up. Grafana 12.1.1 returned series for 12 of 14 queries. The test generated no model calls or learner attempts, so AI and learning charts remained empty. |
| Correlation | Jaeger 1.68.0 returned two HTTP spans and one ingestion worker span under synthetic trace `3fc4d8bec38b4219a0819f11d80fbf02`. The harness supplied the same UUID to requests and an inserted job. This tests correlation and export, not automatic parent-child propagation. |
| Alert delivery | With the worker initially offline, Prometheus evaluated the committed two-minute rule. Alertmanager 0.28.1 delivered `MemoraTelemetryUnavailable` for `memora-worker` to the local webhook at 07:14:50 UTC. After worker startup the receiver recorded resolution at 07:15:20 UTC. |
| Worker behavior | At sampling, 69 synthetic reconciliation jobs had succeeded. Four intentionally missing engagement outbox events dead-lettered. The general worker populated the queue-age chart. The ingestion-specific path only recorded state and attempts. |
| IP limits | Each of two isolated replicas independently returned 90 HTTP 401s then one 429 with `X-RateLimit-Category: ip_unauthenticated` and `Retry-After: 60`. Combined allowance was 180 before throttling across both processes. No shared edge limiter was present. |

[Grafana capture](T23_Grafana.png) · [Sanitized query and trace results](T23_Operations.json)

### Open review items

- Confirm deployment topology and demonstrate the intended overall quota through the real ingress. A multi-process deployment needs shared enforcement for a single aggregate limit.
- Include ingestion queue age in the worker telemetry or document accepted coverage. Check privileged review and policy-change audit coverage against available workflows.
- Confirm staging scanner freshness, collector and receiver routing before rollout. Local tests did not contact staging or production.
- Record named runbook and security review with no unresolved critical/high findings. Publish this evidence, rerun required checks, obtain approval and merge. Then link the merge commit and recalculate T28 readiness under task-table §5.

## 6. T23 technical follow-up

- **Replica ingress.** An isolated Nginx ingress fronted two backend replicas.
  The privacy burst produced eight HTTP 401 responses followed by an ingress 429.
  The profile burst produced 83 HTTP 401s and 13 ingress 429s. Backend completion
  logs counted 46 and 45 admitted requests across the two replicas. The harness
  varied the untrusted forwarding header on every request. The responses retained
  the shared 429 envelope and retry header.
- **Ingestion timing.** The database computes seconds since a job became ready
  when the ingestion worker claims it. The worker exposed a queue-age histogram
  with 16 reconciliation observations at the time of sampling. The PostgreSQL
  ingestion regression also checks the extraction job histogram.
- **Grafana.** The follow-up scrape returned one AI series from deterministic
  extraction and two synthetic learning outcome series. The trace-drop panel
  had no series in the sampled window. See [sanitized query and trace results](T23_Operations_Followup.json).
- **Review and policy audits.** Migration `20261220_0017` records review
  transitions on existing question, curriculum, report and human-grading surfaces.
  Each event stores its database principal, optional reviewer attribution and
  safe transition fields. The import regression checks replay behavior and
  persisted metadata. API and workers in staging and production record settings
  and code policy versions at startup through existing insert permissions.
  PostgreSQL tests verify consecutive policy activations and migration traversal.
  Apply migrations before startup because policy audit writes are required there.
- The ingress supplies aggregate IP and operation quotas on one ingress
  instance. Validated principal quotas still have per-process state. A deployment
  requiring a single principal quota across client IPs or multiple ingress nodes
  needs enforcement in a shared quota service or a separately reviewed grant.
- The outstanding review is to verify the selected staging topology and live
  service configuration, record named runbook and security approval, then merge
  and update the task table. The local run used disposable synthetic resources.


### Follow-up verification commands

- On the disposable PostgreSQL 16/pgvector database, `python -m alembic upgrade head`,
  `python -m pytest tests/test_migrations.py` (15 passed) and
  `python -m pytest tests --ignore=tests/test_migrations.py` (838 passed, seven
  skips for absent local Physics PDFs) from `backend`.
- `flutter test --reporter expanded` from `mobile` passed all 768 tests.
- `python -m ruff check backend infra/observability/verification` and
  `python -m ruff format --check backend infra/observability/verification` passed.
- `python tools/contracts/generate_contracts.py --check` passed.
- Both Docker Compose configurations, the backend image build, `nginx -t`,
  `promtool test rules alerts.test.yml`, and the two CI-plan unit tests passed.

## 7. First-incident alert review and disposition

GitHub reviewer `Kavee-ginty` requested changes on 19 December 2026. All nine
[CI checks for published head a3c1013](https://github.com/Kavee-ginty/Memora/actions/runs/50461043043)
passed. The review identified a first-incident detection gap and did not assign
a severity or record a separate runbook or security approval.

| Review item | Disposition |
| --- | --- |
| Single dead letter, open circuit or exhausted AI budget | Fixed in this local changeset. A bounded gauge per incident type exports zero while idle and the Unix timestamp after one event. Detailed labels remain available on the diagnostic counters. |
| Alert regressions | The exporter tests exercise idle, first event with previously unseen labels and restart. Prometheus fixtures cover a single event after idle and on the first scrape after a stale series, the one-minute hold, resolution at the window boundary and a fresh, idle restart. |
| Runbook and security sign-off | Pending. The GitHub decision is Changes requested. The alert fix needs re-review after publication. There is no reviewer confirmation that all high and critical findings are closed. |
| Verified topology | Two API replicas shared one Nginx ingress for per-IP and operation quotas in an isolated local stack. Validated-principal quotas remained per process. The selected deployment must establish whether it needs shared enforcement across different client IPs or multiple ingress nodes. |
| Staging rollout checks | Scanner signature freshness, collector routing and the designated alert receiver still require checks in staging. The local ClamAV, Jaeger, Grafana and Alertmanager results apply to the sandbox topology. |

The alert gauge is per exporter and resets to zero on startup. A restart alone
cannot trigger an incident alert. Events lost before a scrape during a process
restart are outside this in-memory telemetry. Job state and audit records remain
separate sources of diagnostic evidence.

Local commands passed for this changeset.

- `python -m ruff check backend` and `python -m ruff format --check backend`.
- `python -m pytest -q backend/tests/test_t23_export.py backend/tests/test_observability_logging_telemetry.py backend/tests/test_security_resilience_and_audit.py` with the database URL unset. 23 passed and the existing PostgreSQL audit case skipped.
- From `infra/observability`, `promtool check config prometheus.yml` and
  `promtool test rules alerts.test.yml` using Prometheus v3.5.0.
- On a disposable pgvector PostgreSQL 16 container, `python -m alembic upgrade head` passed. From `backend`, `python -m pytest tests/test_migrations.py` passed all 15 tests, and `python -m pytest tests --ignore=tests/test_migrations.py` passed 841 with seven skips for absent Physics PDFs. The container was removed.

## 8. T23 approval and T29 staging handoff

The repository environment matrix distinguishes local, shared development,
staging and production. GitHub listed the `copilot` and `development`
environments and returned zero deployment records for `staging`. The
maintainer confirmed that staging has not been set up. The documented shared
development deployment runs the API
only and is not the staging target. No staging, development or production
services were modified or exercised in this check.

### T29 staging verification

T29 owns deployment of the signed staging build, migration and seed checks,
smoke and regression tests, UAT, and release approval evidence. For the
controls introduced by T23, record the following against the staging build
and environment once they exist.

| Check | Evidence to record during T29 |
| --- | --- |
| Scanner | Scanner version and signature database timestamp, confirmation that signature updates are working, and outcomes for a harmless clean and detector-positive upload via the guarded ingestion path. |
| Monitoring | Staging release ID, API and worker scrape health, populated dashboard and a scrubbed correlation trace received by the configured collector. |
| Alerts | Received firing and resolution timestamps from the designated staging test receiver. Verify a single controlled event and keep customer-facing paging outside the test. |
| Quotas | Confirm expected 429 and Retry-After behavior through staging ingress, identify tested replica topology and record whether one validated-principal limit must span client IPs or ingress nodes. |

The task table places T29 after T28, which depends on T23 and T26. T28 owns
the production-like load, security and failure testing. T23 §5.3 requires
working controls, operational evidence and reviewed runbooks for approval.
The rehearsal below supports that review. The checks against the eventual
staging deployment belong to T29.

### Historical checklist before publication

1. Once publication is authorized, include the first-incident fix and this
   evidence on PR #72. The published head is `a3c1013` with nine green checks.
   The alert fix at `24166fd` and this evidence update are local.
2. Obtain green required CI on the revised PR and link that run and the
   evidence in the PR description.
3. Request re-review from Kavee-ginty for the three first-incident alerts.
   Record the named runbook and security review and resolve any high or
   critical findings. Confirm the acceptable quota scope for the intended
   topology during review. The verified topology shares IP and operation
   quotas through one ingress. Principal quotas remain per API process.
4. After approval and an authorized merge into `develop`, record the merge
   commit in the task table, mark T23 Done and recalculate T28 readiness
   against T23 and T26.

### Local rollout rehearsal on 19 December 2026

Built backend commit `24166fd` and reran the checks in isolated Docker
network namespaces. Only synthetic events and fixtures were used.

| Control | Result |
| --- | --- |
| ClamAV and upload screening | ClamAV 1.5.5 reported signature database 28210 dated 13 December 2026 at 06:26:32 UTC. The packaged test database was used offline. A clean PNG passed and the otherwise equivalent PNG with the harmless test signature was rejected with 422 and `MemoraSynthetic.UNOFFICIAL FOUND`. Signature-update health and freshness in staging remain unverified. |
| Monitoring | Prometheus v3.5.0 scraped the backend exporter and reported no alerts while idle. Earlier Grafana panel, API and worker scrape, and Jaeger traces are in §§5–6. This rehearsal exercised Prometheus and the receiver pipeline rather than recapturing the dashboard. |
| Alert receiver | Alertmanager v0.28.1 sent one firing and one resolved notification per rule to the designated local webhook. The test emitted one synthetic event per rule at 09:41:39 UTC. It reset the exporter state at 09:42:56 UTC to simulate an idle restart. Natural expiration and idle restart are also covered by the rule fixtures in §7. |
| Shared rate limits | The two-replica Nginx check returned eight 401s then 429 for the privacy burst. The profile burst returned 82 401s and 14 429s. Each replica served 45 admitted requests across the bursts. The test checked the retry header, safe response envelope, and one shared IP allowance despite changing client-supplied forwarding headers. |

| Local alert | Fired UTC | Resolved UTC |
| --- | --- | --- |
| `MemoraCircuitBreakerTripped` | 09:42:46 | 09:43:06 |
| `MemoraAiDailyBudgetExhausted` | 09:42:46 | 09:43:06 |
| `MemoraWorkerDeadLetteredJobs` | 09:42:53 | 09:43:08 |

The temporary containers, isolated network, and scanner socket volume were
removed. The rehearsal did not contact staging.

### PR #72 re-review

The [CI run for 07989a4](https://github.com/Kavee-ginty/Memora/actions/runs/50474641196)
passed all nine checks after integration with develop. Candidate validation checks
prohibited fields before restoring IDs from unique curriculum matches. The
first-incident fixtures and local receiver rehearsal above cover all three alerts.

[Runbook section 4](../operations/runbooks/T23_Operational_Runbooks.md#application-key-recovery)
now separates provider revocation from application key recovery. Direct replacement
would strand existing ciphertext. Recovery requires a reviewed migration before
cutover when protected records exist. No live keys or records were changed.

The tested development scope uses one ingress with aggregate IP and operation
limits and per-process principal limits. This scope is accepted for development
only. T28 should assess replica behavior before T29 verifies staging enforcement.
The [PR review history](https://github.com/Kavee-ginty/Memora/pull/72) records
reviewer identity, disposition and approval status. Earlier publication and
review statuses above describe the original snapshots.
