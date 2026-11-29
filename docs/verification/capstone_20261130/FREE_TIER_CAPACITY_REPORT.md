# Free-tier capacity report (capacity gate before production writes, 2026-11-29/30)

No paid plan, add-on or resource was used or requested. Values are measured unless marked *estimate*.

## 1. Provider plans and limits (verified)

| Provider | Evidence | Result |
|---|---|---|
| Supabase `cii-production` (`pkysnwtvyhkrfmlwdxoc`, ap-southeast-1, PostgreSQL 17.12) | Management API (GET): `database/backups` → `backups: []`, `pitr_enabled: false`; `config/disk` → 2 GB gp3; `config/storage` → `fileSizeLimit` 52,428,800 (50 MB, the Free-plan ceiling); organization plan endpoint 403 (token lacks `organizations_read`) | **Free plan** (no backups, 50 MB file limit, 2 GB fixed disk). supabase.com/pricing and docs: 500 MB database quota (a billing/fair-use quota; read-only only at 95% of disk), 1 GB file storage, 50 MB max object, no backups/PITR, paused after 1 week inactive |
| Supabase usage now | read-only SQL (`supabase_read_only_user`, `transaction_read_only=on`) | `pg_database_size` 106,682,035 B (102 MB): schema `cii` 90.6 MB, `pg_catalog` 14.1 MB, other Supabase schemas ≈ 2.5 MB; disk used 432 MB of 2 GB; Storage bucket `cii-artifacts` 199 objects, 26,486,657 B, largest 692,532 B |
| Render `cii-web` (`srv-dc4p0q4ipgvc738euof0`) | Render API (GET) and render.com/docs/free | Free plan, Singapore, 1 instance, auto-deploy off, branch `claude/zen-pascal-ay5u12`, live deploy `dep-dc52hs5g1s2s738bh790` (`755fd38`). Free: 0.1 CPU / 512 MB, ephemeral filesystem of **undocumented size**, spin-down after 15 min without inbound traffic, may restart at any time, 750 instance-hours/month |
| Qdrant Cloud | qdrant.tech pricing and create-cluster docs | Free cluster: 0.5 vCPU / 1 GB RAM / 4 GB disk, 1 node; suspended after 1 week unused. Cluster not reachable from the operator container (egress proxy 403); usage is read by the bootstrap `preflight` stage on Render |

## 2. Census growth, measured on a restored copy of production

Method: the verified logical backup of production (revision 0017) was restored into a disposable PostgreSQL 16 whose
schema was built by the repository migrations as `cii_migrator`, migration 0018 was applied, and the RC code's real
pipeline was run with `tools/local_census.py bootstrap` against live SEC data (census of SEC's `submissions.zip`,
nominations, reviews, availability with Company Facts, ingestion of the latest 10-K of each publishable issuer, index
build). Only Qdrant (in-process stand-in), embeddings (hash vectors) and chat are local stand-ins; they do not change
the database rows. Generic SEC User-Agent, no personal data.

| Run | Settings | Outcome | `cii` schema |
|---|---|---|---|
| production today | — | 18 issuers, 3,293 filing rows, 67,595 facts, 18,749 chunks | 78.7 MB locally (90.6 MB on Supabase) |
| A (default settings) | all three chunkers; filing rows for every discovered issuer | 1,355 issuers, 78,688 filing rows, 328,285 facts (109 issuers), 86,018 chunks, 13,585 new chunks indexed | **459 MB** |
| B (production settings) | `CII_INGEST_CHUNKERS=c2_section_recursive_v1`, `CII_DISCOVERY_TRACK_INACTIVE_FILINGS=false` | same issuers, evaluations, filings ingested (88), facts (328,285) and indexed chunks (13,585, 0 failed); 27,981 filing rows, 32,367 chunks | **370 MB** |

Both runs: 109 issuers evaluated, 87 publishable *locally*. The other 20 candidates failed the download smoke test
only because their artifacts are rows of the restored production database whose blobs live in Supabase Storage, not in
the local object store (`STORE_NOT_FOUND`): 18 are production's current issuers and 2 are co-registrants sharing their
10-Ks. In production they pass, giving **107 publishable issuers / 101 distinct companies**, as in the 2026-11-28 census.
The one remaining tier-C candidate (CS Diagnostics) is a genuine review-required case.

Largest tables in run B: `financial_fact` 269 MB (328,285 facts of the 40 projected tags; per-accession comparatives
are required by the latest-filed and as-originally-reported selection policies, so they are not pruned), `document_chunk`
32 MB, `filing` 15 MB, `dense_unit` 10 MB.

## 3. Projection for Supabase (estimate from the measurements)

Production stores the same rows in 1.15× the local space (`cii` 90.6 vs 78.7 MB: update bloat) plus ≈ 16.5 MB of fixed
Supabase schemas. Projected `pg_database_size` after the load:

| Settings | Projection | Share of the 500 MB quota |
|---|---|---|
| default (run A) | 459 × 1.15 + 16.5 ≈ **544 MB** | 109% — **not acceptable** |
| production (run B) | 370 × 1.15 + 16.5 ≈ **442 MB**, plus ≈ 3 MB for the e2 rows of the 18 existing filings | ≈ 89% |

Gate decision: **pass with the production settings**, with these conditions: (1) the database size is read after the
`corpus` stage and the load stops if it exceeds 480 MB; (2) growth beyond this corpus (10-Qs, more filings per issuer)
needs either pruning or a plan decision by the owner; (3) the 2 GB disk read-only threshold (95%) is far away.

Supabase Storage: run B wrote 4,118 new objects, 78,967,654 B (gzip codec), largest 530,941 B. Projection ≈ 106 MB of
1 GB; every object far below the 50 MB limit.

## 4. Bootstrap execution resources

| Measure (local, 4-core x86, PostgreSQL local) | Run B |
|---|---|
| `submissions.zip` | 1,578,485,771 B staged on local disk, downloaded in under a minute here |
| corpus stage wall time / CPU time | ≈ 520 s / ≈ 225 s |
| corpus stage peak RSS | ≈ 330 MB |
| index stage | dominated by the stand-in Qdrant held in process (not representative of production memory) |

Render Free has 0.1 CPU: the corpus stage is expected to take several times longer there (*estimate* 45-90 min), and
the IIT embedding of ≈ 31,000 dense units (≈ 2,000 requests at 16 per batch) depends on the provider's latency. The
census needs 2 GB of free staging disk, which Render does not document; the census refuses to start below that, and the
`preflight` stage measures it first. If the instance has less, the stop condition applies to the census stage and the
free alternatives are reported (seed-list discovery of the census candidate set, or a smaller staging approach).

## 5. Backup and recovery (gate for forward-only writes)

See `backup/`: a logical backup of all 46 `cii`/`cii_meta` tables (110,033 rows, 12.6 MB gzip JSONL, 169 read-only
requests, 445 s) with per-table server checksums taken before and after each table; restored into a disposable database
at revision 0017 in 7.9 s with **46/46 tables identical** (row count and content checksum). A first attempt was rejected
by this check (Python had rounded high-precision numerics); the tool was fixed and the regression is pinned by
`tests/integration/test_supabase_logical_backup.py`. A fresh export is taken immediately before migration 0018.
