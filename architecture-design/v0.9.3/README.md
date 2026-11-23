# CII Architecture Design Package

**Project:** Chemical Industries Intelligence (CII) — US chemical-industry issuer research and financial-analysis platform.
**Package version:** 0.9.3 — targeted corrective revision of 0.9.2 (not a redesign); see `REVISION_NOTES_0.9.3.md`.
**Date:** 2026-11-23
**Status:** **PROPOSED — NOT APPROVED.** Nothing here is approved until the owner signs `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md`. No independent review of the 0.9.3 corrections has taken place; the author's self-review and the executed tests are not an approval.
**Source baseline:** `../v0.9.2/` (read-only). `../v0.9.1/` is also read-only; it is a byte copy of `../v0.9.2/` (`evidence/BASELINE_IDENTITY.json`, decision D-41).
**Controlling instruction:** `../../prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md`
**Baseline (unchanged, read-only):** `../../docs/`, `../../config/`, `../../reports/`, `../../README.md`, `../../REPOSITORY_STRUCTURE.md`, `../../SHA256SUMS.json` (re-seal prepared, not applied — D-38)

No application code has been written. SQL DDL, Pydantic models and YAML in this package are **normative specifications**. Package 0.9.3 adds **executable reference models** (`reference/`) and tests (`tests/`) that exercise the corrected algorithms and the database guards; they are specifications in executable form, not the `cii/` implementation.

---

## 1. Scope of 0.9.3

| Finding | What was wrong in 0.9.2 | Correction in 0.9.3 | Status |
|---|---|---|---|
| **C-05** Rule 12b-25 algorithm | A timely notice with checked boxes extended the deadline even if the report was filed after the extension or never (Rule 12b-25(b)(2)(iii) not checked); dimensions collapsed into one reason | Evidence classification with six separate dimensions (notice, effort representation, filing-within representation, completeness, actual report filing, outcome); TV-NT-01 … 28; never inferred from the notice (G §5.3.1) | FIXED_AND_TESTED (reference model) |
| **C-06** Part II parser | Unrestricted nearest-marker rule: the official single box became "both checked"; preamble anchor ambiguity; stale enum values; E-32 mis-cited | Parser `nt_part2@3.0.0`: bounded scope, labelled statements, ≤ 8-character association, explicit `single_box` / `per_statement` layouts, `undetermined` and `contradictory` results; single box → review (D-39) | FIXED_AND_TESTED (reference model, synthetic fixtures); D-39 open |
| **C-07** Archive-CIK selection | Relied on database `ORDER BY`; transient failures unspecified; test had effectively one ordered candidate | Integer ordering in the application from the set of links, validation and exclusions, transient abort, provenance; tests with 2–3 valid candidates in every permutation | FIXED_AND_TESTED (reference model) |
| **C-08** Evaluation freeze | Enforced only by the runner; `cii_worker` could write every evaluation table (reproduced) | Database-enforced: role `cii_eval`, guard triggers for every role incl. owner, held-out lock on stored `case_ids`, immutability, audit log, tamper-evident digests (E §3.13–§3.14, migration 0014) | FIXED_AND_TESTED (PostgreSQL 16.15) |
| **C-09 … C-13** | Not located: the 0.9.2 ledger records only C-06 … C-08, and no repository or GitHub source names C-05 or C-09 … C-13 | None assigned (no defect ID invented); observations in the areas the instruction names are recorded unnumbered in `VALIDATION_REPORT_0.9.3.md` §7 | BLOCKED (D-40) |

Narrow additional corrections found by the 0.9.3 validation (all in `VALIDATION_REPORT_0.9.3.md` §7): approval checklist and executive summary still named package 0.9.1; contract version not bumped for breaking changes (now `CONTRACT_VERSION = "2.0.0"`); stale enum table in E §4; spec files changed without version bump (now `availability_rules.v1.1.yaml`, `sec_access_policy.v1.1.yaml`, `integration_preflight.v1.1.yaml`); a Mermaid participant alias (`PAR`) that breaks the D.2 diagram; non-portable backslash paths in `../../architecture-design-0.9.2.zip` (not modified; the 0.9.3 release ZIP is portable).

## 2. Unresolved decisions (none approved)

All 41 decisions in `registers/UNRESOLVED_DECISIONS_REGISTER.md` remain **open**; 0.9.3 adds **D-39** (single Part II box acceptance), **D-40** (source text of C-05 and C-09 … C-13) and **D-41** (canonical 0.9.1 evidence). The eight decisions that block M1 are unchanged (D-01, D-14, D-15, D-16, D-23, D-29, D-30, D-32). Every ADR stays **Proposed**.

## 3. Validation status (details: `VALIDATION_REPORT_0.9.3.md`)

| Check | Result | How |
|---|---|---|
| Reference-model tests (C-05, C-06, C-07) | 847 passed | `python -m pytest -q tests/test_rule_12b25.py tests/test_nt_part2_parser.py tests/test_archive_cik.py` |
| Mutation check | 11/11 mutants killed | `python tools/mutation_check.py` |
| Database adversarial tests (C-08) and 0.9.2 reproduction | 130 passed (172 recorded attempts, 0 mismatches) on PostgreSQL 16.15 | `CII_TEST_PG="host=… port=…" python -m pytest -q tests/db` |
| All DDL (0001 … 0014) executes | yes (43 tables, 29 triggers, 147 policies) | `tools/run_validation.sh` → `evidence/c08_privilege_snapshot.txt` |
| Package structure, links, section references, JSON/YAML, enumerations, `sql/` sync, version labels | all pass | `python tools/validate_package.py` |
| Mermaid (25 blocks) rendered by mermaid-cli 11.4.2 | 25/25 | `python tools/check_mermaid.py` |
| Manifest and portable ZIP | see `release/VERIFICATION.txt` | `bash tools/verify_release.sh` (manifest, ZIP build, portability, manifest equality, nested extraction, determinism, 0.9.2 ZIP reproduction) |
| Not performed | live SEC requests (sec.gov refused by the environment's proxy), recorded NT fixtures (M4), the target Supabase project (A-29), an independent review | — |

## 4. Reading order

Files follow the master prompt's output order (§15, A–Q). Reviewers of 0.9.2 start with `REVISION_NOTES_0.9.3.md`, then `VALIDATION_REPORT_0.9.3.md`.

| # | File | Contents |
|---|---|---|
| ★ | `00_CONVENTIONS_AND_GLOSSARY.md` | Canonical identifiers, enums (0.9.3: Rule 12b-25 v3, archive probe/candidate enums, `EVAL_*` codes with SQLSTATEs), error codes, time/unit conventions, statement labels. |
| ★ | `00_SPECIFICATION_VALIDATION_REPORT.md` | Baseline findings V-01 … V-41, SEC/vendor evidence E-01 … E-38, prepared baseline re-seal (0.9.3: spec file names only). |
| A ★ | `A_EXECUTIVE_SUMMARY.md` | Architecture in one page, key decisions, MVP cut line. |
| B | `B_ADRS/` | ADR-0004 … ADR-0016; 0.9.3 amended ADR-0005, 0008, 0012, 0015. |
| C | `C_C4_DIAGRAMS.md` | Context, container, component and deployment diagrams. |
| D | `D_SEQUENCE_DIAGRAMS.md` | Sequences and state machines (0.9.3: archive-CIK transient abort, late-notice classification, `PSR` alias). |
| E | `E_DATA_MODEL.md` | ERDs, PostgreSQL DDL (43 tables), executable role model (§3.13), evaluation-freeze enforcement (§3.14), data dictionary, migration order, retention. |
| F | `F_MODULES_AND_CONTRACTS.md` | Module responsibilities, ports, Pydantic contracts (`CONTRACT_VERSION` 2.0.0). |
| G | `G_INGESTION_AND_SOURCE_LIFECYCLE.md` | SEC access, archive-CIK resolution (§2.1), availability and Rule 12b-25 classification (§5.3 – §5.3.2), corpus, ingestion. |
| H | `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` | Parsing, chunking experiments, retrieval, citations, XBRL and calculation engine. |
| I | `I_LANGGRAPH_WORKFLOW.md` | Graph, state, budgets, persistence. |
| J | `J_UI_INFORMATION_ARCHITECTURE.md` | Streamlit pages; late-notice display labelled as evidence classification. |
| K | `K_SECURITY_AND_THREAT_MODEL.md` | STRIDE (0.9.3: T-18 evaluation tampering), controls, SEC-T-01 … SEC-T-15. |
| L | `L_EVALUATION_AND_OBSERVABILITY.md` | Evaluation design; held-out discipline database-enforced (§3.4). |
| M | `M_REPOSITORY_STRUCTURE.md` | Target repository layout and import rules. |
| N | `N_TEST_STRATEGY_AND_ACCEPTANCE.md` | Test pyramid, AV-U-06 … 09, SEC-U-08 (e)–(k), EV-I-02, PKG-V-01 … 06, gates, traceability. |
| O | `O_MILESTONE_PLAN.md` | Gates M0–M10, dependencies, stop-the-line rules. |
| P | `P_RISKS_ASSUMPTIONS_DECISIONS.md` and `registers/` | Decisions D-01 … D-41, risks R-01 … R-33, assumptions A-01 … A-29, defect ledger incl. §6 round 4. |
| Q | `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` | Sign-off checklist for package 0.9.3 (unsigned). |
| — | `REVISION_NOTES_0.9.3.md` | Every file changed in 0.9.3 and why; per-finding root cause, correction, tests, status. |
| — | `VALIDATION_REPORT_0.9.3.md` | Commands, outputs and evidence; security enforcement analysis; observations; what was not tested. |
| — | `REVISION_NOTES_0.9.2.md`, `REVISION_NOTES_0.9.1.md` | Historical revision notes (unchanged). |
| — | `specs/` | Machine-readable proposed configuration (availability v1.1, SEC access policy v1.1, preflight v1.1, others unchanged). |
| — | `sql/` | Generated copies of E §3 (one file per migration, plus the 0014 development downgrade) — never edited directly (`tools/extract_sql.py`). |
| — | `reference/` | Executable reference models: `rule_12b25.py` (C-05), `nt_part2_parser.py` (C-06), `archive_cik.py` (C-07), `business_calendar.py`. |
| — | `tests/` | Reference-model tests and `tests/db/` PostgreSQL adversarial tests (C-08) incl. the 0.9.2 bypass reproduction. |
| — | `tools/` | Validation, extraction, manifest/ZIP build, ZIP portability, mutation and Mermaid checks, `run_validation.sh` (evidence), `verify_release.sh` (seal and verify). |
| — | `evidence/` | Logs and JSON produced by `tools/run_validation.sh` on 2026-11-23. |
| — | `MANIFEST.sha256.json` | SHA-256 of every package file (convention below). |
| — | `release/` | `architecture-design-0.9.3.zip`, its `.sha256`, and `VERIFICATION.txt` (not listed in the manifest). |

## 5. Manifest and archive convention

`MANIFEST.sha256.json` lists every regular file of this directory with its SHA-256 **except** itself and `release/*`. The release ZIP contains every listed file plus the manifest, with forward-slash entry names relative to this directory, sorted, fixed timestamps (2026-11-23 00:00) and Unix permissions, so the same tree always produces the same archive. To verify:

```bash
python tools/build_release.py verify
```

```bash
python tools/zip_portability.py release/architecture-design-0.9.3.zip --manifest MANIFEST.sha256.json
```

## 6. How to use this package for implementation

1. Owner resolves the decisions marked **blocking** in `registers/UNRESOLVED_DECISIONS_REGISTER.md`, decides D-39 … D-41 when convenient, and signs the checklist after an independent review.
2. Implementers create `cii/contracts/` first, exactly as specified in `F_MODULES_AND_CONTRACTS.md` §4, and port the reference tests in `tests/` (and `tests/db/`) unchanged as acceptance tests (R-33).
3. Work proceeds by milestone gate (`O_MILESTONE_PLAN.md`); migration 0014 is applied before the first evaluation run.
4. Any change to a contract, enum, table or config schema requires an ADR amendment or a new ADR and a version bump.

## 7. Diagram format

Diagrams are Mermaid (`flowchart`, `sequenceDiagram`, `stateDiagram-v2`, `erDiagram`); all 25 render with mermaid-cli 11.4.2 (`evidence/mermaid_render.txt`).
