# CII Architecture Design Package

**Project:** Chemical Industries Intelligence (CII) — US chemical-industry issuer research and financial-analysis platform.
**Package version:** 0.9.2 (architecture blueprint for approval; revision of 0.9.1 after the owner's review — see `REVISION_NOTES_0.9.2.md`)
**Date:** 2026-11-23
**Status:** **PROPOSED — NOT APPROVED.** Nothing here is approved until the owner signs `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md`.
**Controlling instruction:** `../prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md`
**Baseline (unchanged, read-only):** `../docs/`, `../config/`, `../reports/`, `../README.md`, `../REPOSITORY_STRUCTURE.md`, `../SHA256SUMS.json` (re-seal prepared, not applied — D-38)

No application code has been written. SQL DDL, Pydantic models and YAML in this package are **normative specifications** for implementers, not implementation.

---

## Reading order

The files follow the output order required by the master prompt (§15, A–Q). Start with the three files marked ★. Reviewers of 0.9.1 should start with `REVISION_NOTES_0.9.2.md`.

| # | File | Contents |
|---|---|---|
| ★ | `00_CONVENTIONS_AND_GLOSSARY.md` | Canonical identifiers (incl. submitter vs archive CIK), enums, error codes, time/unit conventions (365-date window, EDGAR business days), statement labels ([C], [P], [A-nn], [D-nn]). Every other file depends on it. |
| ★ | `00_SPECIFICATION_VALIDATION_REPORT.md` | Contradictions, gaps and unresolved decisions found in the baseline (V-01…V-41), the SEC/vendor evidence log (E-01…E-38) and the prepared baseline re-seal. |
| A ★ | `A_EXECUTIVE_SUMMARY.md` | Architecture in one page, key decisions, MVP cut line. |
| B | `B_ADRS/` | ADR-0004 … ADR-0016 (continue the baseline numbering ADR-0001 … 0003); ADR-0008, 0012, 0015, 0016 amended in 0.9.1. |
| C | `C_C4_DIAGRAMS.md` | System context, container, component and deployment diagrams (host profiles H1–H3). |
| D | `D_SEQUENCE_DIAGRAMS.md` | Discovery, ingestion with archive-CIK resolution, availability with late-notice validation, research query, financial calculation, citation validation — plus state machines. |
| E | `E_DATA_MODEL.md` | ERDs, PostgreSQL DDL specification (42 tables), data dictionary, JSONB justification, migration order, retention and deletion. |
| F | `F_MODULES_AND_CONTRACTS.md` | Twelve module responsibilities, ports, service interfaces, Pydantic contracts, tool contracts, error model. |
| G | `G_INGESTION_AND_SOURCE_LIFECYCLE.md` | SEC request process, archive-CIK resolution, discovery, availability algorithm and Rule 12b-25 handling, corpus planning (three-level dedupe), verified counting and retrieval readiness, ingestion state machine, storage keys, versioning, corrections, retention, job framework. |
| H | `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` | Parsing, sectioning, chunking experiments (dev-only selection, retrieval freeze), embeddings, Qdrant, hybrid retrieval with RRF, citations, sufficiency; XBRL facts and the deterministic calculation engine. |
| I | `I_LANGGRAPH_WORKFLOW.md` | Graph, typed state, transitions, planner/critic contracts, budgets, retries, loop detection, persistence. |
| J | `J_UI_INFORMATION_ARCHITECTURE.md` | Streamlit pages, catalogue and selection, availability details, chat, financial views, warnings. |
| K | `K_SECURITY_AND_THREAT_MODEL.md` | Assets, trust boundaries, STRIDE threat model, controls, security tests. |
| L | `L_EVALUATION_AND_OBSERVABILITY.md` | Evaluation design, held-out discipline and freezes, metrics, protocols, gold annotation, failure taxonomy, Langfuse trace schema, redaction. |
| M | `M_REPOSITORY_STRUCTURE.md` | Target repository layout, module boundaries and import rules. |
| N | `N_TEST_STRATEGY_AND_ACCEPTANCE.md` | Test pyramid, contract tests, acceptance criteria, requirement traceability matrix. |
| O | `O_MILESTONE_PLAN.md` | Gates M0–M10, MVP vs mandatory vs deferred, dependency graph, order inside M6, parallel work streams. |
| P | `P_RISKS_ASSUMPTIONS_DECISIONS.md` | Summary and pointers to the registers. |
| P | `registers/UNRESOLVED_DECISIONS_REGISTER.md` | D-01 … D-38 with recommendation, impact and needed-by gate. |
| P | `registers/RISK_REGISTER.md` | R-01 … R-30. |
| P | `registers/ASSUMPTIONS_REGISTER.md` | A-01 … A-27 (A-23 closed as verified). |
| P | `registers/REVIEW_DEFECT_LEDGER.md` | Traceable ledger of package defects: R1-01 … R1-68 (internal review of the 0.9.0 draft), R2-01 … R2-10 (owner review), X-01; reconciliation with V-01 … V-41. |
| Q | `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` | Sign-off checklist and the exact decisions that need approval. |
| — | `REVISION_NOTES_0.9.1.md` | Every file changed in 0.9.1 and why; per-finding status; fresh list of open owner decisions. |
| — | `REVISION_NOTES_0.9.2.md` | Every file changed in 0.9.2 (C-06, C-07, C-08) and why; verification checks. |
| — | `specs/` | Machine-readable proposed configuration: SEC access policy (archive resolution), eligibility rules, availability rules, EDGAR business calendar, concept groups, metric catalogue, chunking experiments, corpus selection, evaluation errata overlay, integration preflight (host checks), trace schema. |
| — | `MANIFEST.sha256.json` | SHA-256 of every file in this package, so an approval refers to an exact version. |

## How to use this package for implementation

1. Owner resolves the decisions marked **blocking** in `registers/UNRESOLVED_DECISIONS_REGISTER.md` and signs the checklist.
2. Implementers create `cii/contracts/` first, exactly as specified in `F_MODULES_AND_CONTRACTS.md` §4, and freeze it with contract tests (N §3). All modules import identifiers, enums and models only from there.
3. Work proceeds by milestone gate (`O_MILESTONE_PLAN.md`), not by calendar.
4. Any change to a contract, enum, table or config schema requires an ADR amendment or a new ADR and a version bump — never a silent change.

## Diagram format

Diagrams are Mermaid (`flowchart`, `sequenceDiagram`, `stateDiagram-v2`, `erDiagram`) so they render in GitHub/GitLab and most Markdown viewers and stay diff-able. C4 levels are drawn as flowcharts with C4 notation (person, system, container, component) for rendering reliability.
