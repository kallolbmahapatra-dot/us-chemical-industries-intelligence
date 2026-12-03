# Conditional downstream processing

**Status:** **implemented and tested**; scheduled runs start after the owner activates the schedule (`daily_sec_monitoring.md`). The decisions below are made by `cii/cli/daily_monitor.py` through the existing job chain (`cii/app_services/jobs.py`). Every case has an offline test in `tests/integration_app/test_daily_monitor.py`.

The rule: **monitoring is daily, and processing is conditional.** Nothing downstream runs unless a detected change, or a known incomplete state, requires it.

## Decision table

| Detected | Decision | Existing component | Idempotency |
|---|---|---|---|
| nothing changed | record the SEC-backed availability run; **nothing else** | availability service | — |
| new or changed latest **original 10-K**, not yet ingested, tier A, B or review | queue `filing_ingest` | `JobHandlers.queue_latest_ingest`, the corpus rule | key `filing_ingest:<accession>` |
| latest 10-K ingested, the issuer publishable, **not indexed** | queue `index_build` of that filing for the serving index (incremental) | same | key `index_build:<index>:<accession>` |
| previous `index_build` of that filing **failed**, or "succeeded" while the filing is still unindexed | one retry per day | `JobHandlers.retry_index_build` | key `…:retry-<date>` |
| previous `filing_ingest` **failed** because SEC or the document was temporarily unavailable (`SEC_HTTP_404`, `429`, `5XX`, timeout, connection, circuit open) | one retry per day | `JobHandlers.retry_latest_ingest` | key `filing_ingest:<accession>:retry-<date>` |
| previous `filing_ingest` **failed** for any other cause | **not retried automatically**. It is reported every day for operator review, and the day is `partial`. After a fix: `--retry-failed-ingests` | — | — |
| the filing's job is queued by **another requester** | reported, **not run** by the monitor; the day is `partial` until it is done | — | — |
| new **10-Q, 8-K or amendment** | detected and reported; **not ingested**, because the approved corpus rule indexes the latest original 10-K only | — | — |
| a Company Facts snapshot that has **not delivered facts yet** (a new snapshot, or one an earlier projection failed on, or one only the availability-only refresh saw) | project it into `financial_fact` with the existing projection and validation: units, periods, dimensions, accession links, conflict marking | `ConditionalFacts` → `CompanyFactsService.load_companyfacts` | facts keyed by concept, period, unit, accession and dimensions; a conflicting value is marked `conflicted`, never overwritten |
| **new filings registered** for the issuer in this run | project the snapshot too: facts that name an accession are linked to its filing only once it is registered | same | same |
| a snapshot that **already delivered** facts | **no projection** | `ConditionalFacts` skips (`snapshot_delivered`) | — |
| concept groups or extraction version **changed** (a code release) | operator runs once with `--reproject-companyfacts` | same | same |
| availability tier changed | recorded; the tier is the evaluation's own result | availability service | — |

**How "already delivered" is decided.** Every load sets the snapshot's artifact id on each fact it inserts or refreshes, conflicted ones included. A snapshot is therefore delivered when some stored fact of the issuer carries its artifact id. The baseline is what was actually projected, never the artifact a check merely saw.

Nothing replaces a missing GAAP metric with a non-GAAP one. Metric definitions are unchanged (`config/metric_catalogue.v1.0.yaml`).

## Job dependencies

```text
filing_ingest (fetch → normalize → section → chunk → validate)
   └─ success → second eligibility pass → index_build (only if an issuer of the filing is publishable)
        └─ success → retrieval check: a query filtered to the issuer and accession must return chunks of that filing
```

* **Own jobs only.** The monitor runs exactly the jobs it queued, plus the jobs those chain (`chain:<job id>`), each leased by id (`Worker.run_job`). It never takes another requester's due job, even of the same type or with a better priority. Its lease sweep covers only its own lock rows and its own jobs, so another requester's job with an expired lease is never moved. The second eligibility pass refreshes an issuer's submissions from SEC before it records a new availability run, bypassing the in-memory SEC cache (`max_age=0`), so a cached response is never taken as a check; if SEC fails, nothing is recorded.
* **Worker machinery.** It reuses the existing `Worker`:
  * leases renewed during long builds;
  * bounded retries with backoff (`RETRY_BACKOFF_S`: 1, 5 and 30 minutes);
  * dead-lettering after `max_attempts`.
* **Waiting for a retry.** A retry due within ten minutes is waited for inside the run, at most three times. A later retry is left queued, and the next run, which recognises the job as its own, executes it.
* **Incomplete builds.** An index build that left chunks failed or pending (an embedding outage, for example) now fails the job with `EMBED_FAILED`, retryable. Before this change it reported success.
* **Time budget.** The default is 120 minutes in the workflow. Jobs still queued when it ends are reported, and the day is `partial`.
* **Eligibility pass.** The second eligibility pass inside the chain uses the same conditional Company Facts projection.

## Indexing

* Only the newly ingested filing is indexed, into the **serving index**. It is an incremental build scoped to that filing.
* **Never done:** an index creation, activation or rebuild, or a write to any other collection. Qdrant writes stay behind `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION`.
* Points are upserted by id, so a retried build is safe.
* After a filing is newly indexed, the run queries it through hybrid retrieval. The result `searchable` requires at least one hit from that accession.
* **Without the Qdrant or embedding secrets,** new filings are ingested but not indexed. They stay outstanding, and the day is `partial`.

## What a new filing costs

* **Ingestion:** one primary document, already stored by the download test if it ran.
* **Embeddings:** one request per batch of up to 16 dense units.
* **Qdrant:** one upsert per batch.

A 10-K produces roughly 150–250 chunks. All other days cost only the monitoring requests.
