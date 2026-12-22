"""T34 tests: sandboxed document parsing, OCR routing, safety gates, and derivative cleanup."""

from __future__ import annotations

import struct

import pytest

from memora.api.errors import ApiError
from memora.modules.ingestion.parsing import (
    MAX_DOCUMENT_PAGES,
    CleanupOutcome,
    DerivativeTracker,
    DocumentParsingError,
    OcrResult,
    RegionType,
    ScannerUnavailableError,
    parse_document,
)


def _make_pdf(page_texts: list[str], *, extra_raw: bytes = b"", truncated: bool = False) -> bytes:
    """Build a minimal synthetic PDF with explicit /Type /Page objects and text streams."""
    chunks: list[bytes] = [b"%PDF-1.4\n"]
    for idx, text in enumerate(page_texts, start=1):
        chunks.append(f"{idx} 0 obj\n<< /Type /Page >>\nendobj\n".encode())
        if text:
            stream = f"BT ({text}) Tj ET".encode("latin-1")
            chunks.append(
                f"{idx + 100} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode()
                + stream
                + b"\nendstream\nendobj\n"
            )
    if extra_raw:
        chunks.append(extra_raw)
    if not truncated:
        chunks.append(b"%%EOF\n")
    return b"".join(chunks)


def _make_png(width: int = 100, height: int = 100) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", len(ihdr_data))
        + b"IHDR"
        + ihdr_data
        + b"\x00\x00\x00\x00"
        + b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )


class _StubOcrProvider:
    provider_key = "stub-ocr-v1"

    def __init__(self, result: OcrResult) -> None:
        self.result = result
        self.calls: list[int] = []

    def extract_text(self, *, payload: bytes, media_type: str, page_number: int) -> OcrResult:
        self.calls.append(page_number)
        return self.result


def test_multipage_pdf_preserves_page_provenance_and_cleans_derivatives() -> None:
    deleted: list[str] = []
    pdf = _make_pdf(
        [
            "Kinematics defines velocity v = dx/dt.",
            "See Figure 2 for the free-body diagram.",
        ]
    )

    doc = parse_document(
        payload=pdf,
        declared_media_type="application/pdf",
        derivative_deleter=lambda did: deleted.append(did) or True,
    )

    assert doc.page_count == 2
    assert doc.pages[0].page_number == 1
    assert doc.pages[1].page_number == 2
    assert any(r.region_type == RegionType.FORMULA for r in doc.pages[0].regions)
    assert any(r.region_type == RegionType.DIAGRAM for r in doc.pages[1].regions)

    for page in doc.pages:
        for region in page.regions:
            loc = region.locator.to_dict()
            assert loc["page"] == page.page_number
            assert loc["derivative_id"].startswith("drv_")

    # Native text pages share one document-level derivative within the 20-cap.
    assert len(deleted) == 1
    assert len(doc.cleanup_records) == 1
    assert all(r.outcome == CleanupOutcome.SUCCESS and r.deleted for r in doc.cleanup_records)


def test_mixed_page_pdf_maps_streams_to_owning_pages() -> None:
    pdf = _make_pdf(["", "second page"])
    ocr = _StubOcrProvider(OcrResult(text="ocr page one", confidence=0.6))

    doc = parse_document(payload=pdf, declared_media_type="application/pdf", ocr_provider=ocr)

    assert doc.page_count == 2
    assert ocr.calls == [1]
    assert doc.pages[0].is_scanned is True
    assert "ocr page one" in doc.pages[0].text
    assert doc.pages[1].is_scanned is False
    assert "second page" in doc.pages[1].text


def test_thirty_page_text_pdf_stays_within_derivative_cap() -> None:
    pdf = _make_pdf([f"Physics note page {i}" for i in range(1, MAX_DOCUMENT_PAGES + 1)])
    deleted: list[str] = []

    doc = parse_document(
        payload=pdf,
        declared_media_type="application/pdf",
        derivative_deleter=lambda did: deleted.append(did) or True,
    )

    assert doc.page_count == MAX_DOCUMENT_PAGES
    assert len(deleted) == 1
    assert all(r.deleted for r in doc.cleanup_records)


def test_derivative_tracker_requires_deleter_and_retries_failed_deletes() -> None:
    tracker = DerivativeTracker()
    d1 = tracker.register()

    # Without a deleter, deletion is never falsely reported as succeeded.
    records_no_del = tracker.reconcile(CleanupOutcome.FAILURE)
    assert records_no_del[-1].deleted is False
    assert records_no_del[-1].reason == "no_deleter_configured"
    assert tracker.derivative_ids == (d1,)

    # A failed delete retains the ID for durable retry.
    records_fail = tracker.reconcile(CleanupOutcome.FAILURE, deleter=lambda _did: False)
    assert records_fail[-1].deleted is False
    assert tracker.derivative_ids == (d1,)

    # Retry succeeds and clears the tracked ID.
    retried: list[str] = []
    records_ok = tracker.reconcile(
        CleanupOutcome.FAILURE,
        deleter=lambda did: retried.append(did) or True,
    )
    assert retried == [d1]
    assert records_ok[-1].deleted is True
    assert tracker.derivative_ids == ()


def test_scanned_pdf_routes_through_ocr_and_flags_uncertainty() -> None:
    pdf = _make_pdf([""])  # Image-only / no text stream
    ocr = _StubOcrProvider(
        OcrResult(
            text="Ohm's law V = IR",
            confidence=0.68,
            is_handwritten=False,
            diagram_detected=False,
        )
    )

    doc = parse_document(payload=pdf, declared_media_type="application/pdf", ocr_provider=ocr)

    assert ocr.calls == [1]
    assert doc.pages[0].is_scanned is True
    assert len(doc.uncertain_regions) >= 1
    assert any("ocr_extracted" in r.uncertainty_reasons for r in doc.pages[0].regions)
    assert any(r.region_type == RegionType.FORMULA for r in doc.pages[0].regions)


def test_handwritten_image_flags_handwritten_and_diagram_uncertainty() -> None:
    png = _make_png(640, 480)
    ocr = _StubOcrProvider(
        OcrResult(
            text="Rough sketch of pulley system",
            confidence=0.55,
            is_handwritten=True,
            diagram_detected=True,
        )
    )

    doc = parse_document(payload=png, declared_media_type="image/png", ocr_provider=ocr)

    assert doc.page_count == 1
    types = {r.region_type for r in doc.pages[0].regions}
    assert RegionType.HANDWRITTEN in types
    assert RegionType.DIAGRAM in types
    assert all(r.uncertain for r in doc.pages[0].regions)


def test_rejects_over_limit_page_count_before_ocr() -> None:
    pdf = _make_pdf(["page"] * (MAX_DOCUMENT_PAGES + 1))
    ocr = _StubOcrProvider(OcrResult(text="should not run", confidence=0.9))

    with pytest.raises(DocumentParsingError) as exc_info:
        parse_document(payload=pdf, declared_media_type="application/pdf", ocr_provider=ocr)

    assert exc_info.value.status_code == 422
    assert ocr.calls == []


def test_rejects_corrupt_and_malicious_pdfs_before_ocr() -> None:
    truncated = _make_pdf(["ok"], truncated=True)
    malicious = _make_pdf(["ok"], extra_raw=b"/JavaScript (app.alert(1))\n")
    ocr = _StubOcrProvider(OcrResult(text="should not run", confidence=0.9))

    for bad in (truncated, malicious):
        with pytest.raises(DocumentParsingError):
            parse_document(payload=bad, declared_media_type="application/pdf", ocr_provider=ocr)
    assert ocr.calls == []


def test_scanner_outage_fails_closed() -> None:
    pdf = _make_pdf(["Safe looking physics text"])

    def failing_scanner(payload: bytes, media_type: str) -> None:
        raise ApiError(503, "temporarily_unavailable", "down", "retry", retryable=True)

    with pytest.raises(ScannerUnavailableError) as exc_info:
        parse_document(
            payload=pdf,
            declared_media_type="application/pdf",
            scanner=failing_scanner,
        )
    assert exc_info.value.status_code == 503

    with pytest.raises(ScannerUnavailableError):
        parse_document(
            payload=pdf,
            declared_media_type="application/pdf",
            require_scanner=True,
        )


def test_derivative_tracker_reconciles_failure_and_expiry() -> None:
    deleted: list[str] = []
    tracker = DerivativeTracker()
    d1 = tracker.register()
    d2 = tracker.register()

    records = tracker.reconcile(
        CleanupOutcome.FAILURE,
        deleter=lambda did: deleted.append(did) or True,
    )
    assert deleted == [d1, d2]
    assert len(records) == 2
    assert all(r.outcome == CleanupOutcome.FAILURE and r.deleted for r in records)


@pytest.mark.parametrize("page_count", [20, 30])
def test_scanned_pdf_boundary_stays_within_derivative_cap(page_count: int) -> None:
    pdf = _make_pdf([""] * page_count)
    ocr = _StubOcrProvider(OcrResult(text="scanned page text", confidence=0.7))
    deleted: list[str] = []

    doc = parse_document(
        payload=pdf,
        declared_media_type="application/pdf",
        scanner=lambda _payload, _media_type: None,
        require_scanner=True,
        ocr_provider=ocr,
        derivative_deleter=lambda did: deleted.append(did) or True,
    )

    assert doc.page_count == page_count
    assert len(ocr.calls) == page_count
    assert len(deleted) == 1
    assert all(r.outcome == CleanupOutcome.SUCCESS and r.deleted for r in doc.cleanup_records)


def test_worker_enforces_scanner_forwards_parsed_text_and_retries_cleanup() -> None:
    import hashlib
    from types import SimpleNamespace

    pytest.importorskip("langchain_core")
    from memora.worker.ingestion import IngestionWorker

    pdf = _make_pdf(["Kinematics defines acceleration a = dv/dt."])
    sha = hashlib.sha256(pdf).hexdigest()
    ocr = _StubOcrProvider(OcrResult(text="unused", confidence=0.9))
    extracted_texts: list[str | None] = []

    class _FakeStorage:
        def head_object(self, _key: str) -> SimpleNamespace:
            return SimpleNamespace(
                object_key=_key, byte_size=len(pdf), content_type="application/pdf"
            )

        def get_object(self, _key: str) -> bytes:
            return pdf

        def delete_object(self, _key: str) -> None:
            pass

    class _FakeExtractor:
        supports_files = True

        def extract(self, *, manual_text, file_bytes, media_type, declared_name, aliases):
            extracted_texts.append(manual_text)
            return []

    settings = SimpleNamespace(environment="production", upload_max_bytes=10_000_000)
    context = {
        "update": {"id": "upd-1", "manual_text_ciphertext": None},
        "uploads": [
            {
                "object_key": "obj-1",
                "declared_name": "notes.pdf",
                "declared_media_type": "application/pdf",
                "content_sha256": sha,
            }
        ],
        "aliases": [],
    }

    # Missing scanner in production fails closed before OCR or model extraction.
    worker_no_scanner = IngestionWorker(
        engine=None,  # type: ignore[arg-type]
        settings=settings,  # type: ignore[arg-type]
        extractor=_FakeExtractor(),  # type: ignore[arg-type]
        storage=_FakeStorage(),  # type: ignore[arg-type]
        ocr_provider=ocr,
    )
    candidates, failure = worker_no_scanner._extract_candidates(context)
    assert candidates == []
    assert failure == "source_unavailable"
    assert ocr.calls == []
    assert extracted_texts == []

    # With scanner and failing deleter, parsed text is forwarded and failed ID is retained.
    should_delete = {"ok": False}

    def _deleter(_did: str) -> bool:
        return should_delete["ok"]

    worker = IngestionWorker(
        engine=None,  # type: ignore[arg-type]
        settings=settings,  # type: ignore[arg-type]
        extractor=_FakeExtractor(),  # type: ignore[arg-type]
        storage=_FakeStorage(),  # type: ignore[arg-type]
        scanner=lambda _payload, _media_type: None,
        ocr_provider=ocr,
        derivative_deleter=_deleter,
    )
    candidates, failure = worker._extract_candidates(context)
    assert failure is None
    assert len(extracted_texts) == 1
    assert extracted_texts[0] is not None
    assert "acceleration" in extracted_texts[0]
    assert len(worker._pending_derivatives) == 1

    # Retrying cleanup after deleter recovers clears the pending ID.
    should_delete["ok"] = True
    assert worker.retry_pending_derivatives() == ()


def test_worker_keeps_parsed_text_isolated_per_upload() -> None:
    import hashlib
    from types import SimpleNamespace

    pytest.importorskip("langchain_core")
    from memora.worker.ingestion import IngestionWorker

    pdf1 = _make_pdf(["First document describes momentum p = mv."])
    pdf2 = _make_pdf(["Second document describes entropy S = k ln W."])
    blobs = {"obj-1": pdf1, "obj-2": pdf2}
    extracted_calls: list[tuple[str, str | None]] = []

    class _FakeStorage:
        def head_object(self, key: str) -> SimpleNamespace:
            return SimpleNamespace(
                object_key=key, byte_size=len(blobs[key]), content_type="application/pdf"
            )

        def get_object(self, key: str) -> bytes:
            return blobs[key]

        def delete_object(self, _key: str) -> None:
            pass

    class _FakeExtractor:
        supports_files = True

        def extract(self, *, manual_text, file_bytes, media_type, declared_name, aliases):
            extracted_calls.append((declared_name, manual_text))
            return []

    settings = SimpleNamespace(environment="production", upload_max_bytes=10_000_000)
    context = {
        "update": {"id": "upd-2", "manual_text_ciphertext": None},
        "uploads": [
            {
                "object_key": "obj-1",
                "declared_name": "first.pdf",
                "declared_media_type": "application/pdf",
                "content_sha256": hashlib.sha256(pdf1).hexdigest(),
            },
            {
                "object_key": "obj-2",
                "declared_name": "second.pdf",
                "declared_media_type": "application/pdf",
                "content_sha256": hashlib.sha256(pdf2).hexdigest(),
            },
        ],
        "aliases": [],
    }

    worker = IngestionWorker(
        engine=None,  # type: ignore[arg-type]
        settings=settings,  # type: ignore[arg-type]
        extractor=_FakeExtractor(),  # type: ignore[arg-type]
        storage=_FakeStorage(),  # type: ignore[arg-type]
        scanner=lambda _payload, _media_type: None,
        derivative_deleter=lambda _did: True,
    )
    _candidates, failure = worker._extract_candidates(context)
    assert failure is None
    assert len(extracted_calls) == 2
    first_name, first_text = extracted_calls[0]
    second_name, second_text = extracted_calls[1]
    assert first_name == "first.pdf"
    assert second_name == "second.pdf"
    assert first_text is not None and "momentum" in first_text and "entropy" not in first_text
    assert second_text is not None and "entropy" in second_text and "momentum" not in second_text


def test_parse_document_isolated_runs_in_subprocess() -> None:
    from memora.modules.ingestion.parsing import parse_document_isolated

    pdf = _make_pdf(["Thermodynamics defines entropy S = k ln W."])
    doc = parse_document_isolated(
        payload=pdf,
        declared_media_type="application/pdf",
        timeout_seconds=10.0,
    )
    assert doc.page_count == 1
    assert "entropy" in doc.pages[0].text

    bad = _make_pdf(["bad"], truncated=True)
    with pytest.raises(DocumentParsingError):
        parse_document_isolated(
            payload=bad,
            declared_media_type="application/pdf",
            timeout_seconds=10.0,
        )

    with pytest.raises(DocumentParsingError) as exc_info:
        parse_document(payload=_make_pdf(["hello"]), expired=True)
    assert exc_info.value.status_code == 410


def test_pipe_limits_and_restart(tmp_path, monkeypatch):
    import sys

    from memora.modules.ingestion.ocr import bounded_command
    from memora.modules.ingestion.parsing import parse_document_isolated

    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        bounded_command([sys.executable, "-c", "print('X'*4096)"], b"", 3, 32)
    with pytest.raises(DocumentParsingError):
        parse_document_isolated(payload=_make_pdf(["timeout"]), timeout_seconds=0.001)
    with pytest.raises(DocumentParsingError):
        parse_document_isolated(payload=_make_pdf(["bad"], truncated=True))
    recovered = parse_document_isolated(payload=_make_pdf(["force"]))
    assert recovered.cleanup_records[0].reason == "decoder_exited"
    assert recovered.cleanup_records[0].deleted
    assert not list(tmp_path.iterdir())


def test_worker_mixed_scanned_handwriting(tmp_path, monkeypatch):
    import hashlib
    import os
    from types import SimpleNamespace

    from memora.modules.ingestion.ocr import TesseractOcrProvider
    from memora.worker.ingestion import IngestionWorker

    if os.name != "posix":
        pytest.skip("POSIX fixture executables")
    for name, reply in [("pdftoppm", "image"), ("tesseract", "Handwritten force")]:
        path = tmp_path / name
        path.write_text(f"#!/bin/sh\ncat >/dev/null\necho '{reply}'\n")
        path.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    pdf = _make_pdf(["Velocity", ""])
    captured = []

    def extract(**kw):
        captured.append(kw["manual_text"])
        return []

    worker = IngestionWorker(
        engine=None,
        settings=SimpleNamespace(environment="production", upload_max_bytes=1000000),
        storage=SimpleNamespace(
            head_object=lambda _: SimpleNamespace(byte_size=len(pdf)), get_object=lambda _: pdf
        ),
        extractor=SimpleNamespace(supports_files=True, extract=extract),
        scanner=lambda *_: None,
        ocr_provider=TesseractOcrProvider(),
    )
    context = {
        "update": {"id": "synthetic", "manual_text_ciphertext": None},
        "aliases": [],
        "uploads": [
            {
                "object_key": "synthetic",
                "declared_name": "notes.pdf",
                "declared_media_type": "application/pdf",
                "content_sha256": hashlib.sha256(pdf).hexdigest(),
            }
        ],
    }
    assert worker._extract_candidates(context) == ([], None)
    assert "page 1 region=p1_r1" in captured[0]
    assert "page 2 region=p2_r1 type=handwritten" in captured[0]
    assert "ocr=True uncertain=True" in captured[0]
    assert "handwritten_region" in captured[0]
    assert not worker._pending_derivatives
