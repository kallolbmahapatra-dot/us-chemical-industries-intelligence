# Q — Architecture Approval Checklist

**Status:** APPROVED AS THE CONTROLLING PROPOSED ARCHITECTURE BASELINE (2026-11-23). This approval does not certify unperformed preflight checks, implementation acceptance tests or independent review. Implementation proceeds subject to the recorded M1 preflight requirements and milestone gates.
**Checklist version:** for package **0.9.4** (2026-11-27) — a corrective revision of 0.9.3 limited to C-14 (E §3.14 role-membership precondition; `REVISION_NOTES_0.9.4.md`). The owner approval recorded below was given for 0.9.3 and does not extend to 0.9.4; the 0.9.4 review item in §2.1 is unticked. Checklist text for package 0.9.3 (2026-11-23) follows unchanged except where 0.9.4 is named. The 0.9.2 copy of this checklist still asked the signer to quote package version 0.9.1 and listed only the 0.9.1 ledger and revision notes; corrected here (C-10; `VALIDATION_REPORT_0.9.3.md` §7). **Owner approval update 2026-11-23:** the owner explicitly approved v0.9.3 as the controlling proposed architecture baseline, subject to implementation preflight and later acceptance criteria. The Blocking data-model item in §2.3 is ticked under D-29. Other review items remain unticked where they require separate verification; independent review has not been performed and is not claimed.

## 1. How to approve

1. Read `A_EXECUTIVE_SUMMARY.md`, `00_SPECIFICATION_VALIDATION_REPORT.md`, `REVISION_NOTES_0.9.4.md`, `VALIDATION_REPORT_0.9.4.md`, `REVISION_NOTES_0.9.3.md`, `VALIDATION_REPORT_0.9.3.md` and `registers/UNRESOLVED_DECISIONS_REGISTER.md`.
2. Tick each item in §2; for each decision in §3 either approve the recommended default or write the alternative.
3. Record changes as ADR amendments (or new ADRs) before implementation; bump versions of affected specs.
4. Sign §4, quoting the package version (0.9.4) and the SHA-256 of `MANIFEST.sha256.json` that you reviewed (regenerate it with `python tools/build_release.py manifest` after any edit, then verify with `python tools/build_release.py verify`). Re-seal `SHA256SUMS.json` for the baseline when you decide D-38 (exact change in the validation report §1.2).

## 2. Architecture checklist

### 2.1 Scope and baseline

- [ ] Validation findings V-01 … V-41 reviewed; proposed resolutions accepted or amended
- [ ] Review defect ledger (`registers/REVIEW_DEFECT_LEDGER.md`: R1-01 … R1-68, R2-01 … R2-10, X-01, C-06 … C-08 (reopened), C-05 … C-14) and revision notes (`REVISION_NOTES_0.9.1.md`, `REVISION_NOTES_0.9.2.md`, `REVISION_NOTES_0.9.3.md`, `REVISION_NOTES_0.9.4.md`) reviewed; statuses accepted
- [ ] **Round 4 (0.9.3):** C-05 … C-13 corrections and their mapped evidence reviewed against `REVISION_NOTES_0.9.3.md`, `VALIDATION_REPORT_0.9.3.md` and `evidence/` (C-09 … C-13 mapped from the owner-supplied descriptions, D-40; C-13 is PARTIALLY_FIXED with the limitation accepted in D-41)
- [ ] **Round 5 (0.9.4):** the C-14 correction (E §3.14 role-membership precondition) and its evidence reviewed against `REVISION_NOTES_0.9.4.md`, `VALIDATION_REPORT_0.9.4.md` and `evidence/`; 0014 re-run on the target Supabase project by the owner (not yet done)
- [ ] An **independent** review of the 0.9.3 corrections has been performed by someone other than their author (not yet done)
- [ ] Executable reference models (`reference/`) and tests (`tests/`) accepted as normative acceptance tests for `cii/` (R-33)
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

- [x] **Blocking:** Data model, DDL and retention (E) — D-29 (owner accepted E on 2026-11-23)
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
- [ ] Database-enforced evaluation freeze (E §3.13–§3.14, migration 0014) and its adversarial evidence (EV-I-02) reviewed — C-08
- [ ] Machine-readable specs in `specs/` reviewed (SEC policy v1.1 incl. archive resolution and deterministic candidate order, availability v1.1 incl. Rule 12b-25 classification and parser v3, preflight v1.1 incl. P-PG-06, eligibility, availability incl. Rule 12b-25 handling, EDGAR business calendar, concept groups, metric catalogue, chunking incl. dev-only selection and freeze, corpus selection incl. verified vs retrieval-ready counts, errata overlay, preflight incl. host checks, trace schema)

### 2.4 Risks and assumptions

- [ ] Risk register accepted (R-01 … R-33), owners assigned
- [ ] Assumptions acknowledged (A-01 … A-29; A-23 closed as verified) with their verification gates

## 3. Exact decisions requiring approval

Mark **D** (approve default) or write the alternative.

| ID | Decision | Recommended default | Blocks | D / alternative |
|---|---|---|---|---|
| D-01 | Adopt this package as the controlling design | approve | **M1** | ☑ 2026-11-23: adopt 0.9.3 as the controlling **proposed** architecture baseline, subject to implementation preflight and later acceptance criteria |
| D-02 | Paints/coatings, soaps/detergents tier | Adjacent | M2 | ☐ |
| D-03 | Business category overrides SIC default | yes (industrial gases → Adjacent) | M2 | ☐ |
| D-04 | SIC 2891 / SIC 2800 defaults | 2891 Core candidate; 2800 review | M2 | ☐ |
| D-05 | SIC 2840/2842/2844 defaults | review_required | M2 | ☐ |
| D-06 | Supplemental SICs outside 2800–2899 | none; nominations by CIK | M2 | ☐ |
| D-07 | Auto-approval policy | auto + 10 % spot-check | M2 | ☐ |
| D-08 | `us_domiciled` definition | incorporated in US state/DC | M2 | ☐ |
| D-09 | 20-F/40-F filers | catalogued, Tier C unsupported | M4 | ☐ |
| D-10 | Selected 8-K items and exhibits | 1.01, 1.05, 2.01, 2.02, 2.05, 2.06, 4.02, 8.01; EX-99.* for items 2.02/8.01; EX-13 when incorporated; 7.01 not selected (option) | M3 | ☐ |
| D-11 | Corpus target range, window, amendments | confirm with mentor; until then ≥ 500 and ≤ 2,000 verified documents, plan 600; 1,825-date window; amendments counted separately | **M5** | ☐ open — subject to mentor/rubric confirmation |
| D-12 | Non-SEC sources | none in MVP | M5 | ☐ |
| D-13 | Availability rules parameters and late-notice policy | spec v1.1 values; extension only for a timely NT with both Part II representations established and the report filed within (or still within) the extension; EDGAR calendar v1.0 | M4 | ☐ |
| D-14 | Supabase plan | Pro for demo if budget allows, else Free + keep-alive | **M1** | ☑ 2026-11-23: Free initially; monitor capacity and pause risk |
| D-15 | Qdrant Cloud tier | Free until M6 sizing check, keep-alive | **M1** | ☑ 2026-11-23: Free initially; validate capacity before corpus indexing |
| D-16 | Observability backend / data sharing | Langfuse Cloud Hobby with redaction if permitted, else local sink | **M1** | ☑ 2026-11-23: local tracing initially; Langfuse only if IIT policy permits |
| D-17 | BM25 implementation | full-text BM25 if Qdrant ≥ 1.20, else sparse IDF | M1/M6 | ☐ |
| D-18 | Reranker | none in MVP | M6 | ☐ |
| D-19 | Metric catalogue v1 and concept precedence | approve spec; confirm after M4 coverage report | M7 | ☐ |
| D-20 | Default fact-selection policy | latest annual/quarterly report basis | M7 | ☐ |
| D-21 | Filing-level XBRL | deferred | M7 | ☐ |
| D-22 | UI access control | shared passcode + rate limits | M9 | ☐ |
| D-23 | Deployment host, container runtime and IIT network path | evaluate the current Windows 11 + WSL 2 workstation first (H1 Docker Desktop if licensed/permitted, else H2 Docker Engine in WSL 2) with P-HOST checks; separate Linux host (H3) only if they fail | **M1** | ☑ 2026-11-23: Windows 11 + WSL 2 + Docker Desktop as first candidate, subject to host preflight and licence/policy checks |
| D-24 | Retention periods | 30 d UI data; 30/90/180 d operational logs | M8 | ☐ |
| D-25 | Grading method, dev/held-out split, selection rules | human rubric + 20 % second grader; 16/64 split; all selection on dev; held-out only under a freeze | M6 | ☐ |
| D-26 | Evaluation errata overlay and bindings | overlay v1.0.1; bindings after corpus freeze | M0/M5 | ☐ |
| D-27 | Agent tools read-only | yes | M8 | ☐ |
| D-28 | Session persistence | CII tables, no LangGraph checkpointer | M8 | ☐ |
| D-29 | Data-model refinements | accept E | **M1** | ☑ 2026-11-23: accept |
| D-30 | Python 3.12, locked deps, SDK gateway + LangChain retriever abstraction | approve | **M1** | ☑ 2026-11-23: Python 3.12 with locked dependencies (gateway/LangChain scope not restated — see register Decision log) |
| D-31 | Review workflow | CSV via CLI, reviewer IDs, committed CSVs | M2 | ☐ |
| D-32 | SEC User-Agent identity | owner supplies organisation name + monitored mailbox | **M1** | ☑ 2026-11-23: CII project identity + monitored contact e-mail — **e-mail value still to be supplied before M1** |
| D-33 | Thin catalogue UI from M4 | yes | M4 | ☐ |
| D-34 | Object storage provider | Supabase Storage via S3 API; local FS in dev | M1 | ☐ |
| D-35 | Issuer limits | ≤ 5 selected; comparisons 2–5 | M8 | ☐ |
| D-36 | Currency | USD only, no FX | M7 | ☐ |
| D-37 | Industry research without selection | all research-ready issuers, cap 12 | M8 | ☐ |
| D-38 | Re-seal `SHA256SUMS.json` for the replaced master prompt | re-seal at M0 with the prepared single-value change | M0 | ☐ |
| D-39 | Automatic acceptance of the official single Part II box | no — review until M4 measurement; revisit with A-28 evidence | M4 | ☑ 2026-11-23: manual review until real filing fixtures support a different decision |
| D-40 | Source text of findings C-05 and C-09 … C-13 | owner supplies the original review text; C-09 … C-13 stay BLOCKED until then | before sign-off | ☑ 2026-11-23: C-09 … C-13 mapped from the owner-supplied descriptions (ledger §6) |
| D-41 | Canonical 0.9.1 evidence (`v0.9.1/` is a copy of `v0.9.2/`) | add the original 0.9.1 package under a new path by a separate owner-approved commit, if it exists | before sign-off | ☑ 2026-11-23: not reconstructable from the repository; historical directories preserved; limitation recorded |

### 3a. Implementation readiness (recorded 2026-11-23)

Details in `README.md` §2 and the register's *Decision log*.

| Category | Items |
|---|---|
| Approved by the owner | D-01, D-14, D-15, D-16, D-23, D-29, D-30, D-32, D-39, D-40, D-41 (2026-11-23) |
| Preflight conditions not yet tested (M1) | SEC User-Agent e-mail value (D-32); host checks P-HOST-01 … 10 and Docker Desktop licence/policy (D-23); PostgreSQL/Supabase checks P-PG-01 … 06 incl. the evaluation-freeze role model (A-29); Supabase Free capacity and pause behaviour (D-14); IIT chat/embedding checks (A-01 … A-03); SEC archive fixtures P-SEC-07; Langfuse permission (D-16, only if Langfuse is wanted) |
| Implementation acceptance tests still required | port the reference tests (`tests/`, `tests/db/`) unchanged as acceptance tests for `cii/` (R-33); milestone gates N §7; Qdrant Free capacity before corpus indexing (D-15, M6); recorded NT fixtures for the parser (A-27, A-28, M4) |
| Owner steps required by this checklist's own rule before implementation starts | **completed 2026-11-23** — the owner accepted and ticked the **Blocking** item of §2.3 (data model, D-29) and signed §4 (approved as the controlling proposed baseline, subject to M1 preflight and acceptance gates); the other §2 review items and the independent review are not complete |
| Not blocking initial implementation (M0/M1) | the 30 open decisions (needed at M2 … M9; D-38 is an M0 exit item, D-11 blocks M5 only); independent architecture review (not performed and not claimed; not a condition stated in D-01) |

## 4. Sign-off

| Role | Name | Decision | Date | Signature |
|---|---|---|---|---|
| Project owner | Kallol Mahapatra | ☑ approved as controlling proposed baseline, subject to M1 preflight and acceptance gates | 2026-11-23 | Explicit written approval in ChatGPT conversation; recorded by project assistant |
| Implementer — data plane | | acknowledged | | |
| Implementer — intelligence plane | | acknowledged | | |
| Mentor (optional, for D-11 and evaluation design) | | consulted | | |
