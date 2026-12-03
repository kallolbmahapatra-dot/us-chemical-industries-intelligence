# Chemical Industries Intelligence (CII) — US Scope

CII is a research and financial-analysis assistant for publicly reporting US chemical-industry issuers discoverable through SEC EDGAR. It does not provide buy/sell/hold recommendations, share-price targets, portfolio construction or personalized investment advice.

## Current status (2026-12-03)

- **Deployed:** https://cii-web.onrender.com — commit `a9a47c5` (Render deploy `dep-dc8brrec6qcc739hmga0`, live 2026-12-03 00:56 UTC), on the
  same free services as before (Render Free, Supabase Free at migration 0018, Qdrant serving index `c2_v1_e2`, IIT
  Qwen3-8B and BGE embeddings). No paid resource; no production data, schema or index change.
- **Remediation, UI rework and release (PRs #61–#63):**
  - one availability notice per answer, naming each overdue issuer with its own check time;
  - each calculated figure stated once;
  - "debt" planned and answered (reported as not available where the filings lack it);
  - a scheduled availability refresh now asks SEC before it records a check;
  - answers laid out as summary → one notice → key-metrics table (units, Reported/Calculated, true minus sign; cards
    on a phone) → missing evidence and caveats → sources by company and filing → calculation details once each.
  - Verified live with the production model on desktop and phone; the Dow and LyondellBasell figures equal the SEC
    truth table.
- **Data:** last availability check 2026-11-30 00:22 UTC. Every answer says the 48-hour check is overdue. Running a
  production refresh needs owner authorization
  ([refresh investigation](docs/verification/remediation_20261203/03_AVAILABILITY_REFRESH.md)).
- **Open owner decisions:** the production refresh and a zero-cost schedule for it; non-GAAP EBIT margin (not in the
  approved catalogue); the 2026-12-02 decision papers (below).
- **Report:** [remediation, UI rework and release package](docs/verification/remediation_20261203/README.md).

## Status of 2026-12-02 (history; superseded by the status above)

- **Deployed:** https://cii-web.onrender.com — commit `05524f6` (Render deploy `dep-dc89f5om7kps73dhovmg`, live
  2026-12-02 22:12 UTC), on the same services as on 2026-11-30 (below): Render Free, Supabase Free at migration 0018,
  Qdrant serving index `c2_v1_e2`, IIT Qwen3-8B and BGE embeddings. No paid resource; no production data, schema or
  index change.
- **Functional remediation (PRs #52–#59):** no loop abstention on a repeated draft; no prompt-talk or repair text in
  answers; claims a cited passage does not make are removed or visibly qualified; each figure stated once; companies
  outside CII's scope (Apple, Tesla, Eastman Kodak) named and declined without a model call; verbatim filing quotes
  for "show me the evidence"; an overdue availability check described as such, not as stale data; partial debt
  totals said to be understated; follow-ups that compare "their" figures keep both companies.
- **Financial accuracy:** an independent SEC truth table (17 representative issuers × 26 metrics, built without the
  application's code) equals the engine on all 442 rows; every calculation behind the live answers was checked
  against SEC data.
- **Accepted live with the production model:** four runs through the deployed UI (40, 24, 40 and 11 turns) — the five
  acceptance scenarios, outside-company, negative-denominator, debt, multi-company, fiscal-year, evidence, industry
  and guardrail cases and a ten-turn conversation — each answer checked against its production run record; no
  failed or timed-out turn.
- **Open owner decisions:** D-19 total debt with finance-lease-inclusive tags, net income attribution, a cash metric,
  pre-tax substitutes —
  [decision papers](docs/verification/remediation_20261202/decisions/).
- **Data:** last refreshed 2026-11-30 (latest filing date 2026-11-27); answers state that the 48-hour availability
  check is overdue.
- **Report:** [functional remediation package](docs/verification/remediation_20261202/README.md).

## Status of 2026-11-30 (history; superseded by the statuses above)

- **Deployed:** https://cii-web.onrender.com — Render Free (`cii-web`, one instance, manual deploys of
  `claude/zen-pascal-ay5u12`), Supabase Free (`cii-production`, migration 0018), Qdrant Cloud free tier
  (serving index `c2_v1_e2`; the earlier collection `cii_prod_c2_v1_e1` is retained untouched), IIT Qwen3-8B chat
  and IIT BGE embeddings. No paid resource.
- **Data:** SEC census of 1,355 discovered issuers; **107 eligible and research-ready issuers (101 companies)**,
  each with its latest 10-K parsed and indexed (17,323 canonical chunks), plus XBRL Company Facts.
- **Accepted live:** the 15-question regression and 9 further questions, driven through the deployed UI and checked
  against production run records and the SEC (every cited excerpt found in the sec.gov document, every calculation
  input equal to SEC Company Facts), plus UI journeys at 1440, 820 and 390 px. Defects found live were fixed and
  redeployed before acceptance.
- **Reports:** [final capstone report](docs/verification/capstone_20261130/FINAL_CAPSTONE_REPORT.md) ·
  [live acceptance](docs/verification/capstone_20261130/LIVE_ACCEPTANCE_REPORT.md) ·
  [owner authorization ADR-0019](docs/decisions/ADR-0019-owner-authorization-capstone-launch-20261130.md) ·
  [D06 decision](docs/decisions/D06_BENCHMARK_DECISION_20261130.md).

The phase sections below ("Implementation status") record the state of 2026-11-25 and are kept as history; where
they say "not deployed" or "local only", the current status at the top supersedes them.

## Current authority and decisions

- [Owner authorization for the capstone launch — ADR-0019](docs/decisions/ADR-0019-owner-authorization-capstone-launch-20261130.md)
- [Owner-directed remediation decisions — ADR-0017](docs/decisions/ADR-0017-owner-directed-remediation-decisions.md)
- [Consolidated contradiction and dependency register](docs/remediation/CONTRADICTION_AND_DEPENDENCY_REGISTER_20261125.md)
- [AMB-08 current Qdrant decision register](docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md)
- [Qdrant v2.0.0 collection proposal](docs/infrastructure/qdrant-collection-spec.v2.0.0.md) — proposed; not normative until separately approved
- [Qdrant v1.0.1 historical archive](docs/archive/qdrant-dev-collection-spec.v1.0.1.md)
- [CII project specification](docs/PROJECT_SPECIFICATION.md)
- [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md)
- [Target architecture](docs/architecture/TARGET_ARCHITECTURE.md)

## Implementation status

**Backend (Phase 2), branch `feat/backend-full-application-20261125`, draft PR against `remediation/consolidated-audit-20261125`: implemented and tested offline, not deployed.**
- SEC connector (egress gate, 5/s shared limiter with a 9/s ceiling, circuit breaker, cache, bounded retries), filing and artifact registry (content-addressed, immutable), issuer discovery, eligibility, availability and the catalogue read model;
- resumable filing ingestion (normalizer, form sectioners, chunking v1.0) and the D06 dense-unit planner, which refuses to run without the owner-approved token budget and pinned tokenizer;
- XBRL company facts and a deterministic `Decimal` financial engine with full provenance traces;
- Qdrant search/index adapter that enforces the AMB-08 payload and scope rules and refuses writes without a per-collection authorization; hybrid dense + BM25 retrieval with roll-up before RRF and abstention;
- guardrails and a bounded LangGraph planner/executor/critic research agent with validated citations;
- PostgreSQL migrations (sealed 0001–0014 verbatim plus additive 0015–0017), Supabase Storage S3 adapter, separate IIT chat and embedding adapters with the single-request queue;
- anonymous public HTTP API v1 with visitor advisory acceptance, sessions, rate and size limits ([API contract](docs/implementation/API_CONTRACT_V1.md)), a job worker, and the composition root.

Reports: [implementation](docs/implementation/PHASE_BACKEND_IMPLEMENTATION_REPORT.md) · [test evidence](docs/implementation/PHASE_BACKEND_TEST_EVIDENCE.md) · [file changes](docs/implementation/PHASE_BACKEND_FILE_CHANGE_REGISTER.md) · [open issues and owner decisions](docs/implementation/PHASE_BACKEND_OPEN_ISSUES_AND_OWNER_DECISIONS.md) · [decision log](docs/implementation/PHASE_BACKEND_DECISION_LOG.md).

**UI (Phase 1), branch `feat/ui-full-application-20261125`:** the **Streamlit research workspace** (`app/`) talks to the backend only through the canonical HTTP API contract ([`docs/api/cii-api-v1.yaml`](docs/api/cii-api-v1.yaml), accepted by [ADR-0018](docs/decisions/ADR-0018-ui-backend-http-boundary.md)) with a typed client, a complete synthetic mock backend and a reference HTTP server. See [Streamlit research workspace](#streamlit-research-workspace) and `docs/implementation/PHASE_UI_IMPLEMENTATION_REPORT.md`.

**Integration (Phase 3), branch `integration/full-application-20261125`, draft PR [#23](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/23):** the UI and the backend run as one application. The backend serves the canonical public API v1 under `/api/v1` (router `cii/api/public_v1` over the app services); both sides share the wire models in `api_contract/`. Verified offline and in Chromium; see [Full application integration](#full-application-integration).

**Hosting (Phase 4), branch `deployment/production-hosting-20261125`, draft PR [#24](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/24):** a **production container image** (`docker/Dockerfile.production`; non-root, locked dependencies, no tests or secrets), a **start-up guard** that refuses an unsafe production configuration, a **supervised web container** (Streamlit UI on the public port, API on loopback only), a worker role with a liveness heartbeat, **per-visitor address forwarding** for rate limits, **security headers on the UI**, a **non-destructive deployment validator** (`python -m cii.deploy.validate`), a local production-image validation stack (`compose.production.yaml`), a Render Blueprint (`deploy/render.yaml`), and the deployment documents in [`docs/deployment/`](docs/deployment/DEPLOYMENT_GUIDE.md) (architecture, platform selection, guide, environment variables, security checklist, rollback, backup, retention, validation). **Prepared and verified in local containers only: nothing is deployed, no account, resource, domain or cost has been created, and no live provider was contacted.** Platform prices could not be verified from the build environment, so the recommendation (Render, about US$7 per month, unverified) is the owner's decision. Public launch is blocked by owner decisions listed in [the open-issues register](docs/implementation/PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md), notably that data retention is not enforced. Reports: [implementation](docs/implementation/PHASE_HOSTING_IMPLEMENTATION_REPORT.md) · [test evidence](docs/implementation/PHASE_HOSTING_TEST_EVIDENCE.md) · [file changes](docs/implementation/PHASE_HOSTING_FILE_CHANGE_REGISTER.md).

Not claimed: no live SEC request, IIT chat or embedding call, Qdrant write, Supabase bucket operation, database migration on Supabase or deployment has been made. Research chat and index builds stay disabled until the owner decisions in the register (D06 budget, tokenizer and layout; measured chat context window; live-operation authorizations) are made. This is not a production-ready product.

## Owner-selected product and provider direction

- Public anonymous chatbot without login, with a visitor advisory, rate limits, abuse controls and explicit data-handling acceptance. Implementation/release controls remain pending.
- IIT Qwen chat and BAAI BGE embeddings; no geographic processing-region restriction for the intended public-data workload. Never send credentials, secrets or personal data to inference providers.
- Supabase Postgres for canonical relational metadata and Supabase Storage (S3-compatible API) for original filing artifacts.
- Qdrant for rebuildable vector and lexical retrieval indexes; GitHub for source code and versioned project artifacts.

## Latest offline validation

On the backend branch, run locally (see the [test evidence](docs/implementation/PHASE_BACKEND_TEST_EVIDENCE.md) for commands and output): the full suite passed with a disposable PostgreSQL 16 (no test skipped), Ruff and mypy were clean, the contracts and OpenAPI snapshots matched, and pip-audit found no known vulnerabilities. Gitleaks runs in CI only (open issue E-2). Live provider availability, Qdrant schema read-back, SEC ingestion, Supabase Storage behaviour, capacity/latency and retrieval quality remain unverified.

The last CI run of the parent remediation branch: GitHub Actions run [45513276249](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45513276249) (573 tests, Ruff, pip-audit and Gitleaks passed).

## Development checks

Python 3.12 or later is required.

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check cii tests
python -m cii.preflight
```

Run the API locally (in-memory storage when no database URL is set; `CII_SESSION_HMAC_KEY` is required) and the job worker:

```powershell
uvicorn --factory cii.api.main:create_app_from_environment --host 127.0.0.1 --port 8000
python -m cii.cli.worker --once
```

The read-only provider preflight performs bounded HTTPS checks for configured IIT, Qdrant and SEC endpoints. It refuses redirects, disables ambient proxy use, bounds response bodies, reports missing optional provider credentials as skipped, and never prints response bodies or secret values. A missing Qdrant collection is a warning rather than an automatic create operation. Preflight can contact live providers; run it only after separately authorizing the check and supplying local environment variables and the IIT CA bundle.

Configuration is read from process environment variables. The repository's `.env.example` documents variable names and safe placeholders; the current settings module does not automatically load a local `.env` file. Never commit real credentials, API keys, CA certificates, raw filings or production data.

## Streamlit research workspace

The application opens on the **assistant**, a chat (ADR-0017 D-01: an anonymous public chatbot): starter questions, a composer pinned to the bottom of the screen, cited answers with their sources listed underneath, and a *Scope & filters* menu for picking companies and filing filters without leaving the conversation. With no company picked, a question covers every research-ready issuer (D-04 order), so a first question needs no set-up beyond accepting the visitor advisory. Eight supporting pages sit behind the assistant — issuer explorer, issuer detail, company comparison, financial analysis, coverage dashboard, filings & evidence, system & data status, visitor advisory — in a self-hosted-font, institutional theme. The layout is responsive: on a phone the sidebar starts closed and closes again after navigation, the chat uses the full width, fields are sized so iOS does not zoom, and tiles and metrics reflow instead of overflowing. The UI never computes a financial value, never holds a provider credential, and makes only HTTP calls to the CII backend API through one client (`app/api/client.py`).

```bash
uv sync --locked --extra dev --extra ui
uv run streamlit run app/main.py                      # mock mode: synthetic demo data, in-process
```

Run from the repository root (Streamlit reads `.streamlit/config.toml` from the working directory). To exercise the real HTTP client before a product backend exists, start the reference server and switch modes by configuration only:

```bash
uv run python tools/mock_api_server.py --port 8000    # loopback, synthetic data, implements cii-api-v1.yaml
CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 uv run streamlit run app/main.py
```

PowerShell: `$env:CII_UI_API_MODE="live"; $env:CII_API_BASE_URL="http://127.0.0.1:8000"`. `CII_ENVIRONMENT=production` refuses mock mode. Every page labels its data as live, cached or demo fixture and shows its age; mock data is fictional (CIKs 0099000101+, tickers ending `-DEMO`, no SEC links).

After changing `api_contract/models` or `api_contract/routes.py` (the shared contract package), regenerate the contract with `uv run python tools/export_openapi.py` (a test and CI fail if it is stale).

## Full application integration

```bash
docker compose up --build                                    # UI :8501, API :8000, PostgreSQL (TLS), migrations, worker
docker compose --profile demo up --build demo-api demo-ui    # real backend over synthetic offline providers: UI :8601
```

* **One application.** The Streamlit UI calls the FastAPI backend over the canonical public API v1
  ([`docs/api/cii-api-v1.yaml`](docs/api/cii-api-v1.yaml), contract 1.3.0, ADR-0018). The backend's original routes
  remain under `/api/internal/v1` (off in production).
* **No credentials needed locally.** Without providers the full stack shows honest "not configured" states; the `demo`
  profile exercises every workflow with two synthetic issuers and a deterministic stand-in for the chat model.
* **Verified:** 5,500+ tests with PostgreSQL, a full-application suite that drives the UI client against the composed
  backend through all seven workflows (including IIT 401/429/503 and certificate failures through the real adapter),
  CI (unit, PostgreSQL, security) and a Chromium journey.
* **Open owner decisions:** explicit selection cap 5 vs 12, full SHA-256 in public, the fate of the internal routes, and
  the carried A3/A4/A5/A6, D06 and live-operation approvals.

Reports: [integration](docs/implementation/FULL_APPLICATION_INTEGRATION_REPORT.md) · [test evidence](docs/implementation/FULL_APPLICATION_TEST_EVIDENCE.md) · [file changes](docs/implementation/FULL_APPLICATION_FILE_CHANGE_REGISTER.md) · [open issues and owner decisions](docs/implementation/FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md) · [completion report](docs/implementation/CII_FULL_APPLICATION_COMPLETION_REPORT.md). Runbooks: [local development](docs/runbooks/LOCAL_DEVELOPMENT.md) · [provider configuration and environment matrix](docs/runbooks/PROVIDER_CONFIGURATION.md) · [troubleshooting](docs/runbooks/TROUBLESHOOTING.md).
