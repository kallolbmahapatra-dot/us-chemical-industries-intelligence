# Document change log: reconciliation with daily monitoring (2026-12-03)

This log records the reconciliation of the capstone documents with two later developments:
* the daily SEC monitor, as revised after its independent review;
* the recorded demonstration video.

Every claim below was checked against the code, the tests or a live observation listed as its evidence.

**Wording rule (owner instruction, 2026-12-03).** Documents describe the daily monitor as **implemented and tested**, with scheduled runs that start once the owner activates the schedule. They do not use the phrases "not production-verified" or "not production-ready". The project is ready for the capstone. The documents still state, accurately, that no scheduled daily run has executed yet. The dated phase reports under `docs/implementation/` record earlier states and are unchanged.

**Capability classification used throughout:**

| Capability | Classification |
|---|---|
| Research assistant, trace dashboard, financial engine, guardrails (deployed revision `0b89aaa`) | implemented, tested and live |
| Availability-only refresh command and verifier | implemented and tested; the owner runs it |
| Daily SEC monitor and conditional processing | implemented and tested; activation pending (owner merge and secrets) |
| Demonstration video | recorded; in the repository; public link pending (owner Drive upload) |
| Quarterly reports, older 10-Ks and human answer rating | planned |

## Changes per document

The previous version of every document is commit `e9b3878`, except the operations documents (`4558010`) and new files.

| Document | Change summary | Claims added | Claims corrected or downgraded | Evidence |
|---|---|---|---|---|
| `README.md` | daily monitoring section and status; links to the guide and video; reliability bullets match the revised lock | daily monitor at 00:30 UTC; conditional processing; the day judged by stored state; own jobs only | the "lock keyed by date" and "resumes after its lease" wording was replaced by the actual design; an outdated 2026-11-25 "not deployed" sentence became a dated note | `cii/cli/daily_monitor.py`; `tests/integration_app/test_daily_monitor.py` |
| `capstone/report/technical_report.html` → `technical_report.pdf` (12 pages) | daily monitoring subsection (page 4); evaluation row (page 9); known issue reworded (page 11); regression totals | 52 daily-monitor tests; activation steps | "Company Facts projected only when the snapshot changed" became "only for a snapshot not yet delivered" (review B3); the old "22/22" figure updated | test logs; `pdfinfo` 12 pages |
| `capstone/report/project_overview_non_technical.html` → `.pdf` (7 pages), `.md` | "Every morning: the daily SEC check" with flow diagram and librarian analogy; status row; video row; next steps | the daily check as built and tested, started by the owner | the video was "not recorded"; it is now recorded, with a public link pending | the MP4's SHA-256; the tests |
| `capstone/submission/model_card.md` | data freshness, amendments, failure and retry behaviour, human oversight, privacy of the monitor's secrets, robustness tests | the monitor's failure modes and controls | the projection baseline and retry rules updated after the review | `docs/operations/*.md`; tests |
| `capstone/submission/reproducibility.md` | section 7: architecture, scheduler, variables (13 secrets), permissions, run identity, outcomes, recovery, safe local execution | `--dry-run`, offline tests, the PostgreSQL lock test | 15 secrets became 14 (the session key is not needed); run identity and recovery match the revised lock | workflow file; `settings_for_refresh` check |
| `capstone/submission/submission_guide.md` and `.pdf` (5 pages, new) | the evaluator's map of the five requirements, with the acceptance matrix and the link-check log | new document | — | `curl` checks at 18:57 UTC; GitHub API blob check |
| `capstone/submission/submission_links.md` | link statuses re-checked; video and guide rows; daily monitor row | MP4 in the repository; 404 when signed out | the video row ("not recorded") was corrected | `curl`; GitHub API |
| `capstone/submission/demo/demo_script.md` | an "as recorded" note only | the video exists, with captions instead of narration | it does not show daily monitoring | `demo_evidence.md` |
| `capstone/submission/completion_evidence.md`, `final_execution_report.md` | rewritten for the final state | daily monitor, review fixes, guide, video | the old video "BLOCKED" status became "recorded; public link pending" | this session's logs and CI |
| `docs/operations/daily_sec_monitoring.md`, `conditional_filing_processing.md`, `sec_refresh_failure_recovery.md`, `scheduler_and_security.md` | rewritten for the revised design | lock row, own jobs only, outcome table, daily retries, `--retry-failed-ingests`, `--reproject-companyfacts`, per-step secrets | "jobs untouched / deferred", "resume with attempt 2", the `cii.cli.worker` advice, the session key and "missing document recovers automatically" were all corrected (review findings) | independent review; tests |
| `docs/decisions/ADR-0021-daily-sec-monitor-20261203.md` (new, proposed) | records the scheduler, the write path and the deviations from the sealed G §5.7/§11 | — | — | sealed spec G §5.7 |

## Unchanged

* `capstone/submission/demo/cii_capstone_demo.mp4`. Its SHA-256, `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`, was checked before and after this work. Two still frames were read from it for the guide; the file itself was not modified.
* `demo/demo_evidence.md` (its hosting status is still accurate), `public_release_review.md` and `adversarial/offline_results.json`.
* The sealed architecture documents (`architecture-design/`) and ADR-0001 to ADR-0020.

## Final execution update (2026-12-03, 21:30–23:00 UTC)

After PR #65 merged into `main` (`f3b5d49`, 21:29 UTC), the documents were brought to the final state. The classification changes:

| Capability | Classification now |
|---|---|
| Daily SEC monitor | merged into `main` and scheduled (00:30 UTC); writes to production once the owner adds its 13 environment secrets |
| Demonstration video | recorded; presentation copy in the public repository; owner-provided Drive link confirmed signed out |
| Repository | private; release review clean; publication authorized by the owner; the visibility switch is the owner's (refused to this session's GitHub access) |
| Technical report | 12 pages, **FINAL**: built in final mode with the Drive link and public repository check on 4 December 2026 |

| Document | Change summary | Claims added | Claims corrected | Evidence |
|---|---|---|---|---|
| `docs/operations/*.md`, `docs/runbooks/AVAILABILITY_ONLY_REFRESH.md` | merge state; activation step 1 as it happened; the secrets helper; three review fixes in the outcome and failure tables | `not_loaded` and transient download failures are `partial`; the second eligibility pass never uses the SEC cache | "merge with the workflow disabled" became what was done (merged enabled; an early run stops at the secrets check) | `tests/integration_app/test_daily_monitor.py` (48); `tests/unit/deploy/test_setup_production_monitor_env.py` (7) |
| `docs/verification/daily_monitor_20261203/DAILY_MONITOR_EVIDENCE.md` | third independent review F1–F3 with their tests | each fix's test fails without the fix | — | the 6 tests, run on the code with and without the fixes |
| `docs/decisions/ADR-0021-…` | owner authorization record | decisions 1, 2, 3 and 7 authorized for activation; 4 and 6 open | the ADR stays **Proposed**; it is not presented as accepted | the owner's instruction; sealed G §5.7, §6, §11 |
| `capstone/report/technical_report.html` → `.pdf` | deployed revision, test totals, monitor status, repository status, draft/final link handling | the former draft-mark logic; final build checks the link and signed-out repository access | "activation pending" and "pending annotation" wording removed | builder output; `pdfinfo` |
| `capstone/report/submission_guide.html`, `project_overview_non_technical.html`, their `.md` | the same facts | — | the same corrections | as above |
| `capstone/report/build_report.js`, `capstone/report/links.json` (new) | draft/final modes from `links.json` | `--final` refuses without a Drive link, with placeholder wording, or when the repository or the link does not open signed out | — | builder runs (draft: 12 pages; `--final` refused) |
| `capstone/submission/demo/demo_evidence.md`, `demo_script.md` | exact Drive steps; final-build procedure; the recorder's heading-contrast fix (the MP4 is unchanged) | — | "pending" wording | SHA-256 re-verified |
| `capstone/submission/model_card.md`, `reproducibility.md`, `submission_links.md`, `completion_evidence.md`, `final_execution_report.md`, `README.md` | final revision, CI, deploy, clean checkout, live runs, owner actions | — | superseded statuses replaced; history kept where it was dated | this session's logs, CI and Render API |
| `tests/integration_app/test_adversarial_capstone.py` | the four numeric "fabricated figure never appears" checks search the run with random identifiers masked (`figures_of`) | — | a random calculation id (`4f205509-…`) contained "550" and failed `test_r08` once in CI run 47217770934 (PostgreSQL 17); the check itself is unchanged in strength | 19 of 19, three consecutive local runs |

## Update of 4 December 2026 (owner addendum)

| File | What changed | Why |
|---|---|---|
| `docs/decisions/ADR-0021-daily-sec-monitor-20261203.md` | status **ACCEPTED — OWNER APPROVED** (4 December 2026); status history kept; owner acceptance record with a decision-by-decision review (decision 4 recorded as a conflict with the sealed G §6 corpus plan, owner-accepted) | the owner's explicit approval |
| `docs/operations/scheduler_and_security.md`, `daily_sec_monitoring.md`, `capstone/submission/model_card.md`, `reproducibility.md` | the owner's approved wording for the monitor, plus a separate operational status (not operational yet) | approval is not evidence of execution |
| `docs/runbooks/AVAILABILITY_ONLY_REFRESH.md` | re-check of 23:14 UTC: refresh blocked from the automation container; data still overdue | the owner asked for a manual refresh |
| `docs/verification/final_execution_20261203/production_readonly/snapshot_20261203T2314Z.json`, `compare_postdeploy_to_20261203T2314Z.*` (new) | read-only state and comparison: safety PASS, refresh NONE | evidence for the above |
| `capstone/report/technical_report.html`, `submission_guide.html` and the rebuilt PDFs | monitor status (approved, scheduled, not yet operational); refresh status | consistency; final PDF build and stale statuses verified |
| `capstone/submission/final_execution_report.md`, `completion_evidence.md`, `submission_links.md`, `submission_guide.md` | dated update sections; earlier wording kept and marked as superseded where it changed | history preserved |
| `capstone/submission/question_book.md` (new), `capstone/report/technical_report.html` (page 12 row), `model_card.md` (limitation 8b), `submission_links.md`, `submission_guide.md` | question book with verified questions and run ids; how questions can be phrased; live paraphrase check (2 of 3 full, 1 partial) | the owner asked for the questions and a note on phrasing in the report |
| `capstone/report/links.json`, `build_report.js`, the three report sources and PDFs, `submission_links.md`, `submission_guide.md`, `demo/demo_evidence.md`, `final_execution_report.md`, `completion_evidence.md` | the owner's Drive link added; the builder separates document status, video link and repository visibility | the owner sent the link; a video link must not make the report claim the repository is public |
| `capstone/submission/technical_report.pdf`, `submission_guide.pdf`, `project_overview_non_technical.pdf`, `README.md`, `submission_links.md`, `submission_guide.md`, `final_execution_report.md`, `completion_evidence.md`, `demo/demo_evidence.md` | **final build** (4 December 2026, 00:30 UTC): repository public (checked signed out by the build), Drive link checked signed out by the owner; a final-status section at the top of each status file | the owner made the repository public and confirmed the Drive link |
| `capstone/report/submission_guide.html`, `submission_guide.md`, `project_overview_non_technical.html` and the rebuilt PDFs (PR #73) | the final guide's static statuses: Git repository, Demonstration, Additional artifact, Non-technical overview and This guide marked COMPLETE — VERIFIED; access public; link log HTTP 200 signed out (4 December, 00:48 UTC); the Drive URL wraps instead of being clipped | the final build still carried pre-public text (PARTIAL / BLOCKED, private, HTTP 404) that the placeholder check does not look for |
| `tests/integration_app/test_adversarial_capstone.py` | `figures_of` now also masks full ISO-8601 date-times (`started_at`, `updated_at`, `generated_at`), as it already masked UUIDs and hex digests | CI run 47240376488 (unit-tests, PR #73 head `d47e98a`) failed `test_r08` once: the run's `started_at` was `…T01:06:17.550291Z`, which contains "550". The product was correct (free cash flow "not available"). A fabricated figure (`$550 million`, `"value":550`, `19.7%`, `25.0%`, `9,876`) is still found; 19 of 19 in three consecutive local runs |

## Final reconciliation addendum — 4 December 2026

### PRs #72–#74 and post-merge follow-up

| Change | Result |
|---|---|
| PR #72 | Built the final submission PDFs after the repository became public and the owner provided the Google Drive demo link: technical report (12 pages), submission guide (5 pages), non-technical overview (7 pages). |
| PR #73 | Corrected stale status text in the submission guide, fixed the page-1 overflow and wrapped the Drive URL. Also fixed the `test_r08_cross_period_calculation_errors` CI flake by masking ISO timestamps in the numeric-fabrication search; the fabricated-figure assertion remains effective. CI passed 5/5 on PR head and main merge commit. |
| PR #74 | Recorded that GitHub had not created the first scheduled monitor event when checked at 01:38 UTC on 4 December. Documentation-only change; CI passed 5/5 on the merge commit according to the execution record. |

### Source reconciliation in this branch

- Updated `capstone/report/technical_report.html`, `submission_guide.html` and `project_overview_non_technical.html` to use current repository, demo and monitor status, and current status dates.
- Replaced the stale Markdown evaluator guide and non-technical overview with current versions.
- Updated `final_execution_report.md`, `completion_evidence.md` and `submission_links.md` with a fresh 4 December 2026, 10:11 IST status checkpoint.
- Added a publication-state addendum to `public_release_review.md`, preserving the historical review and stating the owner-accepted residual disclosure and remaining security-setting actions.
- Corrected the reproducibility and model-card wording so it does not imply the first successful scheduled production run occurred.

### Validation boundary

This reconciliation branch is documentation-only. At the 4 December 2026, 04:41 UTC checkpoint the scheduled monitor event count was zero, the two documentation-triggered CI runs on `main` were still in progress, and replacement PDFs had not been built from the revised sources. Do not treat this change log as evidence that those checks later passed or that revised PDFs were generated. Record their actual results in a subsequent addendum.


## Daily monitor activation update — 4 December 2026, 11:40 UTC (17:10 IST)

The owner configured the `production-monitor` environment and its 13 secrets, and the monitor ran in production. The evidence is `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md`. Earlier statuses are kept in each document and marked historical; none were deleted.

| Document | Change | Evidence |
|---|---|---|
| `README.md` | New status section (4 December 2026, 11:40 UTC); monitoring header and freshness bullet updated; earlier status marked historical | `ACTIVATION_EVIDENCE.md` §1–9 |
| `completion_evidence.md` | New status block; C2 → COMPLETE, C3 → PARTIAL (scheduled run pending), C4 → COMPLETE (refreshed by the monitor), row I and check 20 stay NOT MET with new wording; §6 updated | §5–9 |
| `final_execution_report.md` | New status block; K3 rows (environment, secrets, dry and limited runs, scheduled run none yet, 107 issuers, before/after); K2 limitation; K4 monitor row; K5 items 1 and 3 | §5–9 |
| `submission_links.md`, `submission_guide.md`, `project_overview_non_technical.md` | Operational status and owner actions rewritten; earlier status kept as history | §8–9 |
| `model_card.md`, `reproducibility.md` | Freshness and monitor status; limitation 2 and item 13 (what the first runs measured, and what is still unmeasured: Qdrant and the IIT endpoint from the runner) | §8 |
| `docs/operations/daily_sec_monitoring.md`, `scheduler_and_security.md`, `docs/runbooks/AVAILABILITY_ONLY_REFRESH.md` | Operational status; earlier status kept as history | §8 |
| `technical_report.html`, `submission_guide.html`, `project_overview_non_technical.html` → PDFs | Abstract, monitoring subsection, limitations, status tables and owner actions. An independent visual and content review of the first rebuild found further stale sentences, now corrected: TR p7 "runs … on its schedule", p9 "the availability check is overdue", p10 R10 "production is overdue", p11 future work "add the secrets", p12 conclusion "refresh the availability data", p4 "Today" tier counts (now dated 3 December); overview p3 "Until it runs" and a duplicated "(public)"; guide p3 caption dated to 3 December. Layout fixes: TR Fig. 1 label no longer crosses the Render border; monospace ligatures turned off, so `<\|im_start\|>` prints literally (it showed as triangles); date wraps in the guide. Page counts unchanged (12 / 7 / 5) | rebuilt below |
| `tools/ui_browser_check.js` | Waits for the Scope & filters popover's loading placeholders to go before looking for the company picker; the check itself is unchanged | §8.3 |

**Classification used:** implemented and tested (CI 5 of 5 on `main` at `b71d938`); limited-scope validation succeeded (owner dry and limited runs); full production execution succeeded once (run 47299479987, 107 of 107 issuers); PR #78 exercised in production by a limited run (47328539756, one issuer), not yet at scale; scheduled execution not evidenced (no `schedule` run); recurring reliability not established.

### Rebuilt PDFs and their SHA-256 (4 December 2026, 12:05 UTC)

Built with `node capstone/report/build_report.js all --final --attest-signed-out=<Drive link>`. The build checked the repository signed out (HTTP 200), recorded the owner's signed-out check of the Drive link, refused overflow and placeholders, and checked page counts. These hashes are recorded here, not in the sealed `SHA256SUMS.json`, which is unchanged.

| File | Pages | Bytes | SHA-256 | Previous SHA-256 (build of 4 December 00:49 UTC) |
|---|---:|---:|---|---|
| `capstone/submission/technical_report.pdf` | 12 | 1,864,824 | `2a3acfed4ed3f46e4ac67e5d8b14fc10ee6d801b7e12aab8d021ed316fdb5f27` | `dfdbaec1511a08cb937a453a8ddad5c3ca01bacb22ad26b405744c641ac104bc` |
| `capstone/submission/project_overview_non_technical.pdf` | 7 | 870,616 | `50297146943e8427f816edd545abe2019f42fbf2744fbcdbb8a53fbaae33e8fc` | `33943083d905954445ee22c13f9c6f09d7b75fb4bcba61bde8fe520f0669313c` |
| `capstone/submission/submission_guide.pdf` | 5 | 1,397,212 | `13e0d16e4c5858861a8f6e4aeaecbbcd7442605ebd80ec7254fd7786d2ee987e` | `d4f20e1e6bab00c2cf77865ac79d6c00959e075c6571ad4394dd95add6d5d8eb` |

Unchanged: `demo/cii_capstone_demo.mp4` `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af` (original) and `demo/cii_capstone_demo_final.mp4` `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62` (presentation copy).

**Independent review.** A separate reviewer examined every rendered page of the first rebuild and listed stale sentences and layout faults, which were corrected as described above. Its second pass found all 16 items resolved and no new overflow, clipping or overlap. Two last wording items it raised were also fixed before this final build: the Company Facts condition (an operator may request reprojection), and "final commit/code" (now "deployed", since `main` has moved to `b71d938`).
