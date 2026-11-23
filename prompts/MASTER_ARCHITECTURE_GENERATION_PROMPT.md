\# ROLE AND OBJECTIVE



Act as a principal software architect, SEC EDGAR data engineer, financial-data specialist, RAG architect and application security engineer.



Design the definitive, implementation-ready architecture for Chemical Industries Intelligence (CII), a US chemical-industry research and financial-analysis platform.



I will use Claude and ChatGPT collaboratively to implement this project. Your architecture must be precise enough that two developers or coding agents can implement separate modules without inventing incompatible designs.



Treat the attached project documents as the starting requirements. Review them critically. Do not blindly accept them. Identify contradictions, missing decisions, unnecessary complexity and technical risks.



\# 1. PROJECT SCOPE — NON-NEGOTIABLE



CII is a research assistant for publicly reporting US chemical-industry issuers.



The system must:

\- Discover the full eligible chemical-industry issuer universe from SEC data.

\- Avoid a manually hard-coded ticker list.

\- Use SEC CIK as canonical issuer identity.

\- Use SIC as a discovery signal, followed by business classification and adjudication.

\- Exclude pharmaceutical SIC 2833–2836 from the core project scope.

\- Distinguish US exchange-listed issuers from US-domiciled issuers.

\- Classify issuers as Core, Adjacent, Excluded or Review Required.

\- Allow users to search and multi-select companies from a database-backed catalogue.

\- Show filing availability and data freshness for each issuer.

\- Support a rolling 365-day filing-availability check.

\- Maintain a multi-year historical corpus where needed to satisfy the 500 unique-document capstone target.

\- Support company research, financial analysis, comparisons and chemical-industry research.

\- Refuse unrelated questions and personalized investment recommendations.



Do not turn this into a general-purpose SEC research platform.



\# 2. FIXED TECHNOLOGY CONSTRAINTS



Use the following unless you identify a demonstrable incompatibility:



\- Language: Python.

\- UI: Streamlit.

\- Application architecture: modular monolith, not microservices.

\- Database: PostgreSQL / Supabase.

\- Original document storage: object storage with a provider-neutral adapter. Prefer an already available Supabase Storage or approved S3-compatible service; do not introduce another cloud dependency without justification. Local filesystem storage is acceptable for development.

\- Vector database: Qdrant Cloud.

\- LLM: IIT-provided OpenAI-compatible chat-completions endpoint backed by the permitted shared model of at most 8B parameters.

\- Embeddings: IIT-provided OpenAI-compatible embeddings endpoint.

\- Orchestration: LangGraph.

\- Retrieval: dense + BM25/sparse + Reciprocal Rank Fusion.

\- LangChain for suitable integrations and retrieval abstractions.

\- Observability: Langfuse or a technically justified alternative.

\- Deployment: Docker.

\- SEC EDGAR as primary issuer, filing and financial disclosure source.



Do not add another generative model, local embedding model or paid third-party financial-data API.



Do not assume endpoint model names, context length, vector dimensions, structured-output support, quota or TLS behaviour. Mark these for integration preflight.



\# 3. ARCHITECTURE PRINCIPLE



Build a modular monolith with clearly separated domain modules and interfaces.



Do not introduce microservices, message brokers, Kubernetes or unnecessary distributed infrastructure.



The Streamlit UI and ingestion CLI/worker should reuse the same application and domain services.



Keep the following responsibilities separate:

1\. Issuer discovery and catalogue.

2\. SEC connector and source acquisition.

3\. Filing ingestion and parsing.

4\. Artifact and storage registry.

5\. XBRL financial facts.

6\. Financial calculation engine.

7\. Hybrid retrieval.

8\. Qdrant indexing.

9\. LangGraph orchestration.

10\. Guardrails and policy enforcement.

11\. Evaluation.

12\. Observability.



Explain why each module exists and define its interfaces.



\# 4. ISSUER DISCOVERY AND CATALOGUE



Design a reproducible process using SEC bulk submissions and submissions API.



Define:

\- Candidate CIK discovery.

\- SIC observations and historical changes.

\- Issuer name and former-name resolution.

\- Ticker and exchange observations with effective dates.

\- Legal domicile and incorporation jurisdiction.

\- Business-description review.

\- Core/Adjacent/Excluded/Review Required classification.

\- Deterministic eligibility rules.

\- Manual review and override process.

\- Duplicate and merger/spin-off handling.

\- Delisted and inactive issuer handling.

\- Discovery run history and refresh cadence.



CIK is the canonical identity. Ticker is not a primary key.



The UI must read the catalogue from the database. Adding a newly discovered issuer must not require a frontend code change.



\# 5. SOURCE REGISTRY AND STORAGE LINEAGE



This is a critical feature.



Design a complete, auditable relationship:



Issuer

→ SEC filing

→ SEC source URL

→ downloaded original artifact

→ internal storage URI

→ parsed artifact

→ extracted financial facts

→ document sections

→ chunks

→ Qdrant points

→ answer citations.



For every filing and artifact, define:

\- CIK and issuer ID.

\- Accession number.

\- Filing form.

\- Filing date.

\- Reporting period.

\- Primary document name.

\- SEC canonical filing URL.

\- SEC filing index URL.

\- Source retrieval timestamp.

\- HTTP status and available source metadata.

\- File type, MIME type and byte size.

\- SHA-256 checksum.

\- Original artifact storage URI.

\- Parsed text or normalized artifact storage URI.

\- XBRL artifact and extracted facts references.

\- Parser and extraction versions.

\- Qdrant collection and point/chunk references.

\- Ingestion, parsing, validation and indexing status.

\- Error history and last successful processing stage.



Do not equate a URL with a storage URI.



PostgreSQL owns metadata and provenance. Object storage owns original and derived file artifacts. Qdrant owns rebuildable retrieval indexes, not the authoritative document archive.



Define storage keys, versioning, correction handling, deduplication and retention.



\# 6. SEC DATA AND AVAILABILITY



Use official SEC sources:

\- Submissions API.

\- Company Facts API.

\- Company Concept API where useful.

\- Filing archives and filing indexes.

\- Bulk submissions and Company Facts ZIP datasets.



Define the exact SEC request process, identifying User-Agent, global rate limiter, caching, retry/backoff and failure handling. Validate published SEC access rules rather than inventing limits.



For each issuer, calculate trailing 365-day availability using actual filing dates, not fiscal period end dates.



Track:

\- 10-K filings.

\- 10-Q filings.

\- Selected 8-K filings.

\- Latest filing and date.

\- Primary filing download success.

\- Company Facts availability.

\- Core financial concept coverage.

\- Period and unit consistency.

\- Last successful validation time.



Define Tier A (Ready), Tier B (Partial), Tier C (Unavailable) and Review Required.



Do not require exactly four filings per year for every issuer. Account for fiscal calendars, filer categories and reporting schedules.



Separate the rolling 365-day availability window from the multi-year corpus window.



\# 7. FINANCIAL DATA MODEL



Design a normalized financial fact model preserving:

\- Issuer and filing.

\- Taxonomy and tag.

\- Unit and numeric value.

\- Instant versus duration fact.

\- Period start and end.

\- Filing date and accession.

\- Form and frame.

\- Dimensions and segment context.

\- Source artifact and provenance.

\- Restatement and amendment handling.



Explain limitations of Company Facts and how custom XBRL tags and segment facts are handled.



Design a deterministic financial calculation engine.



Define metric contracts, formula versioning, units, periods, missing-data semantics and calculation trace.



Do not silently equate:

\- Total liabilities with debt.

\- Operating income with EBIT without defining it.

\- Reported EBITDA with adjusted EBITDA.

\- Operating cash flow with free cash flow.



The LLM must never be the authority for financial arithmetic.



\# 8. RETRIEVAL AND RAG



Design:

\- Filing-specific parsing for 10-K and 10-Q.

\- Section-aware chunking.

\- At least three chunking experiments.

\- IIT embeddings endpoint integration.

\- Dense retrieval.

\- BM25/sparse retrieval.

\- Reciprocal Rank Fusion.

\- Optional reranking only if allowed and feasible within endpoint quota and latency.

\- Metadata filters by CIK, issuer, form, filing date, report period, accession and section.

\- Citation construction and validation.

\- Evidence sufficiency and abstention.



Every chunk must resolve to its original filing and a source locator.



Define how the system handles tables, financial statements, footnotes, duplicate disclosures, amendments and custom XBRL information.



Measure Recall@5/10 separately from answer correctness.



\# 9. AGENT ORCHESTRATION



Use LangGraph with:

Planner → Executor → Critic.



Define:

\- Typed state schema.

\- State transitions.

\- Planner output contract.

\- Tool input/output schemas.

\- Executor dispatch.

\- Critic validation.

\- Persistent session state.

\- Error handling.

\- Bounded retries.

\- Timeout handling.

\- Malformed JSON handling.

\- Loop detection.

\- Token budgets.

\- Maximum 10 graph steps.



At least three functional tools are required. Consider:

1\. Issuer catalogue and availability lookup.

2\. Filing/source registry lookup.

3\. Hybrid retrieval.

4\. Financial fact lookup.

5\. Deterministic financial calculator.

6\. Citation validator.



Do not make the agent responsible for tasks that deterministic code can perform more reliably.



\# 10. RESPONSIBLE AI AND SECURITY



Design:

\- Domain restriction.

\- Investment-advice refusal.

\- Evidence-based abstention.

\- Prompt-injection protection for retrieved documents.

\- PII and secrets handling.

\- API key and CA certificate protection.

\- SEC request and ingestion security.

\- User input validation.

\- Citation validation.

\- Logging redaction.

\- No hidden chain-of-thought storage.

\- No unsupported legal or compliance conclusions.



Define a threat model and security tests.



\# 11. STREAMLIT USER EXPERIENCE



Design the UI around:

\- Searchable multi-select issuer catalogue.

\- Company category and domicile filters.

\- Filing availability tier.

\- Latest filing date.

\- 10-K / 10-Q / 8-K counts.

\- XBRL coverage indicator.

\- Availability details and last checked timestamp.

\- Selected company context.

\- Date and reporting-period controls.

\- Research chat.

\- Financial analysis and comparison views.

\- Source citations with direct SEC links.

\- Clear stale/missing-data warnings.



Do not show a company as fully supported merely because it appears in the catalogue.



\# 12. DATABASE AND INTERFACE CONTRACTS



Produce:

\- ERD.

\- PostgreSQL table definitions and relationships.

\- Primary and foreign keys.

\- Unique constraints and indexes.

\- Status enums.

\- JSONB usage justification.

\- Migration ordering.

\- Data retention and deletion rules.



Define typed Python interfaces or Pydantic schemas for:

\- Issuer.

\- Filing.

\- Source artifact.

\- Storage location.

\- Availability result.

\- Financial fact.

\- Document section.

\- Chunk.

\- Retrieval result.

\- Citation.

\- Agent state.

\- Tool request and response.



All modules must agree on identifiers and contracts.



\# 13. EVALUATION AND OBSERVABILITY



Use the attached 80-query evaluation set.



Preserve the categories and query IDs unless a documented correction is required.



Factual gold answers must be annotated from actual frozen source filings. Do not invent gold facts.



Compare three prompting strategies using the same model and evidence.



Define:

\- Retrieval Recall@5/10.

\- Citation precision and coverage.

\- Factual correctness.

\- Answer completeness.

\- Financial calculation accuracy.

\- Refusal precision/recall.

\- Tool success and completion.

\- Latency.

\- Token usage and cost/quota consumption.

\- Failure taxonomy.



Define Langfuse trace fields, with secrets and sensitive content redacted.



\# 14. CAPSTONE AND TIME CONSTRAINTS



We have very limited time and want a functioning demonstrable project as soon as possible.



Prioritize a technically sound, minimal implementation over enterprise-scale architecture.



Separate:

\- Mandatory capstone requirements.

\- MVP implementation.

\- Enhancements that can be deferred.



The 500-document target must count unique source documents, not chunks, pages or duplicate exhibits. Explain how to reach it using a multi-year filing window.



The evaluation baseline must precede full agentic orchestration.



Use milestone gates, not a calendar-based weekly plan.



\# 15. REQUIRED ARCHITECTURE OUTPUT



Produce the architecture in the following order:



A. Architecture executive summary and key decisions.



B. Architecture decision records (ADRs), including:

\- Modular monolith versus microservices.

\- Database and object storage.

\- SEC discovery strategy.

\- Issuer eligibility.

\- Source registry and lineage.

\- XBRL and financial facts.

\- RAG and Qdrant.

\- Agent orchestration.

\- Evaluation and observability.



C. C4 diagrams:

\- System context.

\- Container.

\- Component.

\- Deployment.



D. Sequence diagrams:

\- Issuer discovery and refresh.

\- Filing ingestion and storage.

\- Availability refresh.

\- User research query.

\- Financial calculation.

\- Citation generation and validation.



E. Database ERD and detailed data dictionary.



F. Module responsibilities and interface contracts.



G. Detailed ingestion and source lifecycle.



H. Retrieval and financial calculation architecture.



I. LangGraph workflow and typed state.



J. UI information architecture.



K. Security and threat model.



L. Evaluation and observability design.



M. Repository structure.



N. Test strategy and acceptance criteria.



O. Milestone implementation plan and dependency graph.



P. Risks, assumptions and unresolved decisions.



Q. Architecture approval checklist.



\# 16. STRICT QUALITY RULES



\- Do not write application code.

\- Do not invent issuer counts, filing availability, financial values, API capabilities, model dimensions or benchmark results.

\- Validate SEC-specific claims against official SEC documentation.

\- Clearly label confirmed facts, assumptions and decisions requiring user confirmation.

\- Avoid unnecessary abstraction and infrastructure.

\- Do not create microservices.

\- Do not add a new paid service without justification.

\- Do not duplicate data unnecessarily.

\- Every data object must have a clear owner and lifecycle.

\- Every chunk and financial fact must have source provenance.

\- Every tool must have a typed contract and error model.

\- Every user-visible financial result must be reproducible.

\- Explain trade-offs and recommend one default design, not a list of vague alternatives.

\- If a requirement is impossible or disproportionate for the time available, say so and propose the smallest compliant alternative.

\- Identify contradictions between attached documents and resolve them explicitly.

\- Do not assume the architecture is approved merely because you generated it.



First produce the complete architecture blueprint and its decision log. Do not start coding. End by listing the exact decisions that require my approval.

