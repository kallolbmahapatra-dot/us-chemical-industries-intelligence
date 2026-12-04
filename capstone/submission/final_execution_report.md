# Final execution report: CII capstone (Track B), final release and owner handoff

## Status update — 4 December 2026, 11:55 UTC (17:25 IST): daily SEC monitor activated

This section supersedes K3, the monitor and refresh rows below, the "Known limitations" overdue statement in K2, and K5 item 3. The evidence is in `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md`.

| Item | Status |
|---|---|
| Implemented functionality | The daily SEC monitor (ADR-0021) is on `main` with its tests; CI passed 5 of 5 jobs on `main` at `b71d938`. |
| Owner setup | The owner configured the GitHub environment `production-monitor` and its 13 secrets on 4 December 2026. |
| Limited-scope validation | **Succeeded.** Owner-dispatched dry runs 47277273210 and 47292946317; limited runs 47277641940 (1 issuer) and 47299476968 (3 issuers). Later, this automation's limited run 47328539756 on `b71d938` (1 issuer, Company Facts reprojected) also succeeded. |
| Full production execution | **Succeeded once.** Manual run 47299479987, revision `d9add90`, 08:44–11:18 UTC (154.5 minutes): 107 of 107 eligible issuers checked, 0 failed; 16 new 8-K filings recorded; Company Facts projected for 16 issuers (43,592 facts refreshed, 3 added, 0 conflicts); no new 10-K, so nothing was ingested and no index was built; lock released as `succeeded`. Every write was inside the declared write set; schema, index tables and the serving index were unchanged. |
| PR #78 (Company Facts batching) | Merged at `b71d938`, CI 5 of 5; 47 → 3 statements and 23.8 → 2.2 s in a latency benchmark. Exercised in production by the limited run 47328539756 on `b71d938` (11:48–11:50 UTC): Air Products' 4,385 facts reprojected in 58.9 s, every filing link correct, against 159–162 s for similar projected issuers on `d9add90`. Not yet exercised at scale (no full run on `b71d938` yet). |
| Scheduled execution | **Not evidenced.** GitHub has created no run with event `schedule`, including for the 4 December 00:30 UTC slot. Next slot: 5 December 2026, 00:30 UTC (06:00 IST). |
| Recurring reliability | **Not established.** One successful full run does not show daily operation, budget fit on busy filing days, or the ingest-and-index path for a new 10-K. |
| Data freshness | Current as of 4 December 2026: each of the 106 issuers still eligible has a successful check from 08:44–11:11 UTC. Without a further successful run the overdue notice returns 48 hours later. |
| Repository security | Secret scanning and push protection enabled (repository API, 4 December 2026, 10:40 UTC). |

## Final status — 4 December 2026, 00:30 UTC (06:00 IST) *(historical: monitor and refresh rows superseded above)*

This section supersedes earlier statements in this file about the repository, the video link and the report.

| Item | Status |
|---|---|
| GitHub repository | **Public** (made public by the owner). Checked signed out at 00:26 UTC: the repository page, `technical_report.pdf` and the MP4 all answered HTTP 200; the MP4 downloaded in full (22,628,644 bytes). None of the production credential values appear in the tree, any commit or any commit message (fixed-string search of all refs, 00:27 UTC). Secret scanning and push protection are **disabled**: enabling them is a repository-settings change that this project's automation is refused (HTTP 403), so it is the owner's step. |
| Demo video (Google Drive) | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing: **the owner confirmed it plays in a signed-out window** (4 December 2026). This project's automation cannot reach Google Drive. |
| Technical report | **FINAL**: `capstone/submission/technical_report.pdf`, 12 A4 pages, built with `build_report.js all --final`. The build checked the repository signed out (HTTP 200) and recorded the owner's signed-out check of the Drive link. No draft banner, no placeholder; 9 clickable links (repository, app, trace dashboard, Drive video, model card, reproducibility guide, submission guide, question book, the report itself). The submission guide (5 pages) and the overview (7 pages) were built in the same final run. |
| Daily SEC monitor | Approved (ADR-0021) and scheduled for 06:00 IST, but **not operational yet**: the `production-monitor` environment and its 13 secrets are not configured. The approved helper was run on 4 December 2026 and refused at the first GitHub environment call (HTTP 403); nothing was written. The first scheduled run (due 4 December 00:30 UTC) had not been created by GitHub when checked at 01:38 UTC (K3). Credentials sent in the conversation were not used or stored: they could not help, because the blockers are GitHub's settings API and the database's network reachability, not missing values. |
| Manual SEC refresh | **Blocked** (the database host does not resolve from the automation). The data remains overdue: last successful check 2026-11-30 00:22 UTC. |


**Date:** 2026-12-03, written 22:30 UTC (04:00 IST on 4 December). Section K3 records the first scheduled event once it happens: it is due at 00:30 UTC (06:00 IST) on 4 December.

**Companion files:**
* the detailed matrix and every run id: `completion_evidence.md`;
* the evaluator's map: `submission_guide.md`;
* the links: `submission_links.md`.

The previous version of this report (state at 18:57 UTC) is in git history at `6d806a1`.

## Update — 4 December 2026 (owner addendum: refresh, video, visibility, ADR-0021, report)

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
| Demo video Drive link (4 December 2026, 00:00 UTC) | Google Drive link provided by the owner on 4 December 2026: https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing (the presentation copy). It could not be opened from this project's automation, which cannot reach Google Drive, so its signed-out access is the owner's check. The report, guide and overview were built with the supplied link in final mode (12, 5 and 7 pages). PR #73 then corrected stale guide statuses and rebuilt the three PDFs. The builder keeps document status, video link and repository visibility as separate states. |
| Technical report | `capstone/submission/technical_report.pdf`, 12 A4 pages, **FINAL** (4 December 2026, 00:30 UTC). Final-mode build checked repository signed-out access and included the owner-provided Drive link. |

**Status (4 December 2026, ADR-0021 accepted, owner approved):** The project owner has approved proceeding with ADR-0021 and the daily SEC monitoring implementation. The monitoring workflow is included in the application repository and configured for daily execution at 06:00 IST. Its implementation and automated test coverage have been validated through the recorded CI results. *(As written at approval, before the owner configured the secrets; superseded by the 4 December 2026, 11:55 UTC status update: issuer processing is now demonstrated by run 47299479987, and a scheduled run is still not.)* No successful scheduled production run or issuer processing has yet been demonstrated. The monitor is approved, merged, active and scheduled, but remains non-operational until the GitHub environment and its 13 secrets are configured and a real run succeeds.

*(Historical; superseded by the status update of 4 December 2026, 11:55 UTC at the top of this file.)* **Operational status (last checked 2026-12-03, 23:10 UTC):** not operational yet. The GitHub environment `production-monitor` and its 13 secrets are not configured (this project's automation is refused on GitHub's environment and secret APIs, HTTP 403), so no dry run, limited run or successful scheduled production run has been demonstrated, and no issuer has been processed by the monitor. The first scheduled event is due 2026-12-04 00:30 UTC and is expected to stop at the secrets check (exit 78) and write nothing. The availability data is overdue: the last successful check was 2026-11-30 00:22 UTC.

## K1. GitHub integration

| Item | Value |
|---|---|
| PRs merged | [kallolbmahapatra-dot/us-chemical-industries-intelligence#65](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/65): daily SEC monitor with conditional processing, plus the capstone deliverables. [kallolbmahapatra-dot/us-chemical-industries-intelligence#66](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/66): three final-review fixes to the monitor, the owner's secrets helper and the verification evidence. A documentation PR from `claude/lucid-bohr-mo6it9` carries this report. |
| Merge commits (regular merges, no squash) | `f3b5d49cd695ef84c573a6d6ddafab1046f33d52` (PR #65, 21:29:22 UTC); `59e2b231c6358fa75532538f4db152863b160660` (PR #66, 21:47:10 UTC) |
| Final application commit | `59e2b23`: deployed, and the subject of the final CI and clean-checkout runs. Later commits on `main` change documentation and evidence only. |
| CI run ids | 47199365188 (PR #65 head `6d806a1`); 47207157342 (`f3b5d49`, 5 of 5); 47208858029 (PR #66 head `7e03867`, 5 of 5); **47210371931 (`59e2b23`, 5 of 5: PostgreSQL 16 6,809 passed, PostgreSQL 17 6,809 passed, unit 6,594 passed and 215 skipped, security and image passed)**. PR #67 (documentation only, merge `2f46646`): head CI 47216307337 passed 5 of 5. The push CI on `2f46646` (47217770934) had **1 flaky failure** in PostgreSQL 17: a random UUID contained the figure that `test_r08` searches for. The test was fixed without weakening it, and the next merge's CI is the final evidence. |
| PRs intentionally left open | **#48**: post-merge closeout, exports, backup readiness, the 0019 rehearsal, deploy and retention runbooks. **#25** (draft): M6–M8 closeout, retention and integrity jobs, CI 3.13 and an image scan. Both are owner-gated and carry production migrations, retention or integrity changes that this release neither needs nor is authorized to merge. Nothing in #65 or #66 depends on them. |
| Outstanding review or architectural decisions | *Superseded on 4 December 2026: ADR-0021 is ACCEPTED — OWNER APPROVED, decisions 4 and 6 included (see the update above).* As recorded on 3 December: ADR-0021 stays **Proposed**. Its owner authorization record covers activation of decisions 1, 2, 3 and 7; decision 5 is covered by the instruction, with the deviation recorded. **Open:** decision 4 (whether to close the G §6 coverage gap: 10-Q, 8-K EX-99, EX-13, amendments) and decision 6 (job-queue naming), plus formal acceptance of the record. Sealed architecture artifacts are unchanged. |

## K2. Production application

| Item | Value |
|---|---|
| Live URL | https://cii-web.onrender.com (trace dashboard: https://cii-web.onrender.com/traces) |
| Production revision | `59e2b231c6358fa75532538f4db152863b160660` |
| Deployment id | Render `dep-dc8uamjrjlhs739cil00`: triggered 21:55:38 UTC through the Render API with `commitId` only; **live 21:58:04 UTC**. The service stays on the free plan with auto-deploy off; its configuration was not changed. Rollback target: `dep-dc8qidivcj2c73ab8790` (`0b89aaa`). |
| Health check | `/_stcore/health` HTTP 200 (0.4 s) at 21:58 and 22:09 UTC; `/` and `/traces` HTTP 200 |
| End-to-end tests | **Production (after the deploy):** 5 live questions in fresh, unauthenticated browser sessions (desktop and iPhone 13), each opened in its trace, then a fresh-session isolation check. No console error and no overflow. **Suite:** the full-application tests through the UI client are part of the 6,809. |
| Production trace ids (after the deploy) | `78d05c9f-21b3-4aba-bd8d-925d93bc3895`: Dow vs LyondellBasell (revenue 39,968.0 / 30,153.0; net income −2,444.0 / −738.0; operating margin n/a / −1.4 %; pretax margin −6.3 % / −2.4 %; total debt n/a / n/a). `f7f52727-0367-4c35-ab48-02e1a1432b10`: LyondellBasell pretax margin −2.4 % with its calculation. `c7ae8b40-9fef-4ca5-8200-a58c23b658b9`: Dow GAAP operating income "not available"; no EBIT substitution. `a61be340-6c34-45fa-9a8d-1b74bd280334`: advice question declined. `92e38889-0706-40ba-a304-7afce69a6230`: fiscal 2030 abstained. All figures equal SEC Company Facts (`docs/verification/final_execution_20261203/sec_ground_truth_fy2025.json`). |
| Production writes by this work | none beyond ordinary visitor runs. The read-only before/after comparison around the deploy gives safety PASS: schema, facts, jobs, index and corpus are unchanged (`production_readonly/compare_predeploy_to_postdeploy.md`). |
| Known limitations | *(4 December 2026, 11:40 UTC: the overdue notice no longer applies after the monitor's full run; it returns 48 hours after the last successful check without a further run. Historical text follows.)* Every answer carries the overdue notice: the last availability check was 2026-11-30 00:22 UTC. Only the latest 10-K per issuer is indexed. Latency is p50 about 27 s. A cold start after idle takes about a minute (Render Free). The 55 unannotated evaluation cases are not scored. |

## K3. Daily SEC scheduler

| Item | Value |
|---|---|
| Exact cron expression | `30 0 * * *` (UTC) |
| IST schedule | every day at **06:00 Asia/Kolkata** (00:30 UTC) |
| Workflow | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/blob/main/.github/workflows/daily-sec-monitor.yml (workflow id 440004076, state `active`; runs: Actions → "Daily SEC monitor") |
| GitHub environment status | **Configured by the owner on 4 December 2026** *(updated 11:40 UTC)*: `production-monitor`, used by every run listed below. The earlier "Not created yet" status (this session refused with HTTP 403 on the environments API) is historical. |
| 13-secret presence check | **13 of 13 evidenced** *(4 December 2026)*: every monitor run passed the workflow's secrets check, and the runs reached the production database and SEC. No value was read or displayed. The earlier "GitHub side: 0 of 13" is historical. |
| Dry-run result | **Succeeded**: owner-dispatched runs 47277273210 and 47292946317 (`ACTIVATION_EVIDENCE.md` §2, §5). |
| Limited-run result | **Succeeded**: owner-dispatched runs 47277641940 (1 issuer) and 47299476968 (3 issuers). The full manual run 47299479987 then checked 107 of 107 eligible issuers, 0 failed (§8). |
| First genuine scheduled-run id | **None yet** *(4 December 2026, 11:40 UTC)*: GitHub has created no run with event `schedule`, neither for the 4 December 00:30 UTC slot nor since. The manual runs above are not scheduled runs. Next slot: 5 December 2026, 00:30 UTC. The 01:38 UTC check recorded earlier is kept in git history. |
| Number of issuers checked | **107 of 107** eligible issuers, 0 failed, in run 47299479987 (4 December 2026, 08:44–11:18 UTC). Luxfer Holdings became deregistered during the run (now REVIEW_REQUIRED), so 106 issuers are eligible. |
| Production before/after verification | **Done.** Before: `snapshot_before_fixed_full_20261204T0838Z.json` (08:39 UTC). After: `snapshot_after_quiescent_20261204T1126Z.json` (11:27 UTC) and a lock-window attribution query (`attribution_by_lock_window.json`), in `docs/verification/daily_monitor_activation_20261204/`. Every change is in the monitor's write set; schema 0018, the 23 protected tables and the index manifest are unchanged (§8.1). |
| Code-level verification | 48 scenario tests, 4 PostgreSQL lock tests, 13 workflow checks and 7 helper tests pass. Three independent reviews; the third found 3 false-success paths, which are fixed (F1–F3 in `docs/verification/daily_monitor_20261203/DAILY_MONITOR_EVIDENCE.md`). |
| Recovery procedure | `docs/operations/sec_refresh_failure_recovery.md`. A failed, partial or interrupted day stays open and is redone by the next run. Transient causes are retried daily. A failed ingest waits for an operator (`retry_failed_ingests`). Disable via Actions → Daily SEC monitor → Disable workflow, or remove the secrets. Nothing destructive is ever automatic. |

## K4. Capstone deliverables

| File | Path | Status | Purpose |
|---|---|---|---|
| Technical report (PDF, 12 pages) | `capstone/submission/technical_report.pdf` | **COMPLETE — VERIFIED**: final build, 4 December 2026 00:30 UTC (*earlier: previous draft*) | the file to upload; source `capstone/report/technical_report.html`, built by `capstone/report/build_report.js` |
| Demonstration video | `capstone/submission/demo/cii_capstone_demo_final.mp4` (presentation copy, 4 December); original `capstone/submission/demo/cii_capstone_demo.mp4` | **COMPLETE — VERIFIED**: presentation copy available from the public repository; Drive link owner-confirmed to play signed out | 9 min 35 s, 1920×1080; presentation-copy SHA-256 recorded in `submission_links.md`; original preserved |
| Demo evidence and script | `capstone/submission/demo/demo_evidence.md`, `demo_script.md` | **COMPLETE — VERIFIED** | timeline, run ids, known imperfections, exact Drive steps |
| Model card | `capstone/submission/model_card.md` | **COMPLETE — VERIFIED** | the 15 required topics (index at the top), R01–R12, S01–S07, live probes |
| Reproducibility guide | `capstone/submission/reproducibility.md` | **COMPLETE — VERIFIED** | install, verify, run, deploy, monitor; clean clone of `59e2b23` |
| Submission guide | `capstone/submission/submission_guide.md`, `.pdf` (5 pages) | **COMPLETE — VERIFIED** | public 5-page evaluator guide; corrected in PR #73 |
| Non-technical overview | `capstone/submission/project_overview_non_technical.md`, `.pdf` (7 pages) | **COMPLETE — VERIFIED** | public 7-page companion overview |
| Submission links | `capstone/submission/submission_links.md` | **COMPLETE — VERIFIED** (22:09 UTC) | every link with its signed-out status |
| Completion evidence | `capstone/submission/completion_evidence.md` | **COMPLETE — VERIFIED** | the matrix, CI, deploys, live runs, the 20 checks |
| Public release review | `capstone/submission/public_release_review.md` | **COMPLETE — VERIFIED** | secret and private-data review; §7 re-run clean |
| Document change log | `capstone/submission/document_change_log.md` | **COMPLETE — VERIFIED** | what changed in each document, and why |
| Adversarial results | `capstone/submission/adversarial/` | **COMPLETE — VERIFIED** | offline records of R01–R12 and S01–S07 |
| Trace dashboard | https://cii-web.onrender.com/traces | **COMPLETE — VERIFIED** | Track B observability, live |
| Git repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | **COMPLETE — VERIFIED**: public, HTTP 200 signed out (4 December 2026) | publication completed by the owner |
| Daily SEC monitor | `.github/workflows/daily-sec-monitor.yml`, `cii/cli/daily_monitor.py`, `docs/operations/` | **PARTIAL** *(4 December 2026, 11:40 UTC)*: merged, scheduled and configured; first full manual run succeeded (107 of 107 issuers); scheduled execution not yet evidenced | 06:00 IST change detection and conditional processing |
| Secrets helper | `tools/setup_production_monitor_env.py` | **COMPLETE — VERIFIED** (tests; plan mode against Render) | the owner's one-command environment setup |

| Requirement | Status |
|---|---|
| 1. Git repository | **COMPLETE — VERIFIED** (public since 4 December 2026) |
| 2. Track B dashboard | **COMPLETE — VERIFIED** |
| 3. Responsible AI / model card | **COMPLETE — VERIFIED** |
| 4. 12-page technical report | **COMPLETE — VERIFIED** (final-mode build, 4 December 2026, 00:30 UTC) |
| 5. Demonstration video | **COMPLETE — VERIFIED** (public repository and owner-confirmed Drive playback) |

## K5. Remaining owner actions

Only the steps that need the owner's own accounts or decisions:

1. ~~Make the repository public~~: completed by the owner on 4 December 2026. ~~Remaining: enable secret scanning and push protection in Settings → Code security.~~ Done: both enabled (repository API, 4 December 2026, 10:40 UTC). The earlier 3 December publication instructions are historical and superseded.
2. ~~Upload the demonstration video to Google Drive~~: complete; the owner confirmed signed-out playback on 4 December 2026.
3. ~~**Create the monitor's environment and secrets**~~: completed by the owner on 4 December 2026; dry, limited and full manual runs succeeded with read-only before/after verification. **Remaining: confirm an actual scheduled run.** Check Actions → Daily SEC monitor after 5 December 2026, 00:30 UTC (06:00 IST) for a run whose event is `schedule`. If none appears by about 02:00 UTC, see `docs/operations/daily_sec_monitoring.md` (scheduled runs). *(Earlier text: use the approved `tools/setup_production_monitor_env.py --apply` helper; then dry run, limited run, before/after and a scheduled run.)*
4. ~~Decide on ADR-0021~~: complete; the owner accepted ADR-0021 on 4 December 2026.
5. **Upload `technical_report.pdf`** to the capstone portal. Add a full name or enrolment number on page 1 only if the programme requires it.

