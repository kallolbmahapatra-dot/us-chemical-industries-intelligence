# M — Repository Structure

**Status:** PROPOSED. Refines the baseline `REPOSITORY_STRUCTURE.md` (not modified) so that each of the twelve required responsibilities is a separate package (V-31).

## 1. Layout

```text
chemical-industries-intelligence/
├── app/                                   # Streamlit UI only — calls cii.app_services, nothing else
│   ├── main.py                            # navigation, access gate, session bootstrap
│   ├── pages/
│   │   ├── 1_catalogue.py                 # search, filters, multi-select
│   │   ├── 2_issuer.py                    # availability, identity, decision details
│   │   ├── 3_research.py                  # chat with citations
│   │   ├── 4_financials.py                # metrics, comparison, traces
│   │   ├── 5_sources.py                   # filing registry / lineage browser
│   │   └── 9_admin.py                     # jobs, reviews, preflight, usage (passcode)
│   └── components/                        # badges, citation cards, warning banners, tables
├── cii/
│   ├── contracts/                         # SHARED KERNEL: ids.py, enums.py, errors.py, issuer.py, filing.py,
│   │                                      #   artifact.py, availability.py, facts.py, calc.py, documents.py,
│   │                                      #   retrieval.py, citations.py, agent.py, tools.py, jobs.py, payload.py,
│   │                                      #   sec_payloads.py (SecJson, SecDownload, SecParsed, SubmissionsDoc,
│   │                                      #   CompanyFactsDoc, FilingDocumentList — typed SEC responses)
│   ├── platform/
│   │   ├── config.py                      # pydantic-settings; validates prod invariants (no DEBUG prompt logging, TLS on)
│   │   ├── db.py                          # SQLAlchemy engine/session, advisory locks
│   │   ├── objectstore/                   # base.py (port), s3.py, local.py
│   │   ├── models/                        # gateway.py (ChatModel, EmbeddingModel), openai_compat.py, quota.py, sanitize.py
│   │   ├── vectorstore/                   # qdrant.py adapter (VectorStore port)
│   │   ├── jobs/                          # queue.py, worker.py (generic loop), scheduler.py, heartbeat.py
│   │   ├── business_calendar.py           # EDGAR business days from config/edgar_business_calendar.v1.0.yaml (pure)
│   │   └── clock.py
│   ├── catalogue/                         # 1  api.py, discovery.py, identity.py, observations.py, eligibility.py,
│   │                                      #    reviews.py, availability.py, expected_coverage.py, late_notices.py
│   │                                      #    (Part II parser + review CSV), query.py, repo.py
│   ├── sec/                               # 2  api.py, client.py, ratelimit.py, breaker.py, cache.py, urls.py,
│   │                                      #    models.py (Submissions, CompanyFacts, FilingDocumentList), zipsafe.py
│   ├── ingestion/                         # 3  api.py, pipeline.py, archive_resolution.py (G §2.1), select_documents.py, html_normalizer.py,
│   │                                      #    sectioners/ (tenk.py, tenq.py, eightk.py, exhibits.py), chunking/
│   │                                      #    (fixed_window.py, section_recursive.py, paragraph_table.py), quality.py
│   ├── registry/                          # 4  api.py, filings.py, artifacts.py, storage_keys.py, lineage.py, corpus.py
│   ├── xbrl/                              # 5  api.py, companyfacts.py, projection.py, concept_groups.py, selector.py,
│   │                                      #    instance_parser.py (deferred phase)
│   ├── finance/                           # 6  api.py, catalogue.py, expressions.py, engine.py, periods.py, trace.py
│   ├── retrieval/                         # 7  api.py, hybrid.py, fusion.py, filters.py, sufficiency.py, packing.py,
│   │                                      #    citations.py (builder + validator), langchain_adapter.py
│   ├── indexing/                          # 8  api.py, collections.py, lexical.py (fulltext/sparse BM25), embedder.py,
│   │                                      #    build.py, verify.py, manifests.py, sizing.py
│   ├── agents/                            # 9  api.py, state.py, graph.py, nodes/ (ingress, policy_gate, planner,
│   │                                      #    executor, synthesizer, critic, finalize), tools/ (one module per tool),
│   │                                      #    planner_templates.py, json_extract.py, prompts.py (loader)
│   ├── guardrails/                        # 10 api.py, input_guard.py, scope_policy.py, patterns.py,
│   │                                      #    evidence_sanitizer.py, output_guard.py
│   ├── evaluation/                        # 11 api.py, dataset.py, errata.py, bindings.py, golds.py, freeze.py, runners/
│   │                                      #    (retrieval.py, baseline.py, agent.py), metrics.py, stats.py, reports.py
│   ├── observability/                     # 12 tracer.py (facade), langfuse_adapter.py, local_adapter.py,
│   │                                      #    redaction.py, logging.py
│   ├── app_services/                      # facades used by app/ and cli: catalogue.py, research.py, finance.py,
│   │                                      #    admin.py, evaluation.py, sessions.py,
│   │                                      #    jobs/ (one handler per JobType, composing domain modules),
│   │                                      #    preflight/ (checks per target, report writer, capability flags)
│   └── cli.py                             # Typer: preflight, db, catalogue, availability, corpus, facts, index,
│                                          #        eval, worker, jobs, storage, contracts
├── config/                                # baseline files (unchanged) + versioned runtime configs copied from
│                                          #   architecture-design/specs at implementation time
├── db/migrations/                         # Alembic: 0001 … 0013 (E §6)
├── schemas/                               # generated JSON Schemas of cii.contracts (committed, CI-checked)
├── prompts/                               # MASTER prompt (baseline) + system/, policy/, planner/, synthesis/, refusal/
├── data/manifests/                        # committed metadata only: catalogue/nominations.csv, catalogue/reviews/,
│                                          #   corpus/*.json, eval/bindings_*.json
├── evaluation/runs/                       # run outputs (git-ignored except summaries)
├── reports/                               # BASELINE_PROTOCOL.md (baseline) + preflight/, catalogue/, corpus/,
│                                          #   retrieval_experiments_*, prompt_baseline_*, agent_eval_*, final report
├── tests/
│   ├── unit/<module>/                     # pure logic
│   ├── contract/                          # schema snapshots, port conformance suites
│   ├── golden/                            # sectioner, normalizer, chunkers, expected-coverage tables, metrics
│   ├── integration/                       # postgres + local qdrant + fakes
│   ├── e2e/                               # Streamlit AppTest smoke flows
│   ├── security/                          # SEC-T-01 … SEC-T-14
│   ├── resilience/                        # agent failure-mode tests (N §5)
│   ├── fakes/                             # FakeSecServer, FakeChatModel, FakeEmbeddingModel, InMemoryObjectStore
│   └── fixtures/                          # recorded SEC responses and a small set of real filings (public data)
├── docs/                                  # baseline documentation (unchanged)
├── architecture-design/                   # this package
├── Dockerfile
├── docker-compose.yml                     # migrate, app, worker
├── docker-compose.dev.yml                 # + postgres, optional qdrant
├── pyproject.toml                         # dependencies, ruff, mypy, pytest, import-linter config
├── uv.lock                                # or requirements lock with hashes (D-30)
├── .env.example                           # variable names only
├── .gitignore                             # .env*, *.pem, data/raw, evaluation/runs/*, staging
├── .pre-commit-config.yaml                # ruff, mypy, gitleaks
└── README.md
```

## 2. What is and is not committed

| Committed | Never committed |
|---|---|
| code, migrations, configs, prompts, JSON Schemas, manifests (metadata only), review CSVs, bindings, golds export, reports, small public fixtures | `.env*`, keys, CA bundles, raw downloads beyond fixtures, staging files, Qdrant snapshots, evaluation raw traces, database dumps |

## 3. Module boundaries (enforced by `import-linter`)

```ini
[importlinter:contract:layers]
name = CII layering
type = layers
layers =
    app
    cii.cli
    cii.app_services
    cii.evaluation
    cii.agents
    cii.retrieval | cii.finance | cii.catalogue
    cii.indexing | cii.xbrl | cii.guardrails
    cii.ingestion
    cii.registry | cii.sec
    cii.observability
    cii.platform
    cii.contracts

[importlinter:contract:contracts-pure]
name = contracts import nothing from cii
type = forbidden
source_modules = cii.contracts
forbidden_modules = cii.platform, cii.catalogue, cii.sec, cii.ingestion, cii.registry, cii.xbrl, cii.finance,
                    cii.retrieval, cii.indexing, cii.agents, cii.guardrails, cii.evaluation, cii.observability,
                    cii.app_services

[importlinter:contract:no-direct-sec-from-ui-or-agents]
name = UI, agents, retrieval and the research facade never import the SEC client directly
type = forbidden
source_modules = app, cii.agents, cii.retrieval, cii.app_services.research
forbidden_modules = cii.sec
allow_indirect_imports = true
```

Notes on enforcement:

* **SEC egress** is guaranteed at runtime, not by imports: the SEC client refuses every request unless its process holds the egress advisory lock, which only the worker acquires (ADR-0014). The import contract above only prevents direct use from UI/agent code; indirect imports are allowed because composition roots legitimately import modules that contain the SEC client.
* **Public-API-only rule** (a module imports another module only via `cii.<module>.api` or `cii.contracts`) is checked by a small CI script (`tools/check_public_api.py`, regex over `from cii.<module>.` imports), because import-linter has no direct contract type for it.
* SEC payload types live in `cii.contracts.sec_payloads`, so `registry`, `xbrl` and `catalogue` signatures never require importing `cii.sec`.
* Preflight orchestration and job handlers live in `cii.app_services` (top layer) because they compose SEC, storage, models, Qdrant and tracing.

The layer list is read top to bottom: a module may import only modules in lower layers; modules separated by `|` are independent of each other. Every dependency drawn in C §C.3 points downward in this order (e.g. `catalogue → ingestion` for the download test, `retrieval → indexing` read model, `indexing → ingestion` for chunk texts, `finance → xbrl`), so no exceptions are needed.

## 4. Configuration files (from `architecture-design/specs/`)

| Spec file | Runtime file | Loaded by |
|---|---|---|
| `sec_access_policy.v1.0.yaml` | `config/sec_access_policy.v1.0.yaml` | `cii.sec` |
| `eligibility_rules.v1.1.proposed.yaml` | `config/eligibility_rules.v1.1.yaml` (after D-02…D-08 approval) | `cii.catalogue` |
| `availability_rules.v1.0.yaml` | `config/availability_rules.v1.0.yaml` | `cii.catalogue.availability` |
| `edgar_business_calendar.v1.0.yaml` | `config/edgar_business_calendar.v1.0.yaml` | `cii.platform.business_calendar` |
| `concept_groups.v1.0.yaml` | `config/concept_groups.v1.0.yaml` | `cii.xbrl` |
| `metric_catalogue.v1.0.yaml` | `config/metric_catalogue.v1.0.yaml` | `cii.finance` |
| `chunking_experiments.v1.0.yaml` | `config/chunking.v1.0.yaml` | `cii.ingestion`, `cii.indexing` |
| `corpus_selection.v1.0.yaml` | `config/corpus_selection.v1.0.yaml` | `cii.registry.corpus` |
| `evaluation_errata.v1.0.1.json` | `config/evaluation_errata.v1.0.1.json` | `cii.evaluation` |
| `integration_preflight.v1.0.yaml` | `config/integration_preflight.v1.0.yaml` | `cii.app_services.preflight` |
| `trace_schema.v1.0.yaml` | `config/trace_schema.v1.0.yaml` | `cii.observability` |

The baseline `config/INDUSTRY_ELIGIBILITY_RULES.json` and `config/SOURCE_REGISTER.json` stay untouched as the historical baseline; the runtime loads only the versioned files above.
