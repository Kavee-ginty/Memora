# T25 API contract and authorization evidence

Branch `task/T25-api-auth-tests` was checked against `develop` at `c017d47`.
The local checks cover API §§5 and 20–22, TRD §19, Schema §16 and Flow §15.
GitHub Actions and comparison with a hosted deployment remain unverified.

## Provider and consumer coverage

| Area | Evidence |
| --- | --- |
| Authentication | The private contract suite discovers all 47 private operations from the canonical OpenAPI file. Each requires bearer authentication and returns 401 with `token_missing` without credentials. It checks the error envelope, request correlation and cache controls. |
| HTTP | A standalone local Uvicorn process served the reviewed OpenAPI document exactly and rejected missing credentials on all 47 operations. The process used the current checkout's `backend/src` on `PYTHONPATH`. |
| Authenticated requests | The PostgreSQL journey exercises all 47 operation IDs through FastAPI TestClient with two synthetic principals. It checks response status and JSON schema. Coverage counts operations, not every possible response. |
| Dart | Generated serializers round-trip all declared component examples. Currently only `ErrorEnvelope` declares an example. Existing Dart fixtures cover successful responses. OpenAPI and generated client drift checks passed. |

## Ownership and retry checks

| Resource | Checks |
| --- | --- |
| Profile, consent and devices | Owner injection and missing consent fail. A foreign device deletion returns 204 and leaves the owner's registration intact. |
| Ingestion | Cross-user update, upload, finalization, candidates, verification and commit requests fail. Replays and changed idempotency bodies are checked. |
| Missions and questions | Foreign mission, item, skip, answer and report operations fail. Tests exercise concurrent online and offline attempts, repeated completion and replay after a simulated lost response. Changed payloads return 409. |
| Progress and rewards | Account-specific reads remain isolated. Memory and engagement jobs produce one XP ledger entry for the tested event. Foreign reward access fails. |
| Privacy | Tests check step-up requirements, export replay and isolation of deletion requests. The journey stops before deletion processing. |
| Database | With the API role, the owner sees populated rows in 24 tables and the other principal sees none of those rows. A foreign profile update affects zero rows. |

The journey exposed foreign cursors that returned a filtered page instead of
400. Ingestion, memory and question queries now validate the anchor against
the account and applicable parent or concept. Tests check pagination of
updates, reports and concept progress and reject foreign cursors.

The journey injects authenticated principals, in-memory storage and synthetic
PDF extraction. A fixture makes approved work due between commit and mission
start. Hosted sign-in, automatic scheduling and actual network interruption
are outside this run. The mission tests share reward setup, and the notification
purge fixture detaches its synthetic identity after checking purge behavior.

## Local validation

| Command and directory | Result |
| --- | --- |
| `python -m pytest -o addopts= -q --tb=short` in backend, split by test file | 806 passed across groups of 209, 129 and 468. Seven pilot evidence checks skipped because the original Physics PDFs were absent. |
| `ruff check backend` and `ruff format --check backend` from root | Passed, 177 files formatted correctly |
| `python tools/contracts/generate_contracts.py --check` from root | Passed |
| `dart analyze --fatal-infos` and `dart test -r expanded` in contracts/dart/memora_api_client_contract_tests | Clean analysis, 18 passed |
| `flutter test --no-pub -r expanded` in the mobile app | 768 passed |

Database checks used a disposable local PostgreSQL 16 instance with pgvector
and a dedicated test database. To run the new database coverage, set
`MEMORA_TEST_DATABASE_URL` to an isolated test database and run the following
from the backend directory with its virtual environment active.

```sh
python -m pytest tests/test_api_journey.py
python -m pytest tests/test_missions_integration.py
python -m pytest tests/test_private_api_contract.py
```

The existing CI migration job now runs the first two commands before migration
tests. The regular backend and Dart suites discover the other contract checks.
