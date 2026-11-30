# Data ingestion and SEC source validation; database and Qdrant deployment

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · Deliverables 7 and 8.

## 1. SEC EDGAR ingestion (deliverable 7)

**No SEC request was made in this session.** `CII_SEC_EGRESS_AUTHORIZED` was not set: it needs the owner's approval and the real monitored contact address (D-32 / A-5). Everything below is verified offline against scripted SEC fakes and synthetic fixtures (`tests/fakes/sec.py`, `tests/fixtures/sec`).

| Requirement | Implementation | State |
|---|---|---|
| Fair-access User-Agent | `cii/sec/headers.py`: organisation + contact e-mail; placeholder contacts warned, and blocked in production while egress is authorized (`sec_contact_placeholder`) | implemented, tested |
| Rate limiting | Shared token bucket, default 5/s, hard ceiling 9/s (`cii/platform/ratelimit.py`) | implemented, tested |
| Retry and circuit breaker | Bounded retries with back-off; breaker opens on repeated failures (`cii/sec/client.py`) | implemented, tested |
| Filing discovery, submissions, Company Facts | `cii/catalogue/discovery.py`, `cii/xbrl/service.py` | implemented, tested |
| Filing download and source integrity | Streaming download with incremental SHA-256; archive-CIK resolution contract (G §2.1) | implemented, tested |
| Content-addressed storage | `blobs/sha256/{aa}/{sha}[.gz]`, put protocol of G §8 | implemented, tested (memory, local, S3 SigV4 adapter tests) |
| Idempotency | Unique `(sec_source_url, sha256)`; job idempotency keys | implemented, tested |
| Resumable ingestion | Stage status per filing; re-runs skip completed stages | implemented, tested |
| Error and quarantine handling | Hash mismatch / missing object → `quarantined`; events per stage | implemented, tested; **new** `integrity_check` handler re-verifies stored originals on demand |
| Egress gate | `HttpSecClient(egress_authorized=False)` refuses every request | implemented, tested |

**Controlled real ingestion (not performed).** Once the owner authorizes egress with the real contact: run discovery in dry-run mode, then availability and ingestion for a small issuer set (for example three issuers), check `sec_request_log`, the artifact registry and `integrity_check`, then expand toward the M5 corpus (≥ 500 verified unique documents, D-11).

## 2. Supabase PostgreSQL and private storage (deliverable 8)

**Nothing was provisioned on Supabase and no live migration was applied** (gates G2/G3: owner approval, backup, rehearsal).

| Requirement | State on this branch |
|---|---|
| TLS | Application connections always `sslmode=verify-full`; transaction pooler (6543) rejected; URL validated by allow-list (`cii/platform/db.py`) — unit-tested |
| Roles and least privilege | `cii_migrator`, `cii_worker`, `cii_app`, `cii_eval`; RLS on every table; evaluation tables protected by 0014 — tested on PostgreSQL 16 |
| Migration chain 0001–0017 | Applied to a fresh disposable PostgreSQL 16 as `cii_migrator` at the start of every PostgreSQL test session (`tests/integration/pg.py`); this is the rehearsal mechanism. Rehearsal on a disposable **Supabase** project: not done |
| Read models and privileges (0017) | tested |
| Session, query, job, evaluation persistence | tested on PostgreSQL (sessions, agents, job queue, EV-I-02) |
| **New:** retention as `cii_worker` | `tests/integration/test_retention_pg.py` |
| **New:** worker heartbeat written by `cii_worker`, read by `cii_app` | same file |
| Private object storage | S3-compatible adapter with SigV4 and private bucket assumption; writes need a named authorized bucket — unit-tested; never contacted |
| Integrity verification | `ArtifactRegistry.verify` + **new** `integrity_check` job |
| Backup and recovery | Documented (`docs/deployment/BACKUP_AND_RECOVERY.md`); no backup exists (no database exists); RPO/RTO are owner decisions (B-6) |
| Migrations at start-up | Never; only the operator-run `alembic` role |

Live-migration procedure (unchanged, must be followed): inspect 0001–0017 → rehearse on a disposable Supabase project → take and verify a backup → owner approval → apply → verify schema and privileges with `python -m cii.deploy.validate internal`.

## 3. Qdrant (deliverable 8)

**No Qdrant collection exists, and none may be created yet.** The code deliberately refuses indexing without the owner-approved configuration; this session did not bypass it.

| Item | State |
|---|---|
| Collection design | Proposal `docs/infrastructure/qdrant-collection-spec.v2.0.0.md` (**not approved**, AMB08-D08); v1.0.1 archived |
| Dense vectors | 384-d cosine for IIT `bge-small-en-v1.5`; model id + dimension + canary hash pinned in the index manifest |
| Lexical BM25 | Qdrant full-text index: word tokenizer, lowercase, Snowball English, English stopwords, no phrase matching (AMB08-D07) |
| Payload schema | AMB-08 payload enforced by the adapter (issuer scope, `doc_status`, `text_sha256`, archive CIK, accession, form, dates) |
| Physical layout (carrier point vs multivector) | **Open** (D06 item 8); read from the manifest at run time, no default |
| Tokenizer artifact + SHA-256, numeric token budget | **Open** (D06). `huggingface.co` is blocked from this environment, and a public download would not prove agreement with the IIT deployment |
| Index lifecycle | create → build → verify → activate → rollback (`cii/indexing/service.py`); activation requires `ready` |
| Capacity, query performance | Not measured (no cluster access; D-15 requires a capacity check before the serving index) |
| Backup / rebuild | Rebuildable from `document_chunk` + chunk-set artifacts + embeddings (G §9.4); serving + previous index kept for rollback |
| Serving readiness | `v_corpus_retrieval_readiness`; IDX-I-06 test delivered in the M6 commits (see `M6_FINAL_REPORT.md`) |
| Write gate | `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` names the only collection that may be written |

Safe order once unblocked: approve v2.0.0 and the D06 values → create a **disposable** test collection under its own write authorization → read back the schema (D-17) → run the layout/equivalence/capacity tests → only then the experiment and serving collections.

## 4. IIT model connectivity

Not verified. No IIT key or CA is available to this session, and the previous environment could not reach ports 1034/1035. Verification must happen **from the deployment platform** (G1): ask the IIT coordinator whether cloud egress addresses must be allow-listed (B-1), then run `python -m cii.live_checks` / `cii.preflight` with the separate chat and embedding keys and CAs (model listing, chat completion, embedding dimension 384, input limits, quota and rate limits, timeouts, measured context window). No other model may be substituted without an owner decision and an index-compatibility check.
