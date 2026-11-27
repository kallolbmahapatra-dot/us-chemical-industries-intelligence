# CII Architecture Design Package

**Project:** Chemical Industries Intelligence (CII) — US chemical-industry issuer research and financial-analysis platform.
**Package version:** 0.9.4 — targeted corrective revision of 0.9.3 limited to C-14 (the role-membership precondition of migration `0014_evaluation_freeze_enforcement`, E §3.14); see `REVISION_NOTES_0.9.4.md`. Everything else is the 0.9.3 content, unchanged.
**Date:** 2026-11-27 (0.9.3: 2026-11-23)
**0.9.4 status:** PROPOSED corrective revision for owner review — **not approved**. The owner approval recorded in the next line applies to 0.9.3; it does not extend to 0.9.4. The sealed `../v0.9.3/` package (manifest, release ZIP) is not modified.
**Status (0.9.3):** **Controlling proposed architecture baseline — approved by the owner on 2026-11-23** (D-01; signed in `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` §4), subject to M1 preflight and acceptance gates. D-29's Blocking data-model item (Q §2.3) was accepted and ticked. This does not complete every approval gate: ADRs remain *Proposed*, the other Q §2 review items remain unticked, 30 decisions remain open (D-11 pending mentor/rubric confirmation), and neither M1 preflight nor the milestone acceptance criteria have been run. No independent review of the 0.9.3 corrections has taken place, and none is claimed; the author's self-review and the executed tests are not an approval.
**Closure update 2026-11-23 (PR #1):** C-09 … C-13 mapped from the owner-supplied descriptions (D-40); owner decisions recorded (§2); documentation only — no SQL, reference model, test, spec or metric change.
**Source baseline:** 0.9.4 revises `../v0.9.3/` (sealed, read-only); 0.9.3 revised `../v0.9.2/` (read-only). `../v0.9.1/` is also read-only; it is a byte copy of `../v0.9.2/` (`evidence/BASELINE_IDENTITY.json`, decision D-41).
**Controlling instruction:** `../../prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md`
**Baseline (unchanged, read-only):** `../../docs/`, `../../config/`, `../../reports/`, `../../README.md`, `../../REPOSITORY_STRUCTURE.md`, `../../SHA256SUMS.json` (re-seal prepared, not applied — D-38)

No application code has been written. SQL DDL, Pydantic models and YAML in this package are **normative specifications**. Package 0.9.3 adds **executable reference models** (`reference/`) and tests (`tests/`) that exercise the corrected algorithms and the database guards; they are specifications in executable form, not the `cii/` implementation.

---

## 0. Scope of 0.9.4

| Finding | What was wrong in 0.9.3 | Correction in 0.9.4 | Status |
|---|---|---|---|
| **C-14** 0014 role-membership precondition rejected administrative memberships | E §3.14 checked `pg_auth_members` only on the granted-role side, so **any** member of a CII role aborted 0014 with "CII roles must not be members of one another". On the production Supabase project `postgres` is a member of the four CII roles (granted by `supabase_admin`) while no CII role is a member of another — the migration failed and rolled back (2026-11-27). | The precondition joins `pg_roles` for both `m.roleid` and `m.member` and rejects a membership only when both are CII roles. The role-existence, role-attribute and M6 entry-gate preconditions and everything after them are unchanged; `sql/` regenerated; 0001 … 0013 and the 0014 downgrade are byte-identical to 0.9.3. | FIXED_AND_TESTED (local PostgreSQL 16.15; the production migration has **not** been re-run) |

## 1. Scope of 0.9.3

| Finding | What was wrong in 0.9.2 | Correction in 0.9.3 | Status |
|---|---|---|---|
| **C-05** Rule 12b-25 algorithm | A timely notice with checked boxes extended the deadline even if the report was filed after the extension or never (Rule 12b-25(b)(2)(iii) not checked); dimensions collapsed into one reason | Evidence classification with six separate dimensions (notice, effort representation, filing-within representation, completeness, actual report filing, outcome); TV-NT-01 … 28; never inferred from the notice (G §5.3.1) | FIXED_AND_TESTED (reference model) |
| **C-06** Part II parser | Unrestricted nearest-marker rule: the official single box became "both checked"; preamble anchor ambiguity; stale enum values; E-32 mis-cited | Parser `nt_part2@3.0.0`: bounded scope, labelled statements, ≤ 8-character association, explicit `single_box` / `per_statement` layouts, `undetermined` and `contradictory` results; single box → review (D-39) | FIXED_AND_TESTED (reference model, synthetic fixtures); D-39 open |
| **C-07** Archive-CIK selection | Relied on database `ORDER BY`; transient failures unspecified; test had effectively one ordered candidate | Integer ordering in the application from the set of links, validation and exclusions, transient abort, provenance; tests with 2–3 valid candidates in every permutation | FIXED_AND_TESTED (reference model) |
| **C-08** Evaluation freeze | Enforced only by the runner; `cii_worker` could write every evaluation table (reproduced) | Database-enforced: role `cii_eval`, guard triggers for every role incl. owner, held-out lock on stored `case_ids`, immutability, audit log, tamper-evident digests (E §3.13–§3.14, migration 0014) | FIXED_AND_TESTED (PostgreSQL 16.15) |
| **C-09** Stale status enumeration | Retired Rule 12b-25 status values remained in G, E §4, D.3, ADR-0015 and A-27 | Replaced everywhere (with C-06); validator enumeration-consistency and retired-value checks | FIXED_STATICALLY_VALIDATED |
| **C-10** Stale approval checklist version | Q asked for package version 0.9.1; A also said 0.9.1 | Q and A name 0.9.3; validator version-label check | FIXED_STATICALLY_VALIDATED |
| **C-11** Archive-CIK test with too few candidates | SEC-U-08 (e) effectively had one ordered candidate | Multi-candidate permutation tests (with C-07), mutation-checked | FIXED_AND_TESTED (reference model) |
| **C-12** Windows ZIP portability | Historical 0.9.2 ZIP uses backslash separators (29 of 51 entries) | New 0.9.3 release ZIP corrected and verified; **the historical 0.9.2 ZIP is preserved unmodified** | FIXED_AND_TESTED (0.9.3 release ZIP) |
| **C-13** Missing canonical correction report / revision evidence | 0.9.2 evidence was a summary table without commands or files; `v0.9.1/` is a copy of `v0.9.2/` | Canonical artefacts: `REVISION_NOTES_0.9.3.md`, `VALIDATION_REPORT_0.9.3.md`, ledger §6, `evidence/`, manifest, `release/` | PARTIALLY_FIXED — complete for 0.9.3; 0.9.1 not reconstructable (D-41) |

C-09 … C-13 were BLOCKED at delivery (no source located); their descriptions were supplied by the owner on 2026-11-23 (D-40) and mapped to corrections already present — see the ledger §6.

Further corrections found by the 0.9.3 validation (all in `VALIDATION_REPORT_0.9.3.md` §7; those now numbered C-09 … C-13 are in the table above): contract version not bumped for breaking changes (now `CONTRACT_VERSION = "2.0.0"`); spec files changed without version bump (now `availability_rules.v1.1.yaml`, `sec_access_policy.v1.1.yaml`, `integration_preflight.v1.1.yaml`); a Mermaid participant alias (`PAR`) that breaks the D.2 diagram; the 0.9.2 role model existing only as comments; E-32 mis-cited.

## 2. Owner decisions and implementation readiness (2026-11-23)

**Approved by the owner (2026-11-23)** — outcomes as worded by the owner; full record in the register's *Decision log*:

| ID | Decision |
|---|---|
| D-01 | Adopt 0.9.3 as the controlling **proposed** architecture baseline, subject to implementation preflight and later acceptance criteria |
| D-14 | Supabase Free initially; monitor capacity and pause risk |
| D-15 | Qdrant Free initially; validate capacity before corpus indexing |
| D-16 | Local tracing initially; Langfuse only if IIT policy permits |
| D-23 | Windows 11 + WSL 2 + Docker Desktop as first deployment candidate, subject to host preflight and licence/policy checks |
| D-29 | Accept the proposed data-model refinements |
| D-30 | Python 3.12 with locked dependencies |
| D-32 | SEC User-Agent = CII project identity + a monitored contact e-mail; **the e-mail value is still to be supplied before M1** |
| D-39 | Official single Part II check box → manual review until real filing fixtures support a different decision |
| D-40 | C-09 … C-13 mapped from the owner-supplied descriptions |
| D-41 | Original 0.9.1 package cannot be reconstructed from the repository; historical directories preserved; limitation recorded |

**Preflight conditions not yet tested** (M1; none has been run): SEC User-Agent e-mail value (D-32); host checks P-HOST-01 … 10 incl. Docker Desktop licence/device policy (D-23); PostgreSQL/Supabase checks P-PG-01 … 06 incl. support for the evaluation-freeze role model (A-29); Supabase Free capacity and pause behaviour (D-14); IIT chat and embedding checks (A-01 … A-03); recorded SEC archive fixtures P-SEC-07; Langfuse permission only if Langfuse is wanted (D-16).

**Implementation acceptance tests still required:** the reference tests in `tests/` and `tests/db/` ported unchanged as acceptance tests for `cii/` (R-33); the milestone gates of N §7; Qdrant Free capacity before corpus indexing (D-15, M6); recorded NT filings for the Part II parser (A-27, A-28, M4).

**Owner steps required by the checklist's own rule:** completed on 2026-11-23 — the owner accepted and ticked the Blocking data-model item of Q §2.3 (D-29) and signed Q §4 (approved as the controlling proposed baseline, subject to M1 preflight and acceptance gates).

**Not blocking initial implementation (M0/M1):** the 30 open decisions, needed at M2 … M9 (D-38 is an M0 exit item; **D-11 remains subject to mentor/rubric confirmation** and blocks M5 only); independent architecture review (not performed and not claimed; not a condition stated in D-01).

**Security scope (owner direction 2026-11-23):** no dedicated security audit or security-engineering programme. The project keeps the basic safeguards a functioning application needs — credential protection, input validation, SEC fair-access controls, and the integrity of evaluation data — and keeps the existing data-integrity, provenance, access and evaluation safeguards of this package unchanged (K, E §3.13–§3.14).

## 3. Validation status (details: `VALIDATION_REPORT_0.9.4.md` for the 0.9.4 re-run, `VALIDATION_REPORT_0.9.3.md` for 0.9.3)

| Check | Result | How |
|---|---|---|
| Reference-model tests (C-05, C-06, C-07) | 847 passed | `python -m pytest -q tests/test_rule_12b25.py tests/test_nt_part2_parser.py tests/test_archive_cik.py` |
| Mutation check | 11/11 mutants killed | `python tools/mutation_check.py` |
| Database adversarial tests (C-08), 0.9.2 reproduction and C-14 role-membership precondition (0.9.4) | 154 passed (130 of 0.9.3 + 24 C-14; 172 recorded attempts, 0 mismatches) on PostgreSQL 16.15 | `CII_TEST_PG="host=… port=…" python -m pytest -q tests/db` |
| C-14 database mutation check (0.9.4) | 5/5 required mutants killed (the stricter "member of any role" predicate survives by design) | `CII_TEST_PG="host=… port=…" python tools/mutation_check_db.py` |
| All DDL (0001 … 0014) executes | yes (43 tables, 29 triggers, 147 policies) | `tools/run_validation.sh` → `evidence/c08_privilege_snapshot.txt` |
| Package structure, links, section references, JSON/YAML, enumerations, `sql/` sync, version labels | all pass | `python tools/validate_package.py` |
| Mermaid (25 blocks) rendered by mermaid-cli 11.4.2 | 25/25 | `python tools/check_mermaid.py` |
| Manifest and portable ZIP | see `release/VERIFICATION.txt` | `bash tools/verify_release.sh` (manifest, ZIP build, portability, manifest equality, nested extraction, determinism, 0.9.2 ZIP reproduction) |
| Not performed | live SEC requests (sec.gov refused by the environment's proxy), recorded NT fixtures (M4), the target Supabase project (A-29), M1 preflight, an independent review | — |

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
| Q | `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` | Sign-off checklist for package 0.9.3 — owner sign-off recorded 2026-11-23; D-29 Blocking item ticked; other review items unticked. |
| — | `REVISION_NOTES_0.9.4.md` | Every file changed in 0.9.4 and why (C-14). |
| — | `VALIDATION_REPORT_0.9.4.md` | Commands, outputs and evidence of the 0.9.4 re-validation; what was not tested. |
| — | `REVISION_NOTES_0.9.3.md` | Every file changed in 0.9.3 and why; per-finding root cause, correction, tests, status. |
| — | `VALIDATION_REPORT_0.9.3.md` | Commands, outputs and evidence; security enforcement analysis; observations; what was not tested. |
| — | `REVISION_NOTES_0.9.2.md`, `REVISION_NOTES_0.9.1.md` | Historical revision notes (unchanged). |
| — | `specs/` | Machine-readable proposed configuration (availability v1.1, SEC access policy v1.1, preflight v1.1, others unchanged). |
| — | `sql/` | Generated copies of E §3 (one file per migration, plus the 0014 development downgrade) — never edited directly (`tools/extract_sql.py`). |
| — | `reference/` | Executable reference models: `rule_12b25.py` (C-05), `nt_part2_parser.py` (C-06), `archive_cik.py` (C-07), `business_calendar.py`. |
| — | `tests/` | Reference-model tests and `tests/db/` PostgreSQL adversarial tests (C-08) incl. the 0.9.2 bypass reproduction; 0.9.4 adds `tests/db/test_role_membership_precondition.py` (C-14). |
| — | `tools/` | Validation, extraction, manifest/ZIP build, ZIP portability, mutation (incl. `mutation_check_db.py`, C-14) and Mermaid checks, `run_validation.sh` (evidence), `verify_release.sh` (seal and verify). |
| — | `evidence/` | Logs and JSON produced by `tools/run_validation.sh` (re-run for 0.9.4 on 2026-11-27). |
| — | `MANIFEST.sha256.json` | SHA-256 of every package file (convention below). |
| — | `release/` | `architecture-design-0.9.4.zip`, its `.sha256`, and `VERIFICATION.txt` (not listed in the manifest). |

## 5. Manifest and archive convention

`MANIFEST.sha256.json` lists every regular file of this directory with its SHA-256 **except** itself and `release/*`. The release ZIP contains every listed file plus the manifest, with forward-slash entry names relative to this directory, sorted, fixed timestamps (2026-11-27 00:00) and Unix permissions, so the same tree always produces the same archive. To verify:

```bash
python tools/build_release.py verify
```

```bash
python tools/zip_portability.py release/architecture-design-0.9.4.zip --manifest MANIFEST.sha256.json
```

## 6. How to use this package for implementation

1. The blocking M1 decisions are decided and the owner approved the package (Q §2.3 Blocking item ticked, Q §4 signed, 2026-11-23); the owner supplies the SEC User-Agent e-mail value; M1 preflight then tests the conditions listed in §2.
2. Implementers create `cii/contracts/` first, exactly as specified in `F_MODULES_AND_CONTRACTS.md` §4, and port the reference tests in `tests/` (and `tests/db/`) unchanged as acceptance tests (R-33).
3. Work proceeds by milestone gate (`O_MILESTONE_PLAN.md`); migration 0014 is applied before the first evaluation run.
4. Any change to a contract, enum, table or config schema requires an ADR amendment or a new ADR and a version bump.

## 7. Diagram format

Diagrams are Mermaid (`flowchart`, `sequenceDiagram`, `stateDiagram-v2`, `erDiagram`); all 25 render with mermaid-cli 11.4.2 (`evidence/mermaid_render.txt`).
