# Memora T34 Study Note — Secure Document Parsing and OCR

**Task ID:** `T34`  
**Branch:** `task/T34-document-parsing`  
**PR:** [#87](https://github.com/Kavee-ginty/Memora/pull/87)  
**Main authorities:** PRD 005–010 · TRD 11, 14–15 (and §1.4 upload bounds) · API §11

---

## 1. What T34 Builds

T34 adds a sandboxed document parsing, OCR routing, and temporary derivative cleanup layer in [`backend/src/memora/modules/ingestion/parsing.py`](../../backend/src/memora/modules/ingestion/parsing.py) and wires it into the durable ingestion worker ([`backend/src/memora/worker/ingestion.py`](../../backend/src/memora/worker/ingestion.py)).

The parser guarantees that unsafe, corrupt, truncated, or over-limit PDFs and images are rejected **before** any OCR or LLM extraction call runs.

---

## 2. Key Design Decisions

### Safety & Resource Limits
- **Page bound:** `MAX_DOCUMENT_PAGES = 30` (TRD §1.4).
- **Bounded decompression:** Inflates FlateDecode streams using `zlib.decompressobj()` with a strict `MAX_DECOMPRESSED_STREAM_BYTES` ceiling to defeat decompression bombs.
- **Fail-closed screening:** Scanner outages raise `ScannerUnavailableError` (`503 temporarily_unavailable`) instead of bypassing malware checks.
- **Worker integration:** `IngestionWorker._extract_candidates()` invokes `parse_document()` after `validate_upload_bytes()` and maps `DocumentParsingError` / `ScannerUnavailableError` into safe failure codes before calling the model extractor.

### Page Provenance & Stream Mapping
- `_extract_pdf_page_texts()` parses PDF indirect objects (`(\d+)\s+\d+\s+obj ... endobj`), follows `/Contents N 0 R` references when present, and falls back to sequential ownership so empty/scanned pages stay `""` instead of shifting text from later pages.
- Native text pages share one document-level derivative (`doc_derivative_id`) so a 30-page text PDF stays within the `MAX_PROCESSING_DERIVATIVES = 20` cap. Per-page OCR derivatives are only registered when a page is scanned.

### Region Extraction & Uncertainty Flagging
- `RegionType` classifies `text`, `ocr_text`, `formula`, `diagram`, `handwritten`, and `table`.
- Every region carries a bounded `SourceLocator` (`page`, `region_id`, `region_type`, `derivative_id`, character span) enforced against `MAX_SOURCE_LOCATOR_BYTES`.
- Scanned OCR regions, handwritten notes, formulas, and diagrams are explicitly flagged `uncertain=True` with structured `uncertainty_reasons` for downstream verification.

### Retryable Derivative Cleanup
- `DerivativeTracker.reconcile()` records redacted `DerivativeCleanupRecord` entries (never logging raw text or document bytes).
- Without a configured deleter (`deleter is None`), `deleted` is always `False` (`reason="no_deleter_configured"`).
- Failed deletions retain their `derivative_id` in `self._derivatives` so subsequent reconciliation passes retry until deletion is confirmed.

---

## 3. Verification

- **Unit & regression tests:** [`backend/tests/test_document_parsing.py`](../../backend/tests/test_document_parsing.py) — **10 passed**:
  - Multi-page PDF provenance and shared document derivative cleanup
  - Mixed-page PDF (`["", "second page"]`) stream-to-page mapping
  - 30-page text PDF boundary within the 20-derivative cap
  - Scanned PDF routing through `OcrProvider` with uncertainty flags
  - Handwritten and diagram region flagging
  - Over-limit, corrupt/truncated, and malicious (`/JavaScript`) PDF rejection before OCR
  - Fail-closed scanner outage (`503`)
  - `DerivativeTracker` failure/expiry reconciliation, no-deleter guard, and failed-delete retry
- **Lint:** `ruff check` clean on `parsing.py`, `worker/ingestion.py`, and `test_document_parsing.py`.
- **CI note:** `.gitleaksignore` entry for the non-secret OCR placeholder identifier in `parsing.py` was reworded to avoid self-triggering gitleaks assignment detection.
