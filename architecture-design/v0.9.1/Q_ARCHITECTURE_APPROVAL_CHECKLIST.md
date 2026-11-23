# Q — Architecture Approval Checklist

**Status:** NOT APPROVED. This architecture is not approved merely because it was generated (master prompt §16). Implementation starts only after the items marked **Blocking** are ticked and signed.

## 1. How to approve

1. Read `A_EXECUTIVE_SUMMARY.md`, `00_SPECIFICATION_VALIDATION_REPORT.md` and `registers/UNRESOLVED_DECISIONS_REGISTER.md`.
2. Tick each item in §2; for each decision in §3 either approve the recommended default or write the alternative.
3. Record changes as ADR amendments (or new ADRs) before implementation; bump versions of affected specs.
4. Sign §4, quoting the package version (0.9.1) and the SHA-256 of `MANIFEST.sha256.json` that you reviewed (regenerate the manifest after any edit). Re-seal `SHA256SUMS.json` for the baseline when you decide D-38 (exact change in the validation report §1.2).

## 2. Architecture checklist

### 2.1 Scope and baseline

- [ ] Validation findings V-01 … V-41 reviewed; proposed resolutions accepted or amended
- [ ] Review defect ledger (`registers/REVIEW_DEFECT_LEDGER.md`: R1-01 … R1-68, R2-01 … R2-10, X-01) and revision notes (`REVISION_NOTES_0.9.1.md`) reviewed; statuses accepted
- [ ] Baseline items listed as unchanged (validation report §5) confirmed
- [ ] Impossible/disproportionate requirements and their smallest compliant alternatives accepted (validation report §3)
- [ ] Statement labels and canonical identifiers (`00_CONVENTIONS_AND_GLOSSARY.md`) accepted as normative

### 2.2 Architecture decisions

- [ ] ADR-0004 Modular monolith, two processes, DB job queue
- [ ] ADR-0005 PostgreSQL + content-addressed object storage
- [ ] ADR-0006 Bulk-ZIP discovery + submissions API refresh
- [ ] ADR-0007 Eligibility rules + adjudication
- [ ] ADR-0008 Source registry and lineage
- [ ] ADR-0009 Company Facts projection + deterministic calculation engine
- [ ] ADR-0010 RAG on Qdrant (section-aware chunks, dense + BM25, client-side RRF)
- [ ] ADR-0011 Bounded LangGraph orchestration
- [ ] ADR-0012 Evaluation before agents; tracing facade
- [ ] ADR-0013 Model gateway and integration preflight
- [ ] ADR-0014 SEC access compliance
- [ ] ADR-0015 Availability tiering
- [ ] ADR-0016 Deployment topology

### 2.3 Specifications

- [ ] **Blocking:** Data model, DDL and retention (E) — D-29
- [ ] Module responsibilities, ports and contracts (F) — the `cii/contracts` package will be built exactly from F §4
- [ ] Ingestion and source lifecycle, SEC request process, archive-CIK resolution, Rule 12b-25 handling, verified-document counting (M5) and retrieval readiness (M6) (G)
- [ ] Retrieval design, citation validation rules, metric catalogue v1 (H) — D-19, D-20
- [ ] LangGraph state, transitions, budgets (I)
- [ ] UI information architecture (J)
- [ ] Security and threat model (K)
- [ ] Evaluation and observability design (L) — D-25, D-26
- [ ] Repository structure and import rules (M)
- [ ] Test strategy and gate acceptance criteria (N)
- [ ] Milestone plan, dependency graph, stop-the-line rules, descoping order (O)
- [ ] Machine-readable specs in `specs/` reviewed (SEC policy incl. archive resolution, eligibility, availability incl. Rule 12b-25 handling, EDGAR business calendar, concept groups, metric catalogue, chunking incl. dev-only selection and freeze, corpus selection incl. verified vs retrieval-ready counts, errata overlay, preflight incl. host checks, trace schema)

### 2.4 Risks and assumptions

- [ ] Risk register accepted (R-01 … R-30), owners assigned
- [ ] Assumptions acknowledged (A-01 … A-27; A-23 closed as verified) with their verification gates

## 3. Exact decisions requiring approval

Mark **D** (approve default) or write the alternative.

| ID | Decision | Recommended default | Blocks | D / alternative |
|---|---|---|---|---|
| D-01 | Adopt this package as the controlling design | approve | **M1** | ☐ |
| D-02 | Paints/coatings, soaps/detergents tier | Adjacent | M2 | ☐ |
| D-03 | Business category overrides SIC default | yes (industrial gases → Adjacent) | M2 | ☐ |
| D-04 | SIC 2891 / SIC 2800 defaults | 2891 Core candidate; 2800 review | M2 | ☐ |
| D-05 | SIC 2840/2842/2844 defaults | review_required | M2 | ☐ |
| D-06 | Supplemental SICs outside 2800–2899 | none; nominations by CIK | M2 | ☐ |
| D-07 | Auto-approval policy | auto + 10 % spot-check | M2 | ☐ |
| D-08 | `us_domiciled` definition | incorporated in US state/DC | M2 | ☐ |
| D-09 | 20-F/40-F filers | catalogued, Tier C unsupported | M4 | ☐ |
| D-10 | Selected 8-K items and exhibits | 1.01, 1.05, 2.01, 2.02, 2.05, 2.06, 4.02, 8.01; EX-99.* for items 2.02/8.01; EX-13 when incorporated; 7.01 not selected (option) | M3 | ☐ |
| D-11 | Corpus target range, window, amendments | confirm with mentor; until then ≥ 500 and ≤ 2,000 verified documents, plan 600; 1,825-date window; amendments counted separately | **M5** | ☐ |
| D-12 | Non-SEC sources | none in MVP | M5 | ☐ |
| D-13 | Availability rules parameters and late-notice policy | spec v1.0 values; extension only for a timely NT with the Part II representation; EDGAR calendar v1.0 | M4 | ☐ |
| D-14 | Supabase plan | Pro for demo if budget allows, else Free + keep-alive | **M1** | ☐ |
| D-15 | Qdrant Cloud tier | Free until M6 sizing check, keep-alive | **M1** | ☐ |
| D-16 | Observability backend / data sharing | Langfuse Cloud Hobby with redaction if permitted, else local sink | **M1** | ☐ |
| D-17 | BM25 implementation | full-text BM25 if Qdrant ≥ 1.20, else sparse IDF | M1/M6 | ☐ |
| D-18 | Reranker | none in MVP | M6 | ☐ |
| D-19 | Metric catalogue v1 and concept precedence | approve spec; confirm after M4 coverage report | M7 | ☐ |
| D-20 | Default fact-selection policy | latest annual/quarterly report basis | M7 | ☐ |
| D-21 | Filing-level XBRL | deferred | M7 | ☐ |
| D-22 | UI access control | shared passcode + rate limits | M9 | ☐ |
| D-23 | Deployment host, container runtime and IIT network path | evaluate the current Windows 11 + WSL 2 workstation first (H1 Docker Desktop if licensed/permitted, else H2 Docker Engine in WSL 2) with P-HOST checks; separate Linux host (H3) only if they fail | **M1** | ☐ |
| D-24 | Retention periods | 30 d UI data; 30/90/180 d operational logs | M8 | ☐ |
| D-25 | Grading method, dev/held-out split, selection rules | human rubric + 20 % second grader; 16/64 split; all selection on dev; held-out only under a freeze | M6 | ☐ |
| D-26 | Evaluation errata overlay and bindings | overlay v1.0.1; bindings after corpus freeze | M0/M5 | ☐ |
| D-27 | Agent tools read-only | yes | M8 | ☐ |
| D-28 | Session persistence | CII tables, no LangGraph checkpointer | M8 | ☐ |
| D-29 | Data-model refinements | accept E | **M1** | ☐ |
| D-30 | Python 3.12, locked deps, SDK gateway + LangChain retriever abstraction | approve | **M1** | ☐ |
| D-31 | Review workflow | CSV via CLI, reviewer IDs, committed CSVs | M2 | ☐ |
| D-32 | SEC User-Agent identity | owner supplies organisation name + monitored mailbox | **M1** | ☐ |
| D-33 | Thin catalogue UI from M4 | yes | M4 | ☐ |
| D-34 | Object storage provider | Supabase Storage via S3 API; local FS in dev | M1 | ☐ |
| D-35 | Issuer limits | ≤ 5 selected; comparisons 2–5 | M8 | ☐ |
| D-36 | Currency | USD only, no FX | M7 | ☐ |
| D-37 | Industry research without selection | all research-ready issuers, cap 12 | M8 | ☐ |
| D-38 | Re-seal `SHA256SUMS.json` for the replaced master prompt | re-seal at M0 with the prepared single-value change | M0 | ☐ |

## 4. Sign-off

| Role | Name | Decision | Date | Signature |
|---|---|---|---|---|
| Project owner | | ☐ approved ☐ approved with changes ☐ rejected | | |
| Implementer — data plane | | acknowledged | | |
| Implementer — intelligence plane | | acknowledged | | |
| Mentor (optional, for D-11 and evaluation design) | | consulted | | |
