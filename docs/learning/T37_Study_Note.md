# Memora T37 Study Note — Ingestion and Verification Graph

**Task ID:** `T37`  
**Branch:** `task/T37-ingestion-graph`  
**Main authorities:** PRD 005–016 · TRD 10–11 · Schema §8 · Flow §9 · UI/UX 9.9–9.11 · API 11–12

---

## 1. What T37 Builds

T37 connects the already-built ingestion pieces into one fail-closed workflow
inside the durable worker:

1. restore the authorized job/update context;
2. extract untrusted candidate evidence;
3. normalize candidates into bounded, JSON-safe data;
4. map titles to the approved Physics catalog;
5. independently ground every claimed concept-version pair;
6. let the student verify uncertain or low-confidence candidates;
7. commit confirmed knowledge transactionally; and
8. delete temporary source files with retryable proof.

The public API, database schema and generated client stay unchanged. The
existing persisted LangGraph cursor values (`ingestion.v1.extract` and
`ingestion.v1.verify`) are preserved so existing expiry and checkpoint behavior
continues to work.

---

## 2. Key Design Decisions

### Normalization before mapping
`normalization.py` treats provider output as untrusted. It canonicalizes
candidate-type aliases, strips control characters, bounds text and nested
payloads, enforces locator size/depth limits, clamps confidence to `[0, 1]`
and marks any repair as uncertain. It preserves server-proposed identifier
keys as strings only; it never invents curriculum IDs.

### Non-strict mapping in the pipeline, strict direct callers
The ingestion pipeline maps all candidates using the T36 catalog in
non-strict mode. A fabricated, mismatched, unauthorized or non-concept
proposal is stripped and routed to review instead of failing the whole update.
Direct T36/curriculum callers keep the strict rejection contract.

### Independent grounding
`grounding.py` re-checks each claimed pair before candidates are persisted.
A pair is confirmed only when it is a concept candidate, mapping reason is one
of `exact`, `semantic` or `graph_supported_alias`, both IDs form a valid approved
pair, the mapping version and objective agree, the source locator is not
uncertain and no contradiction edge exists inside the catalog batch. Grounding
failures strip the IDs, force mapping to `requires_verification` and record a
safe reason such as `missing_mapping`, `unapproved_pair`, `version_mismatch`,
`objective_mismatch`, `contradiction` or `uncertain_source`.

### Human control and edits
Low-confidence, uncertain-source or unverified-mapping candidates require
student review. Student corrections may not supply curriculum IDs (422), but
edits are sanitized and persisted with the server-proposed IDs and mapping
metadata so the reviewed candidate still commits to the approved pair the
student saw. Rejections remain rejected through commit.

### Memory exposed once, no false scheduling
Commit deduplicates committed concepts by `(concept_id, concept_version_id)`.
`learning_update.committed` always carries the committed concept list, while
`ingestion.learning_path_committed` is emitted only when at least one concept
committed. Private-only updates therefore never signal scheduling success, and
outbox replay converges to one memory event/decision/state per concept.

### Source deletion proof
Deletion reuses the existing worker path. A storage outage keeps the upload
`deleting` and the job retryable, dead-lettering at the attempt bound without
proof. `retryLearningUpdate(stage="deletion")` revives eligible dead/failed
deletion jobs. Success deletes the object, marks the upload `deleted` and
writes a `deleted` proof with the SHA-256 fingerprint of the object key.

---

## 3. Verification

- **New suite:** [`backend/tests/test_ingestion_graph.py`](../../backend/tests/test_ingestion_graph.py)
  — **23 tests**, covering:
  - normalization canonicalization, confidence clamps, untrusted payload and
    oversized/malformed locator fail-closed behavior;
  - grounding confirmation, each failure reason, contradiction detection,
    `uncertain_source` pair preservation and non-concept stripping;
  - workflow stage order and verify/stop routing;
  - text, PDF and image end-to-end paths reconciling committed IDs, memory
    exposure and source deletion;
  - high-confidence title-only resolution, ambiguous/unknown titles and
    contradiction cases;
  - edit/rejection preservation, interrupted verification resume, expiry,
    duplicate commit, outbox replay, private-only no-scheduling, and deletion
    failure/dead-letter/retry/proof.
- **Regression suites:** ingestion worker/commit/verification/bug-hunt/integration,
  curriculum retrieval, notification triggers, memory worker, document parsing
  and T41 AI evaluation — **169 passed, 1 skipped**.
- **Migration round trip:** `test_migrations.py` on a clean disposable database
  — **15 passed**.
- **Contract drift checks:** `test_openapi_artifact.py` and
  `test_openapi_contract.py` — **39 passed**.
- **Lint/format:** `ruff check` and `ruff format --check` on all five changed
  backend files and the new test file passed.

See [T37 evidence](../evidence/T37_Ingestion_Graph_Evidence.md) for exact
commands, acceptance mapping and known risks.

---

## 4. Review Notes

- The working tree is not committed, merged or deployed in this handoff; the
  task table records T37 as **In Progress**.
- The image path test uses a stub OCR provider and in-process parser invocation
  to keep the test deterministic on Windows; real isolated PDF/OCR behavior
  remains covered by T34 tests and Linux integration checks.
- No migration or OpenAPI change was required, so no shared generated artifact
  was regenerated.
