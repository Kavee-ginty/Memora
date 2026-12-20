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

    # Derivatives are reconciled and deleted on success.
    assert len(deleted) == 2
    assert len(doc.cleanup_records) == 2
    assert all(r.outcome == CleanupOutcome.SUCCESS and r.deleted for r in doc.cleanup_records)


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

    with pytest.raises(DocumentParsingError) as exc_info:
        parse_document(payload=_make_pdf(["hello"]), expired=True)
    assert exc_info.value.status_code == 410
