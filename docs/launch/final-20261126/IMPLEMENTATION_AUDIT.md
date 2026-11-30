# Implementation audit (capability inventory)

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv`, based on `claude/pensive-fermi-ndfyta` @ `5711e3fdc961e74b5aad3cca735201513b613fdb` (verified on the remote; 14 closeout commits present on top of `deployment/production-hosting-20261125` @ `8faa52e`). Deliverable 1.

Method: code read on this branch, the suite run locally (Python 3.12 with disposable PostgreSQL 16, and Python 3.13), CI on the pushed branch, the production image built and smoke-tested locally, and a browser journey over the real backend with synthetic providers. Documentation claims were checked against code; where earlier documents were wrong they are listed in §3.

Legend — **Tested**: offline, on synthetic fixtures or fakes. **Synthetic**: depends on synthetic fixtures for its only evidence. **Live**: needs a live provider before it can be verified.

## 1. Inventory

| Capability | Exists | Functional | Tested | Synthetic-only evidence | Needs live provider | Remaining before launch |
|---|---|---|---|---|---|---|
| SEC connector (UA, 5/s limiter, 9/s ceiling, breaker, cache, retries, egress gate) | yes | yes | yes | yes | SEC | owner egress approval + real contact; controlled small-issuer run |
| Source registry (content-addressed, immutable, quarantine) | yes | yes | yes (memory + PG) | yes | object store | Supabase bucket + write authorization |
| Discovery, eligibility, availability, catalogue read model | yes | yes | yes | yes | SEC | corpus |
| Ingestion: normalize, section, chunk C1–C3, resumable | yes | yes | yes | yes | SEC, object store | corpus |
| Dense units (D06) | yes | refuses without budget + tokenizer (by design) | yes | yes | tokenizer | D06 decisions, tokenizer artifact |
| Embeddings adapter (IIT BGE) | yes | yes (never called live) | yes | yes | IIT | G1 |
| Qdrant adapter, index lifecycle, write gate | yes | yes over fake Qdrant | yes | yes | Qdrant | v2.0.0 approval, layout, capacity |
| Hybrid retrieval, roll-up, RRF, filters, integrity, dedupe, sufficiency | yes | yes | yes | yes | IIT + Qdrant | τ calibration, real evaluation |
| Citations V1–V8/V4a | yes | yes | yes | yes | — | LIN-01 on real citations |
| XBRL facts, deterministic `Decimal` engine, lineage LIN-02 | yes | yes | yes | yes | SEC (Company Facts) | D-19/20/21/36; real financial golds |
| Guardrails (input, policy, sanitizer, output, canary) | yes | yes | yes (SEC-T-01 corpus) | — | — | PD-04 confirmation |
| LangGraph agent (policy → planner → executor → synthesizer → critic → finalize) | yes | yes | yes (RES-01…15) | yes | IIT | agent freeze, 80-case evaluation |
| Agent persistence (query runs, steps, evidence) | yes | yes | yes (PG) | — | DB | — |
| Evaluation harness (metrics, selection, freeze pre-checks, robustness custody) | yes | yes | yes | yes | — | corpus, golds |
| **M6 tooling** (annotation/binding CLI, P1–P3 baseline runner, evidence-pack writer, DB freeze/run services, RankedRetriever adapter, LIN-01/LIN-03/IDX-I-06 tests) | **new** | yes | yes (unit + PG as `cii_eval`) | yes | IIT, Qdrant | corpus, golds, graders; report writers (`M6_FINAL_REPORT.md`) |
| Public API v1 (anonymous, advisory, sessions, limits) | yes | yes | yes | — | — | PD-01, PD-05 |
| Streamlit UI (9 pages) | yes | yes | yes (AppTest + browser journey) | yes | backend | live data |
| Readiness: configured vs probed | yes | yes: unprobed providers show `unknown`, never `ok` | yes | — | — | — |
| **Worker liveness across services** | **new** | yes: DB heartbeat read by the web role | yes (PG) | — | DB | a running worker |
| **Retention (`retention_gc`) + daily schedule** | **new** | yes | yes (PG as `cii_worker`) | — | DB | D-24 period; worker or cron (PD-09) |
| **Integrity check (`integrity_check`)** | **new** | yes | yes | — | object store | — |
| Production image, start-up guard, supervised web role, validator | yes | yes | yes (local + CI) | — | — | G0–G8 |
| CI (3.12, **3.13**, Ruff, mypy, PG, snapshots, pip-audit, gitleaks, image build/smoke, **Trivy**) | yes | yes | — | — | — | — |

## 2. Product flow check

SEC EDGAR → registry → ingestion → normalization → sectioning → chunking → dense units → embeddings → Qdrant → hybrid retrieval → evidence validation → LangGraph → deterministic tools → API → UI: **every stage exists and is wired in the composition root** (`cii/app_services/composition.py`). The offline end-to-end suite (`tests/e2e_offline`) runs the chain in memory and on PostgreSQL; the browser journey (`e2e/README.md`) drives UI → API → backend. The live chain is gated at four points that are all closed by default and by design: SEC egress, object-store writes, the D06 configuration (no index), and IIT credentials.

Service responsibilities and health contracts: web role (UI on `$PORT`, API on loopback; probes `/_stcore/health`, API `/api/v1/health`, readiness = database answers), worker (no port; file heartbeat for the container probe, **database heartbeat for cross-service readiness**), migrations (operator-run `alembic` role only).

## 3. Documentation found inaccurate (corrected or recorded)

| Document | Statement | Fact on this branch |
|---|---|---|
| `docs/deployment/DATA_RETENTION_AND_LOGGING.md` §1, §5 | no `retention_gc` handler | handler and schedule exist — document updated |
| `docs/deployment/DEPLOYMENT_GUIDE.md` G8 item 2 | no handler | updated to the remaining conditions |
| `docs/implementation/PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md` D-1, D-2 (historical, not edited) | no handlers; DB heartbeat never written | both resolved in this session |
| Closeout `TEST_EXECUTION_REPORT.md` §3 (historical, not edited) | no CI trigger for the branch | triggers added |

## 4. Dead or duplicated paths

None removed. The internal routes (`/api/internal/v1`) remain, off in staging/production; their fate is an open owner decision. The mock backend and reference server remain for development; production refuses mock mode (`app/config.py`).
