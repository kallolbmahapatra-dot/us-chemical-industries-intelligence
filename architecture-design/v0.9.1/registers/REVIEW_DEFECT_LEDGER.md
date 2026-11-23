# Review Defect Ledger

**Status:** PROPOSED — for owner review. **Package:** 0.9.2. **Date:** 2026-11-23.

## 1. Why this ledger exists and how it reconciles with V-01 … V-41

The summary that accompanied package 0.9.0 said that 68 inconsistencies had been found and fixed, but the package contained no list of them; it only contained the 41 baseline findings V-01 … V-41. The two numbers describe **different populations**:

| Population | IDs | What was reviewed | Where recorded |
|---|---|---|---|
| Baseline validation findings | V-01 … V-41 | the baseline documents (`docs/`, `config/`, `reports/`, `prompts/`) | `00_SPECIFICATION_VALIDATION_REPORT.md` §2 |
| Round-1 package defects | **R1-01 … R1-68** | the architecture package draft itself, by an independent internal review (one reviewing agent, 24 Mermaid diagrams and all files read) before 0.9.0 was delivered; numbering = the review's own item numbers #1 … #68 | this ledger, §2 |
| Round-2 package defects | **R2-01 … R2-10** | package 0.9.0, by the owner's independent review | this ledger, §3 |
| Found during the 0.9.1 revision | **X-01** | — | this ledger, §4 |
| Round-3 package defects | **C-06 … C-08** | package 0.9.1, by the owner's independent review | this ledger, §5 |

No R1 item is a restatement of a V item; where a package defect touches a baseline finding, the column "V" names it. The 0.9.0 summary should have published this list; it is published now.

**Verification method.** Every row was re-checked against the 0.9.1 files on 2026-11-23 with a scripted check per row (string or YAML/JSON assertions over the files named in the "Fix (where)" column; the check text is the "Verified by" column). All 68 R1 checks, the 10 R2 checks and the X-01 check pass. Status values: **Fixed** (fix present and verified), **Fixed — superseded** (fixed in 0.9.0, then changed again by a later item that is itself fixed), **Partially fixed** (design done, a measurement or decision outside this package remains), **Unresolved**.

## 2. Round 1 — internal review of the 0.9.0 draft (fixed before delivery, re-verified in 0.9.1)

| ID | Category | Defect (as reported) | Fix (where) | Verified by | V | Status |
|---|---|---|---|---|---|---|
| R1-01 | Enums | E §4 claimed every status column was enumerated in conventions §3, but 17 run/session/evaluation enums were missing | conventions §3.6b; E §4 pointer | §3.6b lists StorageLocationStatus … RelationshipBasis | V-07 | Fixed |
| R1-02 | Enums | `GROSS_PROFIT_MISMATCH` used by the metric catalogue but not a `WarningCode` | conventions §3.6a; J §6 | code present in both | — | Fixed |
| R1-03 | Enums | `CorpusExclusionReason` had no value for unverified, superseded or quarantined documents | conventions §3.3; E §3.8 CHECK | values present in both | — | Fixed — superseded: R2-03 removed `not_indexed` in 0.9.1 |
| R1-04 | Enums | `ArtifactType` lacked candidate manifest and preflight report; bulk ZIP status unclear | conventions §3.3; E §3.4 CHECK | types present; "ZIP never registered" | — | Fixed |
| R1-05 | DDL | `business_category` and `failure_reasons` had no CHECK | E §3.3, §3.5 | two CHECKs + `<@ ARRAY` | V-07 | Fixed |
| R1-06 | DDL | `expected_policy_outcome` CHECK allowed undefined `abstain_if_missing` | E §3.11 | CHECK = answer, refuse, refuse_or_cited_answer | V-17 | Fixed |
| R1-07 | Errata | errata used `inst_latest`, not a `PeriodSpec.kind` | errata overlay; conventions §3.4 `latest_instant` | no `inst_latest`; `latest_instant` defined | V-19 | Fixed |
| R1-08 | Codes | ADR-0009 used lower-case `requires_filing_level_xbrl` | ADR-0009 | canonical code only | — | Fixed |
| R1-09 | Enums | `10-K405/A` missing from the 10-K form family | conventions §3.3 | listed | — | Fixed |
| R1-10 | Enums | "unsectioned" listed as a confidence level | H §1.3 | extraction method `unsectioned`, confidence `low` | — | Fixed |
| R1-11 | Enums | clarification outcome had no `RunStatus`, so it would count as a refusal | conventions §3.6; E §3.10 | `needs_clarification`, excluded from refusal metrics | — | Fixed |
| R1-12 | Codes | `RELATIONSHIP_PROPOSED` used by the review view but not in the reason-code list | eligibility rules spec | code listed | — | Fixed |
| R1-13 | Columns | quarantined filings and the `Superseded` state had no column mapping | E §3.4 `quarantined_at`, `quarantine_reason`; D.7.1 mapping | columns + mapping text | — | Fixed |
| R1-14 | Columns | catalogue view/contract lacked amendment counts, dates, coverage, listing status needed by J | E §3.12 `v_catalogue`; F §4.2 `CatalogueEntry` | fields present in both | — | Fixed |
| R1-15 | Columns | `evaluation_run` had no `prompt_versions` | E §3.11 | column present | — | Fixed |
| R1-16 | Columns | `evaluation_case` could not store `binding_requirements` and per-case notes | E §3.11 | `binding_requirements`, `errata_notes` | V-17, V-19 | Fixed |
| R1-17 | Contracts | `Citation` required filing fields that catalogue evidence cannot have; fact cardinality mismatch | F §4.7; E `ck_evidence_ref` | optional per kind; single `fact_id` | — | Fixed |
| R1-18 | Contracts | metric-on-metric inputs (`total_debt_v1`) had no representation | E §3.7 `input_calc_id` + `ck_one_input` | present | — | Fixed |
| R1-19 | Contracts | `FinancialFact.value` vs column `value_numeric` | F §4.5 | `value_numeric` | — | Fixed |
| R1-20 | Contracts | `AvailabilityResult` names and shapes differed from `availability_run` | F §4.4; E §3.5 | `*_consistency_status`, list-shaped coverage, DownloadTest keys | — | Fixed |
| R1-21 | Contracts | non-null contract fields vs NULLs from LEFT JOINs; INNER JOIN dropped all-failed issuers | E §3.12 views | COALESCE; `latest_any LEFT JOIN latest_ok` | — | Fixed |
| R1-22 | Contracts | quote limit 300 (F, H) vs 400 (E) | E §3.10; F §4.7 | ≤ 300 in both | — | Fixed |
| R1-23 | Contracts | E §5.1 named an exception as validating model; `ToolCallSummary` vs `ToolCallRecord` | E §5.1 | `ErrorPayload`, `ToolCallRecord` | — | Fixed |
| R1-24 | Identifiers | filing index URL lacked the accession directory, so every citation failed V4 | G §2; sec policy `filing_index_page` | `{cik_int}/{accession_nodash}/{accession}-index.html` | — | Fixed (the `{cik_int}` is now the verified archive CIK, R2-02) |
| R1-25 | Parameters | G §5.5 optional groups differed from the spec (18 vs 21) | G §5.5 | list equals spec; denominator 21 | V-14 | Fixed |
| R1-26 | Names | capability flag `json_mode_supported` vs `json_mode` | conventions §7 | `chat.json_mode` only | — | Fixed |
| R1-27 | Specs | H §11.1 example and metric catalogue had different structures (definition hash ambiguity) | metric catalogue spec; H §11.1 | every metric has `definition`; `defaults`; op `rule` listed | — | Fixed |
| R1-28 | Identifiers | experiment index id had four segments | chunking spec; H §2.2 | `c{n}_expv1_{alias}` | — | Fixed |
| R1-29 | Errata | metric `eval_cases` and errata `metric_ids` disagreed (044, 062, 039) | errata overlay; metric catalogue | every metric's eval case binds that metric (0 violations) | V-19 | Fixed |
| R1-30 | Names | D used names absent from F (EligibilityEngine, ResearchService.ask, `cik_int` outside URL builder) | D.1, D.2, D.4 | F names only | — | Fixed |
| R1-31 | Names | redaction placeholder differed between K and the trace schema | K §7; trace schema | `[REDACTED:{kind}]` in both | — | Fixed |
| R1-32 | Citations | SEC link always pointed to the primary document, wrong for EX-99/EX-13 chunks | H §8.1 | chunk's own `sec_document_url` | — | Fixed |
| R1-33 | Names | prompt reference format differed (E vs I, trace schema) | E; conventions §6 | `{prompt_id}@{version}#{sha256}` | — | Fixed |
| R1-34 | Text | disclaimer wording differed between I and J | I; J | identical text | — | Fixed |
| R1-35 | Naming | naming rules broken by several names | conventions §6; L | `CII_TRACE_CONTENT_POLICY`, versioned config pattern, runtime files, prompts | — | Fixed |
| R1-36 | Limits | industry bindings "3-6" > selection cap 5; `per_issuer_min` unreachable for 12 issuers | errata overlay; F §5 | "3-5"; `final_k = min(max(8, 2 × n), 24)` | V-19 | Fixed |
| R1-37 | Limits | tool-call id pattern allowed 11 calls vs cap 8; step ids vs max steps | F §4.8; E §3.10 | `^(s[1-6]r?\|b1\|c[1-2])$`; counting rule | — | Fixed |
| R1-38 | Arithmetic | G §3.3 request formula vs example (1,800) and ADR-0014 | G §3.3; ADR-0014 | 2 N … 4 N → 600–1,200; ADR "2–4 N" | — | Fixed |
| R1-39 | Display | ratio display rules contradicted the metric catalogue | conventions §5; H | display per `output.display` | — | Fixed |
| R1-40 | Allowlist | F default exhibit allowlist was a fixed EX-99.1–99.3 list | F §2.3 `IngestOptions` | `^EX-99(\.[0-9]+)?$` | — | Fixed |
| R1-41 | Duplicate | the 300 vs 400 quote limit (same as R1-22) | — | R1-22 | — | Fixed (duplicate of R1-22) |
| R1-42 | ADR vs design | ZIP pre-filter could drop known/nominated CIKs and supplemental SICs | ADR-0006 §1.3; G §4.1 | known and nominated CIKs always parsed | V-04 | Fixed |
| R1-43 | ADR vs design | industry retrieval per issuer contradicted D-37 and the tool cap | H §5 | one retrieval across the scope, `per_issuer_min = 1` | — | Fixed |
| R1-44 | Module rules | import-linter contracts could not pass (payload types in `cii.sec`, preflight in platform, public-API rule) | F §2.2; M §3 | `cii.contracts.sec_payloads`; `tools/check_public_api.py`; preflight in `app_services` | V-31 | Fixed |
| R1-45 | ADR vs design | ADR-0007 CSV column names differed from G §4.8 | ADR-0007 | `decision_classification`, … | V-37 | Fixed |
| R1-46 | ADR vs design | corpus manifest export path violated content addressing | G §6.4 | content-addressed blob + git copy | — | Fixed |
| R1-47 | ADR vs design | ADR-0012 said policy cases get `required_evidence = []` (frozen field) | ADR-0012 §2 | `effective_required_evidence = []` | V-17 | Fixed |
| R1-48 | ADR vs design | ADR-0015 applied `insufficient_history` unconditionally | ADR-0015 §2 | only when not overdue | V-14 | Fixed (kept in the 0.9.1 rewrite) |
| R1-49 | ADR vs design | ADR-0015 Tier B omitted "smoke-tested" | ADR-0015 §4 | "downloadable and smoke-tested" | V-14 | Fixed (kept in the 0.9.1 rewrite) |
| R1-50 | ADR vs design | ADR-0011 loop guard said abstain; I §4.6 strips or abstains | ADR-0011 §6 | strip or abstain | — | Fixed |
| R1-51 | Cross-refs | README assumption range differed from the register | README | A-01 … A-27 equals the register (0.9.1) | — | Fixed |
| R1-52 | Cross-refs | V-29 pointed to the wrong spec for the exhibit allowlist | validation report V-29 | corpus selection spec | V-29 | Fixed |
| R1-53 | Cross-refs | wrong evidence ids for Company Facts and index pages | F §2.2; H §10.1 | E-03/E-04/E-17, E-29; (E-01, E-04) | — | Fixed |
| R1-54 | Cross-refs | errata ERR-05 cited a decision as a finding | errata overlay | finding is a V-nn | V-17 | Fixed |
| R1-55 | Cross-refs | M omitted D-08 from the eligibility approvals | M §4 | D-02…D-08 | — | Fixed |
| R1-56 | Cross-refs | K and N referred to each other for the security tests | K §10; N §6 | K defines, N schedules | — | Fixed |
| R1-57 | Cross-refs | F cited O §3 for gates | F | O §2 | — | Fixed |
| R1-58 | Labels | IIT reranking capability stated as fact | ADR-0010 | "no reranking endpoint is in scope" **[B]** | — | Fixed |
| R1-59 | Labels | NT extension days cited secondary sources as if confirmed | G §5.3; ADR-0015 | 0.9.0: labelled [A-23]; 0.9.1: verified [C] (E-32), A-23 closed | — | Fixed — superseded by R2-05 |
| R1-60 | Labels | "≤ 8B" without [B] | A, C, I, ADR-0011, ADR-0013 | [B] present in all five | — | Fixed |
| R1-61 | Labels | bulk republish time without [C] | ADR-0015 §7 | **[C]** | — | Fixed |
| R1-62 | Labels | SEC field and format claims without labels | G §3.6, §4.6; eligibility spec | [C] (E-16), [A-24] | V-27 | Fixed |
| R1-63 | Labels | unlabelled volume claims in ADR-0004/0005/0006/0009 | those ADRs | claims removed | — | Fixed |
| R1-64 | Labels | vendor quotas without [C] | E §7; D-14, D-15; R-05, R-06 | [C] with evidence ids | V-24, V-35 | Fixed |
| R1-65 | Security | admin retry/cancel needed UPDATE that `cii_app` lacks | E §3.13; J §9 | retry/cancel via CLI; admin page read-only | V-25 | Fixed |
| R1-66 | Contracts | `register_original` could not register API snapshots or ZIP entries | F §2.4 | `register_original_bytes` | — | Fixed |
| R1-67 | Sequences | D.4 persisted steps and evidence after the graph, contradicting I | D.4 | `query_step` per node; `finalize` writes `answer_evidence` | — | Fixed |
| R1-68 | Diagrams | C.3 missed evaluation→catalogue, finance→platform, retrieval→guardrails | C.3; F §1 | edges present | — | Fixed |

## 3. Round 2 — owner review of 0.9.0 (fixed in 0.9.1)

| ID | Finding | Fix (where) | Verified by | Status |
|---|---|---|---|---|
| R2-01 | **Evaluation leakage**: chunker selection used held-out Recall@10 | chunking spec (`selection_rule.cases: dev`, `freeze`, `heldout_confirmation`); H §2.2 steps 3–8; L §1, §2, §3.1–3.4 (prompt strategy also chosen on dev); ADR-0012 decisions 3 and 8; E §3.11 `evaluation_freeze`, `evaluation_run.freeze_id`, `ck_heldout_needs_freeze`; F §2.9, §4.9; conventions (EvaluationFreezeKind, EVAL_* codes); N EV-U-05/06, EV-I-01, M6/M8 gates; O §2, §3.1, §4; D-25; R-13 | spec selection reads dev only; DB/runner lock; tests and gates present | Fixed |
| R2-02 | **Archive CIK**: `storage_cik` = first catalogued CIK; accession prefix may be a filing agent | G §2.1 (resolution contract), §4.3, §4.9, §7.1; E §3.4 (`submitter_cik`, `archive_cik`, status, header artifact, attempts, URL CHECKs, `filing_issuer.evidence`, `filing_header_filer`); F §2.2–2.4, §4.3, §4.7; D.2, D.6, D.7.1; ADR-0008 1a; H §4.2–4.3, §8.1, V4/V4a; sec policy `archive_resolution`; conventions §2.1, codes; A-09; R-18, R-29; evidence E-30, E-31; tests SEC-U-08 (agent-filed `0001193125-15-118890`, multi-filer `0001751788-26-000147`), REG-I-04, RET-I-06, IDX-U-07, CIT-U-04/09, LIN-01; P-SEC-07. Sub-fixes found while doing it: payload held a single `issuer_id` (co-registrant filings were retrievable for one issuer only) → `issuer_ids`/`ciks` lists; header SIC observation now taken from each issuer's own FILER section | no `storage_cik` left; contract, columns, tests and evidence present | Fixed (real-response fixtures are recorded at M1 with the CII User-Agent; the responses were observed on 2026-11-23) |
| R2-03 | **Corpus freeze ↔ index circularity** | G §1 diagram, §6.3 (no index rule), §6.4 (freeze needs no index), §6.5 (readiness at M6); E §3.8 `verified_document_count`, `not_indexed` removed, §3.9 readiness columns, §3.12 `v_corpus_retrieval_readiness`; corpus spec `retrieval_readiness`; F §4.3a, §2.7; conventions; N M5/M6 gates, REG-U-04, IDX-I-06; O §2, §3 | rule removed; view and gates present | Fixed |
| R2-04 | **366-date window** | availability spec `window` (365 dates, offset 364); G §5.1; E `ck_window_365_dates`; ADR-0015 §1; conventions §4 (general trailing-period rule, also applied to the 548-date reporting status and the 1,825-date corpus window); D.3; J; N AV-U-01; V-15 | `end − start = 364` everywhere | Fixed |
| R2-05 | **Rule 12b-25**: any NT after period end extended the deadline | availability spec `due_date_rules`, `late_filing_notices`; new `specs/edgar_business_calendar.v1.0.yaml`; G §5.3, §5.3.1, §5.3.2 (TV-NT-01 … 10), §7.2; E `late_filing_notice`, reason `NT_EXTENSION_NOT_APPLIED`; F §2.1, §4.4; D.3; ADR-0015; conventions §3.2, §4; J; N AV-U-05/06/07; A-23 closed, A-25 … A-27; R-30; D-13; evidence E-32 … E-34 | adjusted due, notice deadline, representation and roll-forward all specified and tested | Fixed (NT period source, closure-list completeness and parser hit rate are assumptions A-25 … A-27, verified at M4) |
| R2-06 | **Dedupe**: planner subtracted shared accessions from a document count | G §6.2 (three levels), §6.3 rule 6, §10; corpus spec `planning.dedupe_levels`; E `corpus_document.issuer_id` attribution; F §2.4, §4.3a; N REG-U-05 | old formula removed; levels and test present | Fixed |
| R2-07 | **8-K item 7.01** in the EX-99 condition but not selected | corpus spec (`when_items_any: [2.02, 8.01]`, invariant); G §6.2, §6.3, §7.2; D-10 (7.01 as an option); V-29; N CS-U-01 | condition ⊆ selected items | Fixed |
| R2-08 | **500–2,000 wording** vs target and D-11 | corpus spec `target` (min 500, max 2,000, plan 600, applicability); G §6 intro; V-16; D-11; O §1; A §5; N §8; R-24 | requirement wording quoted unchanged; range kept | Fixed (applicability stays an owner/mentor decision, D-11) |
| R2-09 | **D-23**: separate Linux host required without evaluating Windows + WSL 2 | ADR-0016 §9 (H1/H2/H3), context with evidence E-35 … E-38; preflight `host` checks P-HOST-01 … 10; C.4; D-23; A-03; R-27, R-28; N M1/M9; O §2, §4; V-33 | evaluation framework and evidence present | **Partially fixed** — whether IIT endpoints are reachable from a container on the workstation, and whether Docker Desktop may be used under the owner's licence/device policy, can only be measured or confirmed on that machine (P-HOST-04/05/06); D-23 stays open |
| R2-10 | **No 68-item ledger** | this file; validation report §4a; README; P; Q | file present and every row verified | Fixed |

## 4. Found during the 0.9.1 revision

| ID | Defect | Fix (where) | Verified by | Status |
|---|---|---|---|---|
| X-01 | Retention of API JSON snapshots (submissions, Company Facts) was undefined; nightly refreshes would grow storage without bound (R-06) | E §7 new row: snapshots stored with retention class `operational_log`, kept while referenced (facts, retained availability runs, issuer pointer, frozen manifests, evaluation), else deleted 30 days after retrieval | row present | Fixed |

## 5. Round 3 — owner review of 0.9.1 (fixed in 0.9.2)

| ID | Finding | Fix (where) | Verified by | Status |
|---|---|---|---|---|
| C-06 | **Rule 12b-25 representation parser too permissive (blocking):** any checked marker in Part II treated as sufficient for extension; Rule 12b-25(b)(2) requires both the REP_EFFORT and REP_FILING_WITHIN representations | availability spec parser v2 (`nt_part2@2.0.0`) with per-representation validation; G §5.3.1 assess_late_notice pseudocode updated for `all_checked`/`partial_checked`; E `late_filing_notice.representation_status` enum expanded, `representation_detail` JSONB added; F `RepresentationCheck` contract, `LateNoticeAssessment.representation_detail`; ADR-0015 decision 2; conventions `NtRepresentationStatus`/`LateNoticeReason`/`AvailabilityReason`; N AV-U-06 (TV-NT-11…15), AV-U-07, AV-U-08 | per-representation enum values match across conventions, DDL CHECK, YAML spec and F contracts; composite outcome `all_checked` required for extension; boundary tests TV-NT-11 (both checked), TV-NT-12 (only REP_EFFORT), TV-NT-13 (only REP_FILING_WITHIN), TV-NT-14 (neither), TV-NT-15 (undetermined) all specified | Fixed |
| C-07 | **Archive-CIK candidate list has no stable ordering:** `filing_issuer` query producing the candidate set L had no explicit `ORDER BY`, so multi-filer submissions could select a different `archive_cik` when database result ordering changed | G §2.1 candidate order: `ORDER BY cik ASC` made explicit on the `filing_issuer` query; idempotent re-run guarantee documented (verified result never re-probed); F §2.4 `archive_candidates` docstring; ADR-0008 decision 1a and alternatives; E §3.4 `archive_resolution_attempts` comment; N SEC-U-08 (e) deterministic selection test | `ORDER BY cik ASC` present in G §2.1, F §2.4 and E §3.4; idempotent guard present in G §2.1; ADR-0008 alternatives row updated; test (e) specifies reversed-order input producing the same `archive_cik` | Fixed |
| C-08 | **Evaluation freeze enforcement boundary unclear for custom selections:** `ck_heldout_needs_freeze` only covers `heldout`/`all` case_selection; custom lists with held-out cases enforced at application level only, but this was not explicitly documented | L §3.4 held-out discipline row: enforcement boundary documented (CHECK cannot inspect a list against another table); E §3.11 `ck_heldout_needs_freeze` comment expanded (C-08); F §2.9 `EvaluationRunner.run` docstring: custom-list enforcement, role restriction; N EV-U-05: bypass test added (direct INSERT succeeds at DB level, runner rejects; `cii_app` role lacks INSERT) | boundary documented in L, E, F; role restriction stated; test covers both DB-level acceptance and runner rejection | Fixed |
