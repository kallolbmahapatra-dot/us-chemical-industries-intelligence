# Chemical Industries Intelligence (CII) — US Scope

CII is a research and financial-analysis assistant for publicly reporting US chemical-industry issuers discoverable through SEC EDGAR. It does not provide buy/sell/hold recommendations, share-price targets, portfolio construction or personalized investment advice.

## Current authority and decisions

- [Owner-directed remediation decisions — ADR-0017](docs/decisions/ADR-0017-owner-directed-remediation-decisions.md)
- [Consolidated contradiction and dependency register](docs/remediation/CONTRADICTION_AND_DEPENDENCY_REGISTER_20261125.md)
- [AMB-08 current Qdrant decision register](docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md)
- [Qdrant v2.0.0 collection proposal](docs/infrastructure/qdrant-collection-spec.v2.0.0.md) — proposed; not normative until separately approved
- [Qdrant v1.0.1 historical archive](docs/archive/qdrant-dev-collection-spec.v1.0.1.md)
- [CII project specification](docs/PROJECT_SPECIFICATION.md)
- [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md)
- [Target architecture](docs/architecture/TARGET_ARCHITECTURE.md)

## Implementation status

The M1 platform foundation is under active review on feature branches and stacked draft PRs (#19 and #20). The offline foundation currently includes:
- typed configuration and domain contracts;
- separate IIT chat and BGE embedding adapters using the official OpenAI SDK with hardened HTTPX transport;
- Qdrant read-only inspection/schema-validation foundations;
- PostgreSQL connection and health-check foundations;
- provider-neutral object-store contracts and a content-address-validating in-memory fake;
- bounded, redirect/proxy-restricted provider preflight;
- unit, contract, security and CI checks.

The **Streamlit research workspace** (`app/`, UI phase) is implemented against a documented HTTP API contract ([`docs/api/cii-api-v1.yaml`](docs/api/cii-api-v1.yaml)) with a typed client, a complete synthetic mock backend and a reference HTTP server for development. It has not been connected to a product backend (none exists yet). See [Streamlit research workspace](#streamlit-research-workspace) and `docs/implementation/PHASE_UI_IMPLEMENTATION_REPORT.md`.

This is not an end-to-end CII product. SEC issuer discovery and filing ingestion, XBRL financial analysis, the complete dense-unit/hybrid retrieval pipeline, Supabase Storage provider adapter, LangGraph orchestration, integrated Streamlit application (the UI exists but is not yet wired to a product backend) and deployment remain incomplete. No live SEC ingestion, IIT embedding generation, Qdrant collection write, Supabase bucket operation, database migration or production deployment is claimed.

## Owner-selected product and provider direction

- Public anonymous chatbot without login, with a visitor advisory, rate limits, abuse controls and explicit data-handling acceptance. Implementation/release controls remain pending.
- IIT Qwen chat and BAAI BGE embeddings; no geographic processing-region restriction for the intended public-data workload. Never send credentials, secrets or personal data to inference providers.
- Supabase Postgres for canonical relational metadata and Supabase Storage (S3-compatible API) for original filing artifacts.
- Qdrant for rebuildable vector and lexical retrieval indexes; GitHub for source code and versioned project artifacts.

## Latest offline validation

GitHub Actions run [45513276249](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45513276249) succeeded for the remediation code commit:
- 573 tests passed;
- Ruff lint passed;
- pip-audit found no known dependency vulnerabilities;
- Gitleaks found no leaks in scanned history or working tree.

The only subsequent changes to that tested code are documentation updates. Live provider availability, Qdrant schema read-back, SEC ingestion, Supabase Storage behavior, capacity/latency and retrieval quality remain unverified.

## Development checks

Python 3.12 or later is required.

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check cii tests
python -m cii.preflight
```

The read-only provider preflight performs bounded HTTPS checks for configured IIT, Qdrant and SEC endpoints. It refuses redirects, disables ambient proxy use, bounds response bodies, reports missing optional provider credentials as skipped, and never prints response bodies or secret values. A missing Qdrant collection is a warning rather than an automatic create operation. Preflight can contact live providers; run it only after separately authorizing the check and supplying local environment variables and the IIT CA bundle.

Configuration is read from process environment variables. The repository's `.env.example` documents variable names and safe placeholders; the current settings module does not automatically load a local `.env` file. Never commit real credentials, API keys, CA certificates, raw filings or production data.

## Streamlit research workspace

Nine pages — research dashboard, issuer explorer, issuer detail, research workspace, company comparison, financial analysis, filings & evidence, system & data status, visitor advisory — in a self-hosted-font, institutional terminal theme. The UI never computes a financial value, never holds a provider credential, and makes only HTTP calls to the CII backend API through one client (`app/api/client.py`).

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

After changing `app/api/models` or `app/api/routes.py`, regenerate the contract with `uv run python tools/export_openapi.py` (a test and CI fail if it is stale).
