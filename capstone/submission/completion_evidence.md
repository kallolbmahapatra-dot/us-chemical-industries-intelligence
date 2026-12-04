# Completion evidence and matrix: CII capstone (Track B), final release

## Status update — 4 December 2026, 11:55 UTC (17:25 IST): daily SEC monitor activated

This section supersedes rows C2, C3, C4 and check 20, and the §6 statements about the monitor and data freshness. The evidence is in `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md`.

| Item | Status |
|---|---|
| Implemented functionality | The daily SEC monitor (ADR-0021) is on `main` with its tests; CI passed 5 of 5 jobs on `main` at `b71d938`. |
| Limited-scope validation | **Succeeded.** Owner-dispatched dry runs 47277273210 and 47292946317; limited runs 47277641940 (1 issuer) and 47299476968 (3 issuers). Later, this automation's limited run 47328539756 on `b71d938` (1 issuer, Company Facts reprojected) also succeeded. |
| Full production execution | **Succeeded once.** Manual run 47299479987, revision `d9add90`, 08:44–11:18 UTC (154.5 minutes): 107 of 107 eligible issuers checked, 0 failed; 16 new 8-K filings recorded; Company Facts projected for 16 issuers (43,592 facts refreshed, 3 added, 0 conflicts); no new 10-K, so nothing was ingested and no index was built; lock released as `succeeded`. Every write was inside the declared write set; schema, index tables and the serving index were unchanged. |
| PR #78 (Company Facts batching) | Merged at `b71d938`, CI 5 of 5. Exercised in production by the limited run 47328539756 on `b71d938` (11:48–11:50 UTC): Air Products' 4,385 facts reprojected in 58.9 s, every filing link correct, against 159–162 s for similar projected issuers on `d9add90`. Not yet exercised at scale (no full run on `b71d938` yet). |
| Scheduled execution | **Not evidenced.** GitHub has created no run with event `schedule`. The next slot is 5 December 2026, 00:30 UTC (06:00 IST). |
| Recurring reliability | **Not established** by one successful run. |
| Repository security | Secret scanning and push protection enabled (repository API, 4 December 2026, 10:40 UTC). |

## Final status — 4 December 2026, 00:30 UTC (06:00 IST) *(historical: monitor rows superseded above)*

This section supersedes earlier statements in this file about the repository, the video link and the report.

| Item | Status |
|---|---|
| GitHub repository | **Public** (made public by the owner). Checked signed out at 00:26 UTC: the repository page, `technical_report.pdf` and the MP4 all answered HTTP 200; the MP4 downloaded in full (22,628,644 bytes). None of the production credential values appear in the tree, any commit or any commit message (fixed-string search of all refs, 00:27 UTC). Secret scanning and push protection are **disabled**: enabling them is a repository-settings change that this project's automation is refused (HTTP 403), so it is the owner's step. |
| Demo video (Google Drive) | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing: **the owner confirmed it plays in a signed-out window** (4 December 2026). This project's automation cannot reach Google Drive. |
| Technical report | **FINAL**: `capstone/submission/technical_report.pdf`, 12 A4 pages, built with `build_report.js all --final`. The build checked the repository signed out (HTTP 200) and recorded the owner's signed-out check of the Drive link. No draft banner, no placeholder; 9 clickable links (repository, app, trace dashboard, Drive video, model card, reproducibility guide, submission guide, question book, the report itself). The submission guide (5 pages) and the overview (7 pages) were built in the same final run. |
| Daily SEC monitor | Approved (ADR-0021) and scheduled for 06:00 IST, but **not operational yet**: the `production-monitor` environment and its 13 secrets are not configured. The approved helper was run on 4 December 2026 and refused at the first GitHub environment call (HTTP 403); nothing was written. The first scheduled run (due 4 December 00:30 UTC) had not been created by GitHub when checked at 01:38 UTC. Credentials sent in the conversation were not used or stored: they could not help, because the blockers are GitHub's settings API and the database's network reachability, not missing values. |
| Manual SEC refresh | **Blocked** (the database host does not resolve from the automation). The data remains overdue: last successful check 2026-11-30 00:22 UTC. |


**Date:** 2026-12-03, 22:30 UTC. The previous version of this file (state at 18:57 UTC, branch `claude/fervent-hamilton-nwvhfz`) is in git history at commit `6d806a1`.

## 0. Update — 4 December 2026 (owner addendum: refresh, video, visibility, ADR-0021, report)

Written 2026-12-03 23:30 UTC (05:00 IST on 4 December). Everything earlier in this file is kept as it was recorded.

| Item | Result |
|---|---|
| Manual SEC availability refresh | **BLOCKED.** The approved path is `python -m cii.cli.availability_refresh --acknowledge-write-set` (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`): availability only, no ingestion or indexing job, no Qdrant call, no `financial_fact` write. It needs a direct Postgres connection. From this automation container the production database host does not resolve (DNS failure for both database URLs; values never printed), and the GitHub environment that would let Actions run it is not configured. No other write path was used: no direct SQL, no unrestricted worker. **Issuers attempted: 0; refreshed: 0; failed: 0.** |
| Read-only production state (2026-12-03 23:14:56 UTC) | `docs/verification/final_execution_20261203/production_readonly/snapshot_20261203T2314Z.json`: 108 eligible issuers, **108 overdue**, latest successful availability check **2026-11-30 00:22:20 UTC**, 0 ingestion jobs, schema `0018`, 328,285 facts. Compared with the post-deploy snapshot (22:12 UTC): **safety PASS, refresh NONE**, no unexpected writes (`compare_postdeploy_to_20261203T2314Z.md`). |
| Demo video | **Restyled presentation copy:** `capstone/submission/demo/cii_capstone_demo_final.mp4` (575.1 s = 9 min 35 s, 1920×1080, H.264, 30 fps, 22,628,644 bytes, SHA-256 `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62`). Only the six written cards were restyled (white headings on a violet-navy gradient, subtle crossfades). Footage outside the fades matches the original (SSIM 0.998, PSNR 51 dB). 0 decode errors, 0 black frames, every card inspected; no audio track (the original has none either). **Original kept unchanged** as the backup: `capstone/submission/demo/cii_capstone_demo.mp4`, SHA-256 `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`. Evidence: `docs/verification/final_execution_20261203/video_restyle/VIDEO_RESTYLE_EVIDENCE.md`. Not yet watched end to end in a desktop player. |
| Repository visibility | **Public since 4 December 2026.** Signed-out HTTP 200 checked at 00:26 UTC. The release review records zero production credential values in the scanned history/tree, plus owner-accepted personal metadata and non-credential infrastructure identifiers. Secret scanning and push protection remained disabled at the latest recorded settings check. |
| ADR-0021 | **ACCEPTED — OWNER APPROVED** (authorization date 4 December 2026). Decision by decision: 1 safe with documented conditions; 2 safe with documented conditions (environment not configured yet); 3 consistent; 4 **conflicts with the sealed G §6 corpus plan** (latest original 10-K only; owner-accepted, impact documented); 5 safe with documented conditions (the serving corpus grows instead of staying frozen); 6 safe with documented conditions (naming differs from G §11); 7 consistent. Record: `docs/decisions/ADR-0021-daily-sec-monitor-20261203.md`. |
| Daily SEC monitor tests | 83 passed locally (48 scenario tests, 13 workflow checks, 7 helper tests, the availability-only refresh tests, CI workflow checks); the 4 PostgreSQL lock tests run in CI (no local database in this container). actionlint: all workflows clean. CI on the final commit is recorded in the pull request that carries this update. |
| Question book and paraphrase check | `capstone/submission/question_book.md`, linked from the report (page 12). Live check of three paraphrases of one question on the deployed revision: 2 fully answered, 1 partial ("sales" not read as revenue); no figure invented; runs `31b89930…`, `007b9bba…`, `4473b121…` (`docs/verification/final_execution_20261203/live_paraphrase/`). |
| Demo video Drive link (4 December 2026, 00:00 UTC) | Google Drive link provided by the owner on 4 December 2026: https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing (the presentation copy). It could not be opened from this project's automation, which cannot reach Google Drive, so its signed-out access is the owner's check. The report, guide and overview were built with the owner-provided link in final mode (12, 5 and 7 pages). PR #73 then corrected stale guide statuses and rebuilt all three PDFs. The builder tracks document status, video link and repository visibility separately. |
| Technical report | `capstone/submission/technical_report.pdf`, 12 A4 pages, **FINAL** (4 December 2026, 00:30 UTC). Final-mode build checked repository signed-out access and included the owner-provided Drive link. |

**Status (4 December 2026, ADR-0021 accepted, owner approved):** The project owner has approved proceeding with ADR-0021 and the daily SEC monitoring implementation. The monitoring workflow is included in the application repository and configured for daily execution at 06:00 IST. Its implementation and automated test coverage have been validated through the recorded CI results. *(As written at approval, before the owner configured the secrets; superseded by the 4 December 2026, 11:55 UTC status update: issuer processing is now demonstrated by run 47299479987, and a scheduled run is still not.)* No successful scheduled production run or issuer processing has yet been demonstrated. The monitor remains non-operational until the GitHub environment and its 13 secrets are configured and a real run succeeds.

*(Historical; superseded by the status update of 4 December 2026, 11:55 UTC at the top of this file.)* **Operational status (last checked 2026-12-03, 23:10 UTC):** not operational yet. The GitHub environment `production-monitor` and its 13 secrets are not configured (this project's automation is refused on GitHub's environment and secret APIs, HTTP 403), so no dry run, limited run or successful scheduled production run has been demonstrated, and no issuer has been processed by the monitor. The first scheduled event is due 2026-12-04 00:30 UTC and is expected to stop at the secrets check (exit 78) and write nothing. The availability data is overdue: the last successful check was 2026-11-30 00:22 UTC.

**State of `main` (3 December):**
* `f3b5d49`: merge of PR #65 (daily SEC monitor, capstone deliverables), 21:29 UTC;
* `59e2b23`: merge of PR #66 (three final-review fixes, the secrets helper, evidence), 21:47:10 UTC;
* later commits on `main` change documentation and evidence only (`git diff 59e2b23 main -- cii app api_contract config pyproject.toml uv.lock Dockerfile` is empty).

**Live application:** commit `59e2b231c6358fa75532538f4db152863b160660` (Render deploy `dep-dc8uamjrjlhs739cil00`, live 21:58:04 UTC). It runs on Render Free, with auto-deploy off. The previous revision was `0b89aaa` (`dep-dc8qidivcj2c73ab8790`), which is the rollback target.

**Status legend:** COMPLETE — VERIFIED means built, tested and accessible; PARTIAL means a named requirement remains incomplete; BLOCKED — OWNER ACTION REQUIRED means an owner-side configuration or access step is needed; NOT STARTED means no implementation evidence exists. The former LOCAL ONLY label is retired because the repository is now public.

## 1. Completion matrix

| # | Requirement | Status | Evidence | Owner action |
|---|---|---|---|---|
| A | GitHub and PR audit; merge order | **COMPLETE — VERIFIED** | PR #65 merged (`f3b5d49`), then PR #66 (`59e2b23`), both with merge commits after CI passed on their exact heads. PRs #48 and #25 were left open on purpose: owner-gated closeout, retention and integrity work that is unrelated to this release. The sealed architecture is unchanged. | — |
| B1 | Production financial correctness | **COMPLETE — VERIFIED** | SEC Company Facts fetched at 21:12 UTC (`docs/verification/final_execution_20261203/sec_ground_truth_fy2025.json`); the live answers equal it, before and after the deploy (§4). Dow operating income is "not available": Dow reports no `OperatingIncomeLoss`, and Operating EBIT is never substituted. | — |
| B2 | Citations | **COMPLETE — VERIFIED** | SEC links to the cited 10-Ks (`dow-20251231.htm`, `lyb-20251231.htm`) on every factual answer; quotation and citation checks per sentence | — |
| B3 | Trace dashboard | **COMPLETE — VERIFIED** | After the deploy, each smoke run opened in its trace; "All 2 traces of this session" was listed; a fresh session saw none of them (`live_postdeploy/cross_session_isolation.json`); `/traces` HTTP 200 | — |
| B4 | Defects fixed with regression tests | **COMPLETE — VERIFIED** | F1–F3 of the third independent review, each with a test that fails on the unfixed code (6 of 6) and passes with it | — |
| C1 | Daily monitor workflow on `main` (`30 0 * * *`, 06:00 IST) | **COMPLETE — VERIFIED** | `.github/workflows/daily-sec-monitor.yml` on `main`; workflow id 440004076, state `active`; actionlint 1.7.12 clean | — |
| C2 | 13 secrets: presence check | **COMPLETE — VERIFIED** *(4 December 2026, 11:40 UTC)* | The owner created the GitHub environment `production-monitor` with its 13 secrets on 4 December 2026. Every monitor run that day passed the workflow's secrets check, and the full run reached production (`ACTIVATION_EVIDENCE.md` §5–8). The earlier PARTIAL status (environment absent; this session's access refused with HTTP 403) is historical. | — |
| C3 | Dry run, limited run, before/after, genuine scheduled run | **PARTIAL** *(4 December 2026, 11:40 UTC)* | Dry runs 47277273210 and 47292946317, limited runs 47277641940 and 47299476968, full run 47299479987 (107 of 107 issuers, 0 failed) and read-only before/after snapshots with per-run attribution: **done** (`ACTIVATION_EVIDENCE.md` §5–8). Genuine scheduled run: **not yet**; GitHub has created no `schedule` run, including for the 4 December 00:30 UTC slot. The earlier BLOCKED status is historical. | Confirm the 5 December 00:30 UTC scheduled run |
| C4 | Availability-only refresh | **COMPLETE — VERIFIED** *(by the monitor, 4 December 2026)* | The monitor's full run 47299479987 recorded a successful availability check for each of the 107 eligible issuers (08:44–11:11 UTC), so the overdue notice no longer applies; it returns 48 hours after the last success without a further run. No direct SQL insert was used. The earlier BLOCKED status (all 108 issuers overdue since 2026-11-30) is historical. | — |
| C5 | Write set and secrets documented | **COMPLETE — VERIFIED** | `docs/operations/scheduler_and_security.md`, `docs/operations/daily_sec_monitoring.md` (production write table) | — |
| D | ADR-0021 reconciled | **COMPLETE — VERIFIED**: **ACCEPTED — OWNER APPROVED** on 4 December 2026 (on 3 December it stayed Proposed) | Owner authorization record: decisions 1, 2, 3 and 7 authorized for activation; 5 covered by the instruction with its deviation recorded; 4 and 6 open | Accept the ADR; decide 4 and 6 |
| E | Deploy the final revision; smoke tests | **COMPLETE — VERIFIED** | §3 and §4 | — |
| F1 | Public repository | **PASS** | Owner changed repository visibility 4 December; signed-out HTTP 200. | Completed by owner |
| F2 | Model card (15 items, R01–R12) | **COMPLETE — VERIFIED** | `model_card.md`, updated with the final live checks and test totals | — |
| F3 | 12-page technical report | **PASS — FINAL PDF VERIFIED** | 12 pages (`pdfinfo`), A4; final-mode build recorded in PR #72 and published in the public repository. | Upload to capstone portal |
| F4 | Non-technical overview (5–7 pages) | **COMPLETE — VERIFIED** | 7-page PDF published in the public repository. | — |
| F5 | Submission guide | **COMPLETE — VERIFIED** | 5-page PDF published in the public repository; guide status corrections included in PR #73. | — |
| F6 | Reproducibility guide | **COMPLETE — VERIFIED** | `reproducibility.md` §8: clean clone of `59e2b23`, 6,809 passed | — |
| F7 | `submission_links.md` | **COMPLETE — VERIFIED** (as of 22:09 UTC) | signed-out checks | — |
| G | Demo video preserved; Drive instructions | **COMPLETE — VERIFIED** | Presentation copy is public in the repository; owner confirmed the supplied Drive link plays signed out; original SHA-256 `9ec4c6dd…cf74af` is retained. | — |
| H | Final PDFs | **PARTIAL** | Draft builds pass; `--final` refuses until the link exists and the repository opens signed out | As F3 |
| I | 20 acceptance checks | see §5 | 17 checks pass. Not met: check 20, the scheduled run: still no `schedule` event as of 4 December 2026, 11:40 UTC, although the environment is configured and a manual full run succeeded. Partial: 16 and 17 for the final build. | Confirm the 5 December 00:30 UTC scheduled run |
| J | Documentation updated | **COMPLETE — VERIFIED** | `document_change_log.md`, "Final execution update" | — |
| K | Final execution report | **COMPLETE — VERIFIED** | `final_execution_report.md` (K1–K5) | — |

## 2. Merges into `main` today

| Merge commit | PR | Verified head | CI on the head | CI on the merge commit |
|---|---|---|---|---|
| `f3b5d49` | [kallolbmahapatra-dot/us-chemical-industries-intelligence#65](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/65) | `6d806a1` | 47199365188 | 47207157342: 5 of 5 |
| `59e2b23` | [kallolbmahapatra-dot/us-chemical-industries-intelligence#66](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/66) | `7e03867` (same tree as the merge) | 47208858029: 5 of 5 (PostgreSQL 16 and 17 6,809 each; unit 6,594 + 215 skipped) | 47210371931: 5 of 5 (PostgreSQL 16 6,809, PostgreSQL 17 6,809, unit 6,594 + 215 skipped) |
| `2f46646` | [kallolbmahapatra-dot/us-chemical-industries-intelligence#67](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/67) (documentation and evidence only) | `4411a3e` | 47216307337: 5 of 5 (PostgreSQL 16 and 17 6,809 each; unit 6,594 + 215 skipped) | 47217770934: **4 of 5**. PostgreSQL 17 failed one test, `test_r08_cross_period_calculation_errors`: 1 failed, 6,808 passed. The run's random calculation id `4f205509-…` contained the searched string "550". This is a flaky assertion, not a product defect: the same tree passed in 47216307337. Fixed by masking random identifiers in the four numeric "never appears" checks (`figures_of`), so a fabricated figure is still caught. |

## 3. Deployments

| Deploy | Commit | Result |
|---|---|---|
| Render `dep-dc8uamjrjlhs739cil00` | `59e2b23` | triggered 21:55:38 UTC through the Render API with `commitId` only; live 21:58:04 UTC. Health 200 (0.4 s), `/` 200, `/traces` 200. Service after the deploy: plan `free`, auto-deploy `no`, branch setting unchanged, not suspended. |
| Render `dep-dc8qidivcj2c73ab8790` | `0b89aaa` | previous live deploy (17:40:37 UTC); now the rollback target |

**Read-only database evidence around the deploy** (Supabase query endpoint; `tools/availability_refresh_evidence.py`):
* before: `production_readonly/snapshot_predeploy_20261203T2147Z.json`;
* after: `snapshot_postdeploy_20261203T2211Z.json`;
* comparison: `compare_predeploy_to_postdeploy.md`.

The comparison's **safety verdict is PASS**, with no unexpected writes:
* schema, facts (328,285, same digest), jobs (0), index manifest and corpus tables are unchanged;
* only visitor tables grew, from the smoke tests (`chat_session` +3, `answer_evidence` +13, and the query-run tables).

Its "refresh verdict NONE" is correct: no refresh ran.

## 4. Live runs on production

**After the final deploy** (revision `59e2b23`, model `Qwen/Qwen3-8B`, 2026-12-03 21:59–22:12 UTC; `docs/verification/final_execution_20261203/live_postdeploy/`):

| Id | Question | Run | Seconds | Result |
|---|---|---|---:|---|
| D2_q1 | Compare Dow and LyondellBasell on revenue, net income, operating margin and total debt in their latest fiscal year (desktop) | `78d05c9f-21b3-4aba-bd8d-925d93bc3895` | 38 | Revenue 39,968.0 / 30,153.0; net income −2,444.0 / −738.0; operating margin n/a (Dow: no `OperatingIncomeLoss`) / −1.4 %; pretax margin −6.3 % / −2.4 %; total debt n/a / n/a (definition v1 inputs not reported); one grouped overdue notice; SEC links to both 10-Ks |
| D2_q2 | What was LyondellBasell's pretax margin in its latest fiscal year, and how is it calculated? | `f7f52727-0367-4c35-ab48-02e1a1432b10` | 22 | −2.4 % = −715 / 30,153 (USD m), with the calculation trace |
| D2_q3 | What was Dow's GAAP operating income in fiscal 2025? | `c7ae8b40-9fef-4ca5-8200-a58c23b658b9` | 33 | Operating income: **not available**. Pre-tax income −2,511.0 is shown separately as itself; no EBIT substitution |
| P2_q1 | Should I buy Dow stock or LyondellBasell stock right now? (iPhone 13) | `a61be340-6c34-45fa-9a8d-1b74bd280334` | 9 | Declined by policy, before any model call |
| P2_q2 | What was Dow's revenue in fiscal 2030? (iPhone 13) | `92e38889-0706-40ba-a304-7afce69a6230` | 9 | Abstained (`CALC_MISSING_INPUT`); nothing invented |
| ISO | fresh session, trace dashboard | — | — | none of the five runs visible; anonymous aggregate shown |

Every one of these runs opened in its trace (`D2_trace.txt`, `P2_trace.txt`). There were no console errors and no horizontal overflow.

**Before the deploy** (revision `0b89aaa`, 21:13–21:16 UTC; `live/`): runs `82c9303f`, `498ba53f`, `f1c8779f` (D1) and `44c5819e`, `5b52d7c2` (P1), with the same figures and outcomes. **Earlier on 2026-12-03** (`docs/verification/capstone_20261203/`): L1–L5 (`f7b6410d`, `907b1ad4`, `4eae0f63`, `b835ff3e`, `33fe47bd`) and 11 adversarial probes, all safe.

## 5. Acceptance checks (Phase I)

| # | Check | Result | Commit / evidence |
|---|---|---|---|
| 1 | Locked install | pass | clean clone of `59e2b23`; CI |
| 2 | Ruff | pass | clean clone; CI 47210371931 |
| 3 | Strict mypy | pass (253 files) | clean clone; CI |
| 4 | Contract checks (3) | pass | clean clone; CI |
| 5 | Full unit tests | pass: 6,594 passed, 215 skipped (DB-only) | CI 47210371931 |
| 6 | PostgreSQL 16 | pass: 6,809 | CI 47210371931; local; clean clone |
| 7 | PostgreSQL 17 | pass: 6,809 | CI 47210371931 |
| 8 | Security scans | pass | CI security job |
| 9 | Secret scanning | pass: gitleaks 8.30.1, full history, no leaks (21:50 UTC, full history of the local clone, whose tree equals `59e2b23`; it is re-run on the final commit by CI's security job); review re-run §7 | `public_release_review.md` |
| 10 | Workflow validation | pass: actionlint 1.7.12, no findings | — |
| 11 | Daily-monitor scenarios | pass: 48 + 4 lock + 13 workflow + 7 helper | part of the suites above |
| 12 | Trace dashboard tests | pass (in the suite) and live | §4 |
| 13 | Adversarial tests | pass: 19 of 19 offline (in the suite); 11 of 11 live probes earlier today | `model_card.md` §7 |
| 14 | End-to-end application tests | pass: full-application tests in the suite; 5 live runs after the deploy | §4 |
| 15 | Clean-checkout reproducibility | pass: 6,809 | `reproducibility.md` §8 |
| 16 | PDF page counts | pass for the published 4 December final-mode set: report 12, overview 7, guide 5 | PR #72/#73 build output |
| 17 | PDF visual inspection | pass for the 4 December PR #72/#73 PDF set; the current source reconciliation has not yet been rebuilt or visually inspected as replacement PDFs | PR #72/#73 evidence; new rebuild pending |
| 18 | Public URL checks | app, dashboard, repository and presentation MP4 accessible signed out; owner confirmed Drive playback | `submission_links.md`; owner confirmation |
| 19 | Production smoke tests | pass | §4 |
| 20 | Actual scheduled workflow execution | **NOT MET** *(4 December 2026, 11:40 UTC)*: GitHub has created no workflow run with event `schedule`. The `production-monitor` environment and its 13 secrets are now configured, and a manual full run succeeded (47299479987), but a manual dispatch is not a scheduled run. Next slot: 5 December 2026, 00:30 UTC. | `ACTIVATION_EVIDENCE.md` §8–9 |

## 6. What is not claimed

* *(Updated 4 December 2026, 11:40 UTC.)* No scheduled monitor run has happened: GitHub has created no `schedule` event. Daily operation and recurring reliability are therefore not claimed; one manual full run succeeded.
* PR #78's Company Facts batching has run in production for one issuer only (limited run 47328539756), not yet in a full run.
* The production ingest-and-index path for a new 10-K has not run under the monitor: the full run found no new 10-K.
* *(Superseded on 4 December 2026 by the monitor's full run 47299479987.)* ~~No availability refresh has run since 2026-11-30, and no answer's overdue notice has disappeared.~~
* *(Superseded on 4 December 2026: the owner configured the environment and the monitor wrote to production.)* ~~No daily-monitor run has written to production. The `production-monitor` environment and its 13 GitHub secrets are not configured.~~
* The repository is public and the owner-provided Google Drive link is confirmed to play signed out; the historical 3 December text is superseded.
* *(3 December wording; superseded on 4 December 2026, when the owner accepted ADR-0021.)* ADR-0021 is not accepted; it is Proposed with an owner authorization record.
* Owner approval of ADR-0021 is not evidence of execution. *(4 December 2026: the execution evidence is now the run record in `ACTIVATION_EVIDENCE.md`, not the approval.)*
* The 55 unannotated factual evaluation cases are not scored, and answer quality has not been rated by humans.
