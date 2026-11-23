# Chemical Industries Intelligence (CII) — US Scope

CII is a research and financial-analysis assistant for publicly reporting US chemical-industry issuers discoverable through SEC EDGAR. It does not provide buy/sell/hold recommendations, share-price targets, portfolio construction or personalized investment advice.

## Project documentation

1. `docs/PROJECT_SPECIFICATION.md`
2. `docs/REQUIREMENTS_TRACEABILITY.md`
3. `docs/architecture/TARGET_ARCHITECTURE.md`
4. `docs/data/DATA_MODEL.json`
5. `config/INDUSTRY_ELIGIBILITY_RULES.json`
6. `config/SOURCE_REGISTER.json`
7. `docs/evaluation/evaluation_dataset.json`
8. `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md`
9. `docs/decisions/` — accepted and proposed architecture decision records

## Implementation status

M1 foundation bootstrap has started on a feature branch. The initial slice introduces:
- a typed, validated environment-configuration contract;
- separate IIT chat and Qdrant embedding/retrieval settings;
- safe defaults for the selected model IDs, vector dimensions and lexical mode;
- unit tests for configuration validation and secret redaction;
- a GitHub Actions test/lint workflow.

This is not yet a live SEC ingestion service or a production deployment. No live SEC census, Supabase Cloud connection, database migration, or application runtime integration is claimed by this bootstrap.

## Development checks

Python 3.12 or later is required.

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check cii tests
```

Configuration is read from process environment variables. The repository's `.env.example` documents variable names and safe placeholders; the current settings module does not automatically load a local `.env` file. Never commit real credentials, API keys, CA certificates, raw filings or production data.
