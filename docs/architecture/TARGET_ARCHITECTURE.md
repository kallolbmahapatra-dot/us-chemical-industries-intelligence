# CII Target Architecture

## Context
Users ask factual questions about chemical issuers, filing disclosures, financial metrics and peer comparisons. CII uses SEC public data and approved official sources. It does not provide investment recommendations.

## Logical components
1. Streamlit UI: company multi-select, availability details, date/freshness controls, query and citations.
2. API/application service: auth/session, request validation, policy gate and response assembly.
3. Issuer catalogue service: CIK-based discovery, identity resolution, SIC classification, eligibility adjudication.
4. SEC connector: submissions, Company Facts, filing archive retrieval, global rate limiter/cache.
5. Ingestion orchestrator: download, hash, parse, normalize, extract XBRL, validate and register.
6. PostgreSQL: canonical issuer, filing, source, artifact, facts, availability, job and evaluation metadata.
7. Object storage: immutable raw filing bytes and versioned parsed artifacts.
8. Retrieval service: dense, BM25, RRF and optional reranker.
9. Qdrant Cloud: vectors and payload metadata, not source-of-truth archive.
10. Financial engine: deterministic formulas with provenance.
11. LangGraph: planner, executor and critic with bounded state.
12. Observability: traces, metrics, redacted logs.

## Source-to-answer flow
A. Catalogue discovery:
SEC bulk submissions / submissions JSON -> candidate CIKs -> SIC and business validation -> issuer registry -> availability preflight -> UI catalogue.

B. Ingestion:
issuer CIK -> submissions history -> selected filing -> accession and primary document URL -> fetch original -> SHA-256 -> object storage -> parser -> sections and XBRL -> PostgreSQL metadata/facts -> chunking -> IIT embeddings -> Qdrant.

C. Query:
user query + selected CIKs -> domain/policy gate -> planner -> issuer/filing lookup -> hybrid retrieval and/or financial facts -> deterministic calculator -> critic (evidence, period, arithmetic, citation, policy) -> cited response.

## Data ownership
- SEC owns authoritative filing source.
- PostgreSQL owns CII metadata and workflow state.
- Object storage owns CII's immutable source copies and derived artifacts.
- Qdrant owns rebuildable retrieval indexes.
- Never treat Qdrant payload text as the only retained copy of a filing.

## Core database entities
`issuer`, `issuer_alias`, `issuer_sic_observation`, `issuer_eligibility_decision`, `filing`, `source_artifact`, `storage_location`, `financial_fact`, `document_section`, `document_chunk`, `index_manifest`, `availability_run`, `ingestion_job`, `ingestion_event`, `evaluation_case`, `answer_evidence`.

## Key invariants
- CIK is canonical SEC issuer key; ticker is a dated alias.
- Accession number + CIK identifies a filing record.
- SEC canonical URL and CII storage URI are separate.
- Source hashes identify exact downloaded bytes.
- Chunk IDs map to filing, parser version, chunker version and locator.
- Availability is timestamped, derived and refreshable.
- Issuer eligibility has rationale and reviewer/system rule version.
- Financial facts preserve units, period, taxonomy/tag and accession provenance.
