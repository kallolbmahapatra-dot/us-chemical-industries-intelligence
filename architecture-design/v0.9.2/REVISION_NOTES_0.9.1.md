# Revision Notes — Package 0.9.1

**Date:** 2026-11-23 · **Revises:** package 0.9.0 (same day) · **Trigger:** owner's independent review (findings 1–10, ledger IDs R2-01 … R2-10).
**Rules followed:** targeted revision, not a regeneration; valid decisions, ADRs, diagrams and contracts kept; no baseline file modified (15 of 16 `SHA256SUMS.json` entries still match, the 16th is the owner-replaced master prompt; all baseline files keep their 2026-11-22 timestamps); every decision remains **proposed**; no application code written.

## 1. Status per finding

| # | Finding | Status | What changed (main places) | What remains |
|---|---|---|---|---|
| 1 | Evaluation leakage (held-out Recall@10 used for selection) | **Fixed** | Selection reads dev cases only; retrieval, prompt and agent **freezes** (`evaluation_freeze`) must exist before any held-out or all-case run; DB CHECK + runner lock; prompt strategy for M8 also chosen on dev — chunking spec, H §2.2, L §1–§3.4, ADR-0012, E §3.11, F §2.9/§4.9, N EV-U-05/06, EV-I-01, O §2/§3.1/§4, D-25 | — |
| 2 | Archive CIK = first catalogued CIK; accession prefix may be a filing agent | **Fixed** | Explicit resolution contract from header evidence (G §2.1); `submitter_cik` (generated) kept separately, `archive_cik` + status + header artifact + probe audit, URL CHECKs; `filing_header_filer` for every FILER; `filing_issuer.evidence`; co-registrant retrieval via payload `issuer_ids`; citation rules V4/V4a; real SEC examples as tests (agent-filed `0001193125-15-118890`, multi-filer `0001751788-26-000147`) — G, E, F, D, H, ADR-0008, sec policy spec, conventions, N SEC-U-08 etc., evidence E-30/E-31 | Fixtures are recorded at M1 with the CII User-Agent (P-SEC-07); the responses were observed on 2026-11-23 |
| 3 | Corpus freeze needed an index built only at M6 | **Fixed** | Verified source-document count has no index rule (freeze at M5); retrieval readiness of every verified document is an **M6 exit** criterion (`v_corpus_retrieval_readiness`, index-manifest coverage columns); `not_indexed` exclusion removed — G §1/§6.3–6.5, E, corpus spec, F §4.3a, N M5/M6, O | — |
| 4 | Window `end − 365 … end` = 366 dates | **Fixed** | `start = end − 364` (365 dates) in YAML, G algorithm, SQL `ck_window_365_dates`, ADR-0015, D.3, conventions (general trailing-period rule, also applied to the 548-date reporting status and the 1,825-date corpus window), tests AV-U-01 | — |
| 5 | Rule 12b-25: any NT after period end extended the deadline | **Fixed** | Statutory → Rule 0-3 adjusted due → notice deadline = next business day → extension only for a same-period, timely notice with the Part II representation → roll-forward of the extended date; new EDGAR business calendar spec (federal holidays with observance + SEC-announced closures); `late_filing_notice` with parser + reviewer path; 10 boundary vectors — availability spec, calendar spec, G §5.3/5.3.1/5.3.2, E, F, D.3, ADR-0015, N AV-U-05/06/07; E-20 upgraded, E-32…E-34 | Assumptions A-25 (NT period source), A-26 (closure list complete), A-27 (parser hit rate) are verified at M4 |
| 6 | Shared-accession subtraction vs SHA-256 dedupe | **Fixed** | Three explicit levels — accession (planned once), `(accession, document_name)` from headers, SHA-256 after download (earliest kept) — G §6.2/§6.3/§10, corpus spec `planning`, E attribution comment, N REG-U-05 | — |
| 7 | 8-K item 7.01 in the EX-99 condition but not selected | **Fixed** | Condition = items 2.02/8.01 (⊆ selected list); loader invariant CS-U-01; 7.01 offered as a D-10 option | Owner may choose the option (D-10) |
| 8 | "500–2,000" wording vs target and D-11 | **Fixed** | All three baseline wordings quoted unchanged; design keeps ≥ 500 and ≤ 2,000 verified documents, plan 600, applicability confirmed under D-11 — corpus spec `target`, G §6, V-16, D-11, O §1, A §5, N §8 | D-11 stays an owner/mentor decision |
| 9 | D-23 required a separate Linux machine without evaluating Windows + WSL 2 | **Partially fixed** | Host profiles H1 (Windows 11 + WSL 2 + Docker Desktop), H2 (Docker Engine inside WSL 2), H3 (separate Linux host) evaluated in that order with host checks P-HOST-01…10 run from inside a container; Docker Desktop requirements, networking and licensing evidence (E-35…E-38); risks R-27/R-28; A-03; ADR-0016 §9; C.4; N M1/M9 | Reachability of the IIT endpoints from a container on the workstation and the owner's Docker licence/device-policy position can only be measured or confirmed on that machine; D-23 remains open |
| 10 | No ledger for the 68 defects | **Fixed** | `registers/REVIEW_DEFECT_LEDGER.md`: R1-01…R1-68 with location, fix, check and status; R2-01…R2-10; X-01; reconciliation with V-01…V-41 (validation report §4a) | — |

Additional fix found while revising: **X-01** retention rule for API JSON snapshots (E §7).

Baseline re-seal: **prepared, not applied** (owner decision D-38). Change: set the master-prompt value in `SHA256SUMS.json` to `1483c614df8293c6b4479193554821c534dc5c8eb741cfaf2e4571092b33e440`; nothing else. Verified on a scratch copy: all 16 entries then match, and the re-sealed file hashes to `0c2c4a489d55152a716eb355751d9aa5f7119bc4d28c5549dbe66705f60049b1` (validation report §1.2).

## 2. Files modified, added and why

| File | Change | Findings |
|---|---|---|
| `README.md` | version 0.9.1; reading order with new files and counts | 2, 5, 9, 10 |
| `00_CONVENTIONS_AND_GLOSSARY.md` | submitter vs archive CIK; enums ArchiveCikStatus, FilingIssuerEvidence, NtRepresentationStatus, LateNoticeReason, CalendarCoverage, EvaluationFreezeKind; `NT_EXTENSION_NOT_APPLIED`; `not_indexed` removed; error codes SEC_ARCHIVE_*, SEC_FILER_SET_MISMATCH, CITATION_URL_UNVERIFIED, EVAL_*; trailing-period rule, 365-date window, EDGAR business day, deadline terms; glossary | 1, 2, 3, 4, 5 |
| `00_SPECIFICATION_VALIDATION_REPORT.md` | §1.2 re-check and prepared re-seal; V-01, V-08, V-15, V-16, V-29, V-33 updated; E-20 upgraded; E-30…E-38 added; §4a reconciliation with the ledger | 2, 4, 5, 7, 8, 9, 10 |
| `A_EXECUTIVE_SUMMARY.md` | key decisions 5, 6, 14, 16; counts; scope row (500–2,000) | 1, 2, 3, 5, 8, 9 |
| `B_ADRS/README.md` | amended ADRs listed | 1, 2, 5, 9 |
| `B_ADRS/ADR-0008-source-registry-and-lineage.md` | decision 1a archive-CIK resolution; alternatives; 42 tables; verification with real examples | 2 |
| `B_ADRS/ADR-0010-rag-and-qdrant.md` | issuer filters on payload lists (co-registrants) | 2 |
| `B_ADRS/ADR-0012-evaluation-and-observability.md` | protocols on dev-only selection; decision 8 held-out discipline; verification | 1 |
| `B_ADRS/ADR-0015-availability-tiering.md` | rewritten decisions 1–2 (365 dates, Rule 0-3, Rule 12b-25 validation), consequences, verification vectors | 4, 5 |
| `B_ADRS/ADR-0016-deployment-topology.md` | context with Docker/WSL evidence; localhost-bound ports; decision 9 host profiles H1–H3 | 9 |
| `C_C4_DIAGRAMS.md` | C.4 host label and egress note; environments table | 9 |
| `D_SEQUENCE_DIAGRAMS.md` | D.2 archive resolution loop; D.3 window and NT assessment; D.6 V4 wording; D.7.1 Resolving/ArchiveUnresolved states and mapping | 2, 4, 5 |
| `E_DATA_MODEL.md` | ERDs; `filing` archive columns + CHECKs; `filing_issuer.evidence`; new `filing_header_filer`, `late_filing_notice`, `evaluation_freeze`; `evaluation_run.freeze_id` + `ck_heldout_needs_freeze`; window CHECK; `NT_EXTENSION_NOT_APPLIED`; `verified_document_count`; exclusion reasons; index readiness columns; views `v_filing_lineage`, `v_corpus_counts`, `v_corpus_retrieval_readiness`; enums, JSONB, migrations, retention (X-01) | 1, 2, 3, 4, 5, 6 |
| `F_MODULES_AND_CONTRACTS.md` | module map; SecClient CIK semantics; HeaderFiler (was undefined); IngestionPipeline.resolve_archive_cik/fetch_primary; FilingRegistry archive methods; CorpusService; IndexService readiness and payload refresh; AvailabilityService NT methods; FreezeService/EvaluationRunner; Filing, ArchiveCikResolution, FilingRef; §4.3a corpus contracts; ExpectedCoverage + LateNoticeAssessment; RetrievedChunk co-issuers; Citation URL rule; §4.9 evaluation contracts | 1, 2, 3, 5, 6 |
| `G_INGESTION_AND_SOURCE_LIFECYCLE.md` | lifecycle diagram (no freeze↔index cycle); §2.1 archive contract; §4.3, §4.4, §4.9; §5.1 window; §5.3 algorithm, §5.3.1 notices, §5.3.2 vectors; §6 target, windows, three-level planner, verified counting, freeze, §6.5 readiness; §7.1–7.2; §9.2; §10 | 2, 3, 4, 5, 6, 7, 8 |
| `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` | header template; §2.2 dev-only selection, freeze, held-out confirmation, readiness; payload `issuer_ids`/`ciks`/`archive_cik`; filters and attribution; §8.1 URLs from archive CIK and joint filers; V4/V4a | 1, 2, 3 |
| `J_UI_INFORMATION_ARCHITECTURE.md` | availability details (due dates, notice assessment); citation links and joint filers | 2, 5 |
| `L_EVALUATION_AND_OBSERVABILITY.md` | frozen-inputs table with freezes; dev subset text; retrieval cases split; prompt-strategy selection on dev; agent freeze; §3.4 held-out discipline | 1, 3 |
| `M_REPOSITORY_STRUCTURE.md` | business calendar, late notices, archive resolution, freeze modules; calendar config row | 2, 5, 1 |
| `N_TEST_STRATEGY_AND_ACCEPTANCE.md` | SEC-U-07/08, REG-I-04, AV-U-01/05/06/07, REG-U-04/05, CS-U-01, IDX-I-06, IDX-U-07, RET-I-06, CIT-U-01…09, EV-U-05/06, EV-I-01, LIN-01; gates M0, M1, M3, M4, M5, M6, M8, M9; traceability rows | 1–9 |
| `O_MILESTONE_PLAN.md` | scope row; M1, M3, M4, M5, M6, M8, M9 work; critical-path note; §3.1 order inside M6; stop-the-line rules | 1, 2, 3, 5, 8, 9 |
| `P_RISKS_ASSUMPTIONS_DECISIONS.md` | counts, blocking table (D-38 at M0), new risks and assumptions | 9, 10 |
| `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` | ledger item; spec list; risk/assumption ranges; D-10, D-11, D-13, D-23, D-25, D-38 rows; version | 1, 2, 5, 7, 8, 9, 10 |
| `registers/ASSUMPTIONS_REGISTER.md` | A-03, A-09 revised; A-23 closed (verified); A-25, A-26, A-27 added | 2, 5, 9 |
| `registers/RISK_REGISTER.md` | R-13, R-18, R-24 revised; R-27…R-30 added | 1, 2, 5, 6, 9 |
| `registers/UNRESOLVED_DECISIONS_REGISTER.md` | D-10, D-11, D-13, D-23, D-25, D-29 revised; D-38 added | 1, 2, 5, 7, 8, 9 |
| `specs/availability_rules.v1.0.yaml` | window 365 dates; `due_date_rules`; `late_filing_notices` with parser; calendar reference; 548-date status; reason `NT_EXTENSION_NOT_APPLIED` | 4, 5 |
| `specs/chunking_experiments.v1.0.yaml` | `case_partition`, dev-only `selection_rule`, `freeze`, `heldout_confirmation`, serving scope; header template field | 1, 2, 3 |
| `specs/corpus_selection.v1.0.yaml` | target range; 1,824-day offset; EX-99 condition + invariant; `planning.dedupe_levels`; counting rules without index; `retrieval_readiness` | 3, 4, 6, 7, 8 |
| `specs/integration_preflight.v1.0.yaml` | host checks P-HOST-01…10; P-SEC-07 on real examples; host capability flags | 2, 9 |
| `specs/sec_access_policy.v1.0.yaml` | `archive_resolution` section; `{cik_int}` semantics | 2 |
| **added** `specs/edgar_business_calendar.v1.0.yaml` | rule-based federal holidays with observance, SEC EDGAR closures with sources, coverage, test vectors | 5 |
| **added** `registers/REVIEW_DEFECT_LEDGER.md` | traceable ledger | 10 |
| **added** `REVISION_NOTES_0.9.1.md` | this file | all |
| `MANIFEST.sha256.json` | regenerated for 0.9.1 | — |

**Checked and left unchanged** (no affected statement found): ADR-0004, 0005, 0006, 0007, 0009, 0011, 0013, 0014; `I_LANGGRAPH_WORKFLOW.md` (tools read registry data; citation rules live in H); `K_SECURITY_AND_THREAT_MODEL.md` (URL builder and SSRF controls unchanged — archive probes use validated catalogued CIKs and the same host allowlist and rate limiter); `specs/concept_groups`, `eligibility_rules`, `evaluation_errata` (dev-subset flags reused as is), `metric_catalogue`, `trace_schema`.

## 3. Verification performed on the final files

| Check | Result |
|---|---|
| YAML (10 specs) and JSON (errata, manifest) parse | all parse |
| Mermaid lint (block balance, quoting, `;`/`#` in sequence text, ER grammar) | 25 diagrams, 0 problems (one new diagram, O §3.1) |
| Relative Markdown links and backticked package/baseline paths | 0 broken |
| Section references `X §n[.m]` against headings | 0 missing |
| Enum ↔ DDL ↔ contract ↔ spec consistency for every enum touched | identical value sets (incl. 18 availability reasons across conventions, CHECK and YAML) |
| DDL structure (42 tables, 100 statements): balanced parentheses, no trailing commas, FK targets created first, unique constraint names | pass; PostgreSQL is not available in the sandbox, so the DDL was **not executed** — first execution is migration test P-PG-05 at M1 |
| Calendar and Rule 12b-25 vectors recomputed from the YAML specs themselves | 2026 holidays = OPM table; all TV-NT vectors and window examples reproduce |
| Ledger checks (68 R1 + 10 R2 + X-01) | 79 / 79 pass |
| Stale terms (`storage_cik`, `first catalogued`, `− 365 days`, `not_indexed`, `grace_days`, `counted_document_count`, old ranges) | only intentional historical mentions remain |
| Baseline integrity | 15/16 match (master prompt replaced by owner); no baseline file modified |

## 4. Open owner decisions after 0.9.1 (all proposed; default in the register)

| Gate | Decisions | Changed in 0.9.1 |
|---|---|---|
| **M0** | D-38 re-seal `SHA256SUMS.json` (prepared change) | new |
| **M1 — blocking** | D-01 adopt package · D-14 Supabase plan · D-15 Qdrant tier · D-16 observability backend · **D-23 host profile (H1 → H2 → H3), runtime licence/policy, IIT path** · D-29 data-model refinements (incl. 0.9.1 tables) · D-30 Python/dependency policy · D-32 SEC User-Agent identity | D-23, D-29 |
| M2 | D-02 coatings/soaps tier · D-03 category over SIC · D-04 SIC 2891/2800 · D-05 SIC 2840/2842/2844 · D-06 supplemental SICs · D-07 auto-approval · D-08 `us_domiciled` · D-31 review workflow | — |
| M3 | D-10 8-K items and exhibits (7.01 option) | D-10 |
| M4 | D-09 20-F/40-F · D-13 availability parameters and late-notice policy · D-33 thin catalogue UI | D-13 |
| **M5 — blocking** | **D-11 corpus range 500–2,000 (applicability with mentor), window, amendments** · D-12 non-SEC sources | D-11 |
| M6 | D-17 BM25 implementation · D-18 reranker · D-25 grading, split, dev-only selection rules | D-25 |
| M7 | D-19 metric catalogue · D-20 fact-selection policy · D-21 filing-level XBRL · D-36 currency | — |
| M8 | D-24 retention · D-27 read-only tools · D-28 session persistence · D-35 issuer limits · D-37 industry scope | — |
| M9 | D-22 UI access control | — |

## 5. Limits of this revision (stated, not hidden)

* The Windows workstation itself was not inspected: the host checks are specified, not executed (finding 9 is therefore only partially fixed).
* SEC archive behaviour for the examples was observed through the session's fetch tool, not with the CII User-Agent; the exact 4xx status code for the agent paths was not exposed by the tool.
* The eCFR API refused the fetch tool; the CFR text was read on Cornell LII and corroborated by the SEC's Form 12b-25 and C&DIs.
* EDGAR closure completeness before 2024 and after 2026-11-23 is not claimed (A-26).
* Docker licensing applicability to the owner's organisation is not assessed here (not legal advice; D-23 records the owner's confirmation).
