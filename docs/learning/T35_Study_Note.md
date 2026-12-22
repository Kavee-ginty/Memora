# T35 Study Note — Private Embeddings and Vector Indexing

## 1. Purpose and Scope
T35 implements the private embedding client, transport security guardrails, and idempotent vector indexing pipeline (`backend/src/memora/modules/embeddings/`) for Memora's approved concepts, claims, and question versions.

## 2. Key Components
- **`client.py`**:
  - `PrivateNemotronEmbeddingClient`: Calls an authenticated private embedding endpoint with explicit zero-retention headers and validates dimensions (`EMBEDDING_DIMENSIONS`) and content hash.
  - `HttpxEmbeddingTransport`: Concrete HTTP transport with `follow_redirects=False`, mandatory `https://` TLS, required `allowed_hosts` allowlist, and timeout enforcement.
  - `EmbeddingModelMismatchError`: Raised when the returned `model` field does not match the configured model key before any vector is indexed (TRD §10.5).
- **`indexer.py`**:
  - `VectorIndexStore` protocol defining vector lookup, upsert, and `delete_vector`.
  - `index_items`: Idempotently skips unchanged approved items, re-embeds changed content or model keys, and **actively deletes** stale or unapproved vectors even during a provider outage so revoked rows cannot remain retrievable.
- **`postgres_store.py`**:
  - `PostgresVectorIndexStore`: PostgreSQL + `pgvector` implementation of `VectorIndexStore`.

## 3. Reproducing the Synthetic Verification Checks
Run the unit tests covering TLS/host allowlist enforcement, redirect blocking, model identity validation, idempotent reindexing, and stale revocation during outage:

```powershell
.\backend\.venv\Scripts\pytest.exe backend/tests/test_private_embeddings.py -v
```

Run lint and formatting checks:

```powershell
.\backend\.venv\Scripts\ruff.exe check backend/src/memora/modules/embeddings/ backend/tests/test_private_embeddings.py
.\backend\.venv\Scripts\ruff.exe format --check backend/src/memora/modules/embeddings/ backend/tests/test_private_embeddings.py
```

## 4. Known Scope Boundaries / Follow-up
- Private-service live smoke test and PostgreSQL integration tests require the designated non-production private embedding endpoint and PostgreSQL/pgvector instance.
- All automated checks in this branch use synthetic fixtures only; no learning text, answers, or credentials are logged or stored.

## 5. Re-review Fixes (PR #88)
- **Approved deployment route (`openai/text-embedding-3-large`)**: The project owner approved switching from Nemotron to `openai/text-embedding-3-large` via an explicitly allowlisted OpenRouter HTTPS endpoint (`openrouter.ai` must be included in `MEMORA_EMBEDDING_ALLOWED_HOSTS`). Public fallback hosts (`api.openai.com`, `api.cohere.ai`, `api-inference.huggingface.co`) remain unconditionally rejected even if placed in the allowlist. Every request sends `X-No-Retention: true` and `X-Data-Retention: none`, and the client does not log request bodies or vector data. Authorized vectors are stored in PostgreSQL.
- **Two-pass independent revocation**: `index_items()` now deletes all stale/unapproved vectors in a first pass *before* calling `client.embed(...)` for any new/changed items. Mixed batches like `[new A, stale B]` during a 503 outage still revoke `B`.
- **Worker coverage and publication-time authorization**:
  - `load_authoritative_items()` now loads all three targets: `concept_versions`, `knowledge_claims`, and `question_versions`.
  - `index_items()` accepts an optional `eligibility_checker` and re-verifies authoritative eligibility immediately after `client.embed(...)` and before `store.upsert_vector(...)`; a version revoked mid-flight is deleted instead of published.
  - `EmbeddingWorker` is wired into `memora.worker.main` and runs in `_cycle_callback` whenever `MEMORA_EMBEDDING_ENDPOINT_URL`, `MEMORA_EMBEDDING_API_TOKEN`, and `MEMORA_EMBEDDING_ALLOWED_HOSTS` are configured.
- **Fail-closed defaults**:
  - `IndexItem.is_approved` now defaults to `False`.
  - `PrivateNemotronEmbeddingClient` now rejects missing/empty `allowed_hosts` (`EmbeddingConfigError`).
  - `PrivateNemotronEmbeddingClient.embed()` now rejects responses missing the `model` field (`EmbeddingModelMismatchError`).
- **Tests updated/added**: Negative tests for omitted `allowed_hosts`, unapproved routes (public hosts and unallowlisted OpenRouter), missing `model` field, mixed-batch `[new A, stale B]` revocation during 503 outage, conflicting same-ID revocation in both orders, mid-flight revocation blocking publication, and all-three-target authoritative loading. All 12 tests pass (`pytest backend/tests/test_private_embeddings.py -o addopts= -q`).

## 6. Verification on 2026-12-22

The approved model change in [PR 88](https://github.com/Kavee-ginty/Memora/pull/88)
uses `openai/text-embedding-3-large` with 2,048 dimensions. The historical
client class name is retained for compatibility. Only the explicitly
allowlisted OpenRouter embeddings URL uses this routing configuration.

- The [OpenRouter ZDR catalog](https://openrouter.ai/api/v1/endpoints/zdr)
  listed Azure for the exact model with `safety_retention=false`. The client
  pins `azure`, disables fallback, denies data collection and requires ZDR.
  It rejects missing or mismatched provider evidence. Recheck the catalog
  before enabling the route in another environment.
- The synthetic service probe returned HTTP 401 for invalid authorization.
  With backend test authorization it returned HTTP 200, provider `Azure`,
  model `text-embedding-3-large` and 2,048 finite values. Cost was USD
  0.00000143. No vector, key or input is included here. The separate
  generation lookup returned 404. The retention evidence is the provider's
  [published policy](https://openrouter.ai/docs/guides/features/zdr),
  endpoint listing and enforced route, not an inspection of provider storage.
- In a local PostgreSQL 16 pgvector test database, a synthetic client using
  a fixture-specific model key wrote one concept, one claim and one question.
  Rerunning skipped all three. Simulating a stale question hash and outage
  produced one refresh after recovery. A concurrent parent retirement
  blocked publication and removed the previous question vector. Shared
  row locks and content checks are held through the write transaction.
- A simulated 503 followed by a transport timeout allowed all five ingestion
  cycles to run. Embedding retries backed off for one then two seconds and
  recovered. Consecutive failures cap the delay at 60 seconds.

Run from `backend` with a designated disposable test database configured.
The following command passed 14 tests.

```sh
python -m pytest tests/test_private_embeddings.py \
  tests/test_question_db_contracts.py::test_embedding_publication_and_retirement -o addopts= -q
```
