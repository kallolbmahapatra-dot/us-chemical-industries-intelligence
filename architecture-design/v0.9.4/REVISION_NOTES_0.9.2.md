# Revision Notes — Package 0.9.2

**Date:** 2026-11-23 · **Revises:** package 0.9.1 (same day) · **Trigger:** owner's independent review (findings C-06, C-07, C-08).
**Rules followed:** targeted revision, not a regeneration; valid decisions, ADRs, diagrams and contracts kept; no baseline file modified; every decision remains **proposed**; no application code written; sealed baseline files untouched.

## 1. Status per finding

| # | Finding | Status | What changed (main places) | What remains |
|---|---|---|---|---|
| C-06 | Rule 12b-25 representation parser treats any checked marker in Part II as sufficient for extension (blocking) | **Fixed** | Parser v2 (`nt_part2@2.0.0`) identifies each Rule 12b-25(b)(2) representation independently (REP_EFFORT, REP_FILING_WITHIN); composite outcome requires `all_checked` for extension; `partial_checked` → no extension (`representation_partial`); `undetermined` → manual review; `NtRepresentationStatus` enum expanded; `representation_detail` JSONB added; `RepresentationCheck` contract; `NT_PARTIAL_REPRESENTATION` reason code; five boundary tests TV-NT-11…15 — availability spec, G §5.3.1/§5.3.2, E `late_filing_notice`, F `LateNoticeAssessment`/`RepresentationCheck`/`LateFilingNoticeRecord`, ADR-0015 decision 2, conventions, N AV-U-06…08 | — |
| C-07 | Archive-CIK candidate list L has no explicit stable ordering | **Fixed** | `filing_issuer` query producing L now explicitly specifies `ORDER BY cik ASC`; once `archive_cik_status = verified`, repeated ingestion runs return the stored result without re-probing (idempotent); `archive_candidates` contract documents the ordering guarantee — G §2.1, F §2.4, ADR-0008 1a and alternatives, E §3.4 comment, N SEC-U-08 (e) | — |
| C-08 | Evaluation freeze enforcement boundary unclear for custom case selections | **Fixed** | Enforcement boundary explicitly documented: `ck_heldout_needs_freeze` covers `heldout`/`all` only (CHECK cannot reference another table); for `custom` selections, `EvaluationRunner` enforces at the application level; `cii_app` role has no INSERT on `evaluation_run` — L §3.4, E §3.11 comment, F §2.9 docstring, N EV-U-05 bypass test | — |

## 2. Files modified and why

| File | Change | Findings |
|---|---|---|
| `README.md` | version 0.9.2; reading order with new revision notes file | — |
| `00_CONVENTIONS_AND_GLOSSARY.md` | `NtRepresentationStatus` expanded (`all_checked`, `partial_checked`, `none_checked`, `undetermined`, `manual_all_checked`, `manual_not_all_checked`); `LateNoticeReason` + `representation_partial`; `AvailabilityReason` + `NT_PARTIAL_REPRESENTATION` | C-06 |
| `B_ADRS/ADR-0008-source-registry-and-lineage.md` | status amended; decision 1a: explicit `ORDER BY cik ASC`, idempotent re-run guarantee; alternatives row updated; verification SEC-U-08 (e) | C-07 |
| `B_ADRS/ADR-0015-availability-tiering.md` | decision 2: per-representation validation, both representations required, `NT_PARTIAL_REPRESENTATION` | C-06 |
| `E_DATA_MODEL.md` | header updated; `late_filing_notice.representation_status` CHECK expanded; `representation_detail` JSONB added; `parser_version` comment → `nt_part2@2.0.0`; `ck_nt_manual_review`/`ck_nt_parsed` updated; `NT_PARTIAL_REPRESENTATION` added to `failure_reasons` CHECK; `archive_resolution_attempts` comment (C-07); `ck_heldout_needs_freeze` comment expanded (C-08) | C-06, C-07, C-08 |
| `F_MODULES_AND_CONTRACTS.md` | header updated; `RepresentationCheck` contract; `LateNoticeAssessment.representation_detail`; `LateFilingNoticeRecord.representation_detail`; `archive_candidates` docstring (C-07); `EvaluationRunner.run` docstring (C-08) | C-06, C-07, C-08 |
| `G_INGESTION_AND_SOURCE_LIFECYCLE.md` | header updated; §2.1 candidate order: `ORDER BY cik ASC` explicit, idempotent guard; §5.3.1 assess_late_notice pseudocode (parser v2); §5.3.2 boundary vectors TV-NT-11…15 | C-06, C-07 |
| `L_EVALUATION_AND_OBSERVABILITY.md` | header updated; §3.4 held-out discipline: enforcement boundary documented (C-08) | C-08 |
| `N_TEST_STRATEGY_AND_ACCEPTANCE.md` | AV-U-06 TV-NT-11…15; AV-U-07 parser v2 fixtures; AV-U-08 per-representation detail; SEC-U-08 (e) deterministic selection; EV-U-05 enforcement boundary bypass test | C-06, C-07, C-08 |
| `specs/availability_rules.v1.0.yaml` | `representation_parser` v2 with per-representation validation; `extension_requires: all_checked`; `NT_PARTIAL_REPRESENTATION` reason | C-06 |
| `registers/REVIEW_DEFECT_LEDGER.md` | §5 added with C-06, C-07, C-08 entries | all |
| **added** `REVISION_NOTES_0.9.2.md` | this file | all |
| `MANIFEST.sha256.json` | regenerated for 0.9.2 | — |

**Checked and left unchanged** (no affected statement found): `00_SPECIFICATION_VALIDATION_REPORT.md`, `A_EXECUTIVE_SUMMARY.md`, ADR-0004…0007, 0009…0014, 0016, `C_C4_DIAGRAMS.md`, `D_SEQUENCE_DIAGRAMS.md`, `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md`, `I_LANGGRAPH_WORKFLOW.md`, `J_UI_INFORMATION_ARCHITECTURE.md`, `K_SECURITY_AND_THREAT_MODEL.md`, `M_REPOSITORY_STRUCTURE.md`, `O_MILESTONE_PLAN.md`, `P_RISKS_ASSUMPTIONS_DECISIONS.md`, `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md`, all registers except the defect ledger, all specs except `availability_rules.v1.0.yaml`.

## 3. Verification performed on the final files

| Check | Result |
|---|---|
| YAML (10 specs) and JSON (errata, manifest) parse | all parse |
| Enum ↔ DDL ↔ contract ↔ spec consistency for every enum touched | identical value sets: `NtRepresentationStatus` (conventions, E CHECK, YAML), `LateNoticeReason` (conventions, YAML, F), `AvailabilityReason` (conventions, E CHECK, YAML) |
| Section references against headings | G §2.1, §5.3.1, §5.3.2; E §3.11; F §2.4, §2.9; L §3.4; N §3 — all resolve |
| Test IDs in N match descriptions in G and E | TV-NT-11…15 in G §5.3.2 ↔ AV-U-06 in N; SEC-U-08 (e) in N ↔ G §2.1; EV-U-05 boundary in N ↔ E §3.11 |
| Stale terms (`checked` / `manual_checked` as standalone NtRepresentationStatus values, old `ck_heldout_needs_freeze` comment) | only intentional historical mentions remain |
| Baseline integrity | 15/16 match (master prompt replaced by owner); no baseline file modified |
| Defect ledger | 79 R1+R2+X-01 checks unchanged; 3 C-06…C-08 checks pass |

## 4. Open owner decisions after 0.9.2

No change from 0.9.1 — all decisions remain proposed. See `REVISION_NOTES_0.9.1.md` §4 for the full table.
