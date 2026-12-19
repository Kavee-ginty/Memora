# T32 model gateway

## Before enabling extraction

Keep `MEMORA_EXTRACTION_PROVIDER=deterministic` until privacy review covers the model,
the provider endpoint, the OpenRouter account settings and each allowed input type.
This default supports manual text only. The gateway has no route for grading,
embeddings, generation or tool execution. Future tasks need their own approved
route, prompt, schema, usage policy and tests.

1. Verify the review authorizes no training or storage of student material. Check
   that provider logging and account-level prompt logging are off. Confirm
   [provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)
   and [structured output support](https://openrouter.ai/docs/guides/features/structured-outputs)
   on the selected endpoint. Use an immutable model ID that the response reports
   exactly. Record the provider slug, its exact response name and review reference.
   The reference links to an external decision. Setting a string does not grant approval.
2. Configure only backend processes. Store `MEMORA_OPENROUTER_API_KEY` in the
   secret manager. Set `MEMORA_OPENROUTER_MODEL` and supply the single approved
   route as JSON in `MEMORA_OPENROUTER_EXTRACTION_ROUTE`. This synthetic fixture
   illustrates the shape and has no live approval.

```json
{
  "model": "test/model-v1",
  "provider": "test-host",
  "provider_name": "Test Host",
  "privacy_review": "synthetic-1",
  "allow_images": false,
  "allow_pdf": false
}
```

3. Keep both media flags false unless explicitly reviewed. For PDF approval,
   verify [native PDF input](https://openrouter.ai/docs/guides/overview/multimodal/pdfs).
   The request uses only native parsing to avoid an implicit external OCR route.
   The worker validates uploads before extraction. Keep existing cleanup and
   deletion proof processing running during an outage.
4. Apply the existing T23 budget ledger migrations and verify worker access.
   Set `MEMORA_AI_DAILY_TOKEN_BUDGET` (default 2,000,000 per UTC day) and
   `MEMORA_OPENROUTER_TIMEOUT_SECONDS` (default 60, range 5–90). Each attempt
   reserves serialized prompt bytes plus 1,200 output tokens and a 128,000
   token allowance per file in place of base64 bytes. Missing usage leaves
   the estimate charged. Valid usage reconciles against the same reservation.
5. Set `MEMORA_EXTRACTION_PROVIDER=openrouter` and `MEMORA_AI_EXTRACTION_ENABLED=true`
   and restart the configured processes. An absent key, approval or matching
   model fails startup. Use only approved synthetic test data for a smoke test.

## Route policy and response contract

| Condition | Decision |
| --- | --- |
| Default or disabled | Use deterministic text matching. Never send files to a fallback provider. |
| Missing review, mismatched model, automatic route, wildcard or free suffix | Reject configuration. |
| Matching reviewed route | Pin one provider, deny data collection, require ZDR and supported parameters, forbid fallback and HTTP redirects. |
| Unapproved media or no budget | Stop before transport. Check the ledger and the review before resubmitting. |
| Timeout, transport outage, HTTP 502/503/504 or open circuit | Let the durable ingestion job retry. No in-process retries. |
| Other HTTP errors including 429 | Stop automatic replay. Respect Retry-After before any operator retry. |
| Unexpected provider/model, incomplete response or invalid candidate | Reject the complete batch. No automatic replay or partial persistence. |

The LangChain Core Runnable sends no tools or callback traces. The strict
`extraction_v1` response contains at most 40 candidates. Each has a supported
type, title, nullable definition, file page or text range, and confidence in
[0, 1]. Missing locations and out-of-range scores fail validation. Only a unique
approved curriculum alias can supply concept IDs. The worker persists the
validated model ID, prompt `ingestion-openrouter-v3` and candidate schema `1`.
Verification and commit remain domain decisions.

## Observation and recovery

Inspect `memora_ai_operations_total`, `memora_ai_tokens_total` and
`memora_ai_operation_duration_ms`. A synthetic successful exchange records
task `extraction`, model `test/model-v1`, provider `Test_Host`, prompt
`ingestion-openrouter-v3`, outcome `ok`, 50 input tokens and 20 output tokens.
Unconfirmed identities appear as `unverified`. Never capture messages,
provider bodies, headers, source names or credentials in incident records.

Ingestion jobs have at most five attempts with waits of 15, 60, 180 and 600
seconds. Use the [T23 runbook](T23_Operational_Runbooks.md) for circuit and
budget alarms. Set `MEMORA_AI_EXTRACTION_ENABLED=false` and restart workers
to stop remote calls. Remove invalid route settings if startup validation fails.
Verify deterministic text extraction, then re-enable only after resolving the
incident and validating the approved route on synthetic data.

Run the contract tests from `backend` with
`python -m pytest tests/test_t32_gateway.py`. For worker tests use the
[designated local test database](../../../backend/README.md#migration-tests)
and run `python -m pytest tests/test_ingestion_worker.py -k gateway_worker`.
These tests use a stub transport. They do not establish provider approval or availability.
