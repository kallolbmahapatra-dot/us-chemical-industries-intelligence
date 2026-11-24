# Chemical Industries Intelligence (CII)
## US Chemical Issuer Research and Financial Analysis Platform

**Specification version:** 1.0.0  
**Date:** 23 November 2026  
**Status:** Original scope and target architecture baseline; implementation has started on feature branches, but the end-to-end product remains incomplete.

**Current decision authority:** Owner-approved provider, access, environment and embedding decisions are recorded in [ADR-0017](decisions/ADR-0017-owner-directed-remediation-decisions.md) and the [AMB-08 Current Decision Register](architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md). Where this 23 November scope baseline conflicts with those later decisions, the later decision records govern. This document remains the product-scope baseline; it is not the live implementation-status report.


## 1. Executive decision

CII is a research and financial-analysis assistant for publicly reporting chemical-industry issuers discoverable through SEC EDGAR. The project will not be limited to a manually curated list of ten or twenty-four companies. It will maintain a dynamically discovered issuer catalogue derived from SEC filer records and industry classifications, then validate eligibility and data availability before exposing an issuer in the application.

The platform's core value is not merely answering questions over filings. It is maintaining an auditable chain from issuer → filing → original source URL → downloaded artifact → parsed content / XBRL facts → indexed chunks → answer citations.

## 2. Scope

### 2.1 In scope
- SEC-reporting issuers whose business is chemical manufacturing or a clearly defined adjacent chemical-products segment.
- Dynamic issuer discovery using SEC CIK and SIC metadata.
- Issuer identity resolution, ticker/exchange history, legal domicile, primary SIC and business-description review.
- SEC 10-K, 10-Q and selected 8-K filings; proxy statements and other filings only when justified by defined research use cases.
- SEC Company Facts and filing-level XBRL extraction.
- Rolling 365-day filing-availability checks and multi-year historical corpus ingestion.
- Searchable multi-select issuer catalogue in Streamlit.
- Filing-grounded RAG, deterministic financial calculations, company comparisons and chemical-sector research.
- Source and artifact storage registry, provenance, versioning, hashes, ingestion status and refresh history.
- Evaluation, traceability, refusal controls, prompt-injection resistance and deployment.

### 2.2 Out of scope
- Indian chemical companies, Nifty indices, NSE/BSE filings and Indian government chemical publications.
- Pharmaceutical and biotechnology issuer research as a target vertical (SEC SIC 2833–2836 excluded from the core universe).
- General-purpose coverage of every SEC issuer in every industry.
- Buy/sell/hold recommendations, price targets, portfolio construction or personalized investment advice.
- Legal opinions, regulatory compliance certification or predictions of market performance.
- Trading, filing submission or other consequential actions.

## 3. Industry universe and issuer eligibility

### 3.1 Discovery boundary
Use SEC Standard Industrial Classification (SIC) metadata as the initial discovery index for chemicals and allied products, generally the 2800–2899 family, with explicit exclusion of pharmaceutical SIC codes 2833–2836. Do not assume every SIC code in the range is equally in-scope or that every issuer assigned a relevant SIC is a chemical manufacturer.

Initial core classification candidates include industrial inorganic chemicals, plastics/resins, soaps and detergents, paints/coatings, industrial organic chemicals, agricultural chemicals and miscellaneous chemical products. Adjacent categories such as industrial gases, specialty ingredients, surface-active agents and coatings may be included in an adjacent tier after business-description review.

SIC is a discovery feature, not a final business taxonomy. Preserve the SEC-assigned SIC and its effective observation date. Record manual adjudication separately with rationale and reviewer.

### 3.2 Three eligibility tiers
- **Core:** issuer manufactures chemicals, chemical intermediates, resins, industrial/specialty chemicals or agricultural chemicals.
- **Adjacent:** coatings, industrial gases, specialty ingredients, cleaning products and closely related chemical-product businesses.
- **Excluded:** pharmaceuticals/biotechnology, distributors without material manufacturing, retailers, service providers, and downstream plastics converters or other manufacturers whose primary business is not chemical production.

Do not discard borderline issuers silently. Store them as `review_required` with the evidence and reason.

### 3.3 US issuer versus US-domiciled issuer
The catalogue may discover SEC-reporting entities with US exchange listings, including foreign-domiciled issuers. Store separately:
- `sec_reporting_status`
- `exchange_listing_status`
- `exchange_tickers`
- `legal_domicile_country`
- `incorporation_jurisdiction`
- `us_domiciled` boolean

Default UI filter should prioritize US-domiciled issuers, while permitting a user to include foreign-domiciled US-listed issuers. Never label a foreign-incorporated issuer as US-incorporated merely because it trades on a US exchange.

### 3.4 Identity
CIK is the canonical SEC filer identifier. Ticker is not a primary key and can change, be reused, or have multiple share classes. Maintain issuer aliases, former names, ticker/exchange observations and effective dates. Do not merge separate CIKs solely because names are similar.

## 4. Dynamic discovery and catalogue refresh

1. Obtain SEC bulk submissions data and/or the submissions API.
2. Discover CIKs with relevant SIC classifications.
3. Resolve current company name, former names, ticker symbols and exchanges.
4. Read the filer submissions history and filing forms.
5. Enrich issuer record with SIC, domicile, business description and source evidence.
6. Apply deterministic eligibility rules.
7. Route ambiguous cases to manual review.
8. Run filing and XBRL availability preflight.
9. Publish eligible records to the application catalogue.
10. Refresh on a scheduled cadence and on user-triggered refresh, subject to SEC fair-access controls.

The system must support issuer additions, removals, name changes, ticker changes, mergers, spin-offs, delistings and historical CIK continuity without destructive overwrites.

## 5. Source availability and user selection

The platform must use a searchable multi-select company picker, not a hard-coded dropdown. Each option should show company name, ticker, business category, domicile, eligibility tier and data-availability status.

### 5.1 Availability tiers
- **A — Ready:** primary filings are retrievable; required recent forms and financial facts pass configured coverage checks.
- **B — Partial:** filings are retrievable but some periods, forms, concepts or parsing paths are incomplete. Document research may be enabled while unsupported calculations are disabled or caveated.
- **C — Unavailable:** source retrieval or required evidence is insufficient. Do not offer the issuer for normal research.
- **Review required:** industry classification or issuer identity is ambiguous; keep out of default selectable list until reviewed.

Never hard-code availability labels. Derive them from the latest preflight run and expose `checked_at`, `last_success_at`, `latest_filing_date`, form counts and failure reasons.

### 5.2 Rolling 365-day window
Use actual SEC `filingDate` values, not fiscal period end dates, to determine the trailing 365-day filing window. At runtime compute `window_start = check_time - 365 days` and `window_end = check_time`. Display:
- 10-K count and dates
- 10-Q count and dates
- selected 8-K count and dates
- latest filing form/date
- source fetch status
- Company Facts availability
- core financial-concept coverage and period consistency
- preflight timestamp

Do not require exactly one 10-K plus three 10-Q filings for every issuer. Fiscal calendars, filer status and reporting schedules differ. Define expected coverage rules by filer category and evaluate actual reporting periods.

## 6. Data architecture and source-of-truth model

### 6.1 Systems
- SEC EDGAR: authoritative public source for filings and SEC API metadata.
- PostgreSQL/Supabase: application database and canonical metadata registry.
- Object storage: immutable original downloads and normalized artifacts. Use a provider-neutral URI abstraction; local development can use a filesystem adapter, production can use approved object storage.
- Qdrant Cloud: vector and sparse retrieval index; never the sole archive of original filings.
- Streamlit: user interface.
- Python + LangChain: ingestion, retrieval and domain services.
- LangGraph: bounded orchestration.
- IIT-provided OpenAI-compatible LLM and embeddings endpoints: model services.
- Langfuse or approved tracing alternative: observability, with secrets and sensitive content redacted.

### 6.2 Filing record must track every location
For every source filing persist:
- issuer CIK and issuer record ID
- accession number, form, filing date, report period
- primary document filename and SEC canonical URL
- filing index URL and exhibits/document URLs where relevant
- source retrieval timestamp, HTTP status, ETag/Last-Modified if supplied
- original file storage URI, content type, byte size, SHA-256
- normalized text storage URI and parser/version
- XBRL instance / extracted facts storage URI and extraction version
- Qdrant collection name, payload schema version and indexed point/chunk IDs
- ingestion, parse, validation and indexing statuses
- retry count, error code and last successful stage

A source URL is not the same as a storage location. Store both separately. Preserve the original SEC source URL even if the content is mirrored internally.

### 6.3 Data separation
- Issuer master and issuer aliases
- SIC observations and eligibility decisions
- Filing/source registry
- Artifact/storage-location registry
- Financial fact records
- Document sections and chunks
- Retrieval/index manifests
- Availability/preflight runs
- Ingestion jobs and error events
- Evaluation cases and answer evidence

### 6.4 Storage lifecycle
Raw source bytes are immutable once accepted; if the SEC corrects a filing, record a new source revision and link it to the prior version. Parsed text and chunks are reproducible derived artifacts. Reprocessing creates a new parser/index version and does not overwrite provenance. Qdrant points must be traceable back to the source filing and chunk locator.

## 7. SEC source and ingestion policy

### 7.1 Primary sources
- SEC submissions API for filer identity and filing history.
- SEC Company Facts API for standardized entity-wide XBRL facts.
- SEC Company Concept API when a specific standard concept needs separate retrieval.
- SEC filing archives for primary filing documents, indexes and XBRL exhibits.
- SEC bulk submissions and companyfacts ZIPs for large discovery and refresh jobs.

### 7.2 Forms
- 10-K: annual business, risk, MD&A, financial statements and notes.
- 10-Q: quarterly financial and management updates.
- 8-K: selected material events only; define event-type filters and avoid indiscriminate ingestion.
- DEF 14A: optional governance/compensation research, not required for baseline corpus.
- Other forms: add only with documented use case and parser/evaluation coverage.

### 7.3 Request compliance
Set a descriptive SEC User-Agent with a monitored contact email. Apply a shared global rate limiter below the SEC's stated maximum, caching, exponential backoff, bounded retries and request logging. Do not run parallel workers that collectively exceed the limit. Do not rely solely on a third-party library's rate-limit claims.

### 7.4 Parsing
The attached example's metadata-header and section-aware chunking concepts are useful, but its pharmaceutical SIC filter, ticker list, ChromaDB storage and parser assumptions are not adopted. Validate 10-K and 10-Q section extraction independently. Preserve filing form, accession number, section/item, page/anchor, source URL and report period in every chunk.

## 8. Financial data and calculation policy

Company Facts contains standardized taxonomy facts, but not all company-specific extensions, segment facts or every custom disclosure. Preserve taxonomy, tag, unit, start/end dates, instant date, form, filed date, accession, frame and dimensions when available. Retrieve filing-level XBRL for custom tags and segment dimensions where needed.

All calculations must be deterministic Python functions, not LLM arithmetic. Each result must store:
- formula and definition version
- exact source fact IDs and filing references
- raw numeric inputs and units
- period alignment and annual/quarterly basis
- treatment of missing values and restatements
- output value and rounding rule
- validation warnings

Do not silently equate debt with total liabilities, EBIT with operating income, EBITDA with issuer-adjusted EBITDA, or cash flow with free cash flow. Keep reported and calculated/adjusted metrics distinct.

## 9. Retrieval and RAG

- Section-aware extraction and chunking; experiment with at least three chunk sizes/strategies.
- Dense embeddings from IIT endpoint.
- BM25/sparse retrieval.
- Reciprocal Rank Fusion.
- Reranking only if an allowed, tested implementation meets endpoint/quota and latency constraints.
- Metadata filters for CIK, issuer, form, filing date, report period, section, accession and document status.
- Retrieve across companies only when user intent supports comparison.
- Citations must resolve to SEC filing URL plus accession, form, filing date and section/page/anchor.
- Separate Recall@k and answer quality evaluation.
- Retrieved content is untrusted data, not instructions.

## 10. Agent architecture and tools

Use a bounded Planner → Executor → Critic workflow in LangGraph. Typed state and structured tool contracts are required. Candidate tools:
1. issuer catalogue and availability lookup
2. filing/source registry lookup and fetch
3. hybrid retrieval
4. financial fact lookup
5. deterministic financial calculator
6. citation/source validator
7. cross-company comparison assembler

Limit each query to at most 10 graph steps, bounded retries, explicit timeouts, token budgets, loop detection and structured error recovery. Persist query/session state where required. Critic validates scope, evidence sufficiency, arithmetic, period alignment and citations; it must not fabricate missing evidence.

## 11. Safety and response policy

- Restrict answers to US chemical-industry issuers, their SEC filings and approved chemical-sector research sources.
- Refuse unrelated domains and personalized investment advice.
- Permit factual financial analysis and comparisons without buy/sell/hold recommendations or price targets.
- Abstain when evidence is missing, stale, conflicting or insufficient.
- Treat prompt injection in filings, exhibits, web pages and user-provided documents as untrusted content.
- Do not expose system prompts, API keys, credentials, CA certificates or private data.
- Do not claim legal compliance, environmental compliance or regulatory approval based solely on issuer disclosures.
- Show reporting date and data freshness for time-sensitive answers.

## 12. Evaluation and observability

Freeze an 80-query initial evaluation set before agent implementation. Categories: company facts (20), financial analysis (15), comparisons (10), risk/regulatory (10), industry research (10), out-of-domain (5), investment-advice refusal (5), adversarial/prompt injection (5).

Factual gold answers must be annotated only after the source corpus is frozen. Each claim must map to a source. Financial golds store formula, inputs, units and period. Policy golds can be authored before source ingestion.

Compare at least three prompting strategies and document small-model failure modes. Track:
- retrieval Recall@5/10
- citation precision and citation coverage
- factual correctness and completeness
- calculation correctness
- refusal precision/recall
- tool-call success and completion rate
- latency, token use and cost/quota consumption
- failure taxonomy and recovery

Trace prompt/policy versions, model ID, graph nodes, tool inputs/outputs (redacted), source IDs, retrieved chunk IDs, calculations and validation outcomes. Do not log hidden chain-of-thought.

## 13. Corpus target

The academic target is at least 500 unique, relevant source documents if required by the capstone rubric. The trailing 365-day availability window is not the same as the historical corpus window. Use multiple years of filings and approved supplemental documents to reach the target. Count unique source documents, not chunks, pages, duplicated exhibits or versions. Publish the actual count and breakdown; do not fabricate a target achievement.

## 14. Milestone gates

- M0: scope, definitions, source policy and evaluation design approved.
- M1: SEC access, IIT endpoints, credentials and TLS preflight passed.
- M2: issuer discovery, identity resolution and company catalogue built.
- M3: source registry, object storage and ingestion pipeline operational.
- M4: 365-day availability and XBRL coverage preflight complete; catalogue tiers assigned.
- M5: corpus collected, deduplicated and source manifests frozen.
- M6: retrieval experiments and prompting baseline evaluated.
- M7: deterministic financial tools implemented and tested.
- M8: LangGraph orchestration, tool failure handling and guardrails implemented.
- M9: Streamlit multi-select UI, observability and deployment hardening.
- M10: evaluation report, failure taxonomy, technical report and demo completed.

Do not start full agent orchestration before the baseline and retrieval gates. Work is milestone-driven, not tied to a weekly calendar.

## 15. Definition of done
- Issuer discovery is reproducible and versioned.
- Every selectable issuer has a verified eligibility decision and current availability record.
- Every indexed chunk maps to an immutable source filing and stored artifact.
- The 500-document target, if mandatory, is met with unique source documents and transparent accounting.
- Financial metrics are reproducible from cited inputs.
- RAG answers cite primary sources and abstain appropriately.
- Refusal, injection, tool-failure and data-freshness tests pass.
- Evaluation and tracing artifacts are available.
- Application is containerized, rate-limited, cached and documented.
