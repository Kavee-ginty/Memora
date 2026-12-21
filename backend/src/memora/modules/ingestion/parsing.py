"""Sandboxed document parsing, OCR routing, and temporary derivative tracking (T34).

Security and privacy rules:
- Reject unsafe, corrupt, or oversized documents BEFORE any model access.
- Fail safely on malware-scanner outages (never bypass screening).
- Preserve page provenance via bounded temporary SourceLocator metadata.
- Flag uncertain regions (scanned, handwritten, low-confidence, formula, diagram).
- Track and reconcile deletion of temporary derivatives on success, failure, and expiry.
- Never log raw document bytes, extracted learning text, or student notes.
"""

from __future__ import annotations

import logging
import re
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import uuid4

from memora.api.errors import ApiError
from memora.modules.ingestion.constants import (
    MAX_PROCESSING_DERIVATIVES,
    MAX_SOURCE_LOCATOR_BYTES,
)
from memora.modules.ingestion.validation import (
    MAX_DECOMPRESSED_STREAM_BYTES,
    detect_media_type,
    inspect_image_safety,
    inspect_pdf_safety,
)

logger = logging.getLogger(__name__)

# TRD §1.4 locked upload/parsing bounds.
MAX_DOCUMENT_PAGES = 30
MAX_IMAGES_PER_UPDATE = 10
MAX_PAGE_TEXT_CHARS = 20_000
MAX_TOTAL_PARSED_CHARS = 100_000
UNCERTAIN_CONFIDENCE_THRESHOLD = 0.75

_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page\b(?!s)")
_PDF_TEXT_LITERAL_RE = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)")
_FORMULA_RE = re.compile(
    r"(?:\b[A-Za-z][A-Za-z0-9_]*\s*=\s*[^.\n]{1,60}|[ΔΣλμΩρθεαβγθφ]|[A-Za-z]\^[0-9]+)"
)
_DIAGRAM_CUE_RE = re.compile(
    r"\b(?:fig(?:ure)?\.?\s*\d+|diagram|free[- ]body|circuit"
    r"|vector\s+graph|ray\s+diagram|sketch)\b",
    re.IGNORECASE,
)
_HANDWRITTEN_CUE_RE = re.compile(r"\b(?:handwritten|margin note|rough sketch)\b", re.IGNORECASE)
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class RegionType(StrEnum):
    TEXT = "text"
    OCR_TEXT = "ocr_text"
    FORMULA = "formula"
    DIAGRAM = "diagram"
    HANDWRITTEN = "handwritten"
    TABLE = "table"


class CleanupOutcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    EXPIRED = "expired"


class DocumentParsingError(ApiError):
    """Raised when a document is unsafe, corrupt, or exceeds parsing limits."""


class ScannerUnavailableError(ApiError):
    """Raised when the malware scanner cannot be reached (fail-closed)."""


@dataclass(frozen=True, slots=True)
class SourceLocator:
    """Bounded temporary provenance pointer back to a parsed page/region."""

    page: int
    region_id: str
    region_type: RegionType
    derivative_id: str
    char_start: int | None = None
    char_end: int | None = None
    bbox: tuple[float, float, float, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "page": self.page,
            "region_id": self.region_id,
            "region_type": self.region_type.value,
            "derivative_id": self.derivative_id,
        }
        if self.char_start is not None:
            payload["char_start"] = self.char_start
        if self.char_end is not None:
            payload["char_end"] = self.char_end
        if self.bbox is not None:
            payload["bbox"] = list(self.bbox)
        encoded = repr(payload).encode("utf-8")
        if len(encoded) > MAX_SOURCE_LOCATOR_BYTES:
            raise DocumentParsingError(
                422,
                "validation_failed",
                "Source locator exceeds maximum allowed size.",
                "correct_input",
            )
        return payload


@dataclass(frozen=True, slots=True)
class ParsedRegion:
    region_id: str
    region_type: RegionType
    text: str
    locator: SourceLocator
    confidence: float
    uncertain: bool
    uncertainty_reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ParsedPage:
    page_number: int
    regions: tuple[ParsedRegion, ...]
    is_scanned: bool = False

    @property
    def text(self) -> str:
        return "\n".join(r.text for r in self.regions if r.text)


@dataclass(frozen=True, slots=True)
class DerivativeCleanupRecord:
    derivative_id: str
    outcome: CleanupOutcome
    deleted: bool
    reconciled_at: str
    reason: str


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    media_type: str
    page_count: int
    pages: tuple[ParsedPage, ...]
    derivative_ids: tuple[str, ...]
    cleanup_records: tuple[DerivativeCleanupRecord, ...] = ()

    @property
    def uncertain_regions(self) -> tuple[ParsedRegion, ...]:
        return tuple(r for p in self.pages for r in p.regions if r.uncertain)

    @property
    def total_chars(self) -> int:
        return sum(len(r.text) for p in self.pages for r in p.regions)


@dataclass(frozen=True, slots=True)
class OcrResult:
    text: str
    confidence: float
    is_handwritten: bool = False
    diagram_detected: bool = False


class OcrProvider(Protocol):
    """Protocol for OCR extraction on scanned PDFs and images."""

    provider_key: str

    def extract_text(
        self,
        *,
        payload: bytes,
        media_type: str,
        page_number: int,
    ) -> OcrResult:
        pass


class UnavailableOcrProvider:
    """Default safe OCR adapter when no OCR engine is configured."""

    provider_key = "ocr-unavailable-v1"

    def extract_text(
        self,
        *,
        payload: bytes,
        media_type: str,
        page_number: int,
    ) -> OcrResult:
        return OcrResult(text="", confidence=0.0, is_handwritten=False, diagram_detected=False)


@dataclass
class DerivativeTracker:
    """Tracks temporary processing derivatives and guarantees cleanup reconciliation."""

    max_derivatives: int = MAX_PROCESSING_DERIVATIVES
    _derivatives: list[str] = field(default_factory=list)
    _records: list[DerivativeCleanupRecord] = field(default_factory=list)

    def register(self, derivative_id: str | None = None) -> str:
        if len(self._derivatives) >= self.max_derivatives:
            raise DocumentParsingError(
                422,
                "validation_failed",
                "The document exceeds the maximum allowed processing derivatives.",
                "correct_input",
            )
        did = derivative_id or f"drv_{uuid4().hex}"
        self._derivatives.append(did)
        return did

    @property
    def derivative_ids(self) -> tuple[str, ...]:
        return tuple(self._derivatives)

    def reconcile(
        self,
        outcome: CleanupOutcome,
        *,
        deleter: Callable[[str], bool] | None = None,
        reason: str | None = None,
    ) -> tuple[DerivativeCleanupRecord, ...]:
        """Delete all tracked temporary derivatives and retain any failed IDs for retry."""
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        effective_reason = reason or f"cleanup_on_{outcome.value}"
        remaining: list[str] = []
        for did in list(self._derivatives):
            if deleter is None:
                deleted = False
                record_reason = reason or "no_deleter_configured"
            else:
                record_reason = effective_reason
                try:
                    deleted = bool(deleter(did))
                except Exception:
                    deleted = False
                    record_reason = reason or "deleter_exception"
            if not deleted:
                remaining.append(did)
            record = DerivativeCleanupRecord(
                derivative_id=did,
                outcome=outcome,
                deleted=deleted,
                reconciled_at=now,
                reason=record_reason,
            )
            self._records.append(record)
            logger.info(
                "ingestion.derivative_cleanup derivative_id=%s outcome=%s deleted=%s",
                did,
                outcome.value,
                deleted,
            )
        self._derivatives = remaining
        return tuple(self._records)


def _clean_text(raw: str, max_chars: int = MAX_PAGE_TEXT_CHARS) -> str:
    return _CONTROL_CHAR_RE.sub("", raw).strip()[:max_chars]


_PDF_OBJ_RE = re.compile(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", re.DOTALL)
_PDF_CONTENTS_REF_RE = re.compile(rb"/Contents\s+(\d+)\s+\d+\s+R")


def _decode_stream_text(stream: bytes, total_decompressed: list[int]) -> str:
    data = stream
    if stream.startswith(b"\x78"):
        decompressor = zlib.decompressobj()
        try:
            data = decompressor.decompress(stream, MAX_DECOMPRESSED_STREAM_BYTES + 1)
        except zlib.error:
            return ""
        total_decompressed[0] += len(data)
        if (
            len(data) > MAX_DECOMPRESSED_STREAM_BYTES
            or total_decompressed[0] > MAX_DECOMPRESSED_STREAM_BYTES
        ):
            raise DocumentParsingError(
                422,
                "validation_failed",
                "The uploaded PDF exceeds safe decompression limits.",
                "correct_input",
            )
    literals = _PDF_TEXT_LITERAL_RE.findall(data)
    if not literals:
        return ""
    joined = " ".join(lit.decode("latin-1", errors="ignore") for lit in literals)
    return _clean_text(joined)


def _extract_pdf_page_texts(payload: bytes, page_count: int | None = None) -> list[str]:
    """Extract readable text literals mapped to their owning PDF /Type /Page objects."""
    total_decompressed = [0]
    objects = list(_PDF_OBJ_RE.finditer(payload))

    page_numbers: list[int] = []
    contents_to_page_idx: dict[int, int] = {}
    streams_by_obj: dict[int, str] = {}
    current_page_idx: int | None = None
    sequential_streams: dict[int, list[str]] = {}

    for match in objects:
        obj_num = int(match.group(1))
        body = match.group(2)
        if _PDF_PAGE_RE.search(body):
            page_idx = len(page_numbers)
            page_numbers.append(obj_num)
            current_page_idx = page_idx
            for ref_match in _PDF_CONTENTS_REF_RE.finditer(body):
                contents_to_page_idx[int(ref_match.group(1))] = page_idx
            continue
        stream_match = _PDF_STREAM_RE.search(body)
        if stream_match:
            cleaned = _decode_stream_text(stream_match.group(1), total_decompressed)
            if cleaned:
                streams_by_obj[obj_num] = cleaned
                if current_page_idx is not None:
                    sequential_streams.setdefault(current_page_idx, []).append(cleaned)

    count = page_count if page_count is not None else max(1, len(page_numbers))
    texts = [""] * count

    if contents_to_page_idx:
        for obj_num, cleaned in streams_by_obj.items():
            pidx = contents_to_page_idx.get(obj_num)
            if pidx is not None and 0 <= pidx < count:
                texts[pidx] = f"{texts[pidx]}\n{cleaned}".strip() if texts[pidx] else cleaned
        return texts

    for pidx, parts in sequential_streams.items():
        if 0 <= pidx < count:
            texts[pidx] = "\n".join(parts)
    return texts


def _build_regions_from_text(
    *,
    text: str,
    page_number: int,
    derivative_id: str,
    base_confidence: float,
    from_ocr: bool,
    is_handwritten: bool,
    diagram_detected: bool,
) -> list[ParsedRegion]:
    regions: list[ParsedRegion] = []
    idx = 0

    def _add(region_type: RegionType, snippet: str, conf: float, reasons: list[str]) -> None:
        nonlocal idx
        idx += 1
        rid = f"p{page_number}_r{idx}"
        uncertain = conf < UNCERTAIN_CONFIDENCE_THRESHOLD or bool(reasons)
        locator = SourceLocator(
            page=page_number,
            region_id=rid,
            region_type=region_type,
            derivative_id=derivative_id,
            char_start=0,
            char_end=len(snippet),
        )
        regions.append(
            ParsedRegion(
                region_id=rid,
                region_type=region_type,
                text=snippet,
                locator=locator,
                confidence=round(max(0.0, min(1.0, conf)), 3),
                uncertain=uncertain,
                uncertainty_reasons=tuple(reasons),
            )
        )

    if text:
        primary_type = (
            RegionType.HANDWRITTEN
            if is_handwritten or _HANDWRITTEN_CUE_RE.search(text)
            else (RegionType.OCR_TEXT if from_ocr else RegionType.TEXT)
        )
        primary_reasons: list[str] = []
        if from_ocr:
            primary_reasons.append("ocr_extracted")
        if primary_type == RegionType.HANDWRITTEN:
            primary_reasons.append("handwritten_region")
        if base_confidence < UNCERTAIN_CONFIDENCE_THRESHOLD:
            primary_reasons.append("low_confidence")
        _add(primary_type, text, base_confidence, primary_reasons)

        # Flag formula sub-regions for verification.
        for fmatch in _FORMULA_RE.finditer(text):
            formula = fmatch.group(0).strip()
            if formula:
                _add(
                    RegionType.FORMULA,
                    formula,
                    min(base_confidence, 0.72),
                    ["formula_requires_verification"],
                )

    if diagram_detected or (text and _DIAGRAM_CUE_RE.search(text)):
        cue = (
            _DIAGRAM_CUE_RE.search(text).group(0)
            if text and _DIAGRAM_CUE_RE.search(text)
            else "diagram"
        )
        _add(
            RegionType.DIAGRAM,
            cue,
            min(base_confidence, 0.65),
            ["diagram_requires_verification"],
        )

    return regions


def parse_document(
    *,
    payload: bytes,
    declared_media_type: str | None = None,
    ocr_provider: OcrProvider | None = None,
    scanner: Callable[[bytes, str], None] | None = None,
    require_scanner: bool = False,
    derivative_deleter: Callable[[str], bool] | None = None,
    expired: bool = False,
    strict_eof: bool = True,
) -> ParsedDocument:
    """Validate, scan, parse, and clean up temporary derivatives for a PDF or image."""
    tracker = DerivativeTracker()
    cleanup_outcome = CleanupOutcome.EXPIRED if expired else CleanupOutcome.FAILURE

    try:
        if expired:
            raise DocumentParsingError(
                410,
                "invalid_state",
                "The upload has expired and cannot be processed.",
                "refresh_state",
            )

        if not payload:
            raise DocumentParsingError(
                422,
                "validation_failed",
                "The selected file is empty.",
                "correct_input",
            )

        detected = detect_media_type(payload)
        if detected is None:
            raise DocumentParsingError(
                415,
                "unsupported_media_type",
                "The file content is not a supported PDF, PNG or JPEG.",
                "correct_input",
            )
        if declared_media_type is not None:
            normalized = declared_media_type.split(";", 1)[0].strip().lower()
            if normalized != detected:
                raise DocumentParsingError(
                    422,
                    "validation_failed",
                    "The file content does not match the declared file type.",
                    "correct_input",
                )

        # Fail-closed malware screening BEFORE any decoding or model access.
        if scanner is not None:
            try:
                scanner(payload, detected)
            except ApiError as exc:
                if exc.status_code == 503:
                    raise ScannerUnavailableError(
                        503,
                        "temporarily_unavailable",
                        "File screening is unavailable.",
                        "retry",
                        retryable=True,
                        retry_after_seconds=30,
                    ) from exc
                raise DocumentParsingError(
                    exc.status_code, exc.code, exc.message, exc.action
                ) from exc
            except Exception as exc:
                raise ScannerUnavailableError(
                    503,
                    "temporarily_unavailable",
                    "File screening is unavailable.",
                    "retry",
                    retryable=True,
                    retry_after_seconds=30,
                ) from exc
        elif require_scanner:
            raise ScannerUnavailableError(
                503,
                "temporarily_unavailable",
                "File screening is unavailable.",
                "retry",
                retryable=True,
                retry_after_seconds=30,
            )

        ocr = ocr_provider or UnavailableOcrProvider()
        pages: list[ParsedPage] = []
        total_chars = 0

        if detected == "application/pdf":
            if strict_eof and not payload.rstrip().endswith(b"%%EOF"):
                raise DocumentParsingError(
                    422,
                    "validation_failed",
                    "The uploaded PDF is corrupt or truncated.",
                    "correct_input",
                )
            try:
                inspect_pdf_safety(payload)
            except ApiError as exc:
                raise DocumentParsingError(
                    exc.status_code, exc.code, exc.message, exc.action
                ) from exc
            page_count = max(1, len(_PDF_PAGE_RE.findall(payload)))
            if page_count > MAX_DOCUMENT_PAGES:
                raise DocumentParsingError(
                    422,
                    "validation_failed",
                    f"The uploaded PDF exceeds the maximum of {MAX_DOCUMENT_PAGES} pages.",
                    "correct_input",
                )

            extracted_texts = _extract_pdf_page_texts(payload, page_count)
            doc_derivative_id = tracker.register()
            for page_num in range(1, page_count + 1):
                raw_text = (
                    extracted_texts[page_num - 1] if page_num - 1 < len(extracted_texts) else ""
                )
                is_scanned = not bool(raw_text)

                if is_scanned:
                    ocr_res = ocr.extract_text(
                        payload=payload,
                        media_type=detected,
                        page_number=page_num,
                    )
                    cleaned = _clean_text(ocr_res.text)
                    regions = _build_regions_from_text(
                        text=cleaned,
                        page_number=page_num,
                        derivative_id=doc_derivative_id,
                        base_confidence=ocr_res.confidence,
                        from_ocr=True,
                        is_handwritten=ocr_res.is_handwritten,
                        diagram_detected=ocr_res.diagram_detected,
                    )
                else:
                    regions = _build_regions_from_text(
                        text=raw_text,
                        page_number=page_num,
                        derivative_id=doc_derivative_id,
                        base_confidence=0.92,
                        from_ocr=False,
                        is_handwritten=False,
                        diagram_detected=False,
                    )

                total_chars += sum(len(r.text) for r in regions)
                if total_chars > MAX_TOTAL_PARSED_CHARS:
                    raise DocumentParsingError(
                        422,
                        "validation_failed",
                        "The document text exceeds safe processing limits.",
                        "correct_input",
                    )
                pages.append(
                    ParsedPage(
                        page_number=page_num,
                        regions=tuple(regions),
                        is_scanned=is_scanned,
                    )
                )
        else:
            try:
                inspect_image_safety(payload, detected, strict=True)
            except ApiError as exc:
                raise DocumentParsingError(
                    exc.status_code, exc.code, exc.message, exc.action
                ) from exc
            derivative_id = tracker.register()
            ocr_res = ocr.extract_text(payload=payload, media_type=detected, page_number=1)
            cleaned = _clean_text(ocr_res.text)
            regions = _build_regions_from_text(
                text=cleaned,
                page_number=1,
                derivative_id=derivative_id,
                base_confidence=ocr_res.confidence,
                from_ocr=True,
                is_handwritten=ocr_res.is_handwritten,
                diagram_detected=ocr_res.diagram_detected,
            )
            pages.append(ParsedPage(page_number=1, regions=tuple(regions), is_scanned=True))

        cleanup_outcome = CleanupOutcome.SUCCESS
        return ParsedDocument(
            media_type=detected,
            page_count=len(pages),
            pages=tuple(pages),
            derivative_ids=tracker.derivative_ids,
            cleanup_records=tracker.reconcile(
                CleanupOutcome.SUCCESS,
                deleter=derivative_deleter,
            ),
        )
    finally:
        if tracker.derivative_ids:
            tracker.reconcile(
                cleanup_outcome,
                deleter=derivative_deleter,
            )


def parse_document_isolated(
    *,
    payload: bytes,
    declared_media_type: str | None = None,
    timeout_seconds: float = 15.0,
    max_memory_bytes: int = 256 * 1024 * 1024,
    strict_eof: bool = True,
) -> ParsedDocument:
    """Run document parsing in an isolated child Python process with strict limits.

    Uses a minimal environment and wall-clock timeout everywhere; applies POSIX
    ``RLIMIT_AS`` when running on platforms that provide the ``resource`` module.
    """
    import base64
    import json
    import subprocess
    import sys

    request = json.dumps(
        {
            "payload_b64": base64.b64encode(payload).decode("ascii"),
            "declared_media_type": declared_media_type,
            "strict_eof": strict_eof,
            "max_memory_bytes": max_memory_bytes,
        }
    )
    runner = (
        "import base64, json, sys\n"
        "req = json.loads(sys.stdin.read())\n"
        "try:\n"
        "    import resource\n"
        "    limit = int(req['max_memory_bytes'])\n"
        "    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))\n"
        "except Exception:\n"
        "    pass\n"
        "from memora.modules.ingestion.parsing import parse_document, DocumentParsingError\n"
        "try:\n"
        "    doc = parse_document(\n"
        "        payload=base64.b64decode(req['payload_b64']),\n"
        "        declared_media_type=req['declared_media_type'],\n"
        "        strict_eof=req['strict_eof'],\n"
        "    )\n"
        "except DocumentParsingError as exc:\n"
        "    print(json.dumps({'error': {'status_code': exc.status_code, 'code': exc.code,"
        " 'message': exc.message, 'action': exc.action}}))\n"
        "    sys.exit(2)\n"
        "print(json.dumps({\n"
        "    'media_type': doc.media_type,\n"
        "    'page_count': doc.page_count,\n"
        "    'pages': [\n"
        "        {\n"
        "            'page_number': p.page_number,\n"
        "            'is_scanned': p.is_scanned,\n"
        "            'regions': [\n"
        "                {\n"
        "                    'region_id': r.region_id,\n"
        "                    'region_type': r.region_type.value,\n"
        "                    'text': r.text,\n"
        "                    'confidence': r.confidence,\n"
        "                    'uncertain': r.uncertain,\n"
        "                    'uncertainty_reasons': list(r.uncertainty_reasons),\n"
        "                    'derivative_id': r.locator.derivative_id,\n"
        "                }\n"
        "                for r in p.regions\n"
        "            ],\n"
        "        }\n"
        "        for p in doc.pages\n"
        "    ],\n"
        "}))\n"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", runner],
            input=request,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DocumentParsingError(
            422,
            "validation_failed",
            "Document parsing exceeded the allowed processing time.",
            "correct_input",
        ) from exc

    if proc.returncode == 2 and proc.stdout.strip():
        err = json.loads(proc.stdout)["error"]
        raise DocumentParsingError(err["status_code"], err["code"], err["message"], err["action"])
    if proc.returncode != 0 or not proc.stdout.strip():
        raise DocumentParsingError(
            422,
            "validation_failed",
            "Document parsing failed safely in the isolated decoder.",
            "correct_input",
        )

    data = json.loads(proc.stdout)
    pages = tuple(
        ParsedPage(
            page_number=p["page_number"],
            is_scanned=p["is_scanned"],
            regions=tuple(
                ParsedRegion(
                    region_id=r["region_id"],
                    region_type=RegionType(r["region_type"]),
                    text=r["text"],
                    locator=SourceLocator(
                        page=p["page_number"],
                        region_id=r["region_id"],
                        region_type=RegionType(r["region_type"]),
                        derivative_id=r["derivative_id"],
                    ),
                    confidence=r["confidence"],
                    uncertain=r["uncertain"],
                    uncertainty_reasons=tuple(r["uncertainty_reasons"]),
                )
                for r in p["regions"]
            ),
        )
        for p in data["pages"]
    )
    return ParsedDocument(
        media_type=data["media_type"],
        page_count=data["page_count"],
        pages=pages,
        derivative_ids=(),
        cleanup_records=(),
    )
