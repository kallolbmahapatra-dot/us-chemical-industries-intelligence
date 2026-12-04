# Manual production data sync: preflight report (4 December 2026)

Operation ID: `cii-manual-sync-20261204-01`. Preflight from 13:43 to 13:50 UTC.
This preflight was **read-only**: Git, the GitHub Actions API (reads), the Render API (service and deploy metadata, no environment values) and the Supabase Management API's **read-only** query endpoint. Nothing in production was written, and no SEC request was made.

## 1. Repository

| Item | Value |
|---|---|
| Branch | `claude/sweet-edison-tijq30`, the same commit as `origin/main` |
| Commit | `638dfe07eefb463ca6464163e61a98583157749b` (merge of PR #80) |
| Working tree | clean |
| Code changes since `b71d938` (last production monitor run, 47328539756) | `tools/ui_browser_check.js` only (+3 lines). `cii/`, `.github/`, `config/`, `db/` and `deploy/` are unchanged. The code a sync would run is the code that production already ran successfully. |

## 2. Production configuration

| Check | Result |
|---|---|
| Supabase project | `cii-production` (ap-southeast-1), `ACTIVE_HEALTHY` |
| Schema | `0018`. The repository head is `0019_visitor_retention_protection`, which is **documented as not applied** (`docs/deployment/ROLLBACK_PROCEDURE.md`, `SECURITY_CHECKLIST.md`, `DATA_RETENTION_AND_LOGGING.md`). It adds only a retention-protection function that the sync never calls. Production monitor runs on 0018 succeeded. **Compatible; no migration needed or allowed.** |
| Render `cii-web` | live deploy `59e2b23` (on `main`), plan `free`, autoDeploy `no`, region singapore, as in `deploy/render.yaml` |
| Sync configuration (workflow `env`) vs `deploy/render.yaml` | identical for `CII_DENSE_LAYOUT=multivector_maxsim`, `CII_DENSE_UNIT_TOKEN_BUDGET=480`, `CII_INGEST_CHUNKERS=c2_section_recursive_v1`, `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=cii_prod_c2_v1_e2`, `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET=cii-artifacts`, `CII_DISCOVERY_TRACK_INACTIVE_FILINGS=false`, the tokenizer SHA-256, `CII_IIT_CHAT_MAX_CONTEXT_TOKENS=8192` and `CII_SEC_EGRESS_AUTHORIZED=true` |
| Serving index | `c2_v1_e2` / `cii_prod_c2_v1_e2`, 17,323 points (manifest of 2026-11-30 02:31:57), the collection the write gate names |
| Approved decisions | D06 dense units (planner v2, budget 480), Conditional Qdrant layout, BM25 `no_phrase`, conversational context flag off, industry research scope 12, robustness suite 220: **none is touched by the sync path**. The sync writes no configuration and no index manifest, and it creates, rebuilds or activates no index. |

## 3. Entry points

| Entry point | What it does | Is it a full sync? |
|---|---|---|
| `cii.cli.daily_monitor` (via `.github/workflows/daily-sec-monitor.yml`, or locally) | lock → SEC submissions for every eligible issuer → change detection → conditional Company Facts projection → `filing_ingest` of a new latest original 10-K → incremental `index_build` into the serving index → state validation and retrieval check → report | **Yes. This is the only approved end-to-end path** (ADR-0021, `docs/operations/daily_sec_monitoring.md`, `conditional_filing_processing.md`) |
| `cii.cli.availability_refresh` | SEC submissions + availability evaluation only. No `financial_fact`, no ingestion, no jobs, no Qdrant (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md` §1) | **No.** Not a substitute (as instructed) |
| `cii.cli.bootstrap` | first load: discovery, ingestion, then index **create, verify and activate** | **No.** It creates and activates indexes, which a sync must never do |
| `cii.cli.worker` | generic queue worker; takes any due job of any requester | **No.** Not an approved sync caller |

**Where it can run.** This container holds no production credentials (no `CII_*` variable), and SEC refuses it (HTTP 403). Running the CLI from here would mean copying the 13 production secrets out of Render into an agent session. **I refused that path** (secret exposure). The approved channel is the workflow, which holds the secrets in the GitHub environment `production-monitor` (13 secrets, every run since 4 Dec passed the presence check).

## 4. Last syncs and current state

| Fact | Evidence |
|---|---|
| **A full sync already succeeded today.** Lock `daily-sec-monitor:run:4`, subject `daily-sec-monitor:2026-12-04`, scope full, 08:44:10–11:18:41 UTC, status `succeeded`, 107/107 issuers, 0 failed, no new 10-K, 16 new 8-Ks, 3 facts inserted, 0 conflicted | run 47299479987, `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md` §8; lock row read now |
| **A `schedule` run was created today at 13:28:12 UTC** (run 47344067866, `638dfe0`, triggering actor the owner). The lock answered `already_done` (job `fd0d6e09…`, the run:4 row), then `daily_finished` `skipped`. It wrote no lock row (6 job rows before and after). **No document records this yet.** It is the first `schedule` event in the repository's history. | job log, `events_schedule_run_47344067866.txt` |
| No job of any requester is queued or running | `ingestion_job` read at 13:47:13 UTC: 0 active, 6 rows in total (all daily-monitor lock rows) |
| Eligible issuers: **106** (core/adjacent, SEC-active; Luxfer and Magnera became deregistered today) | snapshot 13:46:20 UTC |
| Freshness: 106/106 have a successful check from 08:45:55 to 11:49:35 UTC today; **0 overdue**; tiers A 97, B 8, C 1 | read-only query |
| Latest original 10-K: 105 ingested and indexed; 1 not requested (Enlightify, tier C: the corpus rule excludes it, so it is not outstanding) | read-only query |
| No `filing` row was created after run:4 ended. The newest SEC request was at 11:49:57 (run:6) | read-only query |
| `financial_fact`: 328,288 rows, digest `7ea05790…`, 0 conflicted | snapshot |

## 5. Gate findings

### 5.1 Blocking: the instruction conflicts with the only approved path

The request says **"Do not trigger the daily monitor as part of this manual sync"**, and **"Use existing approved scripts"**. The only approved full-sync implementation **is** the daily monitor (`cii.cli.daily_monitor`). Every way of running it, whether a workflow dispatch, a local CLI run by the owner or a forced run, executes the daily monitor and takes a `daily-monitor:lock` row. No other approved entry point does ingestion, facts and indexing without index creation and activation. I will not invent one or improvise SQL.

### 5.2 A full run today needs `--force-rerun`

The day key `daily-sec-monitor:2026-12-04` is closed by run:4. Without force, a full run is `skipped`, which the 13:28 scheduled run just showed. The workflow input `force_rerun: true` maps to `--force-rerun`. The workflow always passes `--confirm-production --acknowledge-write-set`.

What `--force-rerun` does and does not do:
* It only bypasses the "today's full run already succeeded" check.
* It does **not** bypass the concurrency lock (a running or starting run still refuses it), the GitHub `concurrency` group, the write gates or the SEC limiter.
* A second `succeeded` full lock row is recorded for 4 December. The 5 December key is unaffected.

## 6. What an authorized run would be

| Item | Value |
|---|---|
| Command | `gh api -X POST repos/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/workflows/daily-sec-monitor.yml/dispatches -f ref=main -f 'inputs[mode]=run' -f 'inputs[force_rerun]=true'` (`max_issuers` empty = all; `no_downstream`, `reproject_companyfacts` and `retry_failed_ingests` false) |
| Runs | `.venv/bin/python -m cii.cli.daily_monitor --confirm-production --acknowledge-write-set --time-budget-minutes 300 --force-rerun …` at `main` = `638dfe0`, as `cii_worker` |
| Issuers | the 106 selected by `research_refresh_issuers` at the run's start, in CIK order |
| Sources | SEC `data.sec.gov` submissions and Company Facts; `www.sec.gov` archives (download test, a new 10-K's documents); Supabase Postgres and Storage (`cii-artifacts`); IIT embeddings and Qdrant `cii_prod_c2_v1_e2` **only if** a new latest 10-K is ingested |
| Expected writes | `sec_request_log` about 212; `availability_run` about 106 (append-only); `ingestion_event` about 424; `issuer` and observation upserts and touches; `source_artifact` / `storage_location` only for changed content; `filing` / `filing_issuer` for filings registered after 11:18 UTC; `financial_fact` refresh or insert only for issuers with new filings or an undelivered snapshot; `ingestion_job` +1 lock row (`run:7`). **Only if a new latest 10-K appears:** `filing_ingest` + `index_build` jobs, `document_section`, `document_chunk`, `dense_unit_plan`, `dense_unit`, `chunk_index_entry` and Qdrant point upserts |
| Never written | schema, configuration, `index_manifest`, corpus, session, query, calculation and evaluation tables; no index creation or activation; no deletes beyond the declared replace-in-place steps; other requesters' jobs |
| Duration | about 2.0–2.5 h (run:4: 154.5 min at `d9add90`; PR #78 makes projections cheaper). Caps: 300-min budget, 345-min job timeout |
| Rate limits | shared token bucket 5 req/s (burst 5, ceiling 9/s), at most 5 attempts with full-jitter backoff, `Retry-After` honoured, circuit opens on 403 or 2×429 in 60 s for 10 min. Observed load is about 1 request per issuer-minute |
| Idempotency and recovery | content-addressed artifacts; job idempotency keys; facts are never overwritten (conflicts marked); `availability_run` append-only (newest wins). A cancel releases the lock within seconds (PR #77, verified in production). A hard kill means a 1-h lease and then `dead_letter` |
| Failure modes | SEC 429/5xx or breaker gives `partial`; a transient download-test failure gives `partial` with the tier possibly understated; a new 10-K whose ingest or index path has **never run in production** could fail (embedding endpoint refusing GitHub runners, a parse error), giving `partial` with the filing outstanding; storage write failure gives `partial` |
| Scheduled monitor | a run started at about 14:00 ends by about 16:30 UTC (at worst about 19:45). The next slot is 5 Dec 00:30 UTC, day key `2026-12-05`, which is unaffected. The dispatch is event `workflow_dispatch`, distinguishable from `schedule` for the 01:15 UTC check. No workflow, cron or input is changed |

## 7. Expected value of a forced run now

Run:4 checked every issuer 2.5–5 hours ago. EDGAR started accepting filings for 4 December at 06:00 ET (11:00 UTC). A run now sees only filings accepted between about 11:00 and 14:00 UTC. The 5 December 00:30 UTC scheduled run (19:30 ET) will see them and the rest of today's filings anyway. The SEC side could not be checked from here (SEC refuses this container), so whether anything new exists is **unknown**.

## 8. Gate decision

**Stopped before any production write.** Proceeding needs the owner to:
1. waive "do not trigger the daily monitor" for this operation, since the monitor is the approved full-sync implementation; and
2. authorize `force_rerun: true` with the implications in §5.2.
