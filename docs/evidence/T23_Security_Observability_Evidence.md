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
| Token / secret theft | `RedactingJsonFormatter`, `RedactingFilter`, `SecretStr(repr=False)`, validation telemetry input omission, HTTPS/CORS enforcement | `test_observability_logging_telemetry.py`, `test_security_resilience_and_audit.py`, `test_config.py` |
| Silent retention | `privacy/storage.py` absence verification, `audit_events` append-only records, stuck-deletion alert rule | `alerts.yml`, `T23_Operational_Runbooks.md`, `test_privacy_api.py` |
| Cost denial | Operation-cost rate limiting (`429` + `Retry-After`), `DailyTokenBudget`, OpenRouter/FCM/S3/Supabase circuit breakers & kill-switches | `test_security_rate_limit_and_uploads.py`, `test_security_resilience_and_audit.py` |

## 2. Telemetry & Operations Artifacts (TRD §17.1, DoD §5.3)

* Signals implemented in `backend/src/memora/core/telemetry.py`: API, Jobs, Database, AI, Learning (anonymized bands), Security.
* Alert rules: `infra/observability/alerts.yml`.
* Dashboard definition: `infra/observability/dashboard.json`.
* Runbooks: `docs/operations/runbooks/T23_Operational_Runbooks.md`.
* Study note: `docs/learning/T23_Study_Note.md`.

## 3. Verification Record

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

