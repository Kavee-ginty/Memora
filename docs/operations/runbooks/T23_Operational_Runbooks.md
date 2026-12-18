# Memora Operational Runbooks (T23)

These runbooks correspond to the alert rules in `infra/observability/alerts.yml` and the
telemetry dashboard in `infra/observability/dashboard.json`. Never log or paste student notes,
answers, tokens, signed URLs, or database passwords during incident triage.

## 1. API 5xx & Latency Burn

**Alerts:** `MemoraApiHigh5xxRate`, `MemoraApiHighLatencyP95`, `MemoraDatabaseErrorSpike`, `MemoraDatabasePoolSaturation`

1. Check `/health/live` and `/health/ready` (`503` on `/health/ready` indicates DB connectivity failure or pending deletion reconciliation).
2. Inspect structured JSON logs filtered by `status_code >= 500` or `error_code` and follow `correlation_id` / `request_id`.
3. Inspect `memora_db_operations_total{outcome="error"}` and `memora_db_pool_checked_out` to distinguish slow queries or pool saturation from upstream provider errors.
4. Verify no long-running external HTTP calls are occurring inside open database transactions (Schema §14.2).
5. If database restoration occurred, verify privacy deletion and upload expiry reconcilers completed before reopening traffic.

## 2. Dead-Letter Queue & Stuck Privacy Jobs

**Alerts:** `MemoraWorkerDeadLetteredJobs`, `MemoraWorkerPrivacyDeletionRetryStuck`, `MemoraWorkerQueueAgeHigh`

1. Inspect `memora_worker_jobs_total` grouped by `job_type`, `state`, and `terminal_reason`.
2. Query `background_jobs` using safe metadata only (`id`, `job_type`, `status`, `attempt_count`, `last_error_code`, `available_at`, `lease_expires_at`) — never dump user content.
3. For `privacy.deletion` or `privacy.export` failures:
   * Check `supabase_auth` and `object_storage` circuit breaker states in logs (`event_type="circuit_breaker_open"`).
   * Confirm `MEMORA_SUPABASE_SERVICE_ROLE_KEY` and `MEMORA_OBJECT_STORAGE_*` credentials are valid.
   * Once fixed, re-queue only verified retryable jobs cleanly without altering `deletion_proofs` or `audit_events`.
4. For `ingestion.extract` dead letters with `validation_failed` or `payload_too_large`: confirm `ingestion.delete_upload` still purges the temporary object and writes `deletion_proofs`.

## 3. Circuit Breakers & Provider Outages

**Alerts:** `MemoraCircuitBreakerTripped`, `MemoraAiValidationFailureSpike`, `MemoraLearningUncertainOutcomeSpike`, `MemoraAiDailyBudgetExhausted`

1. Identify the tripped provider from `route_class`:
   * `openrouter`: Set `MEMORA_AI_EXTRACTION_ENABLED=false` (kill-switch) or switch `MEMORA_EXTRACTION_PROVIDER=deterministic` to preserve manual-text ingestion while OpenRouter recovers. Core Daily Missions and verified questions remain unaffected.
   * `fcm`: Set `MEMORA_NOTIFICATIONS_ENABLED=false` if Firebase is experiencing prolonged outage; dispatches degrade cleanly to `LoggingNotificationProvider` and retryable jobs stay bounded.
   * `object_storage`: Check S3 endpoint/bucket health; ingestion uploads/deletions pause safely (`503` / `retry_wait`) without falsely recording deletion proofs.
   * `supabase_auth`: Session revocation returns `503 retryable`; privacy deletion jobs stay in `retry_wait` until Supabase recovers.
2. Breakers automatically probe recovery (`half_open`) after 30 seconds and close on a successful probe.
3. For `MemoraAiDailyBudgetExhausted`: verify whether abnormal ingestion bursts triggered throttling (`MemoraSecurityRateLimitSpike`) before raising `MEMORA_AI_DAILY_TOKEN_BUDGET`.

## 4. Security Abuse, Rate Limits & Secret Incidents

**Alerts:** `MemoraSecurityRateLimitSpike`, `MemoraSecurityAuthDenialSpike`

1. Inspect `memora_security_events_total` by `event_type`, `route_class`, and `limit_category` (never inspect raw JWTs or user content).
2. If `rate_limited` spikes on `privacy_sensitive`, `ingestion_costly`, or `ip_unauthenticated`, verify Caddy/proxy IP forwarding (`MEMORA_TRUST_PROXY_HEADERS`) and confirm abusive IPs are blocked at the edge proxy.
3. If `token_invalid` or `token_expired` spikes suddenly, verify Supabase JWKS reachability and clock skew.
4. **Suspected secret leak or compromise:**
   * Immediately rotate the affected secret in the platform secret manager (`MEMORA_DEVICE_ENCRYPTION_KEY`, `MEMORA_DEVICE_FINGERPRINT_KEY`, `MEMORA_INGESTION_ENCRYPTION_KEY`, `MEMORA_OPENROUTER_API_KEY`, `MEMORA_SUPABASE_SERVICE_ROLE_KEY`, or S3 keys).
   * Restart API and worker containers so `Settings` reloads and validates the rotated secret.
   * Verify `gitleaks`, `trivy`, and `pip-audit` pass before any follow-up deployment.
