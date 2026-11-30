# Phase 2 (backend) — file change register

**Branch:** `feat/backend-full-application-20261125` · **Compared with:** parent `remediation/consolidated-audit-20261125` @ `7b33303` · **Code commit:** `a321f81` (this register and the test-evidence report are added in the following documentation commit)

Generated from `git diff --name-status -M` and `--numstat` between the parent and the code commit. Large line counts
come from generated or locked files: `uv.lock` (dependency lock), `schemas/contracts.json` and `schemas/openapi.v1.json`
(generated snapshots, checked by tests), and the byte-identical copies of the sealed SQL under `db/migrations/sql/`.
No file under `architecture-design/` changed. No file was deleted.

Commit history on the branch includes several `wip: checkpoint` commits made to protect in-progress work during long
sessions; each module was verified by the lead before its `feat`/`test` commit (see the decision log). A squash
merge is recommended (open issue E-3).

## 1. Summary by area

457 files changed: +149485 / -537 lines (binary files counted as 0).

| Area | Files | Change | Lines | Purpose |
|---|---|---|---|---|
| `(repository root)` | 5 | 1 added, 4 modified | +1799 / -31 | pyproject, uv.lock, .env.example, alembic.ini, README |
| `cii (top level)` | 3 | 3 modified | +286 / -7 | Settings, live checks, preflight |
| `cii/agents` | 36 | 36 added | +5722 / -0 | LangGraph research agent |
| `cii/api` | 7 | 7 added | +1455 / -0 | HTTP API v1 and entry point |
| `cii/app_services` | 9 | 9 added | +2325 / -0 | Facades, composition root, job handlers |
| `cii/catalogue` | 13 | 13 added | +5462 / -0 | Discovery, eligibility, availability, catalogue query |
| `cii/cli` | 2 | 2 added | +81 / -0 | Worker CLI |
| `cii/contracts` | 24 | 19 added, 5 modified | +6277 / -23 | Shared contracts kernel (F §4), contract 2.2.0 |
| `cii/finance` | 11 | 11 added | +2810 / -0 | Deterministic financial engine |
| `cii/guardrails` | 7 | 7 added | +930 / -0 | Input/output guards, scope policy, evidence sanitizer |
| `cii/indexing` | 7 | 7 added | +1783 / -0 | Index manifests, builds, payloads |
| `cii/ingestion` | 21 | 21 added | +6577 / -0 | Ingestion pipeline, sectioners, chunking, dense units |
| `cii/observability` | 8 | 8 added | +3158 / -0 | Redaction, JSON logging, local tracing |
| `cii/platform` | 20 | 17 added, 3 modified | +5181 / -24 | Provider adapters, DB, jobs, rate limits, object store, vector store |
| `cii/registry` | 8 | 8 added | +2990 / -0 | Filing and artifact registry |
| `cii/retrieval` | 8 | 8 added | +1861 / -0 | Hybrid retrieval and citations |
| `cii/sec` | 9 | 9 added | +1895 / -0 | SEC EDGAR connector |
| `cii/xbrl` | 9 | 9 added | +1305 / -0 | Company facts, coverage, selector |
| `config` | 11 | 11 added | +1215 / -0 | Runtime configuration copies of sealed specs; visitor advisory draft |
| `db/migrations` | 38 | 38 added | +2362 / -0 | Alembic migrations (sealed 0001-0014 verbatim; additive 0015-0017) |
| `docs/implementation` | 5 | 5 added | +728 / -0 | Phase reports, decision log, API contract, conventions |
| `prompts` | 9 | 9 added | +250 / -0 | Versioned agent prompt templates and refusal texts |
| `schemas` | 2 | 1 added, 1 modified | +52782 / -418 | Generated contract and OpenAPI snapshots |
| `tests` | 1 | 1 modified | +1 / -0 | Test package configuration |
| `tests/acceptance` | 3 | 3 added | +366 / -0 |  |
| `tests/contract` | 3 | 2 added, 1 modified | +315 / -7 |  |
| `tests/e2e_offline` | 2 | 2 added | +496 / -0 |  |
| `tests/fakes` | 11 | 11 added | +3991 / -0 |  |
| `tests/fixtures` | 24 | 24 added | +2150 / -0 |  |
| `tests/integration` | 12 | 12 added | +1800 / -0 |  |
| `tests/resilience` | 2 | 2 added | +207 / -0 |  |
| `tests/security` | 2 | 1 added, 1 modified | +380 / -1 |  |
| `tests/unit` | 3 | 2 added, 1 modified | +393 / -0 |  |
| `tests/unit/agents` | 14 | 14 added | +1790 / -0 |  |
| `tests/unit/api` | 5 | 5 added | +1099 / -0 |  |
| `tests/unit/app_services` | 2 | 2 added | +172 / -0 |  |
| `tests/unit/catalogue` | 9 | 9 added | +2737 / -0 |  |
| `tests/unit/contracts` | 16 | 12 added, 4 modified | +5883 / -8 |  |
| `tests/unit/finance` | 11 | 11 added | +2479 / -0 |  |
| `tests/unit/guardrails` | 5 | 5 added | +479 / -0 |  |
| `tests/unit/indexing` | 6 | 6 added | +1470 / -0 |  |
| `tests/unit/ingestion` | 10 | 10 added | +2461 / -0 |  |
| `tests/unit/observability` | 10 | 10 added | +3045 / -0 |  |
| `tests/unit/platform` | 13 | 12 added, 1 modified | +4207 / -18 |  |
| `tests/unit/registry` | 4 | 4 added | +996 / -0 |  |
| `tests/unit/retrieval` | 5 | 5 added | +1258 / -0 |  |
| `tests/unit/sec` | 5 | 5 added | +1136 / -0 |  |
| `tests/unit/xbrl` | 7 | 7 added | +940 / -0 |  |

## 2. Every file

### `(repository root)`

| File | Change | +/- |
|---|---|---|
| `.env.example` | modified | +90 / -15 |
| `README.md` | modified | +20 / -15 |
| `alembic.ini` | added | +29 / -0 |
| `pyproject.toml` | modified | +31 / -0 |
| `uv.lock` | modified | +1629 / -1 |

### `cii (top level)`

| File | Change | +/- |
|---|---|---|
| `cii/config.py` | modified | +275 / -1 |
| `cii/live_checks.py` | modified | +5 / -4 |
| `cii/preflight.py` | modified | +6 / -2 |

### `cii/agents`

| File | Change | +/- |
|---|---|---|
| `cii/agents/__init__.py` | added | +1 / -0 |
| `cii/agents/agent.py` | added | +318 / -0 |
| `cii/agents/answer.py` | added | +444 / -0 |
| `cii/agents/api.py` | added | +44 / -0 |
| `cii/agents/drafts.py` | added | +226 / -0 |
| `cii/agents/evidence.py` | added | +280 / -0 |
| `cii/agents/graph.py` | added | +396 / -0 |
| `cii/agents/json_extract.py` | added | +208 / -0 |
| `cii/agents/llm.py` | added | +130 / -0 |
| `cii/agents/models.py` | added | +207 / -0 |
| `cii/agents/nodes/__init__.py` | added | +23 / -0 |
| `cii/agents/nodes/common.py` | added | +113 / -0 |
| `cii/agents/nodes/critic.py` | added | +252 / -0 |
| `cii/agents/nodes/executor.py` | added | +391 / -0 |
| `cii/agents/nodes/finalize.py` | added | +31 / -0 |
| `cii/agents/nodes/ingress.py` | added | +116 / -0 |
| `cii/agents/nodes/planner.py` | added | +217 / -0 |
| `cii/agents/nodes/policy_gate.py` | added | +49 / -0 |
| `cii/agents/nodes/synthesizer.py` | added | +198 / -0 |
| `cii/agents/planning.py` | added | +415 / -0 |
| `cii/agents/prompts.py` | added | +195 / -0 |
| `cii/agents/query.py` | added | +154 / -0 |
| `cii/agents/repo.py` | added | +407 / -0 |
| `cii/agents/runtime.py` | added | +130 / -0 |
| `cii/agents/scope_classifier.py` | added | +121 / -0 |
| `cii/agents/state.py` | added | +37 / -0 |
| `cii/agents/tools/__init__.py` | added | +43 / -0 |
| `cii/agents/tools/base.py` | added | +164 / -0 |
| `cii/agents/tools/calculate_metric.py` | added | +26 / -0 |
| `cii/agents/tools/catalogue_lookup.py` | added | +37 / -0 |
| `cii/agents/tools/compare_metrics.py` | added | +30 / -0 |
| `cii/agents/tools/context.py` | added | +76 / -0 |
| `cii/agents/tools/filing_registry_lookup.py` | added | +54 / -0 |
| `cii/agents/tools/financial_fact_lookup.py` | added | +56 / -0 |
| `cii/agents/tools/hybrid_retrieve.py` | added | +105 / -0 |
| `cii/agents/tools/validate_citations.py` | added | +28 / -0 |

### `cii/api`

| File | Change | +/- |
|---|---|---|
| `cii/api/__init__.py` | added | +15 / -0 |
| `cii/api/app.py` | added | +593 / -0 |
| `cii/api/errors.py` | added | +245 / -0 |
| `cii/api/main.py` | added | +60 / -0 |
| `cii/api/openapi.py` | added | +46 / -0 |
| `cii/api/schemas.py` | added | +162 / -0 |
| `cii/api/security.py` | added | +334 / -0 |

### `cii/app_services`

| File | Change | +/- |
|---|---|---|
| `cii/app_services/__init__.py` | added | +6 / -0 |
| `cii/app_services/catalogue.py` | added | +325 / -0 |
| `cii/app_services/composition.py` | added | +752 / -0 |
| `cii/app_services/container.py` | added | +40 / -0 |
| `cii/app_services/jobs.py` | added | +133 / -0 |
| `cii/app_services/providers.py` | added | +134 / -0 |
| `cii/app_services/research.py` | added | +362 / -0 |
| `cii/app_services/sessions.py` | added | +329 / -0 |
| `cii/app_services/status.py` | added | +244 / -0 |

### `cii/catalogue`

| File | Change | +/- |
|---|---|---|
| `cii/catalogue/__init__.py` | added | +1 / -0 |
| `cii/catalogue/api.py` | added | +105 / -0 |
| `cii/catalogue/availability.py` | added | +1131 / -0 |
| `cii/catalogue/business_calendar.py` | added | +150 / -0 |
| `cii/catalogue/discovery.py` | added | +839 / -0 |
| `cii/catalogue/eligibility.py` | added | +732 / -0 |
| `cii/catalogue/models.py` | added | +299 / -0 |
| `cii/catalogue/normalize.py` | added | +94 / -0 |
| `cii/catalogue/pg_repo.py` | added | +843 / -0 |
| `cii/catalogue/query.py` | added | +465 / -0 |
| `cii/catalogue/readmodel.py` | added | +139 / -0 |
| `cii/catalogue/repo.py` | added | +320 / -0 |
| `cii/catalogue/rules.py` | added | +344 / -0 |

### `cii/cli`

| File | Change | +/- |
|---|---|---|
| `cii/cli/__init__.py` | added | +1 / -0 |
| `cii/cli/worker.py` | added | +80 / -0 |

### `cii/contracts`

| File | Change | +/- |
|---|---|---|
| `cii/contracts/__init__.py` | modified | +14 / -4 |
| `cii/contracts/agent.py` | added | +418 / -0 |
| `cii/contracts/app_views.py` | added | +314 / -0 |
| `cii/contracts/availability.py` | added | +303 / -0 |
| `cii/contracts/base.py` | modified | +12 / -1 |
| `cii/contracts/calc.py` | added | +297 / -0 |
| `cii/contracts/citations.py` | added | +202 / -0 |
| `cii/contracts/data_warning.py` | added | +25 / -0 |
| `cii/contracts/documents.py` | added | +235 / -0 |
| `cii/contracts/enums.py` | modified | +1203 / -12 |
| `cii/contracts/evaluation.py` | added | +117 / -0 |
| `cii/contracts/facts.py` | added | +221 / -0 |
| `cii/contracts/filing.py` | added | +594 / -0 |
| `cii/contracts/ids.py` | modified | +310 / -3 |
| `cii/contracts/indexing.py` | added | +125 / -0 |
| `cii/contracts/issuer.py` | added | +279 / -0 |
| `cii/contracts/jobs.py` | added | +313 / -0 |
| `cii/contracts/model_gateway.py` | modified | +8 / -3 |
| `cii/contracts/payload.py` | added | +207 / -0 |
| `cii/contracts/retrieval.py` | added | +158 / -0 |
| `cii/contracts/sec_links.py` | added | +49 / -0 |
| `cii/contracts/sec_payloads.py` | added | +417 / -0 |
| `cii/contracts/tools.py` | added | +238 / -0 |
| `cii/contracts/warning_texts.py` | added | +218 / -0 |

### `cii/finance`

| File | Change | +/- |
|---|---|---|
| `cii/finance/__init__.py` | added | +1 / -0 |
| `cii/finance/api.py` | added | +41 / -0 |
| `cii/finance/catalogue.py` | added | +389 / -0 |
| `cii/finance/engine.py` | added | +1183 / -0 |
| `cii/finance/models.py` | added | +42 / -0 |
| `cii/finance/periods.py` | added | +515 / -0 |
| `cii/finance/repo.py` | added | +231 / -0 |
| `cii/finance/rounding.py` | added | +88 / -0 |
| `cii/finance/rules.py` | added | +128 / -0 |
| `cii/finance/standard_metrics.py` | added | +95 / -0 |
| `cii/finance/supplementary_metrics.v1.yaml` | added | +97 / -0 |

### `cii/guardrails`

| File | Change | +/- |
|---|---|---|
| `cii/guardrails/__init__.py` | added | +1 / -0 |
| `cii/guardrails/api.py` | added | +87 / -0 |
| `cii/guardrails/evidence_sanitizer.py` | added | +77 / -0 |
| `cii/guardrails/input_guard.py` | added | +107 / -0 |
| `cii/guardrails/output_guard.py` | added | +120 / -0 |
| `cii/guardrails/patterns.py` | added | +363 / -0 |
| `cii/guardrails/scope_policy.py` | added | +175 / -0 |

### `cii/indexing`

| File | Change | +/- |
|---|---|---|
| `cii/indexing/__init__.py` | added | +1 / -0 |
| `cii/indexing/api.py` | added | +56 / -0 |
| `cii/indexing/fiscal_year.py` | added | +109 / -0 |
| `cii/indexing/models.py` | added | +119 / -0 |
| `cii/indexing/payload.py` | added | +134 / -0 |
| `cii/indexing/repo.py` | added | +605 / -0 |
| `cii/indexing/service.py` | added | +759 / -0 |

### `cii/ingestion`

| File | Change | +/- |
|---|---|---|
| `cii/ingestion/__init__.py` | added | +1 / -0 |
| `cii/ingestion/api.py` | added | +90 / -0 |
| `cii/ingestion/archive.py` | added | +410 / -0 |
| `cii/ingestion/chunking/__init__.py` | added | +42 / -0 |
| `cii/ingestion/chunking/chunk_set.py` | added | +180 / -0 |
| `cii/ingestion/chunking/config.py` | added | +108 / -0 |
| `cii/ingestion/chunking/splitting.py` | added | +113 / -0 |
| `cii/ingestion/chunking/strategies.py` | added | +421 / -0 |
| `cii/ingestion/dense_units.py` | added | +426 / -0 |
| `cii/ingestion/errors.py` | added | +48 / -0 |
| `cii/ingestion/html_normalizer.py` | added | +803 / -0 |
| `cii/ingestion/models.py` | added | +603 / -0 |
| `cii/ingestion/pipeline.py` | added | +1440 / -0 |
| `cii/ingestion/quality.py` | added | +160 / -0 |
| `cii/ingestion/reader.py` | added | +82 / -0 |
| `cii/ingestion/repo.py` | added | +719 / -0 |
| `cii/ingestion/sectioners/__init__.py` | added | +52 / -0 |
| `cii/ingestion/sectioners/common.py` | added | +351 / -0 |
| `cii/ingestion/sectioners/current.py` | added | +131 / -0 |
| `cii/ingestion/sectioners/exhibits.py` | added | +101 / -0 |
| `cii/ingestion/sectioners/periodic.py` | added | +296 / -0 |

### `cii/observability`

| File | Change | +/- |
|---|---|---|
| `cii/observability/__init__.py` | added | +106 / -0 |
| `cii/observability/api.py` | added | +254 / -0 |
| `cii/observability/local_adapter.py` | added | +146 / -0 |
| `cii/observability/logging.py` | added | +467 / -0 |
| `cii/observability/reasoning.py` | added | +73 / -0 |
| `cii/observability/redaction.py` | added | +1009 / -0 |
| `cii/observability/schema.py` | added | +246 / -0 |
| `cii/observability/tracer.py` | added | +857 / -0 |

### `cii/platform`

| File | Change | +/- |
|---|---|---|
| `cii/platform/clock.py` | added | +49 / -0 |
| `cii/platform/db.py` | modified | +49 / -7 |
| `cii/platform/jobs/__init__.py` | added | +6 / -0 |
| `cii/platform/jobs/events.py` | added | +181 / -0 |
| `cii/platform/jobs/queue.py` | added | +543 / -0 |
| `cii/platform/jobs/worker.py` | added | +176 / -0 |
| `cii/platform/migrations.py` | added | +168 / -0 |
| `cii/platform/models/embedding_batch.py` | added | +190 / -0 |
| `cii/platform/models/iit_embeddings.py` | modified | +38 / -12 |
| `cii/platform/models/queue.py` | added | +249 / -0 |
| `cii/platform/models/tokenizer.py` | added | +149 / -0 |
| `cii/platform/objectstore/__init__.py` | modified | +14 / -5 |
| `cii/platform/objectstore/codec.py` | added | +415 / -0 |
| `cii/platform/objectstore/local.py` | added | +365 / -0 |
| `cii/platform/objectstore/s3.py` | added | +827 / -0 |
| `cii/platform/objectstore/sigv4.py` | added | +286 / -0 |
| `cii/platform/ratelimit.py` | added | +162 / -0 |
| `cii/platform/vectorstore/qdrant_schema_v2.py` | added | +219 / -0 |
| `cii/platform/vectorstore/qdrant_search.py` | added | +886 / -0 |
| `cii/platform/vectorstore/search_port.py` | added | +209 / -0 |

### `cii/registry`

| File | Change | +/- |
|---|---|---|
| `cii/registry/__init__.py` | added | +1 / -0 |
| `cii/registry/api.py` | added | +172 / -0 |
| `cii/registry/archive.py` | added | +331 / -0 |
| `cii/registry/artifacts.py` | added | +591 / -0 |
| `cii/registry/filings.py` | added | +677 / -0 |
| `cii/registry/models.py` | added | +165 / -0 |
| `cii/registry/repo.py` | added | +370 / -0 |
| `cii/registry/repo_pg.py` | added | +683 / -0 |

### `cii/retrieval`

| File | Change | +/- |
|---|---|---|
| `cii/retrieval/__init__.py` | added | +1 / -0 |
| `cii/retrieval/api.py` | added | +38 / -0 |
| `cii/retrieval/citations.py` | added | +723 / -0 |
| `cii/retrieval/fusion.py` | added | +181 / -0 |
| `cii/retrieval/hybrid.py` | added | +575 / -0 |
| `cii/retrieval/models.py` | added | +46 / -0 |
| `cii/retrieval/ports.py` | added | +61 / -0 |
| `cii/retrieval/text.py` | added | +236 / -0 |

### `cii/sec`

| File | Change | +/- |
|---|---|---|
| `cii/sec/__init__.py` | added | +1 / -0 |
| `cii/sec/api.py` | added | +91 / -0 |
| `cii/sec/breaker.py` | added | +87 / -0 |
| `cii/sec/cache.py` | added | +249 / -0 |
| `cii/sec/client.py` | added | +833 / -0 |
| `cii/sec/errors.py` | added | +54 / -0 |
| `cii/sec/headers.py` | added | +282 / -0 |
| `cii/sec/log.py` | added | +127 / -0 |
| `cii/sec/urls.py` | added | +171 / -0 |

### `cii/xbrl`

| File | Change | +/- |
|---|---|---|
| `cii/xbrl/__init__.py` | added | +1 / -0 |
| `cii/xbrl/api.py` | added | +60 / -0 |
| `cii/xbrl/companyfacts.py` | added | +144 / -0 |
| `cii/xbrl/concept_groups.py` | added | +86 / -0 |
| `cii/xbrl/coverage.py` | added | +233 / -0 |
| `cii/xbrl/models.py` | added | +72 / -0 |
| `cii/xbrl/repo.py` | added | +367 / -0 |
| `cii/xbrl/selector.py` | added | +212 / -0 |
| `cii/xbrl/service.py` | added | +130 / -0 |

### `config`

| File | Change | +/- |
|---|---|---|
| `config/availability_rules.v1.1.yaml` | added | +245 / -0 |
| `config/chunking.v1.0.yaml` | added | +56 / -0 |
| `config/concept_groups.v1.0.yaml` | added | +118 / -0 |
| `config/corpus_selection.v1.0.yaml` | added | +77 / -0 |
| `config/edgar_business_calendar.v1.0.yaml` | added | +53 / -0 |
| `config/eligibility_rules.v1.1.proposed.yaml` | added | +99 / -0 |
| `config/integration_preflight.v1.1.yaml` | added | +86 / -0 |
| `config/metric_catalogue.v1.0.yaml` | added | +238 / -0 |
| `config/sec_access_policy.v1.1.yaml` | added | +120 / -0 |
| `config/trace_schema.v1.0.yaml` | added | +56 / -0 |
| `config/visitor_advisory.v1.yaml` | added | +67 / -0 |

### `db/migrations`

| File | Change | +/- |
|---|---|---|
| `db/migrations/env.py` | added | +74 / -0 |
| `db/migrations/sql/0001_schema_and_roles.sql` | added | +6 / -0 |
| `db/migrations/sql/0002_platform.sql` | added | +106 / -0 |
| `db/migrations/sql/0003_catalogue.sql` | added | +156 / -0 |
| `db/migrations/sql/0004_registry.sql` | added | +173 / -0 |
| `db/migrations/sql/0005_availability.sql` | added | +76 / -0 |
| `db/migrations/sql/0006_documents.sql` | added | +63 / -0 |
| `db/migrations/sql/0007_facts_and_finance.sql` | added | +72 / -0 |
| `db/migrations/sql/0008_corpus.sql` | added | +36 / -0 |
| `db/migrations/sql/0009_indexing.sql` | added | +40 / -0 |
| `db/migrations/sql/0010_sessions_and_agent.sql` | added | +100 / -0 |
| `db/migrations/sql/0011_evaluation.sql` | added | +145 / -0 |
| `db/migrations/sql/0012_views.sql` | added | +111 / -0 |
| `db/migrations/sql/0013_security.sql` | added | +69 / -0 |
| `db/migrations/sql/0014_evaluation_freeze_enforcement.down.sql` | added | +43 / -0 |
| `db/migrations/sql/0014_evaluation_freeze_enforcement.sql` | added | +448 / -0 |
| `db/migrations/sql/0015_backend_runtime_additions.down.sql` | added | +10 / -0 |
| `db/migrations/sql/0015_backend_runtime_additions.sql` | added | +76 / -0 |
| `db/migrations/sql/0016_reference_location_codes_us.sql` | added | +70 / -0 |
| `db/migrations/sql/0017_read_model_view_privileges.down.sql` | added | +11 / -0 |
| `db/migrations/sql/0017_read_model_view_privileges.sql` | added | +27 / -0 |
| `db/migrations/versions/0001_schema_and_roles.py` | added | +27 / -0 |
| `db/migrations/versions/0002_platform.py` | added | +27 / -0 |
| `db/migrations/versions/0003_catalogue.py` | added | +27 / -0 |
| `db/migrations/versions/0004_registry.py` | added | +27 / -0 |
| `db/migrations/versions/0005_availability.py` | added | +27 / -0 |
| `db/migrations/versions/0006_documents.py` | added | +27 / -0 |
| `db/migrations/versions/0007_facts_and_finance.py` | added | +27 / -0 |
| `db/migrations/versions/0008_corpus.py` | added | +27 / -0 |
| `db/migrations/versions/0009_indexing.py` | added | +27 / -0 |
| `db/migrations/versions/0010_sessions_and_agent.py` | added | +27 / -0 |
| `db/migrations/versions/0011_evaluation.py` | added | +27 / -0 |
| `db/migrations/versions/0012_views.py` | added | +27 / -0 |
| `db/migrations/versions/0013_security.py` | added | +27 / -0 |
| `db/migrations/versions/0014_evaluation_freeze_enforcement.py` | added | +25 / -0 |
| `db/migrations/versions/0015_backend_runtime_additions.py` | added | +24 / -0 |
| `db/migrations/versions/0016_reference_location_codes_us.py` | added | +26 / -0 |
| `db/migrations/versions/0017_read_model_view_privileges.py` | added | +24 / -0 |

### `docs/implementation`

| File | Change | +/- |
|---|---|---|
| `docs/implementation/API_CONTRACT_V1.md` | added | +128 / -0 |
| `docs/implementation/BACKEND_ENGINEERING_CONVENTIONS.md` | added | +130 / -0 |
| `docs/implementation/PHASE_BACKEND_DECISION_LOG.md` | added | +280 / -0 |
| `docs/implementation/PHASE_BACKEND_IMPLEMENTATION_REPORT.md` | added | +111 / -0 |
| `docs/implementation/PHASE_BACKEND_OPEN_ISSUES_AND_OWNER_DECISIONS.md` | added | +79 / -0 |

### `prompts`

| File | Change | +/- |
|---|---|---|
| `prompts/planner/planner.v1.md` | added | +43 / -0 |
| `prompts/planner/planner_repair.v1.md` | added | +21 / -0 |
| `prompts/policy/scope_classifier.v1.md` | added | +18 / -0 |
| `prompts/refusal/templates.v1.yaml` | added | +71 / -0 |
| `prompts/synthesis/P1.v1.md` | added | +14 / -0 |
| `prompts/synthesis/P2.v1.md` | added | +25 / -0 |
| `prompts/synthesis/P3.v1.md` | added | +19 / -0 |
| `prompts/synthesis/repair.v1.md` | added | +21 / -0 |
| `prompts/system/base.v1.md` | added | +18 / -0 |

### `schemas`

| File | Change | +/- |
|---|---|---|
| `schemas/contracts.json` | modified | +46338 / -418 |
| `schemas/openapi.v1.json` | added | +6444 / -0 |

### `tests`

| File | Change | +/- |
|---|---|---|
| `tests/helpers.py` | modified | +1 / -0 |

### `tests/acceptance`

| File | Change | +/- |
|---|---|---|
| `tests/acceptance/__init__.py` | added | +1 / -0 |
| `tests/acceptance/test_archive_cik_reference.py` | added | +220 / -0 |
| `tests/acceptance/test_business_calendar_reference.py` | added | +145 / -0 |

### `tests/contract`

| File | Change | +/- |
|---|---|---|
| `tests/contract/job_queue_conformance.py` | added | +261 / -0 |
| `tests/contract/test_job_queue_conformance.py` | added | +12 / -0 |
| `tests/contract/test_object_store_conformance.py` | modified | +42 / -7 |

### `tests/e2e_offline`

| File | Change | +/- |
|---|---|---|
| `tests/e2e_offline/__init__.py` | added | +1 / -0 |
| `tests/e2e_offline/test_offline_pipeline.py` | added | +495 / -0 |

### `tests/fakes`

| File | Change | +/- |
|---|---|---|
| `tests/fakes/agents.py` | added | +811 / -0 |
| `tests/fakes/app_services.py` | added | +271 / -0 |
| `tests/fakes/catalogue.py` | added | +578 / -0 |
| `tests/fakes/embeddings.py` | added | +76 / -0 |
| `tests/fakes/finance.py` | added | +422 / -0 |
| `tests/fakes/ingestion.py` | added | +586 / -0 |
| `tests/fakes/qdrant_search.py` | added | +491 / -0 |
| `tests/fakes/s3_http.py` | added | +327 / -0 |
| `tests/fakes/sec.py` | added | +245 / -0 |
| `tests/fakes/tokenizer.py` | added | +53 / -0 |
| `tests/fakes/xbrl.py` | added | +131 / -0 |

### `tests/fixtures`

| File | Change | +/- |
|---|---|---|
| `tests/fixtures/ingestion/README.md` | added | +27 / -0 |
| `tests/fixtures/ingestion/golden/synthetic_10k.json` | added | +312 / -0 |
| `tests/fixtures/ingestion/golden/synthetic_10q.json` | added | +207 / -0 |
| `tests/fixtures/ingestion/golden/synthetic_8k.json` | added | +109 / -0 |
| `tests/fixtures/ingestion/golden/synthetic_ex13.json` | added | +108 / -0 |
| `tests/fixtures/ingestion/golden/synthetic_ex99.json` | added | +60 / -0 |
| `tests/fixtures/ingestion/make_synthetic_fixtures.py` | added | +325 / -0 |
| `tests/fixtures/ingestion/synthetic_10k.htm` | added | +143 / -0 |
| `tests/fixtures/ingestion/synthetic_10q.htm` | added | +44 / -0 |
| `tests/fixtures/ingestion/synthetic_8k.htm` | added | +13 / -0 |
| `tests/fixtures/ingestion/synthetic_ex13.htm` | added | +27 / -0 |
| `tests/fixtures/ingestion/synthetic_ex99.htm` | added | +17 / -0 |
| `tests/fixtures/qdrant/synthetic_v2_collection_multivector_rest.json` | added | +133 / -0 |
| `tests/fixtures/qdrant/synthetic_v2_collection_plain_tagged_text_params.json` | added | +140 / -0 |
| `tests/fixtures/sec/0009990001-26-000010-index-headers.html` | added | +68 / -0 |
| `tests/fixtures/sec/0009990001-26-000030-index-headers.html` | added | +60 / -0 |
| `tests/fixtures/sec/0009990001-26-000050-index-headers.html` | added | +104 / -0 |
| `tests/fixtures/sec/0009990099-26-000040-index-headers.html` | added | +78 / -0 |
| `tests/fixtures/sec/CIK0009990001-submissions-001.json` | added | +16 / -0 |
| `tests/fixtures/sec/README.md` | added | +26 / -0 |
| `tests/fixtures/sec/companyfacts_CIK0009990001.json` | added | +38 / -0 |
| `tests/fixtures/sec/submissions_CIK0009990001.json` | added | +50 / -0 |
| `tests/fixtures/sec/submissions_CIK0009990002.json` | added | +32 / -0 |
| `tests/fixtures/sec/syn-20251231.htm` | added | +13 / -0 |

### `tests/integration`

| File | Change | +/- |
|---|---|---|
| `tests/integration/__init__.py` | added | +1 / -0 |
| `tests/integration/conftest.py` | added | +72 / -0 |
| `tests/integration/pg.py` | added | +151 / -0 |
| `tests/integration/test_agents_pg.py` | added | +109 / -0 |
| `tests/integration/test_catalogue_xbrl_pg.py` | added | +190 / -0 |
| `tests/integration/test_finance_pg.py` | added | +218 / -0 |
| `tests/integration/test_indexing_pg.py` | added | +197 / -0 |
| `tests/integration/test_ingestion_pg.py` | added | +255 / -0 |
| `tests/integration/test_job_queue_pg.py` | added | +75 / -0 |
| `tests/integration/test_migrations.py` | added | +211 / -0 |
| `tests/integration/test_sec_registry_pg.py` | added | +201 / -0 |
| `tests/integration/test_sessions_pg.py` | added | +120 / -0 |

### `tests/resilience`

| File | Change | +/- |
|---|---|---|
| `tests/resilience/__init__.py` | added | +0 / -0 |
| `tests/resilience/test_failure_modes.py` | added | +207 / -0 |

### `tests/security`

| File | Change | +/- |
|---|---|---|
| `tests/security/test_redaction.py` | added | +374 / -0 |
| `tests/security/test_secret_handling.py` | modified | +6 / -1 |

### `tests/unit`

| File | Change | +/- |
|---|---|---|
| `tests/unit/test_architecture.py` | added | +167 / -0 |
| `tests/unit/test_live_checks.py` | modified | +52 / -0 |
| `tests/unit/test_settings_backend.py` | added | +174 / -0 |

### `tests/unit/agents`

| File | Change | +/- |
|---|---|---|
| `tests/unit/agents/__init__.py` | added | +0 / -0 |
| `tests/unit/agents/repo_conformance.py` | added | +202 / -0 |
| `tests/unit/agents/test_drafts.py` | added | +65 / -0 |
| `tests/unit/agents/test_evidence_pack.py` | added | +57 / -0 |
| `tests/unit/agents/test_graph_table.py` | added | +169 / -0 |
| `tests/unit/agents/test_json_extract.py` | added | +256 / -0 |
| `tests/unit/agents/test_llm.py` | added | +79 / -0 |
| `tests/unit/agents/test_planning.py` | added | +109 / -0 |
| `tests/unit/agents/test_prompts.py` | added | +80 / -0 |
| `tests/unit/agents/test_query.py` | added | +74 / -0 |
| `tests/unit/agents/test_repo.py` | added | +18 / -0 |
| `tests/unit/agents/test_research_agent.py` | added | +506 / -0 |
| `tests/unit/agents/test_scope_classifier.py` | added | +48 / -0 |
| `tests/unit/agents/test_tools.py` | added | +127 / -0 |

### `tests/unit/api`

| File | Change | +/- |
|---|---|---|
| `tests/unit/api/__init__.py` | added | +0 / -0 |
| `tests/unit/api/test_errors.py` | added | +137 / -0 |
| `tests/unit/api/test_http_api.py` | added | +593 / -0 |
| `tests/unit/api/test_openapi_contract.py` | added | +109 / -0 |
| `tests/unit/api/test_security_middleware.py` | added | +260 / -0 |

### `tests/unit/app_services`

| File | Change | +/- |
|---|---|---|
| `tests/unit/app_services/__init__.py` | added | +0 / -0 |
| `tests/unit/app_services/test_composition.py` | added | +172 / -0 |

### `tests/unit/catalogue`

| File | Change | +/- |
|---|---|---|
| `tests/unit/catalogue/__init__.py` | added | +0 / -0 |
| `tests/unit/catalogue/repo_conformance.py` | added | +340 / -0 |
| `tests/unit/catalogue/support.py` | added | +239 / -0 |
| `tests/unit/catalogue/test_availability.py` | added | +636 / -0 |
| `tests/unit/catalogue/test_discovery.py` | added | +427 / -0 |
| `tests/unit/catalogue/test_eligibility.py` | added | +497 / -0 |
| `tests/unit/catalogue/test_query.py` | added | +480 / -0 |
| `tests/unit/catalogue/test_repo_inmemory.py` | added | +15 / -0 |
| `tests/unit/catalogue/test_rules_and_normalize.py` | added | +103 / -0 |

### `tests/unit/contracts`

| File | Change | +/- |
|---|---|---|
| `tests/unit/contracts/builders.py` | added | +255 / -0 |
| `tests/unit/contracts/spec_readers.py` | added | +187 / -0 |
| `tests/unit/contracts/test_agent_tools.py` | added | +588 / -0 |
| `tests/unit/contracts/test_app_views_and_texts.py` | added | +431 / -0 |
| `tests/unit/contracts/test_deterministic_ids.py` | added | +336 / -0 |
| `tests/unit/contracts/test_documents_retrieval_citations.py` | added | +508 / -0 |
| `tests/unit/contracts/test_enums.py` | modified | +396 / -6 |
| `tests/unit/contracts/test_facts_calc.py` | added | +450 / -0 |
| `tests/unit/contracts/test_filing.py` | added | +662 / -0 |
| `tests/unit/contracts/test_identifiers.py` | modified | +3 / -2 |
| `tests/unit/contracts/test_issuer_availability.py` | added | +542 / -0 |
| `tests/unit/contracts/test_jobs_payload_indexing_evaluation.py` | added | +631 / -0 |
| `tests/unit/contracts/test_model_gateway_and_storage.py` | modified | +8 / -0 |
| `tests/unit/contracts/test_schema_snapshot.py` | modified | +65 / -0 |
| `tests/unit/contracts/test_sec_payloads.py` | added | +626 / -0 |
| `tests/unit/contracts/test_spec_traceability.py` | added | +195 / -0 |

### `tests/unit/finance`

| File | Change | +/- |
|---|---|---|
| `tests/unit/finance/__init__.py` | added | +0 / -0 |
| `tests/unit/finance/repo_conformance.py` | added | +146 / -0 |
| `tests/unit/finance/test_catalogue.py` | added | +272 / -0 |
| `tests/unit/finance/test_compare.py` | added | +226 / -0 |
| `tests/unit/finance/test_engine_metrics.py` | added | +208 / -0 |
| `tests/unit/finance/test_engine_semantics.py` | added | +768 / -0 |
| `tests/unit/finance/test_periods.py` | added | +279 / -0 |
| `tests/unit/finance/test_repo.py` | added | +39 / -0 |
| `tests/unit/finance/test_rules_and_rounding.py` | added | +114 / -0 |
| `tests/unit/finance/test_standard_metrics.py` | added | +78 / -0 |
| `tests/unit/finance/world.py` | added | +349 / -0 |

### `tests/unit/guardrails`

| File | Change | +/- |
|---|---|---|
| `tests/unit/guardrails/__init__.py` | added | +0 / -0 |
| `tests/unit/guardrails/test_evidence_sanitizer.py` | added | +86 / -0 |
| `tests/unit/guardrails/test_input_guard.py` | added | +98 / -0 |
| `tests/unit/guardrails/test_output_guard.py` | added | +127 / -0 |
| `tests/unit/guardrails/test_scope_policy.py` | added | +168 / -0 |

### `tests/unit/indexing`

| File | Change | +/- |
|---|---|---|
| `tests/unit/indexing/__init__.py` | added | +0 / -0 |
| `tests/unit/indexing/builders.py` | added | +431 / -0 |
| `tests/unit/indexing/repo_conformance.py` | added | +286 / -0 |
| `tests/unit/indexing/test_payload.py` | added | +169 / -0 |
| `tests/unit/indexing/test_repo.py` | added | +33 / -0 |
| `tests/unit/indexing/test_service.py` | added | +551 / -0 |

### `tests/unit/ingestion`

| File | Change | +/- |
|---|---|---|
| `tests/unit/ingestion/__init__.py` | added | +0 / -0 |
| `tests/unit/ingestion/helpers.py` | added | +272 / -0 |
| `tests/unit/ingestion/repo_conformance.py` | added | +348 / -0 |
| `tests/unit/ingestion/test_chunking.py` | added | +253 / -0 |
| `tests/unit/ingestion/test_dense_units.py` | added | +316 / -0 |
| `tests/unit/ingestion/test_goldens.py` | added | +136 / -0 |
| `tests/unit/ingestion/test_html_normalizer.py` | added | +245 / -0 |
| `tests/unit/ingestion/test_pipeline.py` | added | +570 / -0 |
| `tests/unit/ingestion/test_repo_conformance.py` | added | +17 / -0 |
| `tests/unit/ingestion/test_sectioners.py` | added | +304 / -0 |

### `tests/unit/observability`

| File | Change | +/- |
|---|---|---|
| `tests/unit/observability/__init__.py` | added | +0 / -0 |
| `tests/unit/observability/logstate.py` | added | +46 / -0 |
| `tests/unit/observability/samples.py` | added | +78 / -0 |
| `tests/unit/observability/test_layering.py` | added | +84 / -0 |
| `tests/unit/observability/test_logging.py` | added | +670 / -0 |
| `tests/unit/observability/test_reasoning.py` | added | +66 / -0 |
| `tests/unit/observability/test_redaction_patterns.py` | added | +448 / -0 |
| `tests/unit/observability/test_redaction_structures.py` | added | +575 / -0 |
| `tests/unit/observability/test_trace_schema.py` | added | +172 / -0 |
| `tests/unit/observability/test_tracer.py` | added | +906 / -0 |

### `tests/unit/platform`

| File | Change | +/- |
|---|---|---|
| `tests/unit/platform/test_chat_queue.py` | added | +319 / -0 |
| `tests/unit/platform/test_embedding_batch.py` | added | +170 / -0 |
| `tests/unit/platform/test_iit_embeddings.py` | modified | +150 / -18 |
| `tests/unit/platform/test_migrations.py` | added | +154 / -0 |
| `tests/unit/platform/test_objectstore_codec.py` | added | +370 / -0 |
| `tests/unit/platform/test_objectstore_local.py` | added | +440 / -0 |
| `tests/unit/platform/test_objectstore_s3.py` | added | +1173 / -0 |
| `tests/unit/platform/test_objectstore_sigv4.py` | added | +361 / -0 |
| `tests/unit/platform/test_qdrant_schema_v2.py` | added | +152 / -0 |
| `tests/unit/platform/test_qdrant_search.py` | added | +485 / -0 |
| `tests/unit/platform/test_ratelimit_clock.py` | added | +167 / -0 |
| `tests/unit/platform/test_tokenizer.py` | added | +104 / -0 |
| `tests/unit/platform/test_worker.py` | added | +162 / -0 |

### `tests/unit/registry`

| File | Change | +/- |
|---|---|---|
| `tests/unit/registry/__init__.py` | added | +0 / -0 |
| `tests/unit/registry/conformance.py` | added | +847 / -0 |
| `tests/unit/registry/test_archive_selection.py` | added | +109 / -0 |
| `tests/unit/registry/test_registry_conformance.py` | added | +40 / -0 |

### `tests/unit/retrieval`

| File | Change | +/- |
|---|---|---|
| `tests/unit/retrieval/__init__.py` | added | +0 / -0 |
| `tests/unit/retrieval/support.py` | added | +252 / -0 |
| `tests/unit/retrieval/test_citations.py` | added | +468 / -0 |
| `tests/unit/retrieval/test_fusion.py` | added | +148 / -0 |
| `tests/unit/retrieval/test_hybrid.py` | added | +390 / -0 |

### `tests/unit/sec`

| File | Change | +/- |
|---|---|---|
| `tests/unit/sec/__init__.py` | added | +0 / -0 |
| `tests/unit/sec/test_breaker_cache_policy.py` | added | +117 / -0 |
| `tests/unit/sec/test_client.py` | added | +704 / -0 |
| `tests/unit/sec/test_headers.py` | added | +121 / -0 |
| `tests/unit/sec/test_urls.py` | added | +194 / -0 |

### `tests/unit/xbrl`

| File | Change | +/- |
|---|---|---|
| `tests/unit/xbrl/__init__.py` | added | +0 / -0 |
| `tests/unit/xbrl/fact_repo_conformance.py` | added | +173 / -0 |
| `tests/unit/xbrl/test_companyfacts_projection.py` | added | +300 / -0 |
| `tests/unit/xbrl/test_concept_groups.py` | added | +60 / -0 |
| `tests/unit/xbrl/test_coverage.py` | added | +141 / -0 |
| `tests/unit/xbrl/test_fact_repo_inmemory.py` | added | +24 / -0 |
| `tests/unit/xbrl/test_selector.py` | added | +242 / -0 |

