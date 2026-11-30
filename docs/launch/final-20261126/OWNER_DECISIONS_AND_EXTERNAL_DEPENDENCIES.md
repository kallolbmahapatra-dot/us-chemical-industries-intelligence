# Outstanding owner-decision register and external dependency register

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · Deliverables 13 and 14.

This register **adds to** `docs/closeout/m6-m8-20261126/DECISIONS_AND_BLOCKERS.md`, `docs/implementation/PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md` and the sealed `UNRESOLVED_DECISIONS_REGISTER.md`; it does not replace them. No owner decision was taken, reversed or reinterpreted in this session.

## 1. Owner decisions (ordered by what they unblock)

| ID | Decision needed | Why | Blocks | Safest resolution |
|---|---|---|---|---|
| **G0 / A-1** | Approve platform, plan and recurring cost (Render `starter` web service, Singapore — price unverified) | Paid resource | Every deployment step | Confirm the price on Render's live page; approve `cii-web` only first |
| **B-1** | Ask IIT whether ports 1034/1035 accept cloud egress or need an allow-list | Decides whether any cloud host works | Research chat, embeddings, retrieval | Written answer from the IIT coordinator; then a probe from the platform |
| **D-24** | Visitor-record retention period | `retention_gc` now exists but deletes visitor records only when `CII_RETENTION_VISITOR_DAYS` is set; no default | Public launch (G8) | Approve a period (sealed proposal: 30 days); set it; run a dry run on the target DB |
| **PD-09 (new)** | How retention runs: always-on worker (≈ US$7/month, unverified) or the proposed daily cron job in `deploy/render.yaml` (`worker --once`, cents per month, unverified) | The single-web-service plan runs no worker, so nothing would be deleted | Public launch (G8) | Approve the cron job; keep SEC egress off |
| **PD-10 (new)** | Automate the export of the daily model-usage view before ledger deletion (E §7), or accept keeping the ledger longer | E §7 deletes only after export; the export is not automated, so the job keeps the ledger (no visitor identity in it) | Full E §7 conformance (not launch) | Accept keeping it until an export is built |
| A-3 / A-4 | Provision Supabase (roles, private bucket); apply 0001–0017 after backup and rehearsal | Live database | Persistence in production | Rehearse on a disposable Supabase project first |
| A-5 | Live-operation gates, each separately: SEC egress (with the real contact), object-store writes to one bucket, Qdrant writes to one collection | Live operations | Corpus, index | Authorize SEC egress for a small issuer set first |
| B-3 | Provider logging/retention terms in writing; approve the advisory | Advisory must be accurate | Public launch | Obtain terms; keep `verification.*` false until then |
| B-4 | How the pinned BGE tokenizer file reaches the container | Dense-unit planning needs it | Retrieval, index builds | Supply the exact IIT `tokenizer.json` and SHA-256 |
| D06 | Numeric token budget; physical layout; candidate K; score aggregation | Index configuration | M6 serving index | Decide after offline measurements and cluster tests |
| AMB08-D08 | Approve Qdrant spec v2.0.0 | No collection may be created before | Any collection | Review the proposal |
| D-15 | Qdrant capacity check before the serving index | Free tier limits | Serving index | Run after the corpus exists |
| D-17 | Confirm BM25 implementation on read-back | Lexical mode unconfirmed | M6 | Read back a disposable collection |
| D-18 | Reranking (recommendation: none) | — | — | Confirm "none" |
| D-19, D-20, D-21, D-36 | Metric catalogue/precedence, default policy, filing-level XBRL deferral, USD only | M7 acceptance | M7 | Decide after the M4 coverage report |
| D-25 | Grading method, second grader, selection rules | Factual-correctness scoring | M6/M8 evaluation | Name graders and rubric |
| D-27, D-28 | Read-only agent tools; session persistence (recommendations implemented) | Formal acceptance | M8 | Confirm |
| D-35 / OD-INT-1 | Selection cap 5 (backend, DB CHECK) vs 12 (contract, mock UI) | UI/contract/backend consistency | — (live UI already uses the backend's cap) | Decide; then align mock and contract |
| QU-D-12/14/15/16/17/22 | Robustness suite rules and an independent custodian | 220-case suite | M8 | Name the custodian |
| PD-01 | Contract 1.2.0: `queries_per_hour` so the UI stops showing "1 question per minute" | The backend enforces 20/hour; no per-minute integer is truthful | UI accuracy | Approve the additive contract version |
| PD-02 … PD-08 | Recall@k reading, dense-only protocol, injection policy, public hashes/job details, joint selection, exposed held-out cases, "pending approval" labels | See closeout register §3 | M6/M8 reporting | As recommended there |
| B-6 | RPO/RTO, backup storage, paid Supabase backups | No backup exists | G8 | RPO 24 h, RTO 4 h (recommended) |
| B-7 | Edge rate limit and abuse contact | In-process limits are per instance | Public launch | Configure at the platform/CDN |
| B-8 | Accept no script/style CSP for Streamlit | Residual risk | — | Accept for the first release |

## 2. External dependency register

| Dependency | Supplier | Needed for | Status |
|---|---|---|---|
| Hosting account + approved plan | Owner | Any deployment | missing |
| IIT chat key + CA (port 1034), embedding key + CA (port 1035), measured context window, allow-list answer | Owner / IIT | Chat, embeddings, preflight | missing |
| Supabase project, four roles, private bucket, S3 credentials, CA | Owner | Persistence, storage | missing |
| Qdrant cluster URL + key, per-collection write authorization | Owner | Indexes | missing |
| BGE tokenizer artifact + SHA-256 matching IIT | Owner / IIT | Dense units | missing (`huggingface.co` blocked here) |
| SEC egress authorization + monitored contact e-mail | Owner | Corpus (M2–M5) | missing |
| M5 frozen corpus (≥ 500 verified documents), bindings v1, frozen golds (incl. financial golds, 100 % second review) | Owner, operator, annotators, reviewer | M6/M7/M8 acceptance | missing |
| Human graders (R-FACT; second grader on 20 %) | Owner (D-25) | Factual correctness | missing |
| Robustness custodian (QU-D-17) | Owner | 220-case final partition | missing |
| Provider privacy/retention terms in writing | Owner | Advisory, G8 | missing |
| Network access from the build environment to `render.com`, `huggingface.co`, IIT hosts | Environment configuration | Price verification, tokenizer download, connectivity tests | blocked by this environment's network policy |
