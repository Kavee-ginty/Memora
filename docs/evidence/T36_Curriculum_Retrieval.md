# T36 curriculum resolution and retrieval evidence

## Contract and execution

PRD 009–010, TRD 7.2, 8 and 11, schema 7–8 and 16, API 12 and the
verification flow govern this change. No public endpoint, migration or
generated client change is required.

The ingestion worker gets the owner and update from its lease and the scoped
ingestion context. It loads approved versions mapped to approved objectives
in that update's active subject and curriculum. The latest approved mapped
version is used per concept. The highest-weight objective supplies a locator.
The internal Catalog returns up to five ranked matches and a resolution status.
Use only its winner for automatic mapping. The candidate locator carries the
policy, decision reason, model when used, score and supporting references.
An uncertain but unique exact proposal may retain the pair pending explicit
confirmation. Unsupported or conflicting proposals cannot silently add a
curriculum link. Student corrections cannot supply IDs. Contradictory matches within a batch require review regardless of proposal
order. The commit path reloads the approved catalog from the locked update
and checks that the selected version still matches the recorded locator.

1. Match approved aliases and titles after case and whitespace normalization.
   Single-character symbols require context. A duplicate term can resolve only
   when one candidate has unique one-hop support from an unambiguous anchor.
   Active contradiction and misconception edges trigger review.
2. For otherwise unmatched confident titles, use at most five distinct embedding
   queries per update. The T35 client enforces the configured route. SQL uses
   pgvector cosine similarity on scoped concept versions, checked against the
   deployed model and current T35 content hashes. Incomplete coverage cannot
   authorize an automatic semantic mapping.
3. Embedding calls use the existing consent read role when available. They require
   an active, owned processing update and the four latest ingestion consent grants.
   Without that read access, client configuration or service availability, exact
   matches remain available and unresolved concepts require verification.
   No additional grants are needed for this fallback. A failed call suppresses
   further calls in that extraction. No external calls run in a DB transaction.

## Pilot measurement

The local PostgreSQL 16 pgvector database contained 14 approved Physics concepts
and 16 active edges. All 14 concept vectors were indexed with the approved T35
Azure route through OpenRouter, model `openai/text-embedding-3-large`, dimension
2048. Only public seed content and synthetic fixtures were submitted. No learner
records, input text, keys or vector values are included in this report.

The initial 0.50 cosine and 0.05 margin resolved all four calibration positives
and deferred all three negatives. It resolved just one of the five supported
T41 phrases. After inspecting these development cases, policy
`physics-retrieval-v2` uses a 0.35 floor and a stricter 0.075 lead over the
runner-up. The narrowest correct calibration lead was 0.08008. All three negative
calibration leads were below 0.03. The six T41 cases are development data.
The separate seven-case holdout was evaluated after choosing the policy.

| Set | Supported top 1 | Supported top 5 | Correct automatic | Incorrect automatic | Review | Rejected | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Calibration | 4/4 | 4/4 | 4/7 | 0 | 3/7 | 0 | 2019 |
| T41 development | 4/5 | 5/5 | 4/6 | 0 | 2/6 | 0 | 1989 |
| Independent holdout | 4/4 | 4/4 | 2/7 | 0 | 5/7 | 0 | 2120 |

The first two rows apply the final thresholds to measured rankings. Timings
include the query embedding and lookup, excluding seed indexing. Nearest-rank
p95 is the maximum for these small sets. Review is the expected decision for
unanswerable cases. Mapping accuracy counting a deferred known case as a miss
was 7/7, 5/6 and 5/7 respectively. These small samples do not establish a
production accuracy or latency guarantee.

| Case | First candidate | Cosine | Runner-up | Outcome |
| --- | --- | ---: | ---: | --- |
| map-dimensions | SI units | .36468 | .35998 | Review, dimensions ranked second |
| map-spring | Simple harmonic motion | .36087 | .25011 | Resolve |
| map-paired-force | Newton 3 | .47564 | .34089 | Resolve |
| map-collisions | Momentum | .45065 | .35053 | Resolve |
| map-ambiguous | Simple harmonic motion | .22618 | .16707 | Review |
| map-vector | Momentum | .50501 | .38604 | Resolve |
| holdout-acceleration | Acceleration | .67935 | .64097 | Review |
| holdout-displacement | Displacement | .52872 | .31980 | Resolve |
| holdout-gravity | Gravitational potential energy | .63320 | .41932 | Resolve |
| holdout-net-force | Newton 2 | .55408 | .51583 | Review |
| holdout-vague | Displacement | .35347 | .29827 | Review |
| holdout-chemistry | Newton 1 | .17979 | .17504 | Review |
| holdout-symbol | Momentum | Exact symbol | — | Review |

The outage test simulates a timeout. One exact match survives and both
unsupported proposals require review despite 0.99 extraction confidence.
Negative tests separately exercise malformed, crossed and unauthorized pairs,
a different approved curriculum, stale hashes, a different model, a retired
concept, contradictory context, uncertainty and a changed pair at commit.

## Reproduction

Use a dedicated migrated and seeded PostgreSQL test database ending in
`_test`. Run from backend with the package installed and MEMORA_TEST_DATABASE_URL
configured. Ingestion fixtures clear test data. Never use a shared live database.

    python -m pytest tests/test_curriculum_retrieval.py tests/test_ingestion_worker.py tests/test_ingestion_commit.py -k "t36 or curriculum_retrieval" -o addopts= -q

For optional paid measurements, configure the approved T35 endpoint, token and
allowed hosts in the test environment and set PYTHONPATH to src. Each invocation
indexes missing approved seed vectors and prints only case IDs, expected codes,
rankings, decisions and latency.

    python tests/retrieval_pilot.py --live calibration
    python tests/retrieval_pilot.py --live evaluation
    python tests/retrieval_pilot.py --live holdout

T42 owns integrated release evidence. T36 does not authorize release promotion.

## Docker worker smoke check

A fresh PostgreSQL 16 pgvector database and the Compose worker used the same
configured T35 client for indexing and retrieval. The API container received
no embedding token. A temporary encryption key protected the synthetic update.

The ingestion service created an update for a synthetic owner with consent.
A fixture supplied a single extracted title with no exact alias. The real
worker claimed the job, checked consent, called Azure via OpenRouter, scored
the scoped vectors and persisted the result. The service committed the
approved pair. A replay returned the same receipt and exactly one commit row.
This covers T36 from an extracted title to commit. Generative extraction and
the T37 workflow were outside the test.

| Observation | Result |
| --- | --- |
| Seed vectors | 14 concepts and 15 claims |
| Repeat indexing | 29 unchanged, no extra calls |
| Query | One live embedding, 2,048 dimensions |
| Resolution | semantic, PHYS-MEC-VELOCITY, cosine 0.741657 |
| Worker callback including the index check | 1,707 ms |
| Reported total for 30 requests | USD 0.00008892 |

The standard Compose entry point also started successfully. After forwarding
the device key and retrying three synthetic notification jobs with the local
logging provider, the ingestion, memory and notification jobs all succeeded.
