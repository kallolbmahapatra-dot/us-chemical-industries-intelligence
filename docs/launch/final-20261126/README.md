# CII — final engineering completion and release-readiness report

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · **Based on:** `claude/pensive-fermi-ndfyta` @ `5711e3fdc961e74b5aad3cca735201513b613fdb` (verified on the remote, with the 14 closeout commits on top of `deployment/production-hosting-20261125` @ `8faa52e`). **Final code commit:** `b3c0a048ec04dd85212a4c69ac8e56374b64ccfe` (later commits are documentation only). **Draft PR:** [kallolbmahapatra-dot/us-chemical-industries-intelligence#25](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/25) into `deployment/production-hosting-20261125` (not merged). Deliverable 15, and the index of deliverables 1–14.

## 1. Final status

| Item | Status | One-line reason |
|---|---|---|
| **M6** Retrieval intelligence | **IMPLEMENTED — ACCEPTANCE BLOCKED** (was PARTIALLY IMPLEMENTED) | All missing engineering built and tested offline; no frozen corpus, golds, IIT/Qdrant access or D06 configuration |
| **M7** Deterministic financial intelligence | **IMPLEMENTED — ACCEPTANCE BLOCKED** | D-19/D-20/D-21/D-36 open; no real-filing financial golds |
| **M8** Agent orchestration and evaluation | **IMPLEMENTED — ACCEPTANCE BLOCKED** | M6/M7 entry gates; no agent freeze, 80-case evaluation or authored 220-case suite |
| **Deployment** | **DEPLOYMENT BLOCKED** | G0 (no approved platform/cost, no account), G1 (IIT reachability unknown), G2–G8 depend on them |
| **Release readiness** | **Not release-ready** | No milestone accepted; nothing deployed; launch conditions G8 unmet |

No milestone is ACCEPTED, and no gate was waived. **This is not a production research system yet; nothing in this package claims real SEC-grounded answers, because none have been produced.**

* Deployed URL: **none**.
* Verified provider connectivity: **none** (no SEC, IIT, Qdrant or Supabase call was made; none was authorized).
* Real-data evidence: **none**. Every result in this package comes from synthetic fixtures or deterministic fakes and is labelled so.
* Recurring cost: **none approved, none incurred.**

## 2. What this session delivered

| Area | Delivered | Evidence |
|---|---|---|
| Retention (launch blocker) | `retention_gc` handler implementing the sealed E §7 rules, daily 07:00 ET schedule, auditable `gc` events, idempotent; visitor period from `CII_RETENTION_VISITOR_DAYS` (D-24, no default) | PostgreSQL tests as `cii_worker` |
| Integrity (launch blocker) | `integrity_check` handler: re-hash stored originals, quarantine, bounded safe audit, fail on mismatch | unit tests |
| Worker readiness | Database heartbeat (`cii.worker_heartbeat`) written by the worker, read by the web role; status page reports alive / stale / never seen instead of "configured" | PostgreSQL + unit tests |
| Deployment | `worker --once` role; approval-gated daily retention cron proposal in `deploy/render.yaml`; guard warns `visitor_retention_unset`; production image fixed for `libzstd1` CVE-2026-124851 (fail-closed) | container checks local + CI; Trivy 0 HIGH / 0 CRITICAL |
| CI/CD | CI now runs on `claude/**` pushes and PRs into `deployment/**`; Python 3.13 job; Trivy image scan pinned by digest | CI runs listed in `CI_CD_AND_DEPLOYMENT.md` |
| M6 engineering | DB-backed `FreezeService` / `EvaluationRunner`, case loader, gold and binding tooling + CLI, P1/P2/P3 baseline runner, evidence-pack writer, production `RankedRetriever` adapter, LIN-01, LIN-03, IDX-I-06 | unit + PostgreSQL tests as `cii_eval` |
| LangChain assessment | No new LangChain abstraction (typed ports are better suited); LangGraph unchanged | `RAG_AND_LANGCHAIN_LANGGRAPH.md` §4 |
| UI journey | Browser walkthrough over the real backend with synthetic providers: all 10 steps PASS; 8 UI findings, of which D1 (demo pages linked invented issuers to sec.gov), D4, D5 and the D8 grammar were fixed; D2 (critic checks quote presence, not relevance) recorded for M8 | `e2e/README.md` |

## 3. Commits on this branch (after `5711e3f`)

| Commit | Summary |
|---|---|
| `be9259f` | retention_gc and integrity_check handlers with a daily schedule |
| `e50acbe` | cross-service worker liveness through the database heartbeat |
| `14b9a1e` | CI: claude/** pushes, PRs into deployment/**, Python 3.13 job, image scan |
| `399b125` | one-shot worker role and an approval-gated retention cron proposal |
| `6ef682d` | CI: pin the 3.13 job's interpreter |
| `5fb94f4` | image: upgrade libzstd1 for CVE-2026-124851, fail closed |
| `c73cc77` | PostgreSQL freeze service, evaluation runner and gold tooling |
| `dd585c8` | evidence-pack writer and P1–P3 prompting baseline executor |
| `847b74f` | production ranked retriever and LIN-01/LIN-03 checks |
| `ab9fcab` | evaluation services tested on migrations 0001–0017 as cii_eval |
| `7848fa3` | LIN-01, LIN-03 and IDX-I-06 on the composed offline application |
| `e4235da` | M6 evaluation tooling note |
| `695badb` | evaluation reaches other modules only through their public API |
| `68ed705` | merge of the M6 work (built in an isolated worktree) |
| `b3c0a04` | UI: no outbound SEC links for demo data; tie captions; phone sidebar; plurals |
| `2f48b85` and later docs commits | this report package |

No historical commit was rewritten; the deployment branch was not modified; nothing was merged into it.

## 4. Test commands and results

See `TEST_EVIDENCE_AND_FILE_CHANGES.md` for the full table.

| Run | Result |
|---|---|
| Baseline `5711e3f`, Python 3.12 + PostgreSQL 16 | 5,893 passed |
| Final code, Python 3.12 + PostgreSQL 16, warnings as errors | **5,984 passed**, 0 failed, 0 skipped |
| Merged code, Python 3.13, no database | 5,804 passed, 177 skipped (PostgreSQL-only) |
| Ruff / strict mypy / contract snapshots / lock / pip-audit / gitleaks | all clean |
| CI on the pushed branch | all five jobs green (runs in `CI_CD_AND_DEPLOYMENT.md` §1.3); Trivy 0 HIGH / 0 CRITICAL |

## 5. Deliverables

| # | Deliverable | File |
|---|---|---|
| 1 | Complete implementation audit | `IMPLEMENTATION_AUDIT.md` |
| 2 | M6 final report | `M6_FINAL_REPORT.md` |
| 3 | M7 final report | `M7_FINAL_REPORT.md` |
| 4 | M8 final report | `M8_FINAL_REPORT.md` |
| 5 | RAG architecture and operational validation | `RAG_AND_LANGCHAIN_LANGGRAPH.md` §1–§3 |
| 6 | LangChain / LangGraph usage | `RAG_AND_LANGCHAIN_LANGGRAPH.md` §4 |
| 7 | Data ingestion and SEC source validation | `DATA_SOURCES_DATABASE_QDRANT.md` §1 |
| 8 | Database and Qdrant deployment | `DATA_SOURCES_DATABASE_QDRANT.md` §2–§4 |
| 9 | Security and privacy | `SECURITY_AND_PRIVACY.md` |
| 10 | CI/CD | `CI_CD_AND_DEPLOYMENT.md` §1 |
| 11 | Production deployment | `CI_CD_AND_DEPLOYMENT.md` §2 |
| 12 | End-to-end user journey evidence | `e2e/README.md` (+ screenshots) |
| 13 | Outstanding owner-decision register | `OWNER_DECISIONS_AND_EXTERNAL_DEPENDENCIES.md` §1 |
| 14 | External dependency register | `OWNER_DECISIONS_AND_EXTERNAL_DEPENDENCIES.md` §2 |
| 15 | Final release-readiness report | this file |
| — | Test evidence and file-change register | `TEST_EVIDENCE_AND_FILE_CHANGES.md` |

## 6. Blockers to a live, real-data launch (in order)

| # | What is needed | Why | What it blocks | Safest way to resolve |
|---|---|---|---|---|
| 1 | Owner approval of platform, plan and cost (G0) and a hosting account | Paid resource; no credentials here | Any deployment | Confirm the price on Render's live page; approve `cii-web` first |
| 2 | IIT answer on cloud egress / allow-list (B-1) and the separate chat and embedding keys + CAs | Previous environment could not reach ports 1034/1035 | Chat, embeddings, retrieval | Written answer; probe from the platform with `cii.live_checks` |
| 3 | Supabase project, roles, private bucket (A-3); rehearsed, backed-up, approved migrations (A-4) | Live data store | Persistence | Disposable-project rehearsal first |
| 4 | SEC egress authorization with the real contact (A-5) | Fair-access policy | Corpus, M5 | Small issuer set first |
| 5 | D06 budget, tokenizer artifact + SHA-256, layout; Qdrant spec v2.0.0 approval; capacity check | Index configuration is fail-closed | Serving index, research chat | Offline measurement, disposable collection, then approve |
| 6 | M5 corpus, bindings, golds, graders (D-25), custodian (QU-D-17) | Protocol | M6/M7/M8 acceptance | Follow `EVALUATION_STATUS_AND_CONFIGURATION.md` §4 order |
| 7 | D-24 period + a worker or the daily cron (PD-09); provider terms (B-3); edge rate limit (B-7); backup restore + rollback rehearsal | Privacy and launch conditions | Public launch (G8) | Approve 30 days (sealed proposal) and the cron job |
| 8 | D-19/D-20/D-21/D-36 | Metric approval | M7 acceptance | Decide after the M4 coverage report |

## 7. Rollback

Nothing is deployed and nothing was merged, so there is nothing to roll back in any environment. To drop this work: do not merge the PR (or revert individual commits from §3; each is self-contained, and no migration was added). After a future deployment, use `docs/deployment/ROLLBACK_PROCEDURE.md`.

## 8. Recommended next steps for the owner

1. Approve G0 (and PD-09, the retention cron) after checking the live price; ask IIT the allow-list question (B-1).
2. Approve D-24 (the sealed proposal is 30 days) so retention can be configured.
3. Provision Supabase and rehearse migrations; then deploy to the temporary HTTPS domain as **internal validation** with research chat off.
4. Authorize SEC egress for a small issuer set; then decide D06 and approve Qdrant v2.0.0 so a disposable index can be built.
5. Freeze the M5 corpus, then golds, then run the M6 → M7 → M8 protocol in order.
