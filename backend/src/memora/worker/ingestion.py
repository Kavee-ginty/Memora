"""Durable ingestion worker.

External storage/model calls happen outside database transactions. Each handler
re-checks its lease before persisting so a crashed worker cannot commit stale work.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import Connection, Engine, text

from memora.api.errors import ApiError
from memora.core.config import Settings
from memora.core.logging import correlation_id, log_context
from memora.core.model_gateway import GatewayRejected
from memora.core.telemetry import record_job_event, telemetry_span
from memora.modules.curriculum.retrieval import Catalog, Status, normalize
from memora.modules.embeddings.client import DEFAULT_MODEL_KEY, EmbeddingClient
from memora.modules.ingestion.constants import (
    CANDIDATE_SCHEMA_VERSION,
    FAILURE_CODES,
    JOB_BACKOFF_SECONDS,
    JOB_DELETE_UPLOAD,
    JOB_EXTRACT,
    JOB_RECONCILE,
    confidence_band,
    requires_verification,
)
from memora.modules.ingestion.extraction import (
    ExtractionProvider,
    ExtractionUnavailable,
    NoExtractableContent,
    build_extraction_provider,
)
from memora.modules.ingestion.grounding import ground_candidates
from memora.modules.ingestion.normalization import normalize_candidates
from memora.modules.ingestion.parsing import (
    CleanupOutcome,
    DerivativeTracker,
    DocumentParsingError,
    OcrProvider,
    ScannerUnavailableError,
    parse_document_isolated,
)
from memora.modules.ingestion.service import ManualTextProtector
from memora.modules.ingestion.storage import ObjectStorage, StorageUnavailable, build_object_storage
from memora.modules.ingestion.validation import validate_upload_envelope
from memora.worker.workflows import Step, run_ingestion

logger = logging.getLogger(__name__)
LEASE_SECONDS = 120
RECONCILE_INTERVAL_SECONDS = 60
DELETER_VERSION = "ingestion-deleter-v1"


class LeaseLost(Exception):
    """Roll back domain writes if a lease expires during the transaction."""


class IngestionWorker:
    def __init__(
        self,
        engine: Engine,
        settings: Settings,
        *,
        extractor: ExtractionProvider | None = None,
        embedding_client: EmbeddingClient | None = None,
        storage: ObjectStorage | None = None,
        protector: ManualTextProtector | None = None,
        worker_id: str | None = None,
        scanner: Callable[[bytes, str], None] | None = None,
        ocr_provider: OcrProvider | None = None,
        derivative_deleter: Callable[[str], bool] | None = None,
    ) -> None:
        self.engine = engine
        self.embedding_client = embedding_client
        self.settings = settings
        self.extractor = extractor or build_extraction_provider(settings)
        self.storage = storage or build_object_storage(settings)
        self.protector = protector
        self.worker_id = worker_id or f"ingestion-{uuid4()}"
        self.scanner = scanner
        self.ocr_provider = ocr_provider
        self.derivative_deleter = derivative_deleter
        self._pending_derivatives: list[str] = []
        self._last_reconcile = 0.0

    def _delete_derivative(self, derivative_id: str) -> bool:
        if self.derivative_deleter is not None:
            return bool(self.derivative_deleter(derivative_id))
        try:
            self.storage.delete_object(derivative_id)
            return True
        except Exception:
            return False

    def _enqueue_derivative_cleanup(
        self,
        derivative_ids: list[str],
        *,
        owner_user_id: UUID | None,
        resource_id: Any,
    ) -> None:
        """Persist failed derivative deletions to background_jobs so retries survive restarts."""
        if not derivative_ids or self.engine is None:
            return
        with self.engine.begin() as connection:
            self._scope(connection, owner_user_id)
            for did in derivative_ids:
                dedupe_key = f"derivative-cleanup:{did}"
                connection.execute(
                    text("""
                        INSERT INTO background_jobs (
                            id, job_type, dedupe_key, owner_user_id, resource_type, resource_id,
                            status, payload, attempt_count, max_attempts, available_at
                        )
                        VALUES (
                            :id, :job_type, :dedupe_key, :owner_user_id, 'derivative', :resource_id,
                            'retry_wait', CAST(:payload AS jsonb), 0, 5,
                            now() + interval '30 seconds'
                        )
                        ON CONFLICT (dedupe_key) DO NOTHING
                        """),
                    {
                        "id": uuid4(),
                        "job_type": JOB_DELETE_UPLOAD,
                        "dedupe_key": dedupe_key,
                        "owner_user_id": owner_user_id,
                        "resource_id": resource_id,
                        "payload": json.dumps({"kind": "derivative_cleanup", "derivative_id": did}),
                    },
                )

    def retry_pending_derivatives(self) -> tuple[str, ...]:
        """Retry deletion for any temporary derivatives whose previous cleanup failed."""
        if not self._pending_derivatives:
            return ()
        tracker = DerivativeTracker(_derivatives=list(self._pending_derivatives))
        tracker.reconcile(CleanupOutcome.FAILURE, deleter=self._delete_derivative)
        self._pending_derivatives = list(tracker.derivative_ids)
        return tuple(self._pending_derivatives)

    def run_once(self) -> bool:
        now = time.monotonic()
        if now - self._last_reconcile >= RECONCILE_INTERVAL_SECONDS:
            self._last_reconcile = now
            self.reconcile()
            self.retry_pending_derivatives()
        job = self._claim_job()
        if job is None:
            return False
        job_type = str(job["job_type"])
        attempt = int(job["attempt_count"])
        with (
            log_context(
                job_id=str(job["id"]),
                job_type=job_type,
                correlation_id=correlation_id(job.get("payload") or {}),
            ),
            telemetry_span("worker.ingestion_job", job_type=job_type, attempt=attempt),
        ):
            record_job_event(
                job_type=job_type,
                state="leased",
                attempt=attempt,
                queue_age_seconds=float(job["queue_age_seconds"]),
            )
            try:
                if job_type == JOB_EXTRACT:
                    self._run_graph(job)
                    return True
                if job_type == JOB_DELETE_UPLOAD:
                    self._handle_delete(job)
                    return True
                if job_type == JOB_RECONCILE:
                    self._handle_reconcile(job)
                    return True
                self._retry_or_fail(job, "unsupported_job_type")
            except LeaseLost:
                return True
            except Exception:
                logger.error("ingestion job failed safely", extra={"job_id": str(job["id"])})
                self._retry_or_fail(job, "internal_error")
            return True

    def run_forever(self, *, poll_seconds: float = 2.0) -> None:
        logger.info("ingestion worker started", extra={"worker_id": self.worker_id})
        while True:
            worked = self.run_once()
            if not worked:
                time.sleep(poll_seconds)

    def _claim_job(self) -> dict[str, Any] | None:
        with self.engine.begin() as connection:
            connection.execute(text("SET LOCAL ROLE memora_worker"))
            row = (
                connection.execute(
                    text("""
                        WITH next_job AS (
                            SELECT id FROM background_jobs
                            WHERE job_type IN (:extract_job, :delete_job, :reconcile_job)
                              AND (
                                (status IN ('queued','retry_wait') AND available_at <= now())
                                OR (status = 'leased' AND lease_expires_at <= now())
                            )
                            ORDER BY available_at
                            FOR UPDATE SKIP LOCKED
                            LIMIT 1
                        )
                        UPDATE background_jobs
                        SET status = 'leased', lease_owner = :owner,
                            lease_expires_at = now() + (:lease_seconds * interval '1 second'),
                            attempt_count = attempt_count + 1,
                            updated_at = now(), row_version = row_version + 1
                        FROM next_job
                        WHERE background_jobs.id = next_job.id
                        RETURNING background_jobs.id, job_type, owner_user_id,
                                  resource_type, resource_id, attempt_count,
                                  max_attempts, payload, background_jobs.row_version,
                                  GREATEST(0, EXTRACT(EPOCH FROM now() - available_at))
                                      AS queue_age_seconds
                        """),
                    {
                        "owner": self.worker_id,
                        "lease_seconds": LEASE_SECONDS,
                        "extract_job": JOB_EXTRACT,
                        "delete_job": JOB_DELETE_UPLOAD,
                        "reconcile_job": JOB_RECONCILE,
                    },
                )
                .mappings()
                .first()
            )
            if row is None:
                return
            return dict(row)

    def _scope(self, connection: Connection, user_id: UUID | None) -> None:
        connection.execute(text("SET LOCAL ROLE memora_worker"))
        if user_id is not None:
            connection.execute(
                text("SELECT set_config('memora.user_id', :user_id, true)"),
                {"user_id": str(user_id)},
            )

    def _lease_still_held(self, connection: Connection, job: dict[str, Any]) -> bool:
        return bool(
            connection.scalar(
                text(
                    "SELECT 1 FROM background_jobs "
                    "WHERE id = :id AND status = 'leased' AND lease_owner = :owner "
                    "AND lease_expires_at > clock_timestamp() AND row_version = :version "
                    "AND owner_user_id IS NOT DISTINCT FROM :user_id "
                    "AND resource_type = :resource_type AND resource_id = :resource_id "
                    "AND job_type = :job_type FOR UPDATE"
                ),
                {
                    "id": job["id"],
                    "owner": self.worker_id,
                    "version": job["row_version"],
                    "user_id": job["owner_user_id"],
                    "resource_type": job["resource_type"],
                    "resource_id": job["resource_id"],
                    "job_type": job["job_type"],
                },
            )
        )

    def _run_graph(self, job: dict[str, Any]) -> None:
        state: dict[str, Any] = {
            "context": None,
            "candidates": None,
            "aborted": False,
        }

        def abort() -> None:
            state["aborted"] = True

        def extract_stage() -> None:
            if state["aborted"]:
                return
            context = self._load_extraction_context(job)
            if context is None:
                abort()
                return
            try:
                candidates, failure = self._extract_candidates(context)
            except GatewayRejected:
                self._fail_extraction(job, context, "extraction_failed", allow_retry=False)
                abort()
                return
            if failure is not None:
                self._fail_extraction(job, context, failure)
                abort()
                return
            state["context"] = context
            state["candidates"] = candidates

        def normalize_stage() -> None:
            if state["aborted"] or state["context"] is None or state["candidates"] is None:
                return
            try:
                state["candidates"] = normalize_candidates(state["candidates"])
            except Exception:
                self._fail_extraction(job, state["context"], "extraction_failed", allow_retry=False)
                abort()

        def map_stage() -> None:
            if state["aborted"] or state["context"] is None or state["candidates"] is None:
                return
            try:
                state["candidates"] = self._resolve(
                    state["context"], state["candidates"], strict=False
                )
            except GatewayRejected:
                self._fail_extraction(job, state["context"], "extraction_failed", allow_retry=False)
                abort()

        def ground_stage() -> None:
            if state["aborted"] or state["context"] is None or state["candidates"] is None:
                return
            try:
                state["candidates"] = ground_candidates(
                    state["candidates"], state["context"]["catalog"]
                )
            except Exception:
                self._fail_extraction(job, state["context"], "extraction_failed", allow_retry=False)
                abort()

        def persist_stage() -> None:
            if state["aborted"] or state["context"] is None or state["candidates"] is None:
                return
            self._persist_candidates(job, state["context"], state["candidates"])

        run_ingestion(
            restore=lambda: self._restore_step(job),
            extract=extract_stage,
            resume=lambda: self._resume_verification(job),
            normalize=normalize_stage,
            map=map_stage,
            ground=ground_stage,
            persist=persist_stage,
        )

    def _restore_step(self, job: dict[str, Any]) -> Step:
        with self.engine.begin() as connection:
            self._scope(connection, job["owner_user_id"])
            if not self._lease_still_held(connection, job):
                return "stop"
            cursor = connection.scalar(
                text("SELECT payload->'workflow' FROM background_jobs WHERE id = :id"),
                {"id": job["id"]},
            )
            if (
                not job["owner_user_id"]
                or job["job_type"] != JOB_EXTRACT
                or job["resource_type"] != "learning_update"
                or cursor not in (None, "ingestion.v1.extract", "ingestion.v1.verify")
                or job["attempt_count"] > job["max_attempts"]
            ):
                self._finish_job(connection, job, "dead_lettered", "extraction_failed")
                return "stop"
            if cursor is None:
                connection.execute(
                    text("""
                        UPDATE background_jobs SET payload = payload ||
                            '{"workflow":"ingestion.v1.extract"}'::jsonb WHERE id = :id
                    """),
                    {"id": job["id"]},
                )
        return "verify" if cursor == "ingestion.v1.verify" else "extract"

    def _resume_verification(self, job: dict[str, Any]) -> None:
        # A redelivery cannot stand in for an authenticated human commit.
        with self.engine.begin() as connection:
            self._scope(connection, job["owner_user_id"])
            if not self._lease_still_held(connection, job):
                return
            status = connection.scalar(
                text(
                    "SELECT memora_ingestion_context(:resource_id, :owner_user_id)"
                    "->'update'->>'status'"
                ),
                job,
            )
            if status in ("verification_required", "committed"):
                self._finish_job(
                    connection, job, "succeeded", None, pause=status == "verification_required"
                )
            else:
                self._finish_job(connection, job, "cancelled", None)

    def _handle_extract(self, job: dict[str, Any]) -> None:
        """Compatibility full-pipeline wrapper sharing the graph stage helpers."""
        context = self._load_extraction_context(job)
        if context is None:
            return
        try:
            candidates, failure = self._extract_candidates(context)
            if failure is not None:
                self._fail_extraction(job, context, failure)
                return
            candidates = normalize_candidates(candidates)
            candidates = self._resolve(context, candidates, strict=False)
            candidates = ground_candidates(candidates, context["catalog"])
        except GatewayRejected:
            self._fail_extraction(job, context, "extraction_failed", allow_retry=False)
            return
        self._persist_candidates(job, context, candidates)

    def _load_extraction_context(self, job: dict[str, Any]) -> dict[str, Any] | None:
        owner = job["owner_user_id"]
        with self.engine.begin() as connection:
            self._scope(connection, owner)
            if not self._lease_still_held(connection, job):
                return
            payload = connection.scalar(
                text("SELECT memora_ingestion_context(:update_id, :user_id)"),
                {"update_id": job["resource_id"], "user_id": owner},
            )
            if payload is None:
                self._finish_job(connection, job, "cancelled", None)
                return
            update = dict(payload["update"])
            if update["status"] != "processing":
                self._finish_job(connection, job, "succeeded", None)
                return
            ciphertext = update["manual_text_ciphertext"]
            update["manual_text_ciphertext"] = (
                base64.b64decode(ciphertext) if ciphertext is not None else None
            )
            uploads = [dict(item) for item in payload["uploads"] or []]
            catalog = Catalog.load(connection, update)
        return {
            "update": update,
            "uploads": uploads,
            "aliases": catalog.aliases,
            "catalog": catalog,
        }

    def _can_embed(self, update):
        # Use only existing, owner-scoped API read access. Worker-only deployments
        # without consent visibility retain exact matching and verification.
        with self.engine.begin() as connection:
            if not connection.scalar(
                text("SELECT pg_has_role(session_user,'memora_api','MEMBER')")
            ):
                return False
            connection.execute(text("SET LOCAL ROLE memora_api"))
            connection.execute(
                text("SELECT set_config('memora.user_id',:id,true)"), {"id": str(update["user_id"])}
            )
            return connection.scalar(
                text("""
                SELECT EXISTS (
                  SELECT 1 FROM learning_updates
                  WHERE id=:id AND user_id=:user_id AND status='processing'
                  AND expires_at>clock_timestamp() AND subject_id=:subject_id
                  AND curriculum_version_id=:curriculum_version_id
                ) AND (
                  SELECT count(*)=4 FROM (
                    SELECT DISTINCT ON (consent_type) consent_type, decision
                    FROM consent_records WHERE user_id=:user_id
                    AND consent_type IN ('terms','privacy','material_processing','model_processing')
                    ORDER BY consent_type,decided_at DESC,created_at DESC
                  ) latest WHERE decision='granted'
                )
            """),
                update,
            )

    def _resolve(self, context, candidates, *, strict: bool = True):
        catalog = context["catalog"]
        update = context["update"]
        client = self.embedding_client

        def phrase(item):
            return item.payload.get("matched_alias") or item.payload.get("title", "")

        def uncertain(item):
            return requires_verification(item.confidence) or item.source_locator.get(
                "uncertain", False
            )

        # Collect the whole batch before checking conflicts. Otherwise a later
        # semantic proposal cannot invalidate an earlier automatic mapping.
        proposals = []
        results = []
        cache = {}
        for item in candidates:
            payload = dict(item.payload)
            locator = dict(item.source_locator)
            if item.candidate_type != "concept":
                if {"concept_id", "concept_version_id"} & payload.keys():
                    if strict:
                        raise GatewayRejected("Unexpected curriculum reference")
                    for key in ("concept_id", "concept_version_id"):
                        payload.pop(key, None)
                    locator["uncertain"] = True
                if uncertain(item):
                    locator["uncertain"] = True
                results.append(replace(item, payload=payload, source_locator=locator))
                continue
            query = phrase(item)
            if not isinstance(query, str):
                query = ""
            proposed = None
            if {"concept_id", "concept_version_id"} & payload.keys():
                proposed = (
                    payload.pop("concept_id", None),
                    payload.pop("concept_version_id", None),
                )
                if strict:
                    try:
                        valid = catalog.valid_pair(*proposed) and UUID(
                            str(proposed[1])
                        ) in catalog.exact(query)
                    except (TypeError, ValueError):
                        valid = False
                    if not valid:
                        raise GatewayRejected("Unverified curriculum reference")
            key = normalize(query)
            if (
                client
                and client.model_key == DEFAULT_MODEL_KEY
                and len(key) > 1
                and not proposed
                and not catalog.exact(query)
                and not uncertain(item)
                and key not in cache
                and len(cache) < 5
                and self._can_embed(update)
            ):
                try:
                    vector = client.embed(query)
                    with self.engine.begin() as conn:
                        self._scope(conn, update["user_id"])
                        cache[key] = catalog.similarities(conn, vector)
                except (httpx.TransportError, OSError, ValueError):
                    client = None
            proposals.append((item, payload, query, key, proposed))

        anchors = set()
        for item, _, query, _, _ in proposals:
            if not uncertain(item) and len(normalize(query)) > 1:
                direct = catalog.exact(query)
                if len(direct) == 1:
                    anchors.update(direct)

        # Only unambiguous exact matches can disambiguate duplicate labels.
        # All provisional matches, including semantic ones, can contradict.
        decisions = []
        matched = set(anchors)
        for item, payload, query, key, proposed in proposals:
            resolution = catalog.resolve(
                query,
                scores=cache.get(key),
                context=frozenset(anchors),
                proposed=proposed,
                uncertain=uncertain(item),
            )
            if resolution.winner:
                matched.add(resolution.winner.version_id)
            decisions.append((item, payload, query, key, resolution))

        conflicts = catalog.conflicting_versions(matched)
        for item, payload, query, key, resolution in decisions:
            locator = dict(item.source_locator)
            if resolution.winner and resolution.winner.version_id in conflicts:
                resolution = replace(resolution, status=Status.VERIFY, reason="contradiction")
            if resolution.status == Status.REJECTED:
                if strict:
                    raise GatewayRejected("Unverified curriculum reference")
                resolution = replace(resolution, status=Status.VERIFY)
            selected = resolution.winner
            # Keep a unique exact proposal for explicit student acceptance only.
            if (
                resolution.reason == "uncertain_source"
                and len(catalog.exact(query)) == 1
                and len(key) > 1
                and resolution.ranked
            ):
                selected = resolution.ranked[0]
            if selected:
                payload.update(
                    concept_id=str(selected.concept_id),
                    concept_version_id=str(selected.version_id),
                )
            locator["mapping"] = resolution.evidence()
            if selected:
                locator["mapping"]["version_id"] = str(selected.version_id)
            results.append(replace(item, payload=payload, source_locator=locator))
        return results

    def _extract_candidates(self, context: dict[str, Any]) -> tuple[list[Any], str | None]:
        update = context["update"]
        manual_text = None
        if update["manual_text_ciphertext"] is not None:
            if self.protector is None:
                return [], "extraction_unavailable"
            try:
                manual_text = self.protector.decrypt(
                    bytes(update["manual_text_ciphertext"]), update_id=update["id"]
                )
            except Exception:
                logger.exception("manual text could not be decrypted")
                return [], "extraction_failed"
        sources: list[tuple[dict[str, Any], bytes]] = []
        parsed_by_key: dict[str, str] = {}
        for upload in context["uploads"]:
            try:
                observed = self.storage.head_object(upload["object_key"])
                if observed is None:
                    return [], "source_unavailable"
                if observed.byte_size > self.settings.upload_max_bytes:
                    return [], "payload_too_large"
                file_bytes = self.storage.get_object(upload["object_key"])
                validate_upload_envelope(
                    payload=file_bytes,
                    declared_name=upload["declared_name"],
                    declared_media_type=upload["declared_media_type"],
                    maximum=self.settings.upload_max_bytes,
                    expected_sha256=upload["content_sha256"] or "",
                )
                parsed = parse_document_isolated(
                    payload=file_bytes,
                    declared_media_type=upload["declared_media_type"],
                    scanner=self.scanner,
                    require_scanner=self.settings.environment in {"staging", "production"},
                    ocr_provider=self.ocr_provider,
                    derivative_deleter=self.derivative_deleter,
                    strict_eof=self.settings.environment in {"staging", "production"},
                )
                failed_dids = [
                    rec.derivative_id for rec in parsed.cleanup_records if not rec.deleted
                ]
                for did in failed_dids:
                    if did not in self._pending_derivatives:
                        self._pending_derivatives.append(did)
                if failed_dids:
                    self._enqueue_derivative_cleanup(
                        failed_dids,
                        owner_user_id=update.get("owner_user_id"),
                        resource_id=update["id"],
                    )
                page_chunks = []
                for page in parsed.pages:
                    for region in page.regions:
                        if region.uncertain:
                            context.setdefault("uncertain_pages", {}).setdefault(
                                upload["object_key"], set()
                            ).add(page.page_number)
                        locator = region.locator
                        reasons = ",".join(region.uncertainty_reasons)
                        page_chunks.append(
                            f"[page {locator.page} region={locator.region_id} "
                            f"type={region.region_type.value} "
                            f"chars={locator.char_start}-{locator.char_end} "
                            f"ocr={page.is_scanned} uncertain={region.uncertain} "
                            f"confidence={region.confidence} reasons={reasons}] {region.text}"
                        )
                parsed_text = "\n\n".join(page_chunks).strip()
                if parsed_text:
                    parsed_by_key[upload["object_key"]] = parsed_text
            except StorageUnavailable:
                return [], "source_unavailable"
            except (DocumentParsingError, ScannerUnavailableError) as exc:
                return [], "source_unavailable" if exc.retryable else exc.code
            except ApiError as exc:
                return [], "source_unavailable" if exc.retryable else exc.code
            sources.append((upload, file_bytes))
        try:
            candidates = self._extract_from_sources(
                context, sources, manual_text, parsed_by_key=parsed_by_key
            )
        except NoExtractableContent:
            return [], "no_extractable_content"
        except GatewayRejected:
            raise
        except ExtractionUnavailable:
            return [], "extraction_unavailable"
        except Exception:
            logger.exception("extraction provider failed")
            return [], "extraction_failed"
        return candidates, None

    def _extract_from_sources(
        self,
        context: dict[str, Any],
        sources: list[tuple[dict[str, Any], bytes]],
        manual_text: str | None,
        *,
        parsed_by_key: dict[str, str] | None = None,
    ) -> list[Any]:
        """Run one provider call per source so every upload contributes candidates.

        A text-only provider cannot process file bytes at all, so file-only updates
        still fail with extraction_unavailable and text is extracted on its own. A
        file-capable provider keeps the text in the first call and handles the
        remaining uploads one call each; a source that yields nothing is recorded,
        and only an update with no candidates at all fails as no_extractable_content.
        """
        candidates: list[Any] = []
        supports_files = getattr(self.extractor, "supports_files", True)
        pending_text = manual_text
        if not supports_files:
            if sources:
                raise ExtractionUnavailable("File extraction requires a configured model provider.")
            if pending_text is not None:
                candidates.extend(
                    self.extractor.extract(
                        manual_text=pending_text,
                        file_bytes=None,
                        media_type=None,
                        declared_name=None,
                        aliases=context["aliases"],
                    )
                )
            return candidates
        empty_source = False
        per_upload_text = parsed_by_key or {}
        for upload, file_bytes in sources:
            call_text, pending_text = pending_text, None
            doc_text = per_upload_text.get(upload["object_key"])
            if doc_text:
                call_text = f"{call_text}\n\n{doc_text}" if call_text else doc_text
            try:
                extracted = self.extractor.extract(
                    manual_text=call_text,
                    file_bytes=file_bytes,
                    media_type=upload["declared_media_type"],
                    declared_name=upload["declared_name"],
                    aliases=context["aliases"],
                )
                uncertain = context.get("uncertain_pages", {}).get(upload["object_key"], set())
                for item in extracted:
                    page = item.source_locator.get("page")
                    # A text range across merged OCR and notes has no unique page.
                    if uncertain and (page is None or page in uncertain):
                        item = replace(
                            item, source_locator={**item.source_locator, "uncertain": True}
                        )
                    candidates.append(item)
            except NoExtractableContent:
                empty_source = True
        if pending_text is not None:
            try:
                candidates.extend(
                    self.extractor.extract(
                        manual_text=pending_text,
                        file_bytes=None,
                        media_type=None,
                        declared_name=None,
                        aliases=context["aliases"],
                    )
                )
            except NoExtractableContent:
                empty_source = True
        if empty_source and not candidates:
            raise NoExtractableContent("No approved concept or formula was recognized.")
        return candidates

    def _persist_candidates(
        self, job: dict[str, Any], context: dict[str, Any], candidates: list[Any]
    ) -> None:
        update = context["update"]
        with self.engine.begin() as connection:
            self._scope(connection, update["user_id"])
            if not self._lease_still_held(connection, job):
                return
            if not connection.scalar(
                text(
                    "SELECT memora_ingestion_mark_update("
                    ":update_id, :user_id, 'verification_required', NULL)"
                ),
                {"update_id": update["id"], "user_id": update["user_id"]},
            ):
                self._finish_job(connection, job, "cancelled", None)
                return
            connection.execute(
                text("""
                    DELETE FROM verification_requests
                    WHERE learning_update_id = :update_id AND user_id = :user_id
                      AND status IN ('pending','expired')
                    """),
                {"update_id": update["id"], "user_id": update["user_id"]},
            )
            connection.execute(
                text("""
                    DELETE FROM extraction_candidates
                    WHERE learning_update_id = :update_id AND user_id = :user_id
                      AND status IN ('candidate','needs_verification')
                    """),
                {"update_id": update["id"], "user_id": update["user_id"]},
            )
            expires_at = datetime.now(UTC) + timedelta(
                hours=self.settings.verification_expiry_hours
            )
            seen_keys: set[tuple[str, str]] = set()

            def needs_review(candidate: Any) -> bool:
                locator = candidate.source_locator
                mapping = locator.get("mapping")
                grounding = locator.get("grounding")
                return bool(
                    requires_verification(candidate.confidence)
                    or locator.get("uncertain", False)
                    or (isinstance(mapping, dict) and mapping.get("status") == Status.VERIFY)
                    or (isinstance(grounding, dict) and grounding.get("status") == Status.VERIFY)
                )

            # When equivalent mentions disagree, retain the one requiring review.
            for candidate in sorted(
                candidates,
                key=lambda c: (not needs_review(c), c.confidence),
            ):
                payload_identity = candidate.payload.get("concept_version_id") or json.dumps(
                    candidate.payload, sort_keys=True, default=str
                )
                candidate_key = (candidate.candidate_type, payload_identity)
                if candidate_key in seen_keys:
                    continue
                seen_keys.add(candidate_key)
                candidate_id = uuid4()
                needs_verification = needs_review(candidate)
                connection.execute(
                    text("""
                        INSERT INTO extraction_candidates(
                            id, learning_update_id, user_id, candidate_type,
                            candidate_payload, source_locator, confidence,
                            model_key, prompt_version, schema_version, status, expires_at
                        ) VALUES (
                            :id, :update_id, :user_id, :candidate_type,
                            CAST(:payload AS jsonb), CAST(:locator AS jsonb), :confidence,
                            :model_key, :prompt_version, :schema_version, :status, :expires_at
                        )
                        """),
                    {
                        "id": candidate_id,
                        "update_id": update["id"],
                        "user_id": update["user_id"],
                        "candidate_type": candidate.candidate_type,
                        "payload": json.dumps(candidate.payload, default=str),
                        "locator": json.dumps(candidate.source_locator, default=str),
                        "confidence": candidate.confidence,
                        "model_key": self.extractor.model_key,
                        "prompt_version": self.extractor.prompt_version,
                        "schema_version": CANDIDATE_SCHEMA_VERSION,
                        "status": "needs_verification" if needs_verification else "accepted",
                        "expires_at": expires_at,
                    },
                )
                if not needs_verification:
                    continue
                connection.execute(
                    text("""
                            INSERT INTO verification_requests(
                                learning_update_id, candidate_id, user_id,
                                reason_code, question_text, options,
                                status, expires_at
                            ) VALUES (
                                :update_id, :candidate_id, :user_id,
                                :reason, :question,
                                CAST(:options AS jsonb), 'pending', :expires_at
                            )
                            """),
                    {
                        "update_id": update["id"],
                        "candidate_id": candidate_id,
                        "user_id": update["user_id"],
                        "reason": (
                            "low_confidence_extraction"
                            if requires_verification(candidate.confidence)
                            else "uncertain_mapping"
                        ),
                        "question": f"Check this extracted {candidate.candidate_type}.",
                        "options": json.dumps(
                            {
                                "schema_version": CANDIDATE_SCHEMA_VERSION,
                                "confidence_band": confidence_band(candidate.confidence),
                                "decisions": ["accept", "edit", "reject", "merge"],
                            }
                        ),
                        "expires_at": expires_at,
                    },
                )
                continue
            for upload in context["uploads"]:
                connection.execute(
                    text("""
                        UPDATE source_uploads
                        SET status = 'validated', updated_at = now(),
                            row_version = row_version + 1
                        WHERE id = :upload_id AND status = 'processing'
                        """),
                    {"upload_id": upload["id"]},
                )
            # T19 trigger: verification-needed push signal, written in the
            # same transaction as the status transition. Identifiers only —
            # never question text or candidate content.
            connection.execute(
                text(
                    """
                    INSERT INTO outbox_events(
                        domain_event_key, aggregate_type, aggregate_id, event_type,
                        event_version, payload, correlation_id, publication_status
                    ) VALUES (
                        :event_key, 'learning_update', CAST(:update_id AS uuid),
                        'ingestion.verification_required', 1,
                        CAST(:payload AS jsonb), CAST(:correlation AS uuid), 'pending'
                    )
                    """
                ),
                {
                    "correlation": correlation_id(),
                    # Attempt-scoped: a re-extraction round legitimately
                    # re-emits for the same update; the notification worker's
                    # per-resource dispatch dedupe keeps pushes consume-once.
                    "event_key": (f"ingestion.verification_required:{update['id']}:{job['id']}"),
                    "update_id": str(update["id"]),
                    "payload": json.dumps(
                        {
                            "schema_version": "1",
                            "user_id": str(update["user_id"]),
                            "update_id": str(update["id"]),
                        }
                    ),
                },
            )
            self._finish_job(connection, job, "succeeded", None, pause=True)

    def _fail_extraction(
        self,
        job: dict[str, Any],
        context: dict[str, Any],
        failure_code: str,
        *,
        allow_retry: bool = True,
    ) -> None:
        safe_code = failure_code if failure_code in FAILURE_CODES else "extraction_failed"
        logger.warning("ingestion extraction failed", extra={"failure_code": safe_code})
        update = context["update"]
        retryable = allow_retry and safe_code in {
            "extraction_failed",
            "source_unavailable",
            "extraction_unavailable",
        }
        if retryable and job["attempt_count"] < job["max_attempts"]:
            self._retry_or_fail(job, safe_code)
            return
        with self.engine.begin() as connection:
            self._scope(connection, update["user_id"])
            if not self._lease_still_held(connection, job):
                return
            connection.execute(
                text(
                    "SELECT memora_ingestion_mark_update("
                    ":update_id, :user_id, 'failed', :failure_code)"
                ),
                {
                    "failure_code": safe_code,
                    "update_id": update["id"],
                    "user_id": update["user_id"],
                },
            )
            self._finish_job(connection, job, "dead_lettered" if retryable else "failed", safe_code)

    def _handle_delete(self, job: dict[str, Any]) -> None:
        payload = job.get("payload") or {}
        if isinstance(payload, dict) and payload.get("kind") == "derivative_cleanup":
            derivative_id = str(payload.get("derivative_id") or "").strip()
            if not derivative_id:
                with self.engine.begin() as connection:
                    self._scope(connection, job["owner_user_id"])
                    self._finish_job(connection, job, "succeeded", None)
                return
            if self.derivative_deleter is not None:
                if not self.derivative_deleter(derivative_id):
                    self._retry_or_fail(job, "deletion_failed")
                    return
                with self.engine.begin() as connection:
                    self._scope(connection, job["owner_user_id"])
                    self._finish_job(connection, job, "succeeded", None)
                return
            try:
                self.storage.delete_object(derivative_id)
                observed = self.storage.head_object(derivative_id)
            except StorageUnavailable:
                self._retry_or_fail(job, "deletion_failed")
                return
            if observed is not None:
                self._retry_or_fail(job, "deletion_failed")
                return
            with self.engine.begin() as connection:
                self._scope(connection, job["owner_user_id"])
                self._finish_job(connection, job, "succeeded", None)
            return
        with self.engine.begin() as connection:
            self._scope(connection, job["owner_user_id"])
            upload = (
                connection.execute(
                    text("""
                        SELECT id, user_id, object_key, status
                        FROM source_uploads WHERE id = :upload_id
                        """),
                    {"upload_id": job["resource_id"]},
                )
                .mappings()
                .first()
            )
            if upload is None:
                self._finish_job(connection, job, "succeeded", None)
                return
            upload = dict(upload)
            if upload["status"] == "deleted":
                self._finish_job(connection, job, "succeeded", None)
                return
        try:
            self.storage.delete_object(upload["object_key"])
            observed = self.storage.head_object(upload["object_key"])
        except StorageUnavailable:
            self._retry_or_fail(job, "deletion_failed")
            return
        if observed is not None:
            self._retry_or_fail(job, "deletion_failed")
            return
        fingerprint = hashlib.sha256(upload["object_key"].encode()).hexdigest()
        with self.engine.begin() as connection:
            self._scope(connection, upload["user_id"])
            if not self._lease_still_held(connection, job):
                return
            connection.execute(
                text("""
                    INSERT INTO deletion_proofs(
                        source_upload_id, scope, provider, target_fingerprint,
                        result, verified_at, reconciler_version
                    ) VALUES (
                        :upload_id, 'source_upload', :provider, :fingerprint,
                        'deleted', now(), :deleter_version
                    )
                    ON CONFLICT (source_upload_id, scope, provider)
                    WHERE source_upload_id IS NOT NULL DO NOTHING
                    """),
                {
                    "upload_id": upload["id"],
                    "provider": self.storage.provider_name,
                    "fingerprint": fingerprint,
                    "deleter_version": DELETER_VERSION,
                },
            )
            connection.execute(
                text("""
                    UPDATE source_uploads
                    SET status = 'deleted', deleted_at = COALESCE(deleted_at, now()),
                        updated_at = now(), row_version = row_version + 1
                    WHERE id = :upload_id
                    """),
                {"upload_id": upload["id"]},
            )
            self._finish_job(connection, job, "succeeded", None)

    def reconcile(self) -> int:
        with self.engine.begin() as connection:
            connection.execute(text("SET LOCAL ROLE memora_worker"))
            row = connection.execute(text("SELECT memora_expire_ingestion(now())")).scalar()
        return int(row or 0)

    def _handle_reconcile(self, job: dict[str, Any]) -> None:
        self.reconcile()
        with self.engine.begin() as connection:
            self._scope(connection, job["owner_user_id"])
            if self._lease_still_held(connection, job):
                self._finish_job(connection, job, "succeeded", None)

    def _retry_or_fail(self, job: dict[str, Any], failure_code: str) -> None:
        safe_code = failure_code if failure_code in FAILURE_CODES else "extraction_failed"
        attempt = int(job["attempt_count"])
        if attempt < int(job["max_attempts"]):
            record_job_event(
                job_type=str(job["job_type"]),
                state="retry_wait",
                attempt=attempt,
                terminal_reason=safe_code,
            )
            delay = JOB_BACKOFF_SECONDS[min(attempt - 1, len(JOB_BACKOFF_SECONDS) - 1)]
            with self.engine.begin() as connection:
                self._scope(connection, job["owner_user_id"])
                if not self._lease_still_held(connection, job):
                    return
                connection.execute(
                    text("""
                        UPDATE background_jobs
                        SET status = 'retry_wait', last_error_code = :code,
                            available_at = now() + (:delay * interval '1 second'),
                            lease_owner = NULL, lease_expires_at = NULL,
                            updated_at = now(), row_version = row_version + 1
                        WHERE id = :id AND status = 'leased' AND lease_owner = :owner
                        """),
                    {"code": safe_code, "delay": delay, "id": job["id"], "owner": self.worker_id},
                )
            return
        with self.engine.begin() as connection:
            self._scope(connection, job["owner_user_id"])
            if self._lease_still_held(connection, job):
                self._finish_job(connection, job, "dead_lettered", safe_code)

    def _finish_job(
        self,
        connection: Connection,
        job: dict[str, Any],
        status_value: str,
        failure_code: str | None,
        *,
        pause: bool = False,
    ) -> None:
        if not self._lease_still_held(connection, job):
            raise LeaseLost
        record_job_event(
            job_type=str(job["job_type"]),
            state=status_value,
            attempt=int(job["attempt_count"]),
            terminal_reason=failure_code,
        )
        connection.execute(
            text("""
                UPDATE background_jobs
                SET status = :status, last_error_code = :code,
                    payload = CASE WHEN :pause THEN
                        payload || '{"workflow":"ingestion.v1.verify"}'::jsonb
                        WHEN job_type = 'ingestion.extract' THEN payload - 'workflow'
                        ELSE payload END,
                    lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = now(), row_version = row_version + 1
                WHERE id = :id AND status = 'leased' AND lease_owner = :owner
                """),
            {
                "status": status_value,
                "pause": pause,
                "code": failure_code,
                "id": job["id"],
                "owner": self.worker_id,
            },
        )


def build_worker(
    settings: Settings,
    *,
    scanner: Callable[[bytes, str], None] | None = None,
    ocr_provider: OcrProvider | None = None,
    derivative_deleter: Callable[[str], bool] | None = None,
) -> IngestionWorker:
    from memora.db.runtime import database_engine
    from memora.modules.ingestion.ocr import build_ocr_provider_from_env
    from memora.modules.ingestion.scanners import build_scanner_from_env

    if settings.database_url is None:
        raise RuntimeError("MEMORA_DATABASE_URL is required for the ingestion worker")
    protector = None
    if settings.ingestion_encryption_key is not None:
        key = base64.b64decode(settings.ingestion_encryption_key.get_secret_value(), validate=True)
        protector = ManualTextProtector(key)
    return IngestionWorker(
        database_engine(settings.database_url),
        settings,
        protector=protector,
        worker_id=f"ingestion-{uuid4()}",
        scanner=scanner if scanner is not None else build_scanner_from_env(),
        ocr_provider=ocr_provider if ocr_provider is not None else build_ocr_provider_from_env(),
        derivative_deleter=derivative_deleter,
    )


__all__ = ["IngestionWorker", "build_worker"]
