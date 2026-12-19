# T23 Observability & Security Hardening — Study Note

## 1. Purpose

T23 hardens Memora across all nine domain modules (`curriculum`, `identity`, `ingestion`, `memory`,
`questions`, `missions`, `engagement`, `notifications`, `privacy`) and all five worker pipelines so
production incidents can be diagnosed quickly without ever exposing private student data or secrets.

## 2. Architecture Decisions

1. **Zero-dependency observability (`core/logging.py` & `core/telemetry.py`):**
   * Structured JSON logging runs across both FastAPI (`main.py`) and the durable worker
     (`worker/main.py`, `worker/ingestion.py`), binding `correlation_id`, `request_id`, `job_id`,
     and `job_type` via `contextvars`.
   * A recursive redaction filter scrubs `Bearer` tokens, JWTs, API keys, signed URLs, DB
     passwords, `manual_text`, `answer_text`, `prompt`, `push_token`, and validation `input` values.
   * Telemetry builds on the already-locked `opentelemetry-api` plus a thread-safe in-process
     Prometheus registry (`TelemetryRegistry`), keeping the supply chain minimal while emitting all
     six TRD §17.1 domains (API, Jobs, Database, AI, Learning outcome bands, Security) and strictly
     stripping direct identifiers (`user_id`, etc.) per TRD §17.2.
   * No `/metrics` endpoint was added to the main FastAPI router so the locked 52-operation OpenAPI
     surface (`contracts/openapi/memora-v1.json`) remains intact and drift-free.

2. **Principal, IP-risk, and operation-cost rate limiting (`api/rate_limit.py`):**
   * Memory-bounded sliding-window rate limiter enforces tighter quotas on expensive/sensitive
     endpoints (`privacy_sensitive`, `ingestion_costly`, `report_submission`, `auth_sensitive`)
     than standard reads, plus an IP backstop and unauthenticated IP bucket.
   * Excess bursts return the shared `429` `ErrorEnvelope` (`rate_limited`) with `Retry-After` and
     safe `X-RateLimit-Category`.

3. **Upload & prompt-injection defenses (`ingestion/validation.py`, `extraction.py`, `short_answer.py`):**
   * Upload validation rejects active/malicious PDF tokens (`/JavaScript`, `/JS`, `/Launch`,
     `/OpenAction`, `/AA`, `/RichMedia`, `/EmbeddedFile`, `/XFA`, `/Encrypt`), polyglot scripts,
     >100 PDF pages, zlib decompression bombs (>50 MiB expanded), and PNG/JPEG dimension bombs.
   * AI extraction sanitizes control bytes, wraps student notes inside `<untrusted_student_notes>`
     delimiters, instructs the model to treat notes as inert data, and rejects unexpected root keys
     or disallowed authority fields (`due_at`, `next_review_at`, `xp`, `tool_calls`).

4. **Circuit breakers, budgets & kill-switches (`core/resilience.py`):**
   * Named circuit breakers (`openrouter`, `object_storage`, `fcm`, `supabase_auth`) isolate
     external outages so core verified-question missions and health probes keep operating safely.
   * `PostgresBudget` reserves shared daily spend before model dispatch, and `MEMORA_AI_EXTRACTION_ENABLED` /
     `MEMORA_NOTIFICATIONS_ENABLED` take effect after process restart.

5. **Secret posture & append-only audit coverage (`core/config.py`, `core/audit.py`):**
   * `Settings` enforces 32-byte base64 `MEMORA_INGESTION_ENCRYPTION_KEY` when provided in
     staging/production, requires OpenRouter/FCM credentials when those providers are enabled, and
     rejects wildcard or non-HTTPS CORS origins in deployed environments.
   * `record_audit_event()` scrubs sensitive keys before inserting into append-only `audit_events`
     across consent acceptance, device registration/revocation and question reports.
     Session and privacy operations have separate audit writers.
