# CII resource-hardening baseline — 2026-12-01

Status: read-only production audit; recommendations only. No production data, indexes, configuration or Qdrant collections were changed by this investigation.

## Production measurements (2026-12-01)

Supabase project: cii-production (`pkysnwtvyhkrfmlwdxoc`), PostgreSQL 17.12, schema revision 0018.

| Measure | Observed |
|---|---:|
| PostgreSQL database size (raw bytes) | 449,640,115 bytes |
| PostgreSQL pretty database size | 429 MB |
| CII financial_fact relation total | 318 MB |
| financial_fact heap | 132 MB |
| financial_fact indexes | 186 MB |
| financial_fact live / dead tuples | 328,285 / 34,122 |
| document_chunk | 32 MB |
| filing | 15 MB |
| dense_unit | 12 MB |
| dense_unit_plan | 7.2 MB |
| filing_issuer | 6.8 MB |
| chat_session | 98 rows; 29 expired |
| query_run | 128 rows |
| ingestion_event | 2,624 rows |
| sec_request_log | 598 rows |

The database was writable at audit time. The earlier capstone report's 449.3 MB figure is close to the live raw value; PostgreSQL's `pg_size_pretty` prints 429 MB. Supabase quota headroom should be read from the project usage panel, because product quota reporting may not be byte-identical to `pg_database_size`.

## Financial facts index observations

| Index | Size | idx_scan at audit |
|---|---:|---:|
| ux_fact_natural | 121 MB | 377 |
| ix_fact_accn | 32 MB | 3 |
| ix_fact_lookup | 20 MB | 117,014 |
| financial_fact_pkey | 14 MB | 203,926 |

Definitions:
- `ux_fact_natural`: unique (issuer_id, taxonomy, tag, unit, period_start, period_end, accession_number, dims_hash) NULLS NOT DISTINCT.
- `ix_fact_accn`: (issuer_id, accession_number).
- `ix_fact_lookup`: (issuer_id, taxonomy, tag, unit, period_end) WHERE status='active'.
- PK: (fact_id).

Do not drop the natural uniqueness index or primary key. The accession index's scan count is small in the current statistics window but it returned many tuples and may be used by accession lookups; inspect actual query plans and call sites before proposing any change. Statistics are resettable and are not a sufficient basis to drop an index.

The facts table has zero dimensional rows in this production sample and all 328,285 facts have status active. This is a dataset characteristic, not a reason to delete columns or relax the schema. `decimals` is entirely NULL in this Company Facts corpus; only consider a nullable-column data-model change after code/schema audit and restored-copy benchmark.

## Retention controls and policy

At the time of this audit (`main`), `docs/deployment/DATA_RETENTION_AND_LOGGING.md` said retention is not enforced and `retention_gc` had a contract but no worker handler; the branch that carries this baseline adds the handler and an operator command, which are not deployed (see that document, section 5, for the current state). Owner decision ADR-0020 approves visitor sessions and their associated UI research history (questions, steps and answer evidence) for **3 days after last activity**. The previous 30-day proposal is superseded for this scope. Other categories remain unapproved proposals:
- SEC request logs: 30 days;
- ingestion events/jobs: 90 days;
- model usage ledger: 180 days;
- superseded derived artifacts: 14 days.

Only the visitor-history period is approved. Backups also contain visitor records and must observe the same 3-day limit; provider-managed logs/backups must be verified separately. Do not delete data merely because a session token has expired: the deletion cutoff is 3 days after `last_active_at`. Test the foreign-key dependency graph, preserve evaluation-linked runs and evaluation evidence, use bounded batches and keep an audit record. The current set of 29 token-expired sessions and 128 research runs is too small to yield material database savings.

## Supabase recommendations

1. Implement and test retention GC using ADR-0020's approved 3-day visitor-history period. Start with dry-run counts; then use short, bounded transactions in dependency order. Do not erase evaluation-linked runs, sealed evaluation data or issuer/filing/fact/citation lineage.
2. Inspect `financial_fact` query plans and the actual SQL call sites for accession access. Test alternative index designs only on a restored production copy, with the complete financial regression suite and measured size/latency comparison.
3. Use Supabase's built-in autovacuum. Do not run `VACUUM FULL` on the production financial_fact table: it takes an exclusive lock and is inappropriate without a maintenance window and a verified restore. Plain VACUUM/ANALYZE is maintenance, not guaranteed quota shrinkage.
4. Track table/index/WAL/database size separately. Do not mistake database size for all disk consumption.
5. No extra filings or 10-Q expansion until storage headroom and an approved plan have been demonstrated.

## Render recommendations

Production report records the free web service at 512 MiB, with approximately 446 MiB steady state during acceptance. The earlier OOM was caused by loading 27,981 filings for a full listing; that was fixed with database-side pagination. Preserve that fix.

1. Profile separate UI/API processes and collect peak RSS, allocation snapshots and temporary disk usage under representative dashboard/filing/research requests.
2. Audit every full-table list, eager join, conversion-to-list and response serialization. Require keyset/offset pagination and explicit bounds.
3. Bound research-run in-memory retention; completed runs should be evicted to persisted query records without losing progress for active runs. Existing ResearchRunner already has a retained_runs limit (default 1,000), but evaluate a lower deployment-safe bound with tests.
4. Inspect Streamlit caches; configure explicit TTL and max_entries only where the cache is actually used. Do not disable useful caches without measuring request latency.
5. Stream large downloads to temporary files; ensure bootstrap staging files are removed after each completed stage and on failure, without deleting recoverable evidence.
6. Keep one instance and no worker unless compute spending is approved. The single instance and in-process model queue/rate-limit constraints remain architectural constraints.

## Explicit no-touch boundaries

- Keep `cii_prod_c2_v1_e1` and `cii_prod_c2_v1_e2` untouched.
- Keep all facts, canonical filing data, chunks, evaluation baselines, and sealed architecture files.
- No live DDL, index drop/rebuild, VACUUM FULL, row deletion, Render environment change, deploy, Qdrant mutation or plan upgrade from this audit.
- Do not alter original capstone reports or sealed artifacts.

## Next engineering stages

1. Implement the backend daily retention-GC handler for the approved 3-day visitor-history policy; do not enable production deletion yet.
2. Add dry-run, bounded batch size, FK-aware deletion order, restartability, metrics and tests in this feature branch.
3. Run the exact retention suite on a disposable restore, including rows inside/outside policy, concurrent sessions, FK protection, evaluations, and idempotent rerun.
4. Separate memory profiling and bounded-run/caching improvements into independently testable commits.
5. Review financial_fact indexes on a disposable restore; do not propose production index changes without before/after explain plans, write cost, result-equivalence and free-tier headroom.
6. Open a draft PR; do not deploy or run production cleanup until policy and operation have been separately approved.
