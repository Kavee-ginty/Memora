# Memora Operational Runbooks (T23)

These runbooks correspond to the alert rules in `infra/observability/alerts.yml` and the
telemetry dashboard in `infra/observability/dashboard.json`. Never log or paste student notes,
answers, tokens, signed URLs, or database passwords during incident triage.

## 1. API 5xx & Latency Burn

**Alerts:** `MemoraApiHigh5xxRate`, `MemoraApiHighLatencyP95`, `MemoraDatabaseErrorSpike`, `MemoraDatabasePoolSaturation`

1. Check `/health/live` and `/health/ready` (`503` on `/health/ready` indicates DB connectivity failure or pending deletion reconciliation).
2. Inspect structured JSON logs filtered by `status_code >= 500` or `error_code` and follow `correlation_id` / `request_id`.
3. Inspect `memora_db_operations_total{outcome="error"}` and `memora_db_pool_checked_out` to distinguish slow queries or pool saturation from upstream provider errors.
4. Verify no long-running external HTTP calls are occurring inside open database transactions (Schema Â§14.2).
5. If database restoration occurred, verify privacy deletion and upload expiry reconcilers completed before reopening traffic.

## 2. Dead-Letter Queue & Stuck Privacy Jobs

**Alerts:** `MemoraWorkerDeadLetteredJobs`, `MemoraWorkerPrivacyDeletionRetryStuck`, `MemoraWorkerQueueAgeHigh`

1. Inspect `memora_worker_jobs_total` grouped by `job_type`, `state`, and `terminal_reason`.
2. Query `background_jobs` using safe metadata only (`id`, `job_type`, `status`, `attempt_count`, `last_error_code`, `available_at`, `lease_expires_at`) â€” never dump user content.
3. For `privacy.deletion` or `privacy.export` failures:
   * Check `supabase_auth` and `object_storage` circuit breaker states in logs (`event_type="circuit_breaker_open"`).
   * Confirm `MEMORA_SUPABASE_SERVICE_ROLE_KEY` and `MEMORA_OBJECT_STORAGE_*` credentials are valid.
   * Once fixed, re-queue only verified retryable jobs cleanly without altering `deletion_proofs` or `audit_events`.
4. For `ingestion.extract` dead letters with `validation_failed` or `payload_too_large`: confirm `ingestion.delete_upload` still purges the temporary object and writes `deletion_proofs`.

## 3. Circuit Breakers & Provider Outages

**Alerts:** `MemoraCircuitBreakerTripped`, `MemoraAiValidationFailureSpike`, `MemoraLearningUncertainOutcomeSpike`, `MemoraAiDailyBudgetExhausted`

1. Identify the tripped provider from `route_class` on
   `memora_security_events_total{event_type="circuit_breaker_open"}`, filtered
   to the alert's scrape target. The alert itself contains a fixed incident type.
   * `openrouter`: Set `MEMORA_AI_EXTRACTION_ENABLED=false` (kill-switch) or switch `MEMORA_EXTRACTION_PROVIDER=deterministic` to preserve manual-text ingestion while OpenRouter recovers. Core Daily Missions and verified questions remain unaffected.
   * `fcm`: Set `MEMORA_NOTIFICATIONS_ENABLED=false` if Firebase is experiencing prolonged outage; disabled attempts return `provider_disabled` and are recorded as failed. They do not count as sent. Restart the worker after changing configuration.
   * `object_storage`: Check S3 endpoint/bucket health; ingestion uploads/deletions pause safely (`503` / `retry_wait`) without falsely recording deletion proofs.
   * `supabase_auth`: Session revocation returns `503 retryable`; privacy deletion jobs stay in `retry_wait` until Supabase recovers.
2. The next eligible request probes recovery (`half_open`) after 30 seconds and close on a successful probe.
3. For `MemoraAiDailyBudgetExhausted`: verify whether abnormal ingestion bursts triggered throttling (`MemoraSecurityRateLimitSpike`) before raising `MEMORA_AI_DAILY_TOKEN_BUDGET`.

## 4. Security Abuse, Rate Limits & Secret Incidents

**Alerts:** `MemoraSecurityRateLimitSpike`, `MemoraSecurityAuthDenialSpike`

1. Inspect `memora_security_events_total` by `event_type`, `route_class`, and `limit_category` (never inspect raw JWTs or user content).
2. If `rate_limited` spikes on `privacy_sensitive`, `ingestion_costly`, or `ip_unauthenticated`, verify Caddy/proxy IP forwarding and the ASGI server's trusted proxy allowlist and confirm abusive IPs are blocked at the edge proxy.
3. If `token_invalid` or `token_expired` spikes suddenly, verify Supabase JWKS reachability and clock skew.
4. **Suspected secret leak or compromise**
   * Immediately isolate affected instances, revoke unauthorized access and notify
     the incident lead. Record only version identifiers, timestamps, affected
     services and aggregate counts in the restricted incident record.
   * Revoke exposed provider credentials (OpenRouter, Supabase service role or S3)
     and provision replacements through the provider and secret manager. Restart
     affected consumers and verify access with a synthetic health check.
   * For application keys follow the procedure below before restarting. Verify
     secret and dependency scans before redeployment.

### Application key recovery

1. Pause affected writers, workers and retries. Preserve queued jobs and continue
   deletion and expiry processing where safe. Escalate any blocked deadlines.
   Disable normal access to compromised versions and restrict recovery to authorized
   custodians. **Do not replace the only configured key and restart.** Readers
   accept one key and cannot automatically recover earlier ciphertext.
2. Inventory affected records and backups using metadata only.
   - `MEMORA_INGESTION_ENCRYPTION_KEY` protects manual learning text including pending work.
   - `MEMORA_DEVICE_ENCRYPTION_KEY` protects push tokens and underlies report description encryption.
   - `MEMORA_DEVICE_FINGERPRINT_KEY` affects device identity and export link signatures.
     The device encryption key is the fallback signing secret. Suspend affected
     downloads and require fresh authorized links after rotation.
3. Generate replacements in the secret manager. If protected records exist, stop
   until the incident lead approves a separately reviewed recovery plan. There
   is no automatic migration. Rehearse on synthetic records first. Cover
   re-encryption with original record bindings, fingerprint rebuild without
   duplicate registrations and backup recovery without restoring deleted data.
   Never print plaintext or keys. If a key is unavailable, keep affected paths
   closed and escalate recovery instead of discarding records.
4. With writes paused, reconcile counts and verify readability of migrated records
   before switching API and workers together. On mismatch stop the cutover and
   return to the last consistent isolated checkpoint. Never reopen service with
   a compromised key. Verify queued work, report access, device registration
   and rejection of old signed links before resuming affected traffic.
5. Record the decision and aggregate results. Retire old versions only after
   recovery and backup checks under the existing retention policy.

See [OWASP guidance on key rotation](https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html#key-lifetimes-and-rotation).

## 5. Deployment prerequisites and recovery checks

1. Apply Alembic revision `20261219_0016` before starting OpenRouter workers. Only
   `memora_worker` may call the reservation and reconciliation functions. An unavailable
   ledger stops paid calls. Missing usage leaves the estimate charged for that UTC day.
   Compare aggregate provider usage with reservations before reviewing a cap increase.
   Never erase history to resume service. Downgrade refuses a populated ledger.
2. Mount the local ClamAV socket at `/run/clamav/clamd.ctl` for both Linux processes in
   staging and production. Use a scanner with current signatures and sufficient stream
   capacity for the upload limit. Verify socket access for the non-root runtime account.
   Each check uses a separate Python process with a 15-second deadline, 5 CPU seconds
   and 512 MiB address-space cap. A scanner error keeps the file out of extraction.
   Restore scanner health before retrying. Check temporary object cleanup and deletion proofs.
   Local and development fixtures run the in-process validation checks only.
3. Set `MEMORA_MONITORING=1` in the API and worker environments. Use a collector in the
   same network namespace as each process. The example `infra/observability/prometheus.yml`
   assumes a shared namespace. Scrape loopback ports 9464 and 9465 respectively at
   `/metrics`. Use a distinct `MEMORA_METRICS_PORT` per process. Keep these ports private.
   Send OTLP JSON to a loopback HTTP collector on `MEMORA_OTLP_PORT` (default 4318).
   Filter spans by correlation UUID to follow ingestion and privacy jobs across retries.
4. Validate `alerts.yml` with `promtool check rules`. Import `dashboard.json` with a
   Prometheus data source and connect alert delivery to the designated test receiver.
   On a synthetic target, interrupt one scrape for over two minutes, confirm
   `MemoraTelemetryUnavailable` fires, restore the target and confirm resolution.
   Check `MemoraTraceLoss` against collector health and `MemoraDatabaseLockWait`
   against aggregate lock counts. Replica counts depend on database visibility and
   topology. Confirm actual replication health with the database operator.
5. Record a redacted dashboard capture, alert timestamps, a synthetic trace ID,
   reviewer and decision in the evidence file. Never attach raw request or job payloads.
   The shared development Compose topology sends API traffic through one
   Nginx ingress before load balancing. Its shared zones enforce per-IP and
   operation limits across replicas. Only the Caddy address may forward the
   client IP. The API still enforces validated-principal quotas in each process.
   If a deployment uses multiple ingress instances or needs a shared principal
   quota across different client IPs, verify a shared enforcement layer before rollout.
