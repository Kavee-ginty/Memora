# T23 Security & Observability Evidence

**Task:** T23 â€” Observability and security hardening  
**Branch:** `task/T23-security-observability`  
**Owner:** Dima

## 1. Threat-Model Control Mapping (TRD Â§14.4)

| Threat | Implemented Control | Evidence |
| --- | --- | --- |
| Cross-user data access | Server-derived `AuthContext`, `memora_api`/`memora_worker` RLS scoping, `audit_events` ownership logging | `test_identity.py`, `test_privacy_api.py`, `test_migrations.py` |
| Malicious document | Magic bytes, SHA-256, PDF active-content (`/JS`, `/Launch`, `/OpenAction`, `/Encrypt`), page count, zlib bomb, PNG/JPEG dimension bounds | `test_security_rate_limit_and_uploads.py`, `test_ingestion_validation.py` |
| Prompt injection | Control-byte stripping, `<untrusted_student_notes>` framing, strict schema key allowlist, rubric phrase grounding | `test_security_rate_limit_and_uploads.py`, `test_questions_grading.py` |
| Question poisoning | Versioned provenance hashes, expert and teacher precedence, immutable report provenance | `test_questions_models.py`, `test_question_db_contracts.py`, `test_pilot_content_validation.py` |
| Token / secret theft | `RedactingJsonFormatter`, `RedactingFilter`, `SecretStr(repr=False)`, validation telemetry input omission, HTTPS/CORS enforcement | `test_observability_logging_telemetry.py`, `test_security_resilience_and_audit.py`, `test_config.py` |
| Silent retention | `privacy/storage.py` absence verification, `audit_events` append-only records, stuck-deletion alert rule | `alerts.yml`, `T23_Operational_Runbooks.md`, `test_privacy_api.py` |
| Cost denial | Operation-cost rate limiting (`429` + `Retry-After`), `DailyTokenBudget`, OpenRouter/FCM/S3/Supabase circuit breakers & kill-switches | `test_security_rate_limit_and_uploads.py`, `test_security_resilience_and_audit.py` |

## 2. Telemetry & Operations Artifacts (TRD Â§17.1, DoD Â§5.3)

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

### Outstanding operational review

Attach a live ClamAV result, populated dashboard, collector trace, alert receiver and
resolution evidence, deployment-specific quota verification and named runbook review.
Verify the actual scanner and monitoring deployment before enabling staging traffic.
Recheck policy and reviewer audit coverage when privileged workflows are available.
Record the new CI run and security scan results after publication. No independent
security sign-off or release approval is claimed here.
