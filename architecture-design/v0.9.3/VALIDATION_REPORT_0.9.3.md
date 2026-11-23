# Validation Report — Package 0.9.3

**Date:** 2026-11-23 · **Package:** 0.9.3 (corrects 0.9.2) · **Status:** approved by the owner on 2026-11-23 as the controlling proposed architecture baseline, subject to M1 preflight and acceptance gates (Q §4; D-29 Blocking item ticked). Not every approval gate is complete (see §10).
**Nature of this report:** self-validation by the author of the corrections. It is **not** an independent review and does not approve anything. Every result below says how it was obtained: **executed** (a command ran and its output is in `evidence/`), **static** (a script or reading checked text, without running the designed behaviour), or **design reasoning** (argued, not tested). Items that could not be run are listed in §8.

## 1. Environment

| Item | Value |
|---|---|
| Python / pytest / PyYAML | Python 3.13.18, pytest 9.1.1, PyYAML 6.0.3 |
| Database | PostgreSQL 16.15 (Ubuntu build), disposable local cluster, `initdb -A trust`, TCP 127.0.0.1 only |
| Mermaid | `@mermaid-js/mermaid-cli` 11.4.2 with the pre-installed Chromium (headless) |
| Network | outbound HTTPS through a proxy; `www.sec.gov` refused (`CONNECT tunnel failed, response 403`); PyPI/npm reachable |
| Repository state | branch `architecture/revision-0.9.3`, base `8ba15d2` (`main` = `54d7b07`) |

## 2. Source of the findings (executed)

| Search | Command / method | Result |
|---|---|---|
| Working tree incl. `v0.9.1`, `v0.9.2`, root baseline | `grep -rnE "\bC-(0[0-5]\|09\|1[0-9])\b" . --exclude-dir=.git` | no match |
| `architecture-design-0.9.2.zip` (51 entries) | Python `zipfile`, regex over every entry | no match |
| Git history (2 commits on all refs) | `git grep -nE "\bC-(05\|09\|1[0-3])\b" <commit>` for every commit; commit messages | no match |
| GitHub issues, pull requests, branches | GitHub API (list issues, list PRs, list branches) | 0 issues, 0 PRs; branches `main`, `architecture/revision-0.9.3` |
| 0.9.2 defect ledger §5 | read | only C-06, C-07, C-08 |

Conclusion: C-06 … C-08 are taken from the ledger and re-opened with the inadequacies stated in the 0.9.3 instruction; C-05 is taken from the 0.9.3 instruction; C-09 … C-13 are **BLOCKED** (D-40). Each re-opened inadequacy was confirmed in the 0.9.2 files before any edit (ledger §6, column 2).

**Closure update 2026-11-23:** the owner supplied the C-09 … C-13 descriptions (D-40). They map to observations already recorded in §7 and to corrections already present; the mapping is in the ledger §6. The search results above stand; no test result in this report changed.

## 3. Commands executed and results

All commands run from `architecture-design/v0.9.3/`; `tools/run_validation.sh` runs them in sequence and writes `evidence/`.

| # | Command | Result | Evidence |
|---|---|---|---|
| 1 | `python -m pytest -q tests/test_rule_12b25.py tests/test_nt_part2_parser.py tests/test_archive_cik.py` | **847 passed** (787 + 34 + 26) | `evidence/test_reference_models.txt` |
| 2 | `python tools/mutation_check.py` | **11/11 mutants killed** | `evidence/mutation_check.txt` |
| 3 | `CII_TEST_PG="host=127.0.0.1 port=55432" CII_EVIDENCE_DIR=evidence python -m pytest -q tests/db` | **130 passed** (127 enforcement + 3 reproduction) | `evidence/test_db_enforcement.txt`, `evidence/c08_db_attempt_matrix.json` |
| 4 | apply `sql/0001 … 0014` as `cii_migrator` to a fresh database; catalogue queries | **ok**: 43 tables, 7 views, 29 user triggers, 147 RLS policies, 0 tables without RLS | `evidence/c08_privilege_snapshot.txt` |
| 5 | execute all 13 SQL blocks of `../v0.9.2/E_DATA_MODEL.md` (read-only) | **ok**: 42 tables, 7 views, 0 triggers, 0 policies (0.9.2 §3.13 is comments only) | `evidence/ddl_v092_baseline.txt` |
| 6 | `MMDC=… PUPPETEER_CONFIG=… python tools/check_mermaid.py` | **25/25** blocks render (one 0.9.2 block failed before the `PAR` → `PSR` fix; see §7) | `evidence/mermaid_render.txt` |
| 7 | `python tools/validate_package.py` | all checks pass (inventory, JSON/YAML, links and paths, 338 letter-section references, spec file names, enumeration consistency, retired values, `sql/` sync, version labels, Mermaid static) | `evidence/validate_package.txt` |
| 8 | `python tools/baseline_identity.py` | v0.9.1 ≡ v0.9.2 byte-identical (51 files); 0.9.2 ZIP: 29 backslash entries, content equals v0.9.2; root checksums 15/16 (known, D-38) | `evidence/BASELINE_IDENTITY.json` |
| 9 | `bash tools/verify_release.sh` (manifest build and verify; deterministic ZIP build; portability, manifest equality and nested-extraction checks; checksum; rebuild determinism; same checks on the 0.9.2 ZIP) | recorded after the manifest was sealed | `release/VERIFICATION.txt` (outside the manifest by convention — it cannot contain its own hash) |

## 4. Functional validation (executed against the reference models)

The reference models (`reference/cii_ref/`) read their parameters from the package's YAML specs, so a test exercises the specification itself, not a copy. Passing them is evidence that the **specification** is consistent and deterministic; the implementation must pass the same tests later (R-33).

### 4.1 C-05 — Rule 12b-25 classification (787 tests)

* Calendar vectors from `edgar_business_calendar.v1.0.yaml` (OPM 2026 table, Saturday New Year observed on the previous Friday across the year boundary, closure roll-forward, multi-day closure).
* TV-NT-01 … 15 restated (date arithmetic of 0.9.2 reproduced exactly: statutory, adjusted, notice deadline, extended dates for every vector), TV-NT-16 … 28 new: report filed within (satisfied), after and never within the extension (**misleading** representations → `extension_not_satisfied`, regulatory due reverts to the adjusted date), report filed on time despite a notice, **incomplete** evidence (not assessed, unknown period, unknown-period notice next to a same-period one), **contradictory** evidence (conflicting timely NT and NT/A; contradictory Part II markers), single box with and without D-39, late NT/A, notice before period end.
* AV-U-09 property test: 756 combinations (9 statuses × 7 report dates × 4 check dates × 4 notice dates, excluding report dates after the check date). Invariant: `extension_applied` ⇒ timely ∧ established ∧ report filed within or still within the extension; otherwise regulatory due = adjusted due; identical inputs ⇒ identical output.
* Mutants killed: report filing ignored; notice existence treated as an extension; partial representation accepted.

### 4.2 C-06 — Part II parser v3 (34 tests, synthetic fixtures)

The ten required cases are each a named test (`test_01` … `test_10b`), plus single-box (`test_11`, `test_12`), determinism and whitespace invariance (`test_13`) and the 0.9.2 regression proof (`test_14`: under the 0.9.2 nearest-marker rule the single box is the nearest marker to both anchors). Boundary: a marker exactly 8 characters before or after the label is associated, 9 is not (both sides tested). Mutants killed: unbounded association; single box as both; contradictory markers ignored; statement (c) counted as a representation. **Fixtures are synthetic** (`tests/nt_fixtures.py`, labelled); recorded NT documents are an M4 activity (A-27, A-28).

### 4.3 C-07 — archive-CIK selection (26 tests, simulated probes)

Multi-candidate determinism with two and three **valid** catalogued filers (all six permutations; 200 shuffled orders with duplicates and unpadded spellings; identical CIK and identical provenance in every case), agent exclusion (also when the agent path serves the header), duplicates, empty set (no request), invalid candidates (10 kinds), integer vs string ordering, first-rejected/second-accepted, transient abort with identical result on retry, header mismatch, idempotence, provenance content; regression proof that the 0.9.2 test (e) could not detect an ordering defect. Mutants killed: database order kept; lexical order; transient skip; agent accepted without FILER evidence. Probe responses are simulated from the observed behaviour recorded in E-30/E-31.

## 5. Security enforcement evidence — C-08 (executed on PostgreSQL 16.15)

### 5.1 Defect reproduced

`tests/db/test_v092_bypass_reproduction.py` builds the 0.9.2 schema and applies the 0.9.2 role model literally. As `cii_worker` it succeeds in: inserting a `custom` run without freeze and a result for a held-out case; setting `is_dev_subset = true` on a held-out case; updating a freeze; rewriting a terminal run; deleting results, runs and a freeze; truncating `evaluation_freeze`. The 0.9.2 claim that "no alternative write path bypasses the runner" was therefore false at the database boundary.

### 5.2 Role and privilege analysis (snapshot of a freshly migrated database)

| Table | `cii_worker` | `cii_app` | `cii_eval` |
|---|---|---|---|
| evaluation_case | — | — | S I U |
| evaluation_binding | — | — | S I U D (drafts only, trigger) |
| gold_annotation | — | — | S I U D (drafts only, trigger) |
| evidence_pack | S | — | S I U (UPDATE rejected by trigger) |
| evaluation_freeze | S | — | S I U (UPDATE rejected by trigger) |
| evaluation_run | S | — | S I U (trigger rules) |
| evaluation_result | — | — | S I U (trigger rules) |
| evaluation_audit_log | — | — | S |

No CII role is SUPERUSER, CREATEROLE or BYPASSRLS; no CII role is a member of another; only `cii_migrator` may CREATE in schema `cii`; all 15 functions in `cii` are SECURITY DEFINER with `search_path=pg_catalog, pg_temp`, owned by `cii_migrator`, without PUBLIC EXECUTE; all 29 triggers enabled; three RESTRICTIVE policies protect evaluation agent records. (`evidence/c08_privilege_snapshot.txt`; in the test cluster `cii_migrator` has LOGIN for convenience — production keeps it NOLOGIN outside migration windows, P-PG-04.)

### 5.3 Write-path attempts (172 recorded, 0 mismatches)

| Role | Rejected | Allowed (controls) |
|---|---|---|
| `cii_worker` | 42 × `42501` (INSERT/UPDATE/DELETE/TRUNCATE/COPY on 7 tables, SELECT on 4 tables, escalation, agent records), 1 × `CIE06` | 3 SELECTs on run/pack/freeze; 1 UPDATE of an evaluation query run that RLS hid (0 rows; value verified unchanged) |
| `cii_app` | 38 × `42501`, 1 × `CIE06` | 1 INSERT of a UI query run |
| `cii_eval` | 17 × `42501`, 17 × `CIE03`, 9 × `CIE06`, 7 × `CIE01`, 5 × `CIE02`, 2 × `CIE04`, 1 × `CIE05`, 1 × `0A000` (COPY FROM refused under RLS) | 14 legitimate operations (dev runs, results, grade append, freeze, held-out/custom/all runs under freeze, packs) |
| `cii_migrator` (owner) | 8 × `CIE03`, 2 × `CIE04`, 2 × `CIE01` (incl. bulk COPY: row triggers fire) | — |

Covered paths: direct DML and TRUNCATE on each protected table; bulk `COPY … FROM STDIN`; held-out lock for `custom` (one held-out case, only held-out), `heldout`, `all` — for `cii_eval` and for the owner; selection truthfulness; sealed case set and dev/held-out flag (also for the owner); results outside the selection; terminal immutability and append-only grades; freeze insert-only; sealed binding and gold versions; frozen-field, column, kind and version mismatches; held-out evidence packs; evaluation agent records; escalation (`SET ROLE`, `session_replication_role`, `ALTER TABLE … DISABLE TRIGGER`, `DROP TRIGGER`, replacing a guard function, `CREATE` in `cii`, self-`GRANT`, `DROP POLICY`, disabling RLS, calling digest functions, `pg_temp` shadow table with `search_path` set first); audit log protection and content; development downgrade (fail-closed) and refused re-application over existing runs.

### 5.4 Fail-closed behaviour and residual risk (design reasoning, partly executed)

* A trigger exception aborts the statement and its transaction — no partial write (PostgreSQL semantics; exercised by every rejected attempt).
* Missing roles, privileged roles, role memberships or existing evaluation rows make migration 0014 abort (precondition block; the existing-rows case executed in D2).
* The downgrade revokes write privileges before removing guards (executed in D1).
* **Residual:** a superuser or the schema owner can disable triggers (DDL). This is outside every application role. For the frozen case, binding and gold sets it is made non-silent by the digests — executed in C10: after a superuser disabled the case guard and flipped a dev flag, the next held-out run failed with `CIE05`, and passed again after restoration. Changes to runs, results or packs under disabled triggers are not covered by the digests; they rely on the audit log and the exported frozen artifacts (R-31). The database cannot verify that the runner executed the configuration it recorded (R-31). Concurrency safety of the guards relies on `LOCK … IN SHARE MODE` and `FOR SHARE` (design reasoning; no concurrent test was run).
* Not tested on Supabase (A-29, P-PG-06 at M1).

## 6. Structural validation

* **JSON/YAML:** all parse (static, executed script).
* **Links and references:** markdown links, package path references, 338 letter-section references (e.g. `G §5.3.1`) and spec file names resolve (static). Historical revision notes 0.9.1/0.9.2 are exempt.
* **Enumerations (PKG-V-01):** `NtRepresentationStatus`, `Part2Layout`, `RepresentationEvidenceStatus`, `LateNoticeOutcome`, `ReportFilingOutcome`, `NoticePresence`, `AvailabilityReason`, `ArchiveProbeOutcome`, `ArchiveCandidateSource`, `ArchiveCikStatus`, `EvaluationFreezeKind`, `CaseSelection`, `EvaluationProtocol` and the `EVAL_*` codes with SQLSTATEs are identical in conventions, DDL CHECKs, specs, F contracts, the 0014 RAISE statements and the reference models; retired values appear only in historical context (static).
* **SQL:** every DDL block executed on PostgreSQL 16.15 (§3 items 4, 5); `sql/` equals a fresh extraction of E §3 (static).
* **Mermaid:** 25/25 render with mermaid-cli (executed).
* **Contradictory definitions:** E §4 listed 0.9.1 values for `late_filing_notice.representation_status` that contradicted the 0.9.2 DDL CHECK — corrected (§7).

## 7. Observations (recorded unnumbered at delivery; five now mapped to C-09 … C-13)

The 0.9.3 instruction names five areas "where these correspond to the actual findings". Because the findings could not be located, the following observations were recorded without defect IDs. **After D-40 (2026-11-23)** the first five rows correspond to C-09 (enumerations), C-10 (approval checklist versioning), C-11 (archive-CIK test quality), C-12 (Windows ZIP path portability) and C-13 (canonical revision evidence); the remaining rows stay unnumbered.

| Area | Observation in 0.9.2 (evidence) | Disposition in 0.9.3 |
|---|---|---|
| Consistency of enumerations | Retired `NtRepresentationStatus` values (`checked`, `not_checked`, `manual_checked`, `manual_not_checked`) remained in G §5.3.1/§5.3.2, E §4, D.3, ADR-0015 and A-27, contradicting the conventions and the DDL CHECK, while `REVISION_NOTES_0.9.2.md` §3 reported "only intentional historical mentions remain" | Fixed with C-06 (enums replaced everywhere); guarded by PKG-V-01 and the retired-value scan — static, executed |
| Approval checklist versioning | Q §1 step 4 (0.9.2) asked the signer to quote "package version (0.9.1)"; Q §2.1 listed only the 0.9.1 ledger and revision notes; `REVISION_NOTES_0.9.2.md` listed Q as "checked and left unchanged"; `A_EXECUTIVE_SUMMARY.md` status line also said 0.9.1 | Fixed (Q and A name 0.9.3; PKG-V-06 checks it) — static |
| Archive-CIK test quality | SEC-U-08 (e) used the self-filed multi-filer submission, where the submitter is first by rule (1); reversing two rows could not reveal an ordering defect; its stated reason ("because `ORDER BY cik ASC`") was wrong | Fixed with C-07 (multi-candidate permutation tests, mutation-checked) — executed |
| Windows ZIP path portability | `../../architecture-design-0.9.2.zip`: 29 of 51 entries use `\` separators (create system MS-DOS), violating APPNOTE 4.4.17; Info-ZIP `unzip` warns and converts, Python `zipfile` on POSIX extracts 29 flat files with backslashes in their names (reproduced) | Not modified (historical artefact). 0.9.3 release ZIP built by `tools/build_release.py` (forward slashes, sorted, fixed timestamps, Unix attributes) and checked by `tools/zip_portability.py` (also reserved names, trailing dots/spaces, invalid characters, case collisions, path length, `..`/absolute/drive paths, nested archives, manifest equality) — executed (`release/VERIFICATION.txt`) |
| Canonical revision evidence | `architecture-design/v0.9.1/` is byte-identical to `v0.9.2/` (51 files; its README, manifest `version` and `REVISION_NOTES_0.9.2.md` say 0.9.2); the canonical 0.9.1 package is not in the repository, so the 0.9.1 → 0.9.2 change set cannot be re-verified | Not fixable here (both directories are immutable by instruction): recorded in `evidence/BASELINE_IDENTITY.json`; owner decision **D-41** — executed (identity), REQUIRES_OWNER_DECISION |
| Other: evidence citation | G §5.3.1 (0.9.2) cited E-32 for "individual representations may have different checkbox states"; E-32 records one Part II check box | Fixed with C-06 (citation corrected; single-box layout modelled) |
| Other: versioning | Specs and contracts changed in 0.9.2 without version bumps (`availability_rules.v1.0.yaml` content changed at version 1.0.0; `CONTRACT_VERSION` stayed 1.0.0 although F §7 requires a major bump) | Fixed: specs renamed to v1.1 (1.1.0); `CONTRACT_VERSION = "2.0.0"` |
| Other: diagram | D.2 participant alias `PAR` collides with Mermaid's `par` keyword; the 0.9.2 diagram does not render with mermaid-cli 11.4.2 | Fixed (`PSR`) — executed |
| Other: role model | 0.9.2 §3.13 had no executable statements; table privileges were "mirrored" from comments | Fixed with C-08 (executable §3.13) |
| Other: table rendering | three pre-existing table rows (`00_CONVENTIONS_AND_GLOSSARY.md` fact-ID row, L metric rows for Recall@k and calculation accuracy) contain unescaped `\|` inside code spans, which GitHub renders as extra cells | Not changed (cosmetic, pre-existing, outside the corrective scope); noted for the next revision |

## 8. Not performed / not available

| Item | Why | Consequence |
|---|---|---|
| Live SEC requests (Form 12b-25 text, NT filings, archive probes) | `www.sec.gov` refused by the environment's proxy (HTTP 403 at CONNECT) | parser fixtures synthetic; probe responses simulated; recorded fixtures at M1/M4 (A-27, A-28, P-SEC-07) |
| Tests against an implementation | `cii/` does not exist | reference-model results only (R-33) |
| Target Supabase project | not available to this session | A-29; P-PG-06 at M1 |
| Concurrency tests of the guards | out of scope of this revision | design reasoning only (§5.4) |
| Independent review | cannot be performed by the author | Q §2.1 item unticked |
| Owner approval | granted 2026-11-23 as the controlling proposed architecture baseline, subject to M1 preflight and acceptance gates (Q §4); D-29 Blocking item ticked | ADRs keep status *Proposed*; the other Q §2 review items stay unticked; 30 decisions stay open; M1 preflight and acceptance gates not yet met |

## 9. Reproduction

```bash
cd architecture-design/v0.9.3
```

```bash
python -m pytest -q tests/test_rule_12b25.py tests/test_nt_part2_parser.py tests/test_archive_cik.py
```

```bash
python tools/mutation_check.py
```

```bash
CII_TEST_PG="host=127.0.0.1 port=55432" bash tools/run_validation.sh
```

```bash
python tools/build_release.py verify
```

```bash
python tools/zip_portability.py release/architecture-design-0.9.3.zip --manifest MANIFEST.sha256.json
```

The database part needs a disposable PostgreSQL ≥ 15 cluster that accepts password-less local logins for the four test roles (for example `initdb -A trust` listening on 127.0.0.1 only); never a shared server.

## 10. Unresolved issues and whether they block implementation

| Issue | Blocks implementation? |
|---|---|
| C-09 … C-13 source text (D-40) | Resolved 2026-11-23 — owner-supplied descriptions mapped (ledger §6) |
| Single Part II box acceptance (D-39) | Decided 2026-11-23 — manual review until real filing fixtures support a different decision |
| Canonical 0.9.1 evidence (D-41) | Decided 2026-11-23 — not reconstructable; directories preserved; limitation recorded (C-13 PARTIALLY_FIXED) |
| SEC User-Agent e-mail value (D-32) | Yes for M1 — the worker cannot start without it; not supplied |
| M1 preflight (host, PostgreSQL/Supabase, IIT, SEC fixtures) | Yes for the gates that depend on each check; none has been run |
| A-29 (Supabase supports the role model) | Blocks M6 evaluation runs on Supabase if false; fallback defined |
| A-27 / A-28 (real NT layouts) | No — misses go to review, never to an extension |
| Owner sign-off (Q §2.3 Blocking item, Q §4) | Completed 2026-11-23 — D-29 Blocking item accepted and ticked; §4 signed (approved as the controlling proposed baseline, subject to M1 preflight and acceptance gates) |
| Independent review | Not performed and not claimed; not a condition stated in D-01 |
