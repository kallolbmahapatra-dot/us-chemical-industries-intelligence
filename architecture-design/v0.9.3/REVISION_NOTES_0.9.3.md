# Revision Notes — Package 0.9.3

**Date:** 2026-11-23 · **Revises:** package 0.9.2 (`../v0.9.2/`, read-only) · **Trigger:** owner's 0.9.3 instruction "Final Targeted Corrections and Independent Validation" (findings C-05 … C-13).
**Rules followed:** targeted correction, not a redesign; `../v0.9.1/`, `../v0.9.2/`, the root baseline files, `../../architecture-design-0.9.2.zip` and the historical manifests untouched; every decision and ADR remains **proposed**; no approval, test result or external verification is claimed that did not happen; no application code (`cii/`) written — the executable files added are reference models, tests and tools of the architecture package.
**Not an independent review.** The corrections and the checks below were made by the same author. An independent review is still required (Q §2.1).

## 1. Status per finding

| Finding | Root cause | Correction | Tests | Evidence | Status |
|---|---|---|---|---|---|
| **C-05** Rule 12b-25 algorithm — a notice treated as sufficient evidence of the extension. *Source: the owner's 0.9.3 instruction; not in the 0.9.2 ledger (D-40).* | G §5.3.1 (0.9.2) encoded Rule 12b-25(b)(1) and (b)(2)(i)-(ii) but not (b)(2)(iii) — the report must actually be filed within the extension; `regulatory_due` became the extended date for any timely, checked notice; one `LateNoticeReason` mixed notice existence, representations, completeness and outcome | Six separate dimensions — notice presence, REP_EFFORT, REP_FILING_WITHIN, evidence completeness (gaps), report filing outcome, final `LateNoticeOutcome` — with a fixed precedence; extension only for `extension_pending` (provisional) and `extension_satisfied`; `extension_not_satisfied` for misleading representations; operational grace anchored on the extended date only for relied-on notices (G §5.3, §5.3.1, §5.3.2; availability spec v1.1 `classification`; conventions; F §4.4; ADR-0015 decision 2; J; D.3) | `tests/test_rule_12b25.py`: TV-NT-01 … 28 (incomplete, contradictory, misleading cases incl.), AV-U-09 property test (756 combinations), calendar vectors — 787 passed; mutants M09 – M11 killed | `evidence/test_reference_models.txt`, `evidence/mutation_check.txt` | **FIXED_AND_TESTED** (reference model) |
| **C-06** Part II checkbox parsing and representation association | Unrestricted nearest-marker heuristic: the official single box (E-32) was associated with both anchors (`all_checked` from one marker); the REP_EFFORT anchor also matches the Part II preamble; Part IV / cover boxes could enter an unbounded scope; G cited E-32 for per-representation boxes although E-32 records one box; the 0.9.2 enum change left `manual_checked`, `manual_not_checked`, `not_checked`, `checked` in G, E §4, D.3, ADR-0015 and A-27 | Parser `nt_part2@3.0.0`: bounded scope (Part II … Part III headings, exactly once), statements by labels (a)/(b)/(c) with keyword validation (references like "Rule 12b-25(b)" excluded), ≤ 8-character positional association with no nearest-marker search, layouts `per_statement` / `single_box` / `unrecognized`, per-statement `RepresentationEvidenceStatus`, joint `NtRepresentationStatus` v3 by a fixed table; a checked single box is `group_marked` (review, D-39), never `both_marked`; `undetermined` and `contradictory` explicit (spec v1.1; E §3.5, §4; F §4.4; conventions; G §5.3.1 incl. E-32 correction; ADR-0015; D.3; A-27, A-28) | `tests/test_nt_part2_parser.py`: the ten required cases (both; first only; second only; neither; unrelated checked box; ambiguous; contradictory; missing/malformed markers; multiple nearby statements; positional boundaries at 8/9 characters before and after the label) plus single-box, determinism and a regression proof of the 0.9.2 rule — 34 passed; mutants M05 – M08 killed | same | **FIXED_AND_TESTED** (reference model, synthetic fixtures; recorded NT fixtures at M4); single-box acceptance **REQUIRES_OWNER_DECISION** (D-39; safe default in place) |
| **C-07** Archive-CIK candidate selection | Ordering delegated to an SQL `ORDER BY` (database/collation-dependent); transient probe failures unspecified, so a fluke could change the chosen CIK; SEC-U-08 (e) used the self-filed submission, where the submitter is first by rule — it could not detect an ordering defect; no stored provenance | Pure application-side ordering from the *set* of links: submitter if linked, others by integer value, submitter last if unlinked; validation with recorded exclusions (`invalid_cik`, `duplicate`, `known_non_filer_submitter`); selection = first accepted after only definitive rejections; transient failures abort the attempt; provenance (`filing.archive_candidates`, attempts with ordinals); agent never accepted (must be a header FILER) (G §2.1; SEC access policy spec v1.1; E §3.4; F §2.4, §4.3; conventions; ADR-0008 1a; D.2) | `tests/test_archive_cik.py`: 2- and 3-candidate selection over all permutations and 200 shuffled orders with duplicates and unpadded spellings (identical CIK and provenance), agent exclusion, duplicates, empty set, invalid candidates, integer order, transient abort, header mismatch, idempotence — 26 passed; mutants M01 – M04 killed | same | **FIXED_AND_TESTED** (reference model, simulated probes; recorded fixtures at M1) |
| **C-08** Database-enforced evaluation freeze | The freeze was enforced in `EvaluationRunner` only; 0.9.2 granted `cii_worker` full privileges on every table and documented that a direct `custom` held-out insert succeeds; the role model was comments only — reproduced on PostgreSQL 16: the worker inserts held-out runs/results, flips the split, rewrites and deletes freezes and terminal runs, truncates | Executable role model (E §3.13, new role `cii_eval`); migration `0014_evaluation_freeze_enforcement` (E §3.14): guard triggers for every role incl. the owner (held-out lock on stored `case_ids` for every selection; frozen-field/kind/version matching; sealed case set; immutable freezes, packs, frozen golds/bindings and terminal runs; append-only grades; TRUNCATE blocked; evaluation agent records protected by RESTRICTIVE RLS), audit log, database-computed digests (tamper evidence), preconditions, fail-closed downgrade; E §3.11 columns; error codes `CIE01 … CIE06`; F §2.9, §4.9; L §3.4; ADR-0005, ADR-0012; K T-18, SEC-T-15; N EV-U-05, EV-I-02; preflight P-PG-04/06; A-29; R-31 | `tests/db/test_evaluation_freeze_db.py` (127 passed; 172 recorded attempts as `cii_worker`, `cii_app`, `cii_eval`, `cii_migrator`; 0 mismatches) and `tests/db/test_v092_bypass_reproduction.py` (3 passed — the defect is real) on PostgreSQL 16.15 | `evidence/test_db_enforcement.txt`, `evidence/c08_db_attempt_matrix.json`, `evidence/c08_privilege_snapshot.txt` | **FIXED_AND_TESTED** (local PostgreSQL 16.15; target Supabase not tested — A-29) |
| **C-09** | — | — | — | source not located (§3) | **BLOCKED** (D-40) |
| **C-10** | — | — | — | source not located | **BLOCKED** (D-40) |
| **C-11** | — | — | — | source not located | **BLOCKED** (D-40) |
| **C-12** | — | — | — | source not located | **BLOCKED** (D-40) |
| **C-13** | — | — | — | source not located | **BLOCKED** (D-40) |

Observations in the areas the instruction names for C-09 … C-13 (enumeration consistency, approval-checklist versioning, archive-CIK test quality, Windows ZIP path portability, canonical revision evidence) and other validation findings are listed, unnumbered and with their own disposition, in `VALIDATION_REPORT_0.9.3.md` §7. They are **not** presented as C-09 … C-13.

## 2. Files changed and why

| File | Change | Findings |
|---|---|---|
| `README.md` | rewritten for 0.9.3: scope, baseline, findings, open decisions, validation status, non-approval, manifest convention | all |
| `00_CONVENTIONS_AND_GLOSSARY.md` | Rule 12b-25 enums v3 (`NtRepresentationStatus`, `RepresentationEvidenceStatus`, `Part2Layout`, `NoticePresence`, `ReportFilingOutcome`, `EvidenceCompleteness`, `LateNoticeOutcome`), `ArchiveCandidateSource`, `ArchiveProbeOutcome`, `CaseSelection` note, `EVAL_*` codes with SQLSTATEs, deadline terms, glossary | C-05 … C-08 |
| `00_SPECIFICATION_VALIDATION_REPORT.md` | header note; three renamed spec file names; no finding or evidence changed | — |
| `A_EXECUTIVE_SUMMARY.md` | status line (still said 0.9.1 in 0.9.2), decision 6 wording, counts | C-05, C-06 |
| `B_ADRS/ADR-0005-…` | role `cii_eval` | C-08 |
| `B_ADRS/ADR-0008-…` | decision 1a: application-side integer ordering, transient abort, provenance, agent exclusion; verification SEC-U-08 (e)–(k); table count | C-07 |
| `B_ADRS/ADR-0012-…` | decision 9 database-enforced freeze; alternatives; verification EV-I-02 | C-08 |
| `B_ADRS/ADR-0013-…`, `B_ADRS/ADR-0016-…` | renamed preflight spec reference only | — |
| `B_ADRS/ADR-0015-…` | decision 2 evidence classification and parser v3; alternatives; verification TV-NT-01 … 28, AV-U-07 … 09 | C-05, C-06 |
| `B_ADRS/README.md` | list of 0.9.2 / 0.9.3 amendments | — |
| `D_SEQUENCE_DIAGRAMS.md` | D.2 candidate ordering and transient branch; D.3 parser v3 and classification; participant alias `PAR` → `PSR` (Mermaid keyword clash, pre-existing) | C-05 … C-07 |
| `E_DATA_MODEL.md` | header; table inventory (43); `filing.archive_candidates`; `late_filing_notice` v3; evaluation columns (`case_ids`, `frozen_fields`, freeze versions/digests, `evidence_pack.freeze_id`); executable §3.13; new §3.14 (migration 0014 + downgrade); §4 enum table (was stale); §5.1 JSONB rows; §6 order; §7 retention; ERD | C-05 … C-08 |
| `F_MODULES_AND_CONTRACTS.md` | `CONTRACT_VERSION` 2.0.0; `archive_candidates` → `ArchiveCandidatePlan`; `ArchiveProbe`, `ArchiveCikResolution`; `LateNoticeAssessment` v3, `RepresentationCheck` v3, `Part2Evidence`, `LateFilingNoticeRecord`; `FreezeService`, `EvaluationRunner`, `FreezeSpec`, `EvaluationFreezeRecord`, `EvalRunSpec` | C-05 … C-08 |
| `G_INGESTION_AND_SOURCE_LIFECYCLE.md` | header; §2.1 contract; §5.3 pseudocode and reason codes; §5.3.1 algorithm, parser v3, review; §5.3.2 vectors TV-NT-01 … 28 | C-05 … C-07 |
| `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` | §2.2 step 7: database guard wording | C-08 |
| `J_UI_INFORMATION_ARCHITECTURE.md` | late-notice display incl. outcome and "not a legal determination" label | C-05 |
| `K_SECURITY_AND_THREAT_MODEL.md` | assets, T-18, database controls, SEC-T-15 | C-08 |
| `L_EVALUATION_AND_OBSERVABILITY.md` | header; §3.4 held-out discipline database-enforced; frozen data rule; no exception mechanism | C-08 |
| `M_REPOSITORY_STRUCTURE.md` | renamed spec references; SEC-T-15 | — |
| `N_TEST_STRATEGY_AND_ACCEPTANCE.md` | AV-U-06 … 09, SEC-U-08 (e)–(k), EV-U-05, EV-I-02, PKG-V-01 … 06, SEC-T-15, M6 gate, traceability | C-05 … C-08 |
| `O_MILESTONE_PLAN.md` | stop-the-line row: database guards | C-08 |
| `P_RISKS_ASSUMPTIONS_DECISIONS.md` | counts, ledger scope, assumptions table | — |
| `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` | checklist version 0.9.3 (0.9.2 copy still asked for 0.9.1), round-4 and independent-review items, D-39 … D-41, D-13 wording, counts | all |
| `registers/REVIEW_DEFECT_LEDGER.md` | §1 population row; §5 C-06 … C-08 marked reopened; new §6 round 4 | all |
| `registers/UNRESOLVED_DECISIONS_REGISTER.md` | D-13 revised; D-39, D-40, D-41 added; D-29 table count | C-05, C-06, C-09 … C-13 |
| `registers/RISK_REGISTER.md` | R-31, R-32, R-33 | C-06, C-08 |
| `registers/ASSUMPTIONS_REGISTER.md` | A-27 wording; A-28, A-29 | C-06, C-08 |
| `specs/availability_rules.v1.0.yaml` → **`specs/availability_rules.v1.1.yaml`** | version 1.1.0; `due_date_rules` (regulatory due, operational anchor); `late_filing_notices.classification`; `representation_parser` v3; reason texts | C-05, C-06 |
| `specs/sec_access_policy.v1.0.yaml` → **`specs/sec_access_policy.v1.1.yaml`** | version 1.1.0; `archive_resolution` inputs, validation, ordering, selection, transient abort, provenance | C-07 |
| `specs/integration_preflight.v1.0.yaml` → **`specs/integration_preflight.v1.1.yaml`** | version 1.1.0; P-PG-04 roles; new P-PG-06 evaluation guards | C-08 |
| **added** `REVISION_NOTES_0.9.3.md`, `VALIDATION_REPORT_0.9.3.md` | this file; evidence report | all |
| **added** `reference/cii_ref/*.py` | executable reference models (calendar, Rule 12b-25 classification, Part II parser, archive-CIK selection) | C-05 … C-07 |
| **added** `tests/*.py`, `tests/db/*.py` | reference-model tests; PostgreSQL adversarial tests; 0.9.2 reproduction | C-05 … C-08 |
| **added** `sql/*.sql` | generated from E §3 (15 files) | C-08 |
| **added** `tools/*` | `validate_package.py`, `extract_sql.py`, `build_release.py`, `zip_portability.py`, `mutation_check.py`, `check_mermaid.py`, `baseline_identity.py`, `run_validation.sh` | all |
| **added** `evidence/*` | logs and JSON of the 2026-11-23 validation run | all |
| `MANIFEST.sha256.json` | regenerated for 0.9.3 (new convention field) | — |
| **added** `release/` | `architecture-design-0.9.3.zip`, `.sha256`, `VERIFICATION.txt` (outside the manifest by convention) | — |

**Unchanged** (copied byte-for-byte from 0.9.2): ADR-0004, 0006, 0007, 0009, 0010, 0011, 0014; `C_C4_DIAGRAMS.md`; `I_LANGGRAPH_WORKFLOW.md`; `REVISION_NOTES_0.9.1.md`; `REVISION_NOTES_0.9.2.md`; specs `chunking_experiments`, `concept_groups`, `corpus_selection`, `edgar_business_calendar`, `eligibility_rules`, `evaluation_errata`, `metric_catalogue`, `trace_schema`. The package is self-contained (full copy) so that one manifest identifies exactly what is approved, as in 0.9.1 and 0.9.2.

## 3. Search for the source of C-05 and C-09 … C-13

Searched on 2026-11-23: every file of the working tree (incl. `v0.9.1`, `v0.9.2`, root baseline), every entry of `architecture-design-0.9.2.zip`, the full git history of both branches (`main`, `architecture/revision-0.9.3`), and the GitHub repository's issues, pull requests and branches. Only C-06, C-07 and C-08 occur (0.9.2 ledger §5 and the files they changed). Result: C-05 is treated from the 0.9.3 instruction; C-09 … C-13 are BLOCKED; D-40 asks the owner for the source.

## 4. Open owner decisions after 0.9.3

All 0.9.2 decisions remain open and unchanged except D-13 (wording aligned with C-05/C-06). New: **D-39** single Part II box, **D-40** source of C-05 / C-09 … C-13, **D-41** canonical 0.9.1 evidence. None of the new decisions blocks M1.
