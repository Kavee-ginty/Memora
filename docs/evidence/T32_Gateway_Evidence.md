# T32 gateway verification

Branch `task/T32-ai-gateway` includes `develop` through `5378c77`. T09, T20
and T23 were Done before implementation. This is local verification for review.

## Acceptance boundary

- TRD §§4, 10.2–10.4 and 14 and API §§18–19 govern the backend adapter,
  privacy policy, retries, usage limits, redaction and disabled route.
  The [runbook](../operations/runbooks/T32_Model_Gateway.md) contains the
  configuration, decision matrix, redacted usage example and recovery steps.
- PRD 005–010, schema §8, UI/UX §9.10 and the ingestion flow keep the worker
  responsible for candidate evidence and the existing verification path.
  No model can supply a curriculum ID or execute a tool. No mobile, database
  schema or public API contract changed.
- T32 replaces permissive handling of mixed batches. The old fixtures used
  automatic model selection, silently dropped invalid siblings, clamped scores
  and filled missing locations. The revised tests require valid responses to
  retain their evidence and malformed batches to leave zero persisted rows.
- The backend uses the LangChain Core Runnable interface with a fixed HTTPS
  transport. Both Python 3.12 lockfiles pin the dependency and its transitive
  packages with hashes. No LangSmith exporter, generic agent or remote tools
  are enabled. T41 owns the evaluation and tracing rollout.

## Checks after syncing develop

The gateway constructs the provider messages and computes the inline media
allowance. Regression cases cover rejected raw messages, tool and length
overrides, invalid attachments, PNG and JPEG serialization and budget denial.

From `backend`, `python -m pytest tests/test_t32_gateway.py tests/test_ingestion_worker.py tests/test_security_rate_limit_and_uploads.py tests/test_security_resilience_and_audit.py`
passed all 132 checks using synthetic transports and the designated local
PostgreSQL test database. Repository-root `python -m ruff check backend`,
`python -m ruff format --check backend`, `python -m pip check` and
`git diff --check` passed.

## Earlier local checks at 02dbbf1

| Command or check | Result |
| --- | --- |
| `python -m pytest tests/test_t32_gateway.py` from backend | 73 passed with synthetic transports |
| `python -m pytest tests/test_ingestion_worker.py -k gateway_worker` | 3 passed against PostgreSQL, including version persistence, terminal rejection and five-attempt exhaustion |
| `python -m pytest tests/test_migrations.py` | 15 passed on clean PostgreSQL 16 with pgvector |
| `python -m pytest tests --ignore=tests/test_migrations.py` | 918 passed including the gateway and worker checks, 7 skipped because local Physics pilot PDFs were absent |
| `python -m ruff check backend` and `python -m ruff format --check backend` | Passed |
| `python -m pip check` and `pip-audit --require-hashes --disable-pip -r <lockfile>` | Installed dependencies consistent. No known vulnerabilities reported for either lockfile |
| `python tools/contracts/generate_contracts.py --check` | Passed with no OpenAPI or Dart drift |
| `docker build -t memora-backend:t32-local backend` | Built and imported the extraction schema in an offline container |

The initial run on a reused test database counted two expired privacy exports.
The downgrade guard also refused a populated budget ledger. After verifying
the designated local test database was idle and separate from the runtime
database, the test database was reset and migrations ran before the suite.
The clean run passed without changing the guard or the privacy assertion.

No live provider calls were made. A privacy decision and a synthetic smoke test
on the approved route are still required before enabling it for learner data.
