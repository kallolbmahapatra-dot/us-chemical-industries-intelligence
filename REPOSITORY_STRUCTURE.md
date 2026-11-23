# Proposed Repository Structure

```text
chemical-industries-intelligence/
├── app/                         # Streamlit entrypoint and UI
├── cii/
│   ├── catalogue/                # SEC issuer discovery and eligibility
│   ├── connectors/sec/           # Submissions, Company Facts, archive
│   ├── ingestion/                # Fetch, hash, parse, normalize, chunk
│   ├── storage/                  # Postgres and object storage adapters
│   ├── retrieval/                # Dense, BM25, RRF, optional reranker
│   ├── finance/                  # XBRL mapping and deterministic formulas
│   ├── agents/                   # LangGraph planner/executor/critic
│   ├── guardrails/               # Scope, refusal, injection, abstention
│   ├── evaluation/               # Dataset runner and metrics
│   └── observability/             # Tracing and redaction
├── config/
├── db/migrations/
├── schemas/
├── prompts/
├── evaluation/
├── data/manifests/               # Metadata manifests only; raw data excluded
├── reports/
├── tests/
├── docs/
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── .env.example
└── README.md
```

Raw filings, credentials, API keys, CA certificates and production data must not be committed to Git.
