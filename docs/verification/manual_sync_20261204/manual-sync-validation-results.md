# Manual production data sync: validation results (4 December 2026)

**No sync was executed (status NOT EXECUTED).** This file therefore validates two things:
1. that this operation changed nothing;
2. the integrity of the production state left by today's full run (lock `run:4`, 08:44–11:18 UTC) and limited run `run:6` (11:49–11:50 UTC).

Every production check below is a read-only `SELECT` through the Supabase read-only query endpoint, between 13:46 and 14:20 UTC. The raw rows are in `preflight_readonly_queries_20261204T1350Z.jsonl` and `integrity_readonly_queries_20261204T1415Z.jsonl`.

## 1. Stage status

| Stage | Result of this operation | State of production (from the last full run) |
|---|---|---|
| Ingestion (SEC retrieval) | **not executed** | 106/106 eligible issuers have a successful SEC-backed check today (08:45:55–11:49:35 UTC) |
| Processing (Company Facts projection, 10-K ingest) | **not executed** | run:4: 16 issuers projected, 3 facts inserted, 0 conflicted; no new 10-K |
| Database persistence | **no writes** (delta +0 on every table) | integrity checks in §3 pass |
| Reconciliation | **not executed** (no sync totals exist to reconcile) | snapshot-to-snapshot comparison: PASS, 0 unexpected writes |
| Indexing | **not executed** | serving index entries equal the manifest point count (§3) |

## 2. No-write verification

`compare_preflight_to_closing.md` (`tools/availability_refresh_evidence.py compare`, 13:46:20 → 14:08:48 UTC):
* safety verdict **PASS**, `unexpected_writes: []`;
* schema `0018` unchanged;
* `financial_fact` unchanged in count (328,288), value digest (`7ea057905827300f814d4d49c0062075`) and `max(last_seen_at)` (11:49:59.9 UTC);
* `ingestion_job` unchanged (6 rows, 0 active);
* `index_manifest` rows identical;
* every declared and ambient table +0.

The refresh verdict is NONE, which is expected because nothing ran. Exit code 3 means PASS + NONE.

## 3. Production integrity (read-only)

| Check | Result | Verdict |
|---|---|---|
| Issuer coverage: eligible issuers with a successful check | 106 / 106 | PASS |
| Freshness: overdue more than 48 h | 0 | PASS |
| Published tiers | A 97, B 8, C 1 (unchanged from run:4) | — |
| Latest original 10-K: eligible issuers with one | 106 / 106 | PASS |
| Latest 10-K ingested and indexed | 105 issuer links = 102 distinct filings (3 joint filings); the 1 remaining is Enlightify, tier C, excluded by the corpus rule, not outstanding | PASS |
| Latest 10-K partially indexed (fewer upserted entries than chunks) | 0 | PASS |
| Duplicate prevention: duplicate `filing.accession_number` | 0 | PASS |
| Duplicate `filing_issuer` (filing, issuer) links | 0 | PASS |
| Duplicate fact keys (issuer, taxonomy, tag, unit, period type and dates, accession, dims hash) | 0 | PASS |
| Fact status | 328,288 `active`, 0 `conflicted` | PASS |
| Fact → filing links: fact with a registered accession but a wrong or missing `filing_id` | 0 | PASS |
| Fact with a dangling `filing_id` | 0 | PASS |
| Period consistency: duration facts with end before start | 0 | PASS |
| Units (top) | USD 322,384; shares 5,891; ZAR 7; EUR 4; CAD 2 | — (as reported by the issuers; no normalisation change) |
| Serving index `c2_v1_e2`: `chunk_index_entry` `upserted` vs manifest `point_count` | 17,323 = 17,323 | PASS |
| Points of the 102 distinct latest 10-Ks | 17,132; the other 191 are indexed filings that are no longer an eligible issuer's latest 10-K (points are never deleted; Luxfer and Magnera deregistered today) | consistent |
| No job queued or running (any requester) | 0 | PASS |

Not checked: Qdrant itself. This automation holds no Qdrant credentials. Database-side index state is consistent, and no index operation occurred.

## 4. Automated tests (offline; no production access)

Run in this session on commit `638dfe0`, Python 3.12, `uv sync --locked`, with a disposable local PostgreSQL 16 on loopback. The database was removed afterwards.

| Suite | Result | Output |
|---|---|---|
| `tests/integration_app/test_daily_monitor.py`, `test_availability_only_refresh.py`, `tests/unit/deploy/test_daily_monitor_workflow.py`, `tests/integration/test_daily_monitor_lock_pg.py`, `test_sec_registry_pg.py` (no database) | 74 passed, 60 skipped (need PostgreSQL) | `tests/pytest_sync_suites_no_pg.txt` |
| Same suites with PostgreSQL 16 | **134 passed, 0 skipped** | `tests/pytest_sync_suites_pg16.txt` |
| 26 XBRL / Company Facts / finance / concept-group / ingestion / dense-unit test files | **873 passed** | `tests/pytest_xbrl_finance_ingest.txt` |

The full repository suite (about 6,800 tests) was not rerun here. Python CI run 47334526663 (push, `638dfe0`, 12:28 UTC) concluded `success` on this exact commit.
