# Independent closeout review (before publication)

**Date:** 2026-11-26 · **Scope:** the eight closeout commits `129ea6b … 7c3fa8b` on `claude/pensive-fermi-ndfyta`, reviewed again in full before any push. Defects found in the closeout's own work were fixed in separate commits, each with regression tests.

## 1. Verdict

The eight commits are free of accidental churn, secrets and generated-file changes, and the decision-record restoration is byte-identical to PR #8. The review nevertheless found **real defects in the closeout's own new code**, one of them a user-facing regression:

| # | Defect (commit) | Severity | Fix |
|---|---|---|---|
| 1 | The dev-only selection rule was evaluated in binary floating point. At an exact threshold, Recall@10 values of 0.3 vs 0.1 with five dev cases (an exact difference of 1/5) were treated as a tie, and the tie-break picked the **worse** chunker. 0.90 vs 0.85 was not treated as a tie under "≤ 0.05" (`8badc49`) | High (wrong pre-registered selection) | `2817626`: integer per-case counts and exact `Fraction` comparisons |
| 2 | The freeze did not bind the tuned retrieval parameters (`rrf_k`, `dense_k`, `lexical_k`), so the held-out run could execute other parameters than the ones frozen (`8badc49`) | High (weak freeze) | `2817626`: parameter grid, selection on (chunker, params), and a held-out run with the frozen params after verifying the freeze record's `config_hash` |
| 3 | Selection, grid and robustness functions trusted caller-supplied "dev" ids, so a held-out id could be passed as dev (`8badc49`) | High (leakage path) | `2817626`: core ids outside the sealed L §2 dev subset are refused |
| 4 | The dataset loader accepted a consistent edit of the overlay (dev list + flag), or of the dataset together with the overlay's base hash (`8badc49`) | Medium | `2817626`: D-38 sealed dataset SHA-256 and sealed L §2 dev subset pinned; overlay digest recorded; binding data deep-frozen |
| 5 | Invalid annotations (zero-length or quote-less gold spans, unknown calculation statuses) and missing policy observations were scored silently (`8badc49`) | Medium | `2817626`: rejected |
| 6 | The freeze pre-check skipped `decoding_config` (compared by 0014) and matched the `qr-` prefix case-sensitively (`8badc49`) | Low | `2817626` |
| 7 | LIN-02 replayed from fact ids copied in the trace instead of the relational `calculation_input` rows. It ignored facts later marked `conflicted`, never checked that the snapshot belongs to the fact's CIK, and crashed on a metric missing from the catalogue (`13a18fc`) | Medium | `63e718f` |
| 8 | **False-positive regression:** making the strict injection families always-refuse turned legitimate research questions into refusals, e.g. cybersecurity breaches involving credentials (10-K Item 1C), EPA "original instructions", "rules that apply to PFAS disclosure", "issuers that do not cite supply chain risks" (`ff4287a`) | High (user-facing) | `6d603ba`: strict families are refused unless the text also asks a question; narrower override and citation-suppression patterns; 9 new controls |
| 9 | The OpenAPI document depended on the Python version (3.13 renamed the 422 phrase); this was the only failure on Python 3.13 (pre-existing, not introduced by the closeout) | Low | `18e743e`: descriptions pinned; snapshot byte-identical; passes on 3.12 and 3.13 |

After the fixes the branch is internally consistent, and every check that can run here passes (see `TEST_EXECUTION_REPORT.md`). No milestone status changes: M6 PARTIALLY IMPLEMENTED; M7 and M8 IMPLEMENTED — ACCEPTANCE BLOCKED.

## 2. Commit-by-commit findings

| Commit | Files | Purpose | Necessary | Tests | Unrelated / accidental changes | Risk |
|---|---|---|---|---|---|---|
| `129ea6b`, `041e790` (author: project owner, 2026-11-24) | `docs/decision-records/OWNER_DECISIONS_M6_M8_20261124.md` | Restore the owner decision record of PR #8 | Yes: the D-37 / QU-D-02 / QU-D-11 / AMB08-D06/D07 record was missing from the integrated branch | n/a | None. Blob `27719269e197d5b09509656dd7321023aa4794d4` equals PR #8's; both patches are identical to the originals (`9153f47`, `e2d8d9b`) | None. New SHAs only because the parent differs; identical content is already public on PR #8 |
| `8badc49` | `cii/evaluation/*` (new), `tests/unit/evaluation/*`, `tests/integration/test_evaluation_freeze_guards_pg.py` | Evaluation harness (none existed); EV-I-02 on migrations 0001–0017 | Yes (F §2.9 row 11; N EV-U/EV-I) | 71 tests at the time + EV-I-02 | None | Defects 1–6 above, fixed in `2817626` |
| `13a18fc` | `cii/finance/lineage.py` (new), `cii/app_services/composition.py` (+`Application.lineage`, adapter), tests | LIN-02; FIN-U-05 static check | Yes (N §4 LIN-02; N §3 FIN-U-05) | 29 + 2 + e2e step | None (composition diff is additive: 21 lines) | Defect 7, fixed in `63e718f` |
| `ff4287a` | `cii/guardrails/patterns.py`, `scope_policy.py`, `tests/security/*` | Injection gaps; SEC-T-01 corpus | Yes (N §6 required the corpus; real exfiltration gaps) | 98 | Formatter reflow of unrelated lines (removed in `f118c3b`) | Defect 8, fixed in `6d603ba` |
| `f118c3b` | same two guardrail files | Remove formatter churn | Yes (reviewability) | guardrail/agent suites | None: the net diff against `8faa52e` is semantic only | None |
| `c469d5f` | `cii/api/public_v1/router.py`, `cii/api/security.py`, `cii/app_services/{composition,container,status}.py`, `cii/config.py`, `tools/dev_synthetic_backend.py`, `app/components/layout.py`, `app/views/research.py`, `.gitleaks.toml`, tests | Demo provenance; honest readiness; 429 header consistency; internal routes off in staging; Gitleaks `AND`; UI independence caption | Yes (confirmed defects) | 5 new tests | None. The router diff is the 20 mechanical `self._meta` substitutions plus the readiness wording | Readiness booleans are now stricter (embeddings "not ready" until probed): intended honesty, may look more negative on the status page |
| `7c3fa8b` | `docs/closeout/*` (new), `README.md` (status lines), `.python-version` | Closeout documentation; local interpreter pin | Yes | n/a | None. Historical reports untouched; `SHA256SUMS.json` seal not regenerated (recorded) | Docs contained some imprecise test-ID mappings, corrected in this revision |

Repository hygiene (all eight commits): no generated snapshot changed (`schemas/`, `docs/api/` untouched), no binaries, no temp files, no untracked files. 174 of the 182 commits ahead of the remote branch are already published; the 8 closeout commits are the only unpublished ones. Gitleaks 8.30.1 (the CI pin, checksum-verified) found no leaks in the history (340 commits) or in a clean export of HEAD.

## 3. Evaluation module (after fixes)

| Requirement | Implementation | Status |
|---|---|---|
| Recall@5/10 (L §5) | Gold span hit = (same artifact ∧ overlap ≥ min(50, 0.5·\|g\|)) ∨ quote ⊂ text (whitespace-normalized); macro over cases with gold spans; exact rationals | Correct. The quote rule's cross-artifact reading is flagged as PD-02 |
| MRR@10 | 1 / rank of the first item hitting any gold span; 0 beyond rank 10 | Correct |
| Refusal precision/recall | L §5 definitions; clarifications counted neither way; CII-US-078 rule; full case list enforceable | Correct |
| Calculation accuracy | status class, metric, period, per-role input periods, absolute tolerance; vocabularies validated | Correct |
| Confidence intervals | Wilson 95 % (checked against published values); seeded paired bootstrap with `math.fsum`; exact two-sided sign test | Correct |
| 3 chunkers × 3 retrievers | `run_dev_grid` requires ≥ 3 distinct chunkers × modes × parameter sets | Correct |
| Dataset and overlay | D-38 sealed dataset SHA-256; sealed L §2 dev list; overlay digest recorded; deep-frozen | Correct |
| Held-out lock | Runner pre-check (fail-fast); the enforcement boundary is the 0014 database guard (EV-I-02 green on 0001–0017) | Correct; the pre-check is explicitly not a security boundary |
| Freeze checks | Kind, versions, frozen fields, `config_hash` of run and record, column values, `decoding_config`; `prompt_versions` is DB-only | Correct |
| Dev-only selection | Reads dev case ids only (EV-U-06 over 25 random held-out fillings); refuses robustness runs and held-out ids posing as dev | Correct |
| Selection report | Dev metrics only; provenance banner; parameters shown; exact threshold | Correct |
| 220-case custody | 28/60/132 allocation per category; tier-D seeds ⊆ sealed dev subset; H1 id + verbatim-wording scan; single final exposure after the agent freeze; no pooling; QU-D-02 categories | Correct as tooling. Paraphrase detection still requires the human reviewer |

Determinism: no randomness except the seeded bootstrap; aggregation is exact and order-independent; sorting keys are total orders.

## 4. M7 lineage (after fixes)

LIN-02 does not trust the stored output. The replay recomputes the expression from facts read back from the fact store, through the relational input rows, and only then compares the result with the stored value. Snapshot membership is read from the artifact (SHA-256 verified) with `Decimal` parsing and a CIK match. Tampering is detected: edited fact, edited stored value, swapped input row, conflicted fact, missing, corrupt or wrong-CIK snapshot, definition drift, unknown metric. Limits are stated: request `params` are not persisted; named rules are shared definitions with the engine. Period alignment, unit, missing and conflicting-fact semantics are covered by the existing FIN tests (unchanged). D-19, D-20, D-21 and D-36 remain OPEN. Neither catalogue is presented as approved, but the API does not say that definitions are pending either (recorded).

## 5. Security and cross-workstream (after fixes)

Verified by tests or empirically:

* **Injection gate:** all 40 corpus items behave as labelled, and cases 076–080 are refused without a model call. The 18 plain controls are allowed and unflagged, and the 5 secret-word research questions are allowed. "What internal rules govern …" is refused by both the original and the current gate (pre-existing, recorded).
* **Provenance:** demo containers label every public response `demo_fixture`.
* **Readiness:** unprobed providers read "unknown" / not ready, and the serving index is re-read per status call.
* **Rate limits:** a downstream 429 carries no per-client "remaining" header.
* **Internal routes:** off by default in staging.
* **Gitleaks:** the planted-key probe is caught with `AND` and was missed by the old config.
* **UI caption:** matches both backends (no context use).
* **API contract:** unchanged (1.1.0). The rate-limit field change is proposed (PD-01), not made.

## 6. Held-out exposure assessment

See `DECISIONS_AND_BLOCKERS.md` §5 for the full assessment, including the counts-only verification that the branch changed none of the eight held-out policy decisions outside SEC-T-01.
