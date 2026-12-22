"""Durable worker entry point.

Runs the outbox-driven worker loop: polls background jobs (memory events,
privacy export/deletion) and invokes the ingestion worker once per cycle.
Reconciles expired leases and unprocessed producer evidence periodically.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, text

from memora.core.config import get_settings
from memora.core.logging import configure_logging, correlation_id, log_context
from memora.core.telemetry import record_job_event, telemetry_span
from memora.db.runtime import database_engine
from memora.modules.engagement.constants import ENGAGEMENT_JOB_TYPE
from memora.modules.privacy.repository import PrivacyRepository
from memora.worker.engagement import enqueue_engagement_backlog, handle_engagement_job
from memora.worker.ingestion import build_worker
from memora.worker.memory import (
    JOB_TYPE_MEMORY_PROCESS_EVENT,
    OUTCOME_DEAD_LETTERED,
    OUTCOME_IDLE,
    OUTCOME_LEASE_LOST,
    OUTCOME_RETRY_WAIT,
    OUTCOME_SUCCEEDED,
    POLL_SECONDS,
    RECONCILE_SECONDS,
    WORKER_ROLE,
    NonRetryableJobError,
    claim_job,
    complete_job,
    enqueue_outbox_backlog,
    fail_job,
    recover_expired_leases,
)
from memora.worker.memory import (
    handle_job as handle_memory_job,
)
from memora.worker.notifications import (
    JOB_TYPE_NOTIFICATION_SEND,
    _send_plan_outside_transaction,
    enqueue_notification_backlog,
    handle_notification_job,
    reconcile_stale_sending,
)
from memora.worker.notifications import (
    get_dispatcher as get_notification_dispatcher,
)

logger = logging.getLogger(__name__)

ALL_JOB_TYPES: tuple[str, ...] = (
    JOB_TYPE_MEMORY_PROCESS_EVENT,
    ENGAGEMENT_JOB_TYPE,
    "privacy.export",
    "privacy.deletion",
    JOB_TYPE_NOTIFICATION_SEND,
)


def _fail_and_sync(
    engine: Engine,
    *,
    job: dict[str, Any],
    lease_owner: str,
    error_code: str,
    retryable: bool,
    now: datetime,
) -> str | None:
    with engine.begin() as connection:
        connection.execute(text(f"SET LOCAL ROLE {WORKER_ROLE}"))
        status = fail_job(
            connection,
            job_id=job["id"],
            lease_owner=lease_owner,
            error_code=error_code,
            retryable=retryable,
            now=now,
        )
        if status == "dead_lettered":
            job_type = job.get("job_type")
            payload = job.get("payload") or {}
            if job_type in ("privacy.export", "privacy.deletion") and "request_id" in payload:
                request_id = UUID(str(payload["request_id"]))
                user_id = UUID(str(payload["user_id"])) if "user_id" in payload else None
                if user_id is not None:
                    connection.execute(text("SET LOCAL ROLE memora_api"))
                    connection.execute(
                        text("SELECT set_config('memora.user_id', :user_id, true)"),
                        {"user_id": str(user_id)},
                    )
                connection.execute(
                    text(
                        """
                        UPDATE privacy_requests
                        SET status = 'failed', failure_code = :error_code,
                            updated_at = :now, row_version = row_version + 1
                        WHERE id = :request_id
                          AND status IN ('requested', 'verifying', 'processing')
                        """
                    ),
                    {"request_id": request_id, "error_code": error_code, "now": now},
                )
                if job_type == "privacy.deletion" and user_id is not None:
                    connection.execute(
                        text(
                            """
                            UPDATE users
                            SET status = 'active', updated_at = :now, row_version = row_version + 1
                            WHERE id = :user_id AND status = 'deletion_pending'
                            """
                        ),
                        {"user_id": user_id, "now": now},
                    )
    return status


def process_next_job(
    engine: Engine,
    *,
    now: datetime,
    lease_owner: str,
    job_types: tuple[str, ...] = ALL_JOB_TYPES,
) -> str:
    """Claims and executes the next available background job."""
    with engine.begin() as connection:
        connection.execute(text(f"SET LOCAL ROLE {WORKER_ROLE}"))
        job = claim_job(connection, job_types=job_types, now=now, lease_owner=lease_owner)
    if job is None:
        return OUTCOME_IDLE

    job_id = job["id"]
    job_type = job["job_type"]
    payload = job.get("payload") or {}
    attempt = int(job.get("attempt_count") or 1)
    available_at = job.get("available_at")
    queue_age = (
        max(0.0, (now - available_at).total_seconds())
        if isinstance(available_at, datetime)
        else None
    )

    with (
        log_context(
            job_id=str(job_id),
            job_type=job_type,
            correlation_id=correlation_id(payload if isinstance(payload, dict) else {}),
        ),
        telemetry_span("worker.job", job_type=job_type, attempt=attempt),
    ):
        record_job_event(
            job_type=job_type,
            state="leased",
            attempt=attempt,
            queue_age_seconds=queue_age,
        )
        try:
            if job_type == JOB_TYPE_MEMORY_PROCESS_EVENT:
                handle_memory_job(engine, job, now=now)
            elif job_type == JOB_TYPE_NOTIFICATION_SEND:
                # Two-phase send (Schema 14.2): the handler plans and records
                # inside its own transaction; the external provider call runs
                # with no transaction open, then a short transaction completes
                # the ledger rows.
                plan = handle_notification_job(engine, job, now=now)
                if plan is not None and plan.is_send:
                    _send_plan_outside_transaction(engine, plan, get_notification_dispatcher(), now)
            elif job_type == ENGAGEMENT_JOB_TYPE:
                handle_engagement_job(engine, job, now=now)
            elif job_type == "privacy.export":
                request_id = UUID(str(payload["request_id"]))
                user_id = UUID(str(payload["user_id"]))
                PrivacyRepository(engine).execute_export_job(request_id, user_id)
            elif job_type == "privacy.deletion":
                request_id = UUID(str(payload["request_id"]))
                user_id = UUID(str(payload["user_id"]))
                PrivacyRepository(engine).execute_deletion_job(request_id, user_id)
            else:
                raise NonRetryableJobError("unknown_job_type")

        except NonRetryableJobError as exc:
            logger.warning(
                "Job dead-lettered non-retryable",
                extra={"job_id": str(job_id), "job_type": job_type, "error_code": exc.code},
            )
            status = _fail_and_sync(
                engine,
                job=job,
                lease_owner=lease_owner,
                error_code=exc.code,
                retryable=False,
                now=now,
            )
            outcome = OUTCOME_DEAD_LETTERED if status == "dead_lettered" else OUTCOME_LEASE_LOST
            record_job_event(
                job_type=job_type,
                state=outcome,
                attempt=attempt,
                terminal_reason=exc.code,
            )
            return outcome

        except Exception as exc:
            logger.exception(
                "Job processing failed",
                extra={
                    "job_id": str(job_id),
                    "job_type": job_type,
                    "error_code": type(exc).__name__,
                },
            )
            status = _fail_and_sync(
                engine,
                job=job,
                lease_owner=lease_owner,
                error_code="execution_failed",
                retryable=True,
                now=now,
            )
            if status is None:
                record_job_event(job_type=job_type, state=OUTCOME_LEASE_LOST, attempt=attempt)
                return OUTCOME_LEASE_LOST
            outcome = OUTCOME_RETRY_WAIT if status == "retry_wait" else OUTCOME_DEAD_LETTERED
            record_job_event(
                job_type=job_type,
                state=outcome,
                attempt=attempt,
                terminal_reason="execution_failed",
            )
            return outcome

        with engine.begin() as connection:
            connection.execute(text(f"SET LOCAL ROLE {WORKER_ROLE}"))
            completed = complete_job(connection, job_id=job_id, lease_owner=lease_owner)
        if not completed:
            logger.info("Job lease lost during completion", extra={"job_id": str(job_id)})
            record_job_event(job_type=job_type, state=OUTCOME_LEASE_LOST, attempt=attempt)
            return OUTCOME_LEASE_LOST

        record_job_event(job_type=job_type, state=OUTCOME_SUCCEEDED, attempt=attempt)
        logger.info("Job succeeded", extra={"job_id": str(job_id), "job_type": job_type})
        return OUTCOME_SUCCEEDED


def process_one_job(engine: Engine) -> bool:
    """Leases and processes one eligible background job.

    Returns True if a job was found and processed, False otherwise.
    """
    owner = f"worker-once:{os.getpid()}:{uuid4().hex[:8]}"
    outcome = process_next_job(engine, now=datetime.now(UTC), lease_owner=owner)
    return outcome not in (OUTCOME_IDLE, OUTCOME_LEASE_LOST)


def run_worker_once(engine: Engine, limit: int = 100) -> int:
    """Processes up to `limit` available jobs and returns the count processed."""
    processed = 0
    for _ in range(limit):
        if not process_one_job(engine):
            break
        processed += 1
    return processed


def run_worker(
    engine: Engine,
    *,
    poll_seconds: float = POLL_SECONDS,
    reconcile_seconds: float = RECONCILE_SECONDS,
    lease_owner: str | None = None,
    stop_after_cycles: int | None = None,
    cycle_callback: Callable[[], bool] | None = None,
) -> None:
    """Poll for background jobs forever; reconcile leases and backlog periodically."""
    owner = lease_owner or f"memora-worker:{os.getpid()}:{uuid4().hex[:8]}"
    logger.info("Durable worker started: owner=%s", owner)
    last_reconcile = 0.0
    cycles = 0
    while True:
        now = datetime.now(UTC)
        if time.monotonic() - last_reconcile >= reconcile_seconds:
            with engine.begin() as connection:
                connection.execute(text(f"SET LOCAL ROLE {WORKER_ROLE}"))
                recovered = recover_expired_leases(connection, now=now)
                enqueued = enqueue_outbox_backlog(connection, now=now)
                notifications_enqueued = enqueue_notification_backlog(connection, now=now)
                stale_sending_expired = reconcile_stale_sending(connection, now=now)
                engagement_enqueued = enqueue_engagement_backlog(connection, now=now)
                from memora.modules.privacy.repository import (
                    reconcile_expired_export_archives,
                    reconcile_privacy_deletions,
                )

                privacy_reconciled = reconcile_privacy_deletions(connection, now=now)
                exports_expired = reconcile_expired_export_archives(connection, now=now)
            if (
                recovered
                or enqueued
                or notifications_enqueued
                or stale_sending_expired
                or engagement_enqueued
                or privacy_reconciled
                or exports_expired
            ):
                logger.info(
                    "Worker reconcile: recovered=%s enqueued=%s notifications_enqueued=%s "
                    "stale_sending_expired=%s engagement_enqueued=%s privacy_reconciled=%s "
                    "exports_expired=%s",
                    recovered,
                    enqueued,
                    notifications_enqueued,
                    stale_sending_expired,
                    engagement_enqueued,
                    privacy_reconciled,
                    exports_expired,
                )
            last_reconcile = time.monotonic()

        outcome = process_next_job(engine, now=datetime.now(UTC), lease_owner=owner)
        callback_worked = cycle_callback() if cycle_callback is not None else False
        if outcome == OUTCOME_IDLE and not callback_worked:
            time.sleep(poll_seconds)
        cycles += 1
        if stop_after_cycles is not None and cycles >= stop_after_cycles:
            return


def build_worker_engine() -> Engine:
    settings = get_settings()
    database_url = settings.database_url
    if not database_url:
        raise RuntimeError("MEMORA_DATABASE_URL is required for the worker")
    return database_engine(database_url)


def build_cycle_callback(ingestion_worker, embedding_worker, clock=time.monotonic):
    """Keep ingestion available during outages without sleeping in the shared loop."""
    import httpx

    from memora.modules.embeddings.client import (
        EmbeddingAccessError,
        EmbeddingModelMismatchError,
        EmbeddingValidationError,
    )

    retry_at = 0.0
    delay = 1.0

    def cycle():
        nonlocal retry_at, delay
        worked = bool(ingestion_worker.run_once())
        if embedding_worker is None or clock() < retry_at:
            return worked
        try:
            report = embedding_worker.run_once()
        except (
            httpx.TransportError,
            TimeoutError,
            ConnectionError,
            EmbeddingAccessError,
            EmbeddingModelMismatchError,
            EmbeddingValidationError,
        ):
            retry_at = clock() + delay
            logger.warning("Embedding cycle deferred for %s seconds", delay)
            delay = min(60.0, delay * 2)
            return worked
        delay = 1.0
        return worked or report.indexed > 0

    return cycle


def build_pipeline(settings):
    ingestion_worker = build_worker(settings)
    embedding_worker = None
    if (
        settings.embedding_endpoint_url.strip()
        or settings.embedding_api_token
        or settings.embedding_allowed_hosts.strip()
    ):
        from memora.worker.embeddings import build_embedding_worker

        embedding_worker = build_embedding_worker(ingestion_worker.engine, settings)
        ingestion_worker.embedding_client = embedding_worker.client
    return ingestion_worker, embedding_worker


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    ingestion_worker, embedding_worker = build_pipeline(settings)
    _cycle_callback = build_cycle_callback(ingestion_worker, embedding_worker)

    from memora.core.export import monitoring

    if settings.environment in {"staging", "production"}:
        from memora.core.audit import audit_policy_activation

        audit_policy_activation(settings, "worker")
    with monitoring("worker"):
        run_worker(
            ingestion_worker.engine,
            cycle_callback=_cycle_callback,
        )


if __name__ == "__main__":
    main()
