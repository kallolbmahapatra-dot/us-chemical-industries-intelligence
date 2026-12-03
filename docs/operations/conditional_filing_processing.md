# Conditional downstream processing

**Status:** **IMPLEMENTED AND TESTED, NOT PRODUCTION-VERIFIED.** The decisions below are made by `cii/cli/daily_monitor.py` through the existing job chain (`cii/app_services/jobs.py`). Every case has an offline test in `tests/integration_app/test_daily_monitor.py`.

The rule: **monitoring is daily, and processing is conditional.** Nothing downstream runs unless a detected change, or a known incomplete state, requires it.

## Decision table

| Detected | Decision | Existing component | Idempotency |
|---|---|---|---|
| nothing changed | record the SEC-backed availability run; **nothing else** | availability service | — |
| new or changed latest **original 10-K**, not yet ingested, tier A, B or review | queue `filing_ingest` | `JobHandlers.queue_latest_ingest`, the corpus rule | key `filing_ingest:<accession>` |
| latest 10-K ingested but **not indexed** | queue `index_build` of that filing for the serving index (incremental) | same | key `index_build:<index>:<accession>` |
| previous `index_build` of that filing **failed** | one retry per day | `JobHandlers.retry_index_build` | key `…:retry-<date>` |
| previous `filing_ingest` **failed** | **not retried automatically**; reported for operator review; the day is `partial` | — | — |
| new **10-Q, 8-K or amendment** | detected and reported; **not ingested**, because the approved corpus rule indexes the latest original 10-K only | — | — |
| **Company Facts** artifact changed | project the new snapshot into `financial_fact` (existing projection and validation: units, periods, dimensions, accession links, conflict marking) | `ConditionalFacts` → `CompanyFactsService.load_companyfacts` | facts keyed by concept, period, unit, accession and dimensions; a conflicting value is marked `conflicted`, never overwritten |
| Company Facts **unchanged** | **no projection** | `ConditionalFacts` skips | — |
| availability tier changed | recorded; the tier is the evaluation's own result | availability service | — |

Nothing replaces a missing GAAP metric with a non-GAAP one. Metric definitions are unchanged (`config/metric_catalogue.v1.0.yaml`).

## Job dependencies

```text
filing_ingest (fetch → normalize → section → chunk → validate)
   └─ success → second eligibility pass → index_build (only if an issuer of the filing is publishable)
        └─ success → retrieval check: a query filtered to the issuer and accession must return chunks of that filing
```

* The daily run executes only `filing_ingest` and `index_build` jobs, in the existing `Worker`. That gives:
  * leases renewed during long builds;
  * bounded retries with backoff (`RETRY_BACKOFF_S`);
  * dead-lettering after `max_attempts`;
  * no other job type is leased.
* **Foreign jobs.** Queued jobs of those types created by another requester (not `daily-monitor:*` or `chain:*`) are **not** run. Downstream work is deferred and reported.
* **Time budget.** The default is 120 minutes in the workflow. Jobs still queued when it ends are reported, and the day is `partial`. The next run continues them, because their idempotency keys prevent duplicates.

## Indexing

* Only the newly ingested filing is indexed, into the **serving index**. It is an incremental build scoped to the filing.
* Never done: an index creation, activation or rebuild, or a write to any other collection. Qdrant writes stay behind `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION`.
* Points are upserted by id, so a retried build is safe.
* After a successful build the run queries the filing through hybrid retrieval. The result `searchable` requires at least one hit from that accession.

## What a new filing costs

* ingestion: one primary document, already stored by the download test if it ran;
* embeddings: one request per batch of up to 16 dense units;
* one Qdrant upsert per batch.

A 10-K produces roughly 150–250 chunks. All other days cost only the monitoring requests.
