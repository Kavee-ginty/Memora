# T37 ingestion and verification graph evidence

## Contract and boundary

Branch `task/T37-ingestion-graph` implements T37 from the development task
table. Dependencies T10, T11, T33, T34 and T36 are Done. Scope follows PRD
005–016, TRD 10–11, flow §9, UI/UX 9.9–9.11, API 11–12 and schema §8.

The change orchestrates existing ingestion, curriculum-resolution, storage and
memory services. No migration, OpenAPI artifact, generated client, public
endpoint or production credential change is required. Contract tests confirm
the generated API artifact is unchanged.

## Execution

1. The durable worker keeps the persisted LangGraph cursor values
   `ingestion.v1.extract` and `ingestion.v1.verify`, preserving migration 0019
   expiry semantics and existing checkpoint compatibility. Inside a claimed
   extraction job, explicit graph stages run in order:
   restore → extract → normalize → map → ground → persist.
2. Normalization converts untrusted provider candidates into bounded,
   JSON-safe evidence. It canonicalizes candidate-type aliases and locator
   shapes, strips control characters, enforces payload/locator size and depth
   limits, clamps invalid confidence to `[0, 1]` and marks any repair as
   uncertain. It never invents curriculum identifiers.
3. Mapping reuses the T36 authorized `Catalog` snapshot. The pipeline calls
   mapping in non-strict mode so fabricated, mismatched or non-concept
   proposals fail closed to student review rather than aborting unrelated
   candidates. Direct T36/curriculum callers retain strict rejection behavior.
4. Independent grounding re-checks every claimed `(concept_id,
   concept_version_id)` pair before persistence. Confirmation requires a
   concept candidate, an approved mapping reason (`exact`, `semantic` or
   `graph_supported_alias`), a valid pair and matching mapping version, a
   matching objective when present, an unambiguous source locator and no
   contradiction in the catalog batch. Failures strip concept identifiers,
   force mapping to `requires_verification` and record a specific safe reason.
   A unique exact uncertain-source proposal may retain its review pair for
   explicit student acceptance; single-character or non-unique phrases do not.
5. Persistence marks candidates for review when confidence is low, the source
   locator is uncertain, or mapping/grounding requires verification. Student
   accept/edit/reject decisions remain authoritative, and student-supplied
   curriculum IDs are still rejected. Edits are sanitized while preserving the
   existing server-proposed identifiers and mapping metadata.
6. Commit reconstruction deduplicates committed concepts by pair. A
   `learning_update.committed` outbox event always carries the committed
   concepts list; `ingestion.learning_path_committed` is emitted only when at
   least one concept was committed, so private-only updates never emit false
   scheduling success. The memory worker processes confirmed concepts once
   even on duplicate outbox delivery.
7. Source deletion remains the existing `ingestion.delete_upload` path.
   Provider failure keeps the upload `deleting` and the job retryable, then
   dead-lettered at the attempt bound with no deletion proof. The retry
   endpoint revives eligible failed deletion jobs; success deletes the object,
   marks the upload `deleted` and inserts a `result='deleted'` proof with the
   SHA-256 fingerprint of the object key.

## Requirement evidence

| Acceptance requirement | Implementation and test evidence |
| --- | --- |
| Text, PDF and image paths reconcile candidate decisions with committed IDs and memory exposure | `test_text_path_title_only_resolves_to_pair_and_reaches_memory_once`, `test_pdf_path_reconciles_ids_deletes_source_and_exposes_memory`, `test_image_path_requires_verification_then_commits_and_deletes_source` |
| High-confidence title-only regression | Title-only `Velocity` resolves to the approved pair and commits once; `test_title_only_ambiguous_and_unknown_remain_unresolved_for_review` proves ambiguous/unknown titles stay unresolved |
| Ambiguity and contradiction cases | `test_title_only_ambiguous_and_unknown_remain_unresolved_for_review` and `test_ambiguity_and_contradiction_fail_closed_without_approved_ids`; unit grounding tests cover missing/unapproved/mismatched/objective/uncertain failures |
| No false scheduling success | `test_private_only_commit_never_emits_scheduling_success`; committed-concept outbox entries are conditional on an actual concept pair |
| Confirmed mappings reach memory once | End-to-end tests process the outbox backlog once; `test_duplicate_commit_and_outbox_replay_converge_once` replays both commit and outbox delivery |
| Preserve edits and rejection | `test_edits_and_rejections_are_preserved_through_commit_and_memory` verifies audit payload shape, sanitized edit, retained server IDs and rejected candidate status |
| Interrupted verification | `test_interrupted_verification_resumes_once_and_waits_for_human` crashes before acknowledgement, reclaims after lease expiry, requires human decisions, and resumes verification once after commit |
| Expiry | `test_expiry_invalidates_pending_verification_without_commit` expires candidate, request and update without commit or committed event; decision and commit are denied after expiry |
| Deletion integration and retry proof | `test_deletion_failure_dead_letters_retry_and_records_proof` forces a storage outage, dead-letters the deletion, retries through the service and records the deletion proof |
| Deterministic normalization/grounding/workflow units | `test_normalize_*`, `test_grounding_*`, `test_workflow_runs_stages_in_order_and_verify_never_auto_commits` |

Synthetic fixtures use the seeded Physics curriculum and generated PDF/PNG
bytes. The contradiction test inserts a temporary approved `contradicts` edge
and removes it in `finally`. No learner content or credentials are logged or
included in evidence.

## Local verification

Run serially against the designated disposable local PostgreSQL test database
ending in `_test`. The database was reset after confirming it was idle and
contained only test fixtures. No live model or storage provider was contacted.

| Command | Result |
| --- | --- |
| `python -m pytest tests/test_ingestion_graph.py --tb=short` from backend | 23 passed |
| `python -m pytest tests/test_ingestion_graph.py tests/test_ingestion_worker.py tests/test_ingestion_commit.py tests/test_ingestion_verification.py tests/test_ingestion_bug_hunt.py tests/test_ingestion_integration.py tests/test_curriculum_retrieval.py tests/test_notification_triggers.py tests/test_memory_worker.py tests/test_document_parsing.py tests/test_t41_ai_evaluation.py --tb=short` | 169 passed, 1 skipped |
| `python -m pytest tests/test_migrations.py --tb=short` (clean database) | 15 passed, including upgrade/downgrade/upgrade |
| `python -m pytest tests/test_openapi_artifact.py tests/test_openapi_contract.py --tb=short` | 39 passed |
| `python -m ruff check` on the five changed backend files and new test file | All checks passed |
| `python -m ruff format --check` on the five changed backend files and new test file | 6 files already formatted |

A single full-suite run on the shared local test database produced 1080 passed
and 1 skipped, with one unrelated ordering failure in
`test_upgrade_downgrade_upgrade_against_postgres`: `test_ingestion_worker.py`
earlier in the same process reserves AI budget history, and migration 0016's
intentional downgrade guard refuses to drop that history. Running
`test_migrations.py` alone on the clean disposable database passed all 15 tests.

## Known risks and follow-up

- No pull request, merge, deployment or task completion is claimed here; the
  working tree is ready for branch review and the task table stays In Progress.
- The image integration test runs the parser in-process with a synthetic OCR
  provider because isolated decoder execution owns its own temp/I/O contract;
  POSIX isolation and real OCR remain covered by T34 and integration QA.
- T37 uses deterministic synthetic extraction providers in its tests. Live
  provider quality, cost and latency remain under T41/T42 evaluation gates.
- Full-suite ordering on a reused local database still depends on resetting the
  shared disposable database or running the migration suite first; this is an
  existing test-harness property, not a T37 schema change.
