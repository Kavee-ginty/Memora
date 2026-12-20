# T33 LangGraph worker and PostgreSQL checkpoints

Branch `task/T33-langgraph-worker` started at `f9cbe3d` after T09, T20 and
T32 merged. T33 implements the worker boundary in TRD §§10.1, 11, 15–16,
schema §§8 and 13 and API §7. PRD 007–009, UI/UX §9.10 and flow §9 keep
verification and commit under student control. T37 owns the full ingestion
graph, including mapping and grounding.

## Durable state

LangGraph routes one authorized worker claim at a time. The checkpoint is
the versioned step in PostgreSQL `background_jobs.payload.workflow`. The job
row already holds the job ID, owner and resource reference. Keeping this
step on the same row allows the worker to commit candidate writes, the
verification event, the next step and the job acknowledgement together.
No graph snapshot, message history, answers or file bytes are serialized.

| Stored step | Worker behavior |
| --- | --- |
| Absent on a new or legacy extraction job | Check the claim and record `ingestion.v1.extract` before accessing the source. |
| `ingestion.v1.extract` | Load owner-scoped context and process only a processing update. A rollback leaves the step available for retry. |
| `ingestion.v1.verify` | The extraction job has succeeded and released its lease. Human decisions alone do not resume it. An authorized commit queues the same job in the commit transaction. The worker rechecks the update and clears the step after commit. |
| Unknown version | Dead-letter the claim without dispatching extraction. Investigate the worker version before retrying. |

The worker checks the current lease holder, expiry, row version, job type,
owner and resource before writing. Reclaiming a job with the same worker
name creates a new row version. An interrupted external provider request
may run again if its transaction never committed. Replay protects database
effects and outbox events. It cannot guarantee a single provider charge.

## Operations

Apply Alembic migrations through `20261220_0019` before starting updated workers.
Revision 0019 checks the update deadline when loading extraction input and
again when transitioning to verification. If the deadline passes during
extraction, the worker cancels the claim without publishing candidates.
Scheduled reconciliation still handles cleanup.
The 0018 trigger uses the caller's permissions and removes the cursor on expiry,
discard or physical deletion. It cancels outstanding extraction claims.
No new grants, tables, credentials or public endpoints are needed.

Start `python -m memora.worker.main` from the installed backend. After a
crash, let the lease expire and let the worker reclaim the job. Do not
manually reset a completed update to processing. Inspect counts without
reading learner content or entire job payloads.

```sql
SELECT status, payload->>'workflow' AS step, count(*)
FROM background_jobs
WHERE job_type = 'ingestion.extract' AND payload ? 'workflow'
GROUP BY status, payload->>'workflow';
```

Keep the cleanup trigger in place while any worker writes checkpoints.
Before rolling back the migration, stop those workers and drain or resolve
outstanding checkpoints. The downgrade removes the trigger and function.

## Verification

Use the designated local PostgreSQL test database and synthetic providers.
The migration suite exercises an upgrade, downgrade to base and fresh upgrade.
Run it first on an empty test database.

- `tests/test_ingestion_worker.py` interrupts the transaction before
  acknowledgement, inspects the surviving cursor and verifies one event on
  replay. An unsupported version cannot produce candidates.
- `tests/test_ingestion_commit.py` checks owner isolation, an expired lease,
  same-worker reclaim, duplicate commits, expiry and discard.
- `tests/test_ingestion_verification.py` checks a real verification decision,
  the separate commit and refusal after the deadline before reconciliation.
- `tests/test_privacy_db_contracts.py` checks cursor removal during the
  existing account deletion workflow.

### Local results

| Command | Result |
| --- | --- |
| `python -m pytest tests/test_migrations.py` from backend | 15 passed, including the full migration round trip |
| `python -m pytest tests --ignore=tests/test_migrations.py --tb=short -rs` from backend | 934 passed and 7 skipped for missing local Physics source PDFs |
| `python -m ruff check backend` and `python -m ruff format --check backend` | Passed |
| `python -m pip check` and `pip-audit --require-hashes --disable-pip -r <lockfile>` | Dependency consistency passed and neither lockfile had known vulnerabilities reported |
| `docker build -t memora-backend:t33-local backend` | Built the runtime and exercised the verification route in a network-disabled container |

An initial run on the reused local test database counted two expired exports
where the privacy test expected one. After confirming the designated test
database was idle and contained test fixtures, it was reset. The unchanged
export assertion passed on the clean run. No live provider was contacted.
