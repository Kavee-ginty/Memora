"""T37 ingestion and verification graph tests.

Covers deterministic normalization, independent grounding, staged LangGraph
execution, and database-backed text/PDF/image paths through verification,
commit, memory exposure, expiry, replay and source deletion proof.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from memora.api.errors import ApiError
from memora.api.security import AuthContext, AuthenticatedRequest
from memora.api.v1.schemas.ingestion import (
    CreateLearningUpdateRequest,
    DeclaredFile,
    FinalizeUploadRequest,
    SubmitVerificationDecisionsRequest,
    UploadGrantRequest,
    VerificationDecision,
    VerificationDecisionValue,
)
from memora.core.config import Settings
from memora.db.seed import seed_database
from memora.modules.curriculum.retrieval import Catalog
from memora.modules.ingestion.constants import (
    MAX_CANDIDATE_TITLE_CHARS,
    MAX_SOURCE_LOCATOR_BYTES,
)
from memora.modules.ingestion.extraction import ExtractedCandidate
from memora.modules.ingestion.grounding import ground_candidates
from memora.modules.ingestion.normalization import normalize_candidate, normalize_candidates
from memora.modules.ingestion.parsing import OcrResult, parse_document
from memora.modules.ingestion.repository import IngestionRepository
from memora.modules.ingestion.service import IngestionService, ManualTextProtector
from memora.modules.ingestion.storage import MemoryObjectStorage, StorageUnavailable
from memora.worker.ingestion import IngestionWorker
from memora.worker.memory import (
    OUTCOME_IDLE,
    OUTCOME_SUCCEEDED,
    enqueue_outbox_backlog,
    process_next_job,
)
from memora.worker.workflows import run_ingestion

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PHYSICS_SUBJECT_ID = UUID("10000000-0000-0000-0000-000000000001")
INGESTION_KEY = base64.b64encode(
    hashlib.sha256(b"T37 synthetic ingestion test key").digest()
).decode("ascii")
VELOCITY_CODE = "PHYS-MEC-VELOCITY"
ACCELERATION_CODE = "PHYS-MEC-ACCELERATION"


# ---------------------------------------------------------------------------
# Pure normalization, grounding and workflow tests
# ---------------------------------------------------------------------------


def test_normalize_candidate_canonicalizes_without_uncertainty() -> None:
    concept_id = uuid4()
    normalized = normalize_candidate(
        ExtractedCandidate(
            candidate_type=" Definition ",
            payload={
                "title": "  Velocity\x00  ",
                "definition": "  Rate of displacement  ",
                "concept_id": concept_id,
                "concept_version_id": " version-4 ",
                "schema_version": "999",
            },
            source_locator={"page": 1},
            confidence=0.91,
        )
    )

    assert normalized.candidate_type == "concept"
    assert normalized.confidence == pytest.approx(0.91)
    assert normalized.payload == {
        "schema_version": "1",
        "title": "Velocity",
        "definition": "Rate of displacement",
        "concept_id": str(concept_id),
        "concept_version_id": "version-4",
    }
    assert normalized.source_locator == {
        "schema_version": "1",
        "kind": "page",
        "page": 1,
    }

    text_range = normalize_candidate(
        ExtractedCandidate(
            "claim",
            {"title": "Inertia"},
            {"kind": "text_range", "start": 0, "end": 7},
            0.8,
        )
    )
    assert text_range.source_locator == {
        "schema_version": "1",
        "kind": "text_range",
        "start": 0,
        "end": 7,
    }

    region = normalize_candidate(
        ExtractedCandidate(
            "concept",
            {"title": "Velocity"},
            {
                "page": 2,
                "region_id": "p2_r1",
                "region_type": "text",
                "derivative_id": "drv_1",
                "char_start": 0,
                "char_end": 8,
            },
            0.9,
        )
    )
    assert region.source_locator == {
        "schema_version": "1",
        "kind": "region",
        "page": 2,
        "region_id": "p2_r1",
        "region_type": "text",
        "derivative_id": "drv_1",
        "char_start": 0,
        "char_end": 8,
    }


@pytest.mark.parametrize(
    ("raw_confidence", "expected", "reason"),
    [
        (1.5, 1.0, "confidence_clamped"),
        (-0.1, 0.0, "confidence_clamped"),
        (True, 0.0, "invalid_confidence"),
        (float("nan"), 0.0, "invalid_confidence"),
        ("0.5", 0.0, "invalid_confidence"),
    ],
)
def test_normalize_confidence_clamps_and_fails_closed(
    raw_confidence: Any, expected: float, reason: str
) -> None:
    normalized = normalize_candidate(
        ExtractedCandidate(
            "concept",
            {"title": "Velocity"},
            {"kind": "text_range", "start": 0, "end": 8},
            raw_confidence,
        )
    )

    assert normalized.confidence == expected
    assert normalized.source_locator["uncertain"] is True
    assert reason in normalized.source_locator["uncertain_reasons"]


def test_normalize_untrusted_payload_is_bounded_and_json_safe() -> None:
    deep: dict[str, Any] = {"leaf": "value"}
    for index in range(10):
        deep = {f"level_{index}": deep}
    normalized = normalize_candidate(
        ExtractedCandidate(
            candidate_type="mystery-type",
            payload={
                "title": ("Title\x00" * 80),
                "concept_id": 12345,
                "concept_version_id": True,
                "bad_number": float("inf"),
                "deep": deep,
                "obj": object(),
                "schema_version": "999",
            },
            source_locator={"page": 1},
            confidence=float("inf"),
        )
    )

    assert normalized.candidate_type == "claim"
    assert normalized.confidence == 0.0
    assert normalized.payload["schema_version"] == "1"
    assert normalized.payload["concept_id"] == "12345"
    assert "concept_version_id" not in normalized.payload
    assert "bad_number" not in normalized.payload
    assert "obj" not in normalized.payload
    assert "leaf" not in json.dumps(normalized.payload)
    assert len(normalized.payload["title"]) <= MAX_CANDIDATE_TITLE_CHARS
    assert "\x00" not in normalized.payload["title"]
    json.dumps(normalized.payload, allow_nan=False)
    reasons = normalized.source_locator["uncertain_reasons"]
    assert normalized.source_locator["uncertain"] is True
    assert {
        "unknown_candidate_type",
        "invalid_confidence",
        "invalid_identifier",
        "invalid_payload_value",
        "payload_truncated",
        "title_truncated",
    } <= set(reasons)

    without_ids = normalize_candidates(
        [ExtractedCandidate("concept", {"title": "Acceleration"}, {"page": 1}, 0.9)]
    )[0]
    assert "concept_id" not in without_ids.payload
    assert "concept_version_id" not in without_ids.payload


def test_normalize_oversized_and_malformed_locator_is_fail_closed_compact() -> None:
    oversized_locator: dict[str, Any] = {"page": 1}
    for index in range(30):
        oversized_locator[f"extra_{index}"] = "y" * 300
    oversized = normalize_candidate(
        ExtractedCandidate(
            "concept",
            {"title": "Velocity"},
            oversized_locator,
            0.9,
        )
    )
    encoded = json.dumps(oversized.source_locator, separators=(",", ":")).encode()
    assert len(encoded) <= MAX_SOURCE_LOCATOR_BYTES
    assert oversized.source_locator["kind"] == "page"
    assert oversized.source_locator["page"] == 1
    assert oversized.source_locator["uncertain"] is True
    assert "locator_oversized" in oversized.source_locator["uncertain_reasons"]

    malformed = normalize_candidate(
        ExtractedCandidate(
            "concept",
            {"title": "Velocity"},
            {
                "kind": "unknown",
                "page": 0,
                "bbox": [1, 2, 3],
                "start": 10,
                "end": 5,
                "uncertain": "yes",
            },
            0.9,
        )
    )
    malformed_reasons = set(malformed.source_locator["uncertain_reasons"])
    assert malformed.source_locator["uncertain"] is True
    assert "kind" not in malformed.source_locator
    assert "page" not in malformed.source_locator
    assert "bbox" not in malformed.source_locator
    assert {"invalid_uncertain_flag", "unknown_locator_kind", "invalid_locator_page"} <= (
        malformed_reasons
    )
    assert {"invalid_bbox", "invalid_text_range", "malformed_locator"} <= malformed_reasons


def _synthetic_catalog() -> tuple[Catalog, dict[str, UUID]]:
    velocity_concept, velocity_version, velocity_objective = uuid4(), uuid4(), uuid4()
    acceleration_concept, acceleration_version, acceleration_objective = (
        uuid4(),
        uuid4(),
        uuid4(),
    )
    versions = {
        velocity_version: {
            "concept_id": velocity_concept,
            "concept_version_id": velocity_version,
            "title": "Velocity",
            "stable_code": "PHYS-MEC-VELOCITY",
            "objective_id": velocity_objective,
        },
        acceleration_version: {
            "concept_id": acceleration_concept,
            "concept_version_id": acceleration_version,
            "title": "Acceleration",
            "stable_code": "PHYS-MEC-ACCELERATION",
            "objective_id": acceleration_objective,
        },
    }
    aliases = [
        {
            "concept_version_id": velocity_version,
            "alias_text": "Velocity",
            "is_preferred": True,
        },
        {
            "concept_version_id": acceleration_version,
            "alias_text": "Acceleration",
            "is_preferred": True,
        },
    ]
    catalog = Catalog(aliases=aliases, versions=versions, edges=[])
    return catalog, {
        "velocity_concept": velocity_concept,
        "velocity_version": velocity_version,
        "velocity_objective": velocity_objective,
        "acceleration_concept": acceleration_concept,
        "acceleration_version": acceleration_version,
        "acceleration_objective": acceleration_objective,
    }


def _resolved_mapping(version: UUID, objective: UUID, **overrides: Any) -> dict[str, Any]:
    mapping: dict[str, Any] = {
        "policy": "physics-retrieval-v2",
        "status": "resolved",
        "reason": "exact",
        "model": None,
        "semantic_available": False,
        "similarity": None,
        "objective": str(objective),
        "edges": [],
        "version_id": str(version),
    }
    mapping.update(overrides)
    return mapping


def _mapped_concept(
    *,
    title: str,
    concept_id: UUID,
    version_id: UUID,
    mapping: dict[str, Any] | None,
    payload_extra: dict[str, Any] | None = None,
    locator_extra: dict[str, Any] | None = None,
) -> ExtractedCandidate:
    locator: dict[str, Any] = {
        "schema_version": "1",
        "kind": "text_range",
        "start": 0,
        "end": len(title),
    }
    if mapping is not None:
        locator["mapping"] = mapping
    if locator_extra:
        locator.update(locator_extra)
    payload: dict[str, Any] = {
        "schema_version": "1",
        "title": title,
        "concept_id": str(concept_id),
        "concept_version_id": str(version_id),
    }
    if payload_extra:
        payload.update(payload_extra)
    return ExtractedCandidate("concept", payload, locator, 0.95)


def test_grounding_confirms_only_independently_verified_pairs() -> None:
    catalog, ids = _synthetic_catalog()
    mapping = _resolved_mapping(ids["velocity_version"], ids["velocity_objective"])
    candidate = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=mapping,
        payload_extra={"objective_id": str(ids["velocity_objective"])},
    )

    grounded = ground_candidates([candidate], catalog)[0]

    assert grounded.payload["concept_id"] == str(ids["velocity_concept"])
    assert grounded.payload["concept_version_id"] == str(ids["velocity_version"])
    assert grounded.source_locator["mapping"] == mapping
    assert grounded.source_locator["grounding"] == {
        "schema_version": "1",
        "policy": "physics-grounding-v1",
        "status": "confirmed",
        "reason": "verified",
    }


def test_grounding_fails_closed_on_each_independently_detected_failure() -> None:
    catalog, ids = _synthetic_catalog()
    velocity_mapping = _resolved_mapping(ids["velocity_version"], ids["velocity_objective"])
    valid = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=velocity_mapping,
    )

    cases: list[tuple[str, ExtractedCandidate, str]] = []

    missing = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=None,
    )
    cases.append(("missing_mapping", missing, "missing_mapping"))

    unapproved = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=_resolved_mapping(
            ids["velocity_version"], ids["velocity_objective"], reason="guessed"
        ),
    )
    cases.append(("unapproved_mapping", unapproved, "unapproved_mapping"))

    version_mismatch = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=_resolved_mapping(
            ids["velocity_version"], ids["velocity_objective"], version_id=str(uuid4())
        ),
    )
    cases.append(("version_mismatch", version_mismatch, "version_mismatch"))

    unapproved_pair = _mapped_concept(
        title="Velocity",
        concept_id=ids["acceleration_concept"],
        version_id=ids["velocity_version"],
        mapping=velocity_mapping,
    )
    cases.append(("unapproved_pair", unapproved_pair, "unapproved_pair"))

    objective_mismatch = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=velocity_mapping,
        payload_extra={"objective_id": str(uuid4())},
    )
    cases.append(("objective_mismatch", objective_mismatch, "objective_mismatch"))

    uncertain_source = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=velocity_mapping,
        locator_extra={"uncertain": True},
    )
    cases.append(("uncertain_source", uncertain_source, "uncertain_source"))

    missing_ids = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=velocity_mapping,
    )
    missing_ids.payload.pop("concept_id")
    missing_ids.payload.pop("concept_version_id")
    cases.append(("missing_ids", missing_ids, "missing_ids"))

    for label, case, expected_reason in cases:
        grounded = ground_candidates([case], catalog)[0]
        assert "concept_id" not in grounded.payload, label
        assert "concept_version_id" not in grounded.payload, label
        assert grounded.source_locator["mapping"]["status"] == "requires_verification", label
        assert "version_id" not in grounded.source_locator["mapping"], label
        assert grounded.source_locator["grounding"]["status"] == "requires_verification", label
        assert grounded.source_locator["grounding"]["reason"] == expected_reason, label

    unmodified = ground_candidates([valid], catalog)[0]
    assert unmodified.source_locator["grounding"]["status"] == "confirmed"


def test_grounding_detects_contradictions_and_preserves_uncertain_source_review_pair() -> None:
    catalog, ids = _synthetic_catalog()
    conflict_catalog = Catalog(
        aliases=catalog.aliases,
        versions=catalog.versions,
        edges=[
            {
                "id": uuid4(),
                "src": ids["velocity_version"],
                "dst": ids["acceleration_version"],
                "kind": "contradicts",
            }
        ],
    )
    velocity = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=_resolved_mapping(ids["velocity_version"], ids["velocity_objective"]),
    )
    acceleration = _mapped_concept(
        title="Acceleration",
        concept_id=ids["acceleration_concept"],
        version_id=ids["acceleration_version"],
        mapping=_resolved_mapping(ids["acceleration_version"], ids["acceleration_objective"]),
    )

    grounded_conflicts = ground_candidates([velocity, acceleration], conflict_catalog)

    for grounded in grounded_conflicts:
        assert "concept_id" not in grounded.payload
        assert "concept_version_id" not in grounded.payload
        assert grounded.source_locator["mapping"]["status"] == "requires_verification"
        assert grounded.source_locator["grounding"]["status"] == "requires_verification"
        assert grounded.source_locator["grounding"]["reason"] == "contradiction"

    review_mapping = {
        "status": "requires_verification",
        "reason": "uncertain_source",
        "version_id": str(ids["velocity_version"]),
    }
    review = _mapped_concept(
        title="Velocity",
        concept_id=ids["velocity_concept"],
        version_id=ids["velocity_version"],
        mapping=review_mapping,
        locator_extra={"uncertain": True},
    )
    preserved = ground_candidates([review], catalog)[0]
    assert preserved.payload["concept_id"] == str(ids["velocity_concept"])
    assert preserved.payload["concept_version_id"] == str(ids["velocity_version"])
    assert preserved.source_locator["mapping"] == review_mapping
    assert preserved.source_locator["grounding"]["status"] == "requires_verification"
    assert preserved.source_locator["grounding"]["reason"] == "uncertain_source"

    single_character = _mapped_concept(
        title="a",
        concept_id=ids["acceleration_concept"],
        version_id=ids["acceleration_version"],
        mapping={
            "status": "requires_verification",
            "reason": "uncertain_source",
            "version_id": str(ids["acceleration_version"]),
        },
    )
    rejected = ground_candidates([single_character], catalog)[0]
    assert "concept_id" not in rejected.payload
    assert rejected.source_locator["grounding"]["reason"] == "uncertain_source"

    non_concept = ExtractedCandidate(
        "claim",
        {
            "schema_version": "1",
            "title": "Private claim",
            "concept_id": str(ids["velocity_concept"]),
            "concept_version_id": str(ids["velocity_version"]),
        },
        {
            "schema_version": "1",
            "kind": "text_range",
            "start": 0,
            "end": 5,
            "mapping": _resolved_mapping(ids["velocity_version"], ids["velocity_objective"]),
        },
        0.95,
    )
    grounded_non_concept = ground_candidates([non_concept], catalog)[0]
    assert "concept_id" not in grounded_non_concept.payload
    assert "concept_version_id" not in grounded_non_concept.payload
    assert "mapping" not in grounded_non_concept.source_locator
    assert grounded_non_concept.source_locator["uncertain"] is True
    assert grounded_non_concept.source_locator["grounding"]["status"] == "not_applicable"
    assert grounded_non_concept.source_locator["grounding"]["reason"] == "non_concept"


def test_workflow_runs_stages_in_order_and_verify_never_auto_commits() -> None:
    calls: list[str] = []

    def restore_extract() -> Any:
        calls.append("restore")
        return "extract"

    def restore_verify() -> Any:
        calls.append("restore")
        return "verify"

    def restore_stop() -> Any:
        calls.append("restore")
        return "stop"

    run_ingestion(
        restore=restore_extract,
        extract=lambda: calls.append("extract"),
        normalize=lambda: calls.append("normalize"),
        map=lambda: calls.append("map"),
        ground=lambda: calls.append("ground"),
        persist=lambda: calls.append("persist"),
        resume=lambda: calls.append("resume"),
    )
    assert calls == ["restore", "extract", "normalize", "map", "ground", "persist"]

    calls.clear()
    run_ingestion(
        restore=restore_verify,
        extract=lambda: calls.append("extract"),
        normalize=lambda: calls.append("normalize"),
        map=lambda: calls.append("map"),
        ground=lambda: calls.append("ground"),
        persist=lambda: calls.append("persist"),
        resume=lambda: calls.append("resume"),
    )
    assert calls == ["restore", "resume"]

    calls.clear()
    run_ingestion(
        restore=restore_stop,
        extract=lambda: calls.append("extract"),
        resume=lambda: calls.append("resume"),
        normalize=lambda: calls.append("normalize"),
        map=lambda: calls.append("map"),
        ground=lambda: calls.append("ground"),
        persist=lambda: calls.append("persist"),
    )
    assert calls == ["restore"]

    calls.clear()
    run_ingestion(
        restore=restore_extract,
        extract=lambda: calls.append("extract"),
        resume=lambda: calls.append("resume"),
    )
    assert calls == ["restore", "extract"]


# ---------------------------------------------------------------------------
# Database fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def graph_engine() -> Engine:
    database_url = os.getenv("MEMORA_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("MEMORA_TEST_DATABASE_URL is not configured")
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("MEMORA_DATABASE_URL", database_url)
    config = Config(BACKEND_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")
    seed_database(database_url)
    engine = create_engine(database_url, connect_args={"connect_timeout": 10})
    yield engine
    engine.dispose()
    monkeypatch.undo()


class ToggleDeleteStorage(MemoryObjectStorage):
    def __init__(self) -> None:
        super().__init__()
        self.fail_deletes = False
        self.deleted_keys: list[str] = []

    def delete_object(self, object_key: str) -> None:
        if self.fail_deletes:
            raise StorageUnavailable("synthetic provider outage")
        self.deleted_keys.append(object_key)
        super().delete_object(object_key)


class RecordingExtractionProvider:
    model_key = "graph-fixed-provider"
    prompt_version = "v1"
    supports_files = True

    def __init__(self, candidates: list[ExtractedCandidate]) -> None:
        self.candidates = candidates
        self.calls: list[dict[str, Any]] = []

    def extract(self, **kwargs: Any) -> list[ExtractedCandidate]:
        self.calls.append(kwargs)
        return list(self.candidates)


class StubOcrProvider:
    provider_key = "graph-stub-ocr-v1"

    def __init__(self, result: OcrResult) -> None:
        self.result = result
        self.calls: list[int] = []

    def extract_text(self, *, payload: bytes, media_type: str, page_number: int) -> OcrResult:
        self.calls.append(page_number)
        return self.result


def _create_user(engine: Engine) -> AuthenticatedRequest:
    now = datetime.now(UTC)
    subject = str(uuid4())
    with engine.begin() as connection:
        user_id = connection.scalar(
            text("""
                INSERT INTO users(
                    oidc_issuer, oidc_subject, status, default_timezone, locale
                ) VALUES ('https://synthetic.supabase.co/auth/v1', :subject, 'active',
                          'Asia/Colombo', 'en-LK')
                RETURNING id
                """),
            {"subject": subject},
        )
        for consent_type in ("terms", "privacy", "material_processing", "model_processing"):
            connection.execute(
                text("""
                    INSERT INTO consent_records(
                        user_id, consent_type, policy_version, decision, decided_at, evidence
                    ) VALUES (
                        :user_id, :consent_type, 'synthetic-v1', 'granted', now(),
                        '{"schema_version":"1"}'
                    )
                    """),
                {"user_id": user_id, "consent_type": consent_type},
            )
    return AuthenticatedRequest(
        context=AuthContext(
            issuer="https://synthetic.supabase.co/auth/v1",
            subject=subject,
            session_id=uuid4(),
            role="authenticated",
            authenticated_at=now,
            expires_at=now + timedelta(minutes=5),
        ),
        access_token=SecretStr("synthetic-token"),
    )


@pytest.fixture
def graph_context(graph_engine: Engine) -> dict[str, Any]:
    with graph_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE background_jobs, outbox_events, memory_events, memory_decisions, "
                "learner_concept_states, learning_updates, source_uploads, "
                "extraction_candidates, verification_requests, verification_decisions, "
                "knowledge_commits, private_knowledge_items, deletion_proofs, "
                "idempotency_records, audit_events CASCADE"
            )
        )
    settings = Settings(
        _env_file=None,
        environment="local",
        database_url=os.environ["MEMORA_TEST_DATABASE_URL"],
        ingestion_encryption_key=SecretStr(INGESTION_KEY),
        extraction_provider="deterministic",
        object_storage_provider="memory",
        upload_max_bytes=1048576,
        ingestion_expiry_hours=72,
        verification_expiry_hours=72,
    )
    storage = ToggleDeleteStorage()
    protector = ManualTextProtector(base64.b64decode(INGESTION_KEY))
    repository = IngestionRepository(graph_engine)
    service = IngestionService(repository, storage, settings, protector)
    return {
        "engine": graph_engine,
        "settings": settings,
        "storage": storage,
        "protector": protector,
        "repository": repository,
        "service": service,
        "auth": _create_user(graph_engine),
    }


def _make_pdf(page_texts: list[str]) -> bytes:
    chunks: list[bytes] = [b"%PDF-1.4\n"]
    for idx, page_text in enumerate(page_texts, start=1):
        chunks.append(f"{idx} 0 obj\n<< /Type /Page >>\nendobj\n".encode())
        if page_text:
            stream = f"BT ({page_text}) Tj ET".encode("latin-1")
            chunks.append(
                f"{idx + 100} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode()
                + stream
                + b"\nendstream\nendobj\n"
            )
    chunks.append(b"%%EOF\n")
    return b"".join(chunks)


def _make_png(width: int = 640, height: int = 480) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", len(ihdr_data))
        + b"IHDR"
        + ihdr_data
        + b"\x00\x00\x00\x00"
        + b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )


def _install_in_process_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    import memora.worker.ingestion as ingestion_worker

    def fake_isolated_parse(
        *,
        payload: bytes,
        declared_media_type: str | None = None,
        strict_eof: bool = True,
        scanner: Any = None,
        require_scanner: bool = False,
        ocr_provider: Any = None,
        derivative_deleter: Any = None,
        **_: Any,
    ) -> Any:
        return parse_document(
            payload=payload,
            declared_media_type=declared_media_type,
            strict_eof=strict_eof,
            scanner=scanner,
            require_scanner=require_scanner,
            ocr_provider=ocr_provider,
            derivative_deleter=derivative_deleter or (lambda _did: True),
        )

    monkeypatch.setattr(ingestion_worker, "parse_document_isolated", fake_isolated_parse)


def _worker(
    ctx: dict[str, Any],
    extractor: Any,
    *,
    ocr_provider: Any = None,
) -> IngestionWorker:
    return IngestionWorker(
        ctx["engine"],
        ctx["settings"],
        storage=ctx["storage"],
        protector=ctx["protector"],
        extractor=extractor,
        ocr_provider=ocr_provider,
        worker_id=f"graph-worker-{uuid4()}",
    )


def _concept_pair(engine: Engine, stable_code: str) -> dict[str, Any]:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text("""
                    SELECT cv.concept_id, cv.id AS version_id, cv.title
                    FROM concept_versions cv
                    JOIN concepts c ON c.id = cv.concept_id
                    JOIN concept_objective_maps m ON m.concept_version_id = cv.id
                    JOIN learning_objectives lo ON lo.id = m.learning_objective_id
                    WHERE c.stable_code = :code
                      AND c.status = 'approved'
                      AND cv.content_status = 'approved'
                      AND lo.status = 'approved'
                    ORDER BY m.coverage_weight DESC, lo.id, cv.version_no DESC
                    LIMIT 1
                    """),
                {"code": stable_code},
            )
            .mappings()
            .one()
        )
    return dict(row)


def _concept(
    title: str,
    *,
    confidence: float = 0.95,
    locator: dict[str, Any] | None = None,
) -> ExtractedCandidate:
    return ExtractedCandidate(
        candidate_type="concept",
        payload={"title": title},
        source_locator=locator or {"kind": "text_range", "start": 0, "end": max(1, len(title))},
        confidence=confidence,
    )


def _create_manual_update(ctx: dict[str, Any], manual_text: str = "Synthetic study note.") -> UUID:
    update = ctx["service"].create(
        ctx["auth"],
        CreateLearningUpdateRequest(
            subject_id=PHYSICS_SUBJECT_ID,
            input_type="manual_text",
            learned_at=datetime.now(UTC),
            client_operation_id=uuid4(),
            manual_text=manual_text,
        ),
        idempotency_key=str(uuid4()),
    )
    return update.id


def _create_file_update(
    ctx: dict[str, Any],
    *,
    input_type: str,
    declared_name: str,
    media_type: str,
    payload: bytes,
) -> tuple[UUID, UUID, str]:
    digest = hashlib.sha256(payload).hexdigest()
    created = ctx["service"].create(
        ctx["auth"],
        CreateLearningUpdateRequest(
            subject_id=PHYSICS_SUBJECT_ID,
            input_type=input_type,
            learned_at=datetime.now(UTC),
            client_operation_id=uuid4(),
            files=[
                DeclaredFile(
                    declared_name=declared_name,
                    declared_media_type=media_type,
                    byte_size=len(payload),
                    content_sha256=digest,
                )
            ],
        ),
        idempotency_key=str(uuid4()),
    )
    grant = ctx["service"].grant(
        ctx["auth"],
        created.id,
        UploadGrantRequest(
            declared_name=declared_name,
            declared_media_type=media_type,
            byte_size=len(payload),
            content_sha256=digest,
        ),
        idempotency_key=str(uuid4()),
    )
    upload = ctx["repository"].get_upload(ctx["auth"].context, created.id, grant.upload_id)
    object_key = upload["object_key"]
    ctx["storage"].put_object(object_key, payload, media_type)
    ctx["service"].finalize(
        ctx["auth"],
        created.id,
        grant.upload_id,
        FinalizeUploadRequest(
            observed_size=len(payload),
            content_sha256=digest,
            client_operation_id=uuid4(),
        ),
        idempotency_key=str(uuid4()),
    )
    return created.id, grant.upload_id, object_key


def _candidate_rows(engine: Engine, update_id: UUID) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        rows = (
            connection.execute(
                text("""
                    SELECT id, candidate_type, candidate_payload, source_locator, status,
                           confidence, row_version
                    FROM extraction_candidates
                    WHERE learning_update_id = :update_id
                    ORDER BY created_at, id
                    """),
                {"update_id": update_id},
            )
            .mappings()
            .all()
        )
    return [dict(row) for row in rows]


def _user_id(engine: Engine, auth: AuthenticatedRequest) -> UUID:
    with engine.connect() as connection:
        return UUID(
            str(
                connection.scalar(
                    text("SELECT id FROM users WHERE oidc_subject = :subject"),
                    {"subject": auth.context.subject},
                )
            )
        )


def _memory_counts(engine: Engine, user_id: UUID) -> tuple[int, int, int]:
    with engine.connect() as connection:
        return tuple(
            int(
                connection.scalar(
                    text(f"SELECT count(*) FROM {table} WHERE user_id = :user_id"),
                    {"user_id": str(user_id)},
                )
            )
            for table in ("memory_events", "memory_decisions", "learner_concept_states")
        )  # type: ignore[return-value]


def _scheduled_outbox_count(engine: Engine, user_id: UUID) -> int:
    with engine.connect() as connection:
        return int(
            connection.scalar(
                text(
                    "SELECT count(*) FROM outbox_events WHERE event_type = "
                    "'memory.schedule_changed' AND payload->>'user_id' = :user_id"
                ),
                {"user_id": str(user_id)},
            )
        )


def _process_memory_outbox(engine: Engine) -> tuple[int, int]:
    now = datetime.now(UTC)
    with engine.begin() as connection:
        enqueued = enqueue_outbox_backlog(connection, now=now)
    processed = 0
    while True:
        outcome = process_next_job(
            engine,
            now=datetime.now(UTC),
            lease_owner=f"graph-memory-{uuid4()}",
        )
        if outcome == OUTCOME_IDLE:
            return enqueued, processed
        assert outcome == OUTCOME_SUCCEEDED, outcome
        processed += 1
        assert processed < 10


def _drain_ingestion(worker: IngestionWorker, *, max_steps: int = 10) -> int:
    for step in range(max_steps):
        if not worker.run_once():
            return step
    raise AssertionError("Ingestion worker did not drain")


def _accept_all_pending(ctx: dict[str, Any], update_id: UUID) -> None:
    items = ctx["service"].candidates(ctx["auth"], update_id, cursor=None, limit=50).items
    pending = [item for item in items if item.requires_verification]
    if not pending:
        return
    ctx["service"].decide(
        ctx["auth"],
        update_id,
        SubmitVerificationDecisionsRequest(
            decisions=[
                VerificationDecision(
                    candidate_id=item.id,
                    candidate_version=item.candidate_version,
                    decision=VerificationDecisionValue.ACCEPT,
                )
                for item in pending
            ]
        ),
        idempotency_key=str(uuid4()),
    )


# ---------------------------------------------------------------------------
# End-to-end graph paths
# ---------------------------------------------------------------------------


def test_text_path_title_only_resolves_to_pair_and_reaches_memory_once(
    graph_context: dict[str, Any],
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    pair = _concept_pair(engine, VELOCITY_CODE)
    update_id = _create_manual_update(ctx, "Velocity is the rate of change of displacement.")
    extractor = RecordingExtractionProvider([_concept("Velocity")])
    worker = _worker(ctx, extractor)

    assert worker.run_once() is True

    rows = _candidate_rows(engine, update_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "accepted"
    assert row["candidate_payload"]["title"] == "Velocity"
    assert row["candidate_payload"]["concept_id"] == str(pair["concept_id"])
    assert row["candidate_payload"]["concept_version_id"] == str(pair["version_id"])
    assert row["source_locator"]["mapping"]["status"] == "resolved"
    assert row["source_locator"]["mapping"]["reason"] == "exact"
    assert row["source_locator"]["grounding"]["status"] == "confirmed"
    assert row["source_locator"]["grounding"]["reason"] == "verified"

    preview = ctx["service"].preview(ctx["auth"], update_id)
    assert preview.can_commit is True
    assert preview.blocked_reason is None
    assert preview.concept_count == 1

    committed = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert committed.learning_update.status == "committed"
    assert committed.committed_counts["concept"] == 1
    assert [
        (mapping.concept_id, mapping.concept_version_id) for mapping in committed.concept_mappings
    ] == [(pair["concept_id"], pair["version_id"])]
    assert committed.concept_mappings[0].title == "Velocity"

    with engine.connect() as connection:
        events = (
            connection.execute(
                text("""
                    SELECT id, payload FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'learning_update.committed'
                    """),
                {"update_id": update_id},
            )
            .mappings()
            .all()
        )
        assert len(events) == 1
        committed_payload = events[0]["payload"]
        assert len(committed_payload["committed_concepts"]) == 1
        entry = committed_payload["committed_concepts"][0]
        assert entry["concept_id"] == str(pair["concept_id"])
        assert entry["concept_version_id"] == str(pair["version_id"])
        assert entry["confidence"] == pytest.approx(0.95)
        learning_path_events = connection.scalar(
            text("""
                SELECT count(*) FROM outbox_events
                WHERE aggregate_id = :update_id
                  AND event_type = 'ingestion.learning_path_committed'
                """),
            {"update_id": update_id},
        )
        assert learning_path_events == 1

    enqueued, processed = _process_memory_outbox(engine)
    assert (enqueued, processed) == (1, 1)
    user_id = _user_id(engine, ctx["auth"])
    assert _memory_counts(engine, user_id) == (1, 1, 1)
    with engine.connect() as connection:
        memory_event = (
            connection.execute(
                text("""
                    SELECT me.event_type, me.concept_id, me.source_type,
                           lcs.active_concept_version_id
                    FROM memory_events me
                    JOIN learner_concept_states lcs
                      ON lcs.user_id = me.user_id AND lcs.concept_id = me.concept_id
                    WHERE me.user_id = :user_id
                    """),
                {"user_id": str(user_id)},
            )
            .mappings()
            .one()
        )
    assert memory_event["event_type"] == "exposure"
    assert memory_event["source_type"] == "learning_update"
    assert memory_event["concept_id"] == pair["concept_id"]
    assert memory_event["active_concept_version_id"] == pair["version_id"]
    assert _scheduled_outbox_count(engine, user_id) == 1


def test_pdf_path_reconciles_ids_deletes_source_and_exposes_memory(
    graph_context: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    _install_in_process_parser(monkeypatch)
    pair = _concept_pair(engine, VELOCITY_CODE)
    pdf = _make_pdf(["Velocity is the rate of change of displacement."])
    update_id, upload_id, object_key = _create_file_update(
        ctx,
        input_type="pdf",
        declared_name="kinematics_notes.pdf",
        media_type="application/pdf",
        payload=pdf,
    )
    extractor = RecordingExtractionProvider(
        [_concept("Velocity", locator={"kind": "page", "page": 1})]
    )
    worker = _worker(ctx, extractor)

    assert worker.run_once() is True
    assert len(extractor.calls) == 1
    assert extractor.calls[0]["declared_name"] == "kinematics_notes.pdf"
    assert extractor.calls[0]["media_type"] == "application/pdf"
    assert "Velocity is the rate of change" in extractor.calls[0]["manual_text"]

    rows = _candidate_rows(engine, update_id)
    assert len(rows) == 1
    assert rows[0]["status"] == "accepted"
    assert rows[0]["candidate_payload"]["concept_id"] == str(pair["concept_id"])
    assert rows[0]["candidate_payload"]["concept_version_id"] == str(pair["version_id"])
    assert rows[0]["source_locator"]["page"] == 1
    assert rows[0]["source_locator"]["grounding"]["status"] == "confirmed"

    committed = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert committed.learning_update.status == "committed"
    assert [(m.concept_id, m.concept_version_id) for m in committed.concept_mappings] == [
        (pair["concept_id"], pair["version_id"])
    ]
    _drain_ingestion(worker)

    assert ctx["storage"].head_object(object_key) is None
    assert object_key in ctx["storage"].deleted_keys
    with engine.connect() as connection:
        upload = (
            connection.execute(
                text("""
                    SELECT status, deleted_at FROM source_uploads WHERE id = :upload_id
                    """),
                {"upload_id": upload_id},
            )
            .mappings()
            .one()
        )
        assert upload["status"] == "deleted"
        assert upload["deleted_at"] is not None
        proofs = (
            connection.execute(
                text("""
                    SELECT result, target_fingerprint FROM deletion_proofs
                    WHERE source_upload_id = :upload_id
                    """),
                {"upload_id": upload_id},
            )
            .mappings()
            .all()
        )
        assert len(proofs) == 1
        assert proofs[0]["result"] == "deleted"
        assert proofs[0]["target_fingerprint"] == hashlib.sha256(object_key.encode()).hexdigest()

    enqueued, processed = _process_memory_outbox(engine)
    assert (enqueued, processed) == (1, 1)
    user_id = _user_id(engine, ctx["auth"])
    assert _memory_counts(engine, user_id) == (1, 1, 1)
    assert _scheduled_outbox_count(engine, user_id) == 1


def test_image_path_requires_verification_then_commits_and_deletes_source(
    graph_context: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    _install_in_process_parser(monkeypatch)
    pair = _concept_pair(engine, VELOCITY_CODE)
    png = _make_png(640, 480)
    update_id, upload_id, object_key = _create_file_update(
        ctx,
        input_type="image",
        declared_name="whiteboard_scan.png",
        media_type="image/png",
        payload=png,
    )
    ocr = StubOcrProvider(OcrResult(text="Velocity", confidence=0.92))
    extractor = RecordingExtractionProvider(
        [_concept("Velocity", locator={"kind": "page", "page": 1})]
    )
    worker = _worker(ctx, extractor, ocr_provider=ocr)

    assert worker.run_once() is True
    assert ocr.calls == [1]
    assert len(extractor.calls) == 1
    assert "Velocity" in extractor.calls[0]["manual_text"]
    assert "ocr=True" in extractor.calls[0]["manual_text"]

    rows = _candidate_rows(engine, update_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "needs_verification"
    assert row["candidate_payload"]["concept_id"] == str(pair["concept_id"])
    assert row["candidate_payload"]["concept_version_id"] == str(pair["version_id"])
    assert row["source_locator"]["uncertain"] is True
    assert row["source_locator"]["mapping"]["status"] == "requires_verification"
    assert row["source_locator"]["mapping"]["reason"] == "uncertain_source"
    assert row["source_locator"]["mapping"]["version_id"] == str(pair["version_id"])
    assert row["source_locator"]["grounding"]["status"] == "requires_verification"
    assert row["source_locator"]["grounding"]["reason"] == "uncertain_source"
    with engine.connect() as connection:
        request_reason = connection.scalar(
            text("""
                SELECT reason_code FROM verification_requests
                WHERE candidate_id = :candidate_id
                """),
            {"candidate_id": row["id"]},
        )
    assert request_reason == "uncertain_mapping"

    preview = ctx["service"].preview(ctx["auth"], update_id)
    assert preview.can_commit is False
    assert preview.blocked_reason == "verification_pending"
    with pytest.raises(ApiError) as blocked:
        ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert blocked.value.status_code == 409

    _accept_all_pending(ctx, update_id)
    committed = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert committed.learning_update.status == "committed"
    assert [(m.concept_id, m.concept_version_id) for m in committed.concept_mappings] == [
        (pair["concept_id"], pair["version_id"])
    ]
    _drain_ingestion(worker)

    assert ctx["storage"].head_object(object_key) is None
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT status FROM source_uploads WHERE id = :upload_id"),
                {"upload_id": upload_id},
            )
            == "deleted"
        )
        proof = (
            connection.execute(
                text("""
                    SELECT result, target_fingerprint FROM deletion_proofs
                    WHERE source_upload_id = :upload_id
                    """),
                {"upload_id": upload_id},
            )
            .mappings()
            .one()
        )
    assert proof["result"] == "deleted"
    assert proof["target_fingerprint"] == hashlib.sha256(object_key.encode()).hexdigest()

    enqueued, processed = _process_memory_outbox(engine)
    assert (enqueued, processed) == (1, 1)
    user_id = _user_id(engine, ctx["auth"])
    assert _memory_counts(engine, user_id) == (1, 1, 1)
    assert _scheduled_outbox_count(engine, user_id) == 1


def test_title_only_ambiguous_and_unknown_remain_unresolved_for_review(
    graph_context: dict[str, Any],
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    velocity = _concept_pair(engine, VELOCITY_CODE)
    update_id = _create_manual_update(
        ctx, "Velocity, a and opaque description are title-only mentions."
    )
    extractor = RecordingExtractionProvider(
        [
            _concept("Velocity"),
            _concept("a"),
            _concept("opaque description"),
        ]
    )
    worker = _worker(ctx, extractor)

    assert worker.run_once() is True

    rows = {row["candidate_payload"]["title"]: row for row in _candidate_rows(engine, update_id)}
    assert set(rows) == {"Velocity", "a", "opaque description"}

    resolved = rows["Velocity"]
    assert resolved["status"] == "accepted"
    assert resolved["candidate_payload"]["concept_id"] == str(velocity["concept_id"])
    assert resolved["candidate_payload"]["concept_version_id"] == str(velocity["version_id"])
    assert resolved["source_locator"]["grounding"]["status"] == "confirmed"

    ambiguous = rows["a"]
    assert ambiguous["status"] == "needs_verification"
    assert "concept_id" not in ambiguous["candidate_payload"]
    assert "concept_version_id" not in ambiguous["candidate_payload"]
    assert ambiguous["source_locator"]["mapping"]["status"] == "requires_verification"
    assert ambiguous["source_locator"]["mapping"]["reason"] == "ambiguous"
    assert ambiguous["source_locator"]["grounding"]["reason"] == "ambiguous"

    unknown = rows["opaque description"]
    assert unknown["status"] == "needs_verification"
    assert "concept_id" not in unknown["candidate_payload"]
    assert "concept_version_id" not in unknown["candidate_payload"]
    assert unknown["source_locator"]["mapping"]["reason"] == "unsupported"
    assert unknown["source_locator"]["grounding"]["reason"] == "unsupported"
    assert unknown["source_locator"]["grounding"]["status"] == "requires_verification"

    with engine.connect() as connection:
        pending_count = connection.scalar(
            text("""
                SELECT count(*) FROM verification_requests
                WHERE learning_update_id = :update_id AND status = 'pending'
                """),
            {"update_id": update_id},
        )
    assert pending_count == 2
    preview = ctx["service"].preview(ctx["auth"], update_id)
    assert preview.can_commit is False
    assert preview.blocked_reason == "verification_pending"


def test_ambiguity_and_contradiction_fail_closed_without_approved_ids(
    graph_context: dict[str, Any],
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    velocity = _concept_pair(engine, VELOCITY_CODE)
    acceleration = _concept_pair(engine, ACCELERATION_CODE)
    edge_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO concept_edges(
                    id, from_concept_version_id, to_concept_version_id, edge_type,
                    confidence, status, provenance_type, provenance_ref, valid_from
                ) VALUES (
                    :id, :from_version, :to_version, 'contradicts',
                    0.9, 'approved', 'synthetic_test', 'T37 contradiction fixture',
                    now() - interval '1 minute'
                )
                """),
            {
                "id": edge_id,
                "from_version": velocity["version_id"],
                "to_version": acceleration["version_id"],
            },
        )
    try:
        update_id = _create_manual_update(
            ctx, "Velocity, Acceleration and a appear together in a contradiction note."
        )
        extractor = RecordingExtractionProvider(
            [_concept("Velocity"), _concept("Acceleration"), _concept("a")]
        )
        worker = _worker(ctx, extractor)

        assert worker.run_once() is True

        rows = {
            row["candidate_payload"]["title"]: row for row in _candidate_rows(engine, update_id)
        }
        assert set(rows) == {"Velocity", "Acceleration", "a"}
        for title, row in rows.items():
            assert row["status"] == "needs_verification", title
            assert "concept_id" not in row["candidate_payload"], title
            assert "concept_version_id" not in row["candidate_payload"], title
            assert row["source_locator"]["mapping"]["status"] == "requires_verification", title
            assert row["source_locator"]["grounding"]["status"] == "requires_verification", title

        for title in ("Velocity", "Acceleration"):
            assert rows[title]["source_locator"]["mapping"]["reason"] == "contradiction"
            assert rows[title]["source_locator"]["grounding"]["reason"] == "contradiction"
        # Contradiction against an exact anchor takes precedence over the
        # single-character ambiguity fallback, and still fails closed.
        assert rows["a"]["source_locator"]["mapping"]["reason"] == "contradiction"
        assert rows["a"]["source_locator"]["grounding"]["reason"] == "contradiction"

        with engine.connect() as connection:
            pending_count = connection.scalar(
                text("""
                    SELECT count(*) FROM verification_requests
                    WHERE learning_update_id = :update_id AND status = 'pending'
                    """),
                {"update_id": update_id},
            )
        assert pending_count == 3
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM concept_edges WHERE id = :id"), {"id": edge_id})


def test_edits_and_rejections_are_preserved_through_commit_and_memory(
    graph_context: dict[str, Any],
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    velocity = _concept_pair(engine, VELOCITY_CODE)
    acceleration = _concept_pair(engine, ACCELERATION_CODE)
    update_id = _create_manual_update(
        ctx, "Velocity, Acceleration and Linear Momentum study notes."
    )
    extractor = RecordingExtractionProvider(
        [
            _concept("Velocity", confidence=0.95),
            _concept("Acceleration", confidence=0.60),
            _concept("Linear Momentum", confidence=0.60),
        ]
    )
    worker = _worker(ctx, extractor)

    assert worker.run_once() is True

    items = ctx["service"].candidates(ctx["auth"], update_id, cursor=None, limit=20).items
    by_title = {item.display_title: item for item in items}
    assert by_title["Velocity"].status == "accepted"
    assert by_title["Velocity"].requires_verification is False
    assert by_title["Acceleration"].status == "needs_verification"
    assert by_title["Linear Momentum"].status == "needs_verification"

    with pytest.raises(ApiError) as forbidden_id:
        ctx["service"].decide(
            ctx["auth"],
            update_id,
            SubmitVerificationDecisionsRequest(
                decisions=[
                    VerificationDecision(
                        candidate_id=by_title["Acceleration"].id,
                        candidate_version=by_title["Acceleration"].candidate_version,
                        decision=VerificationDecisionValue.EDIT,
                        corrected_payload={
                            "title": "Tampered",
                            "concept_id": str(uuid4()),
                        },
                    )
                ]
            ),
            idempotency_key=str(uuid4()),
        )
    assert forbidden_id.value.status_code == 422
    assert forbidden_id.value.code == "validation_failed"

    ctx["service"].decide(
        ctx["auth"],
        update_id,
        SubmitVerificationDecisionsRequest(
            decisions=[
                VerificationDecision(
                    candidate_id=by_title["Acceleration"].id,
                    candidate_version=by_title["Acceleration"].candidate_version,
                    decision=VerificationDecisionValue.EDIT,
                    corrected_payload={
                        "title": "Acceleration reviewed",
                        "definition": "Rate of change of velocity.",
                    },
                ),
                VerificationDecision(
                    candidate_id=by_title["Linear Momentum"].id,
                    candidate_version=by_title["Linear Momentum"].candidate_version,
                    decision=VerificationDecisionValue.REJECT,
                ),
            ]
        ),
        idempotency_key=str(uuid4()),
    )

    edited_item = next(
        item
        for item in ctx["service"].candidates(ctx["auth"], update_id, cursor=None, limit=20).items
        if item.id == by_title["Acceleration"].id
    )
    assert edited_item.display_title == "Acceleration reviewed"

    rows = {row["id"]: row for row in _candidate_rows(engine, update_id)}
    edited_row = rows[by_title["Acceleration"].id]
    assert edited_row["status"] == "accepted"
    assert edited_row["candidate_payload"]["title"] == "Acceleration reviewed"
    assert edited_row["candidate_payload"]["definition"] == "Rate of change of velocity."
    assert edited_row["candidate_payload"]["concept_id"] == str(acceleration["concept_id"])
    assert edited_row["candidate_payload"]["concept_version_id"] == str(acceleration["version_id"])
    assert rows[by_title["Linear Momentum"].id]["status"] == "rejected"
    with engine.connect() as connection:
        audit = (
            connection.execute(
                text("""
                    SELECT vd.decision, vd.corrected_payload
                    FROM verification_decisions vd
                    JOIN verification_requests vr ON vr.id = vd.verification_request_id
                    WHERE vr.candidate_id = :candidate_id
                    """),
                {"candidate_id": by_title["Acceleration"].id},
            )
            .mappings()
            .one()
        )
    assert audit["decision"] == "correct"
    assert audit["corrected_payload"]["payload"]["title"] == "Acceleration reviewed"
    assert "concept_id" not in audit["corrected_payload"]["payload"]

    committed = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert committed.learning_update.status == "committed"
    assert committed.committed_counts["concept"] == 2
    assert committed.private_knowledge_count == 0
    assert {
        (mapping.concept_id, mapping.concept_version_id) for mapping in committed.concept_mappings
    } == {
        (velocity["concept_id"], velocity["version_id"]),
        (acceleration["concept_id"], acceleration["version_id"]),
    }
    assert {mapping.title for mapping in committed.concept_mappings} == {
        "Velocity",
        "Acceleration reviewed",
    }
    with engine.connect() as connection:
        statuses = {
            row["title"]: row["status"]
            for row in connection.execute(
                text("""
                    SELECT candidate_payload ->> 'title' AS title, status
                    FROM extraction_candidates
                    WHERE learning_update_id = :update_id
                    """),
                {"update_id": update_id},
            )
            .mappings()
            .all()
        }
        assert statuses == {
            "Velocity": "committed",
            "Acceleration reviewed": "committed",
            "Linear Momentum": "rejected",
        }
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM private_knowledge_items
                    WHERE learning_update_id = :update_id
                    """),
                {"update_id": update_id},
            )
            == 0
        )
        event = (
            connection.execute(
                text("""
                    SELECT payload FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'learning_update.committed'
                    """),
                {"update_id": update_id},
            )
            .mappings()
            .one()
        )
    committed_entries = event["payload"]["committed_concepts"]
    assert {(entry["concept_id"], entry["concept_version_id"]) for entry in committed_entries} == {
        (str(velocity["concept_id"]), str(velocity["version_id"])),
        (str(acceleration["concept_id"]), str(acceleration["version_id"])),
    }

    enqueued, processed = _process_memory_outbox(engine)
    assert (enqueued, processed) == (1, 1)
    user_id = _user_id(engine, ctx["auth"])
    assert _memory_counts(engine, user_id) == (2, 2, 2)
    with engine.connect() as connection:
        memory_concepts = {
            row[0]
            for row in connection.execute(
                text("SELECT concept_id FROM memory_events WHERE user_id = :user_id"),
                {"user_id": str(user_id)},
            ).all()
        }
    assert memory_concepts == {velocity["concept_id"], acceleration["concept_id"]}
    assert _scheduled_outbox_count(engine, user_id) == 2


def test_interrupted_verification_resumes_once_and_waits_for_human(
    graph_context: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    acceleration = _concept_pair(engine, ACCELERATION_CODE)
    update_id = _create_manual_update(ctx, "Acceleration review note.")
    extractor = RecordingExtractionProvider([_concept("Acceleration", confidence=0.60)])
    worker = _worker(ctx, extractor)

    job = worker._claim_job()
    assert job is not None
    assert job["resource_id"] == update_id

    def crash(*args: Any, **kwargs: Any) -> None:
        raise SystemExit

    with monkeypatch.context() as patch:
        patch.setattr(worker, "_finish_job", crash)
        with pytest.raises(SystemExit):
            worker._run_graph(job)

    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM extraction_candidates
                    WHERE learning_update_id = :update_id
                    """),
                {"update_id": update_id},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM outbox_events
                    WHERE event_type = 'ingestion.verification_required'
                    """)
            )
            == 0
        )
        interrupted = (
            connection.execute(
                text("SELECT status, payload FROM background_jobs WHERE id = :id"),
                {"id": job["id"]},
            )
            .mappings()
            .one()
        )
    assert interrupted["status"] == "leased"
    assert interrupted["payload"]["workflow"] == "ingestion.v1.extract"

    with engine.begin() as connection:
        connection.execute(
            text("UPDATE background_jobs SET lease_expires_at = now() WHERE id = :id"),
            {"id": job["id"]},
        )
    resumed = _worker(ctx, extractor)
    assert resumed.run_once() is True
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM extraction_candidates
                    WHERE learning_update_id = :update_id
                    """),
                {"update_id": update_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM verification_requests
                    WHERE learning_update_id = :update_id AND status = 'pending'
                    """),
                {"update_id": update_id},
            )
            == 1
        )
        job_row = (
            connection.execute(
                text("SELECT status, payload FROM background_jobs WHERE id = :id"),
                {"id": job["id"]},
            )
            .mappings()
            .one()
        )
    assert job_row["status"] == "succeeded"
    assert job_row["payload"]["workflow"] == "ingestion.v1.verify"
    assert resumed.run_once() is False

    _accept_all_pending(ctx, update_id)
    committed = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert committed.learning_update.status == "committed"
    assert [(m.concept_id, m.concept_version_id) for m in committed.concept_mappings] == [
        (acceleration["concept_id"], acceleration["version_id"])
    ]

    resume_job = resumed._claim_job()
    assert resume_job is not None
    assert resume_job["payload"]["workflow"] == "ingestion.v1.verify"
    with monkeypatch.context() as patch:
        patch.setattr(resumed, "_finish_job", crash)
        with pytest.raises(SystemExit):
            resumed._run_graph(resume_job)
    with engine.connect() as connection:
        mid_resume = (
            connection.execute(
                text("SELECT status, payload FROM background_jobs WHERE id = :id"),
                {"id": job["id"]},
            )
            .mappings()
            .one()
        )
    assert mid_resume["status"] == "leased"
    assert mid_resume["payload"]["workflow"] == "ingestion.v1.verify"

    with engine.begin() as connection:
        connection.execute(
            text("UPDATE background_jobs SET lease_expires_at = now() WHERE id = :id"),
            {"id": job["id"]},
        )
    assert resumed.run_once() is True
    with engine.connect() as connection:
        finished = (
            connection.execute(
                text("SELECT status, payload FROM background_jobs WHERE id = :id"),
                {"id": job["id"]},
            )
            .mappings()
            .one()
        )
        assert finished["status"] == "succeeded"
        assert "workflow" not in finished["payload"]
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM knowledge_commits
                    WHERE learning_update_id = :update_id
                    """),
                {"update_id": update_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'learning_update.committed'
                    """),
                {"update_id": update_id},
            )
            == 1
        )


def test_expiry_invalidates_pending_verification_without_commit(
    graph_context: dict[str, Any],
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    update_id = _create_manual_update(ctx, "Velocity low confidence expiry note.")
    extractor = RecordingExtractionProvider([_concept("Velocity", confidence=0.60)])
    worker = _worker(ctx, extractor)
    assert worker.run_once() is True

    item = ctx["service"].candidates(ctx["auth"], update_id, cursor=None, limit=10).items[0]
    assert item.status == "needs_verification"

    with engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE learning_updates
                SET expires_at = now() - interval '1 hour'
                WHERE id = :update_id
                """),
            {"update_id": update_id},
        )
        connection.execute(
            text("""
                UPDATE extraction_candidates
                SET expires_at = now() - interval '1 hour'
                WHERE learning_update_id = :update_id
                """),
            {"update_id": update_id},
        )
        connection.execute(
            text("""
                UPDATE verification_requests
                SET expires_at = now() - interval '1 hour'
                WHERE learning_update_id = :update_id
                """),
            {"update_id": update_id},
        )
    assert worker.reconcile() >= 1

    with engine.connect() as connection:
        candidate_status = connection.scalar(
            text("""
                SELECT status FROM extraction_candidates
                WHERE learning_update_id = :update_id
                """),
            {"update_id": update_id},
        )
        request_status = connection.scalar(
            text("""
                SELECT status FROM verification_requests
                WHERE learning_update_id = :update_id
                """),
            {"update_id": update_id},
        )
        update_status = connection.scalar(
            text("SELECT status FROM learning_updates WHERE id = :update_id"),
            {"update_id": update_id},
        )
        assert candidate_status == "expired"
        assert request_status == "expired"
        assert update_status == "expired"
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM knowledge_commits
                    WHERE learning_update_id = :update_id
                    """),
                {"update_id": update_id},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'learning_update.committed'
                    """),
                {"update_id": update_id},
            )
            == 0
        )

    with pytest.raises(ApiError) as denied_decision:
        ctx["service"].decide(
            ctx["auth"],
            update_id,
            SubmitVerificationDecisionsRequest(
                decisions=[
                    VerificationDecision(
                        candidate_id=item.id,
                        candidate_version=item.candidate_version,
                        decision=VerificationDecisionValue.ACCEPT,
                    )
                ]
            ),
            idempotency_key=str(uuid4()),
        )
    assert denied_decision.value.status_code == 409
    with pytest.raises(ApiError) as denied_commit:
        ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert denied_commit.value.status_code == 409


def test_duplicate_commit_and_outbox_replay_converge_once(
    graph_context: dict[str, Any],
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    pair = _concept_pair(engine, VELOCITY_CODE)
    update_id = _create_manual_update(ctx, "Duplicate Velocity mention regression note.")
    extractor = RecordingExtractionProvider(
        [
            _concept("Velocity", locator={"kind": "text_range", "start": 0, "end": 8}),
            _concept("Velocity", locator={"kind": "text_range", "start": 10, "end": 18}),
        ]
    )
    worker = _worker(ctx, extractor)
    assert worker.run_once() is True

    rows = _candidate_rows(engine, update_id)
    assert len(rows) == 1
    assert rows[0]["candidate_payload"]["concept_id"] == str(pair["concept_id"])

    key = str(uuid4())
    first = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=key)
    second = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=key)
    third = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert first.knowledge_commit_id == second.knowledge_commit_id == third.knowledge_commit_id
    assert first.commit_version == second.commit_version == third.commit_version == 1
    assert [(m.concept_id, m.concept_version_id) for m in first.concept_mappings] == [
        (pair["concept_id"], pair["version_id"])
    ]

    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM knowledge_commits
                    WHERE learning_update_id = :update_id
                    """),
                {"update_id": update_id},
            )
            == 1
        )
        committed_events = (
            connection.execute(
                text("""
                    SELECT id, payload FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'learning_update.committed'
                    """),
                {"update_id": update_id},
            )
            .mappings()
            .all()
        )
        assert len(committed_events) == 1
        event_id = committed_events[0]["id"]
        assert len(committed_events[0]["payload"]["committed_concepts"]) == 1
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'ingestion.learning_path_committed'
                    """),
                {"update_id": update_id},
            )
            == 1
        )

    enqueued, processed = _process_memory_outbox(engine)
    assert (enqueued, processed) == (1, 1)
    user_id = _user_id(engine, ctx["auth"])
    assert _memory_counts(engine, user_id) == (1, 1, 1)
    assert _scheduled_outbox_count(engine, user_id) == 1

    with engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO background_jobs(
                    job_type, owner_user_id, resource_type, resource_id, dedupe_key,
                    status, attempt_count, max_attempts, available_at, payload
                ) VALUES (
                    'memory.process_event', NULL, 'outbox_event', :event_id, :dedupe_key,
                    'queued', 0, 5, now(), CAST(:payload AS jsonb)
                )
                """),
            {
                "event_id": event_id,
                "dedupe_key": f"memory:outbox:{event_id}:replay",
                "payload": json.dumps({"schema_version": "1", "outbox_event_id": str(event_id)}),
            },
        )
    replay = process_next_job(engine, now=datetime.now(UTC), lease_owner=f"graph-memory-{uuid4()}")
    assert replay == OUTCOME_SUCCEEDED
    assert _memory_counts(engine, user_id) == (1, 1, 1)
    assert _scheduled_outbox_count(engine, user_id) == 1


def test_private_only_commit_never_emits_scheduling_success(
    graph_context: dict[str, Any],
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    update_id = _create_manual_update(ctx, "A private claim without an approved concept.")
    extractor = RecordingExtractionProvider(
        [
            ExtractedCandidate(
                "claim",
                {
                    "title": "Private study claim",
                    "statement": "Synthetic claim retained privately.",
                },
                {"kind": "text_range", "start": 0, "end": 20},
                0.95,
            )
        ]
    )
    worker = _worker(ctx, extractor)
    assert worker.run_once() is True

    row = _candidate_rows(engine, update_id)[0]
    assert row["status"] == "accepted"
    assert row["source_locator"]["grounding"]["status"] == "not_applicable"
    assert "concept_id" not in row["candidate_payload"]

    committed = ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))
    assert committed.learning_update.status == "committed"
    assert committed.concept_mappings == []
    assert committed.first_mission is None
    assert committed.committed_counts == {"concept": 0, "claim": 1, "edge": 0, "private": 1}
    assert committed.private_knowledge_count == 1

    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'ingestion.learning_path_committed'
                    """),
                {"update_id": update_id},
            )
            == 0
        )
        committed_event = (
            connection.execute(
                text("""
                    SELECT payload FROM outbox_events
                    WHERE aggregate_id = :update_id
                      AND event_type = 'learning_update.committed'
                    """),
                {"update_id": update_id},
            )
            .mappings()
            .one()
        )
    assert committed_event["payload"]["committed_concepts"] == []

    enqueued, processed = _process_memory_outbox(engine)
    assert (enqueued, processed) == (1, 1)
    user_id = _user_id(engine, ctx["auth"])
    assert _memory_counts(engine, user_id) == (0, 0, 0)
    assert _scheduled_outbox_count(engine, user_id) == 0


def test_deletion_failure_dead_letters_retry_and_records_proof(
    graph_context: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = graph_context
    engine: Engine = ctx["engine"]
    storage: ToggleDeleteStorage = ctx["storage"]
    _install_in_process_parser(monkeypatch)
    pdf = _make_pdf(["Velocity is the rate of change of displacement."])
    update_id, upload_id, object_key = _create_file_update(
        ctx,
        input_type="pdf",
        declared_name="retry_delete_notes.pdf",
        media_type="application/pdf",
        payload=pdf,
    )
    extractor = RecordingExtractionProvider(
        [_concept("Velocity", locator={"kind": "page", "page": 1})]
    )
    worker = _worker(ctx, extractor)
    assert worker.run_once() is True
    ctx["service"].commit(ctx["auth"], update_id, idempotency_key=str(uuid4()))

    storage.fail_deletes = True
    with engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE background_jobs SET max_attempts = 1
                WHERE resource_id = :upload_id
                  AND job_type = 'ingestion.delete_upload'
                """),
            {"upload_id": upload_id},
        )
    _drain_ingestion(worker)

    with engine.connect() as connection:
        upload = (
            connection.execute(
                text("SELECT status, deleted_at FROM source_uploads WHERE id = :upload_id"),
                {"upload_id": upload_id},
            )
            .mappings()
            .one()
        )
        assert upload["status"] == "deleting"
        assert upload["deleted_at"] is None
        assert (
            connection.scalar(
                text("""
                    SELECT count(*) FROM deletion_proofs
                    WHERE source_upload_id = :upload_id
                    """),
                {"upload_id": upload_id},
            )
            == 0
        )
        dead_job = (
            connection.execute(
                text("""
                    SELECT status, attempt_count, last_error_code FROM background_jobs
                    WHERE dedupe_key = :dedupe_key
                    """),
                {"dedupe_key": f"delete_upload:{upload_id}"},
            )
            .mappings()
            .one()
        )
        assert dead_job["status"] == "dead_lettered"
        assert dead_job["attempt_count"] == 1
        assert dead_job["last_error_code"] == "deletion_failed"
    still_present = storage.head_object(object_key)
    assert still_present is not None
    assert still_present.byte_size == len(pdf)

    storage.fail_deletes = False
    retried = ctx["service"].retry(
        ctx["auth"],
        update_id,
        stage="deletion",
        idempotency_key=str(uuid4()),
    )
    assert retried.status == "committed"
    with engine.connect() as connection:
        requeued = (
            connection.execute(
                text("""
                    SELECT status, attempt_count, last_error_code FROM background_jobs
                    WHERE dedupe_key = :dedupe_key
                    """),
                {"dedupe_key": f"delete_upload:{upload_id}"},
            )
            .mappings()
            .one()
        )
    assert requeued["status"] == "queued"
    assert requeued["attempt_count"] == 0
    assert requeued["last_error_code"] is None

    assert worker.run_once() is True
    assert storage.head_object(object_key) is None
    with engine.connect() as connection:
        upload = (
            connection.execute(
                text("""
                    SELECT status, deleted_at FROM source_uploads WHERE id = :upload_id
                    """),
                {"upload_id": upload_id},
            )
            .mappings()
            .one()
        )
        assert upload["status"] == "deleted"
        assert upload["deleted_at"] is not None
        proofs = (
            connection.execute(
                text("""
                    SELECT result, target_fingerprint FROM deletion_proofs
                    WHERE source_upload_id = :upload_id
                    """),
                {"upload_id": upload_id},
            )
            .mappings()
            .all()
        )
        assert len(proofs) == 1
        assert proofs[0]["result"] == "deleted"
        assert proofs[0]["target_fingerprint"] == hashlib.sha256(object_key.encode()).hexdigest()
        finished = (
            connection.execute(
                text("""
                    SELECT status, attempt_count, last_error_code FROM background_jobs
                    WHERE dedupe_key = :dedupe_key
                    """),
                {"dedupe_key": f"delete_upload:{upload_id}"},
            )
            .mappings()
            .one()
        )
    assert finished["status"] == "succeeded"
    assert finished["attempt_count"] == 1
    assert finished["last_error_code"] is None
    assert worker.run_once() is False

    with pytest.raises(ApiError) as duplicate_retry:
        ctx["service"].retry(
            ctx["auth"],
            update_id,
            stage="deletion",
            idempotency_key=str(uuid4()),
        )
    assert duplicate_retry.value.status_code == 409
