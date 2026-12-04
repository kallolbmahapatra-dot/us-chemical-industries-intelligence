# Submission links and access verification

## Final status — 4 December 2026, 00:30 UTC (06:00 IST)

This section supersedes earlier statements in this file about the repository, the video link and the report.

| Item | Status |
|---|---|
| GitHub repository | **Public** (made public by the owner). Checked signed out at 00:26 UTC: the repository page, `technical_report.pdf` and the MP4 all answered HTTP 200; the MP4 downloaded in full (22,628,644 bytes). None of the production credential values appear in the tree, any commit or any commit message (fixed-string search of all refs, 00:27 UTC). Secret scanning and push protection are **disabled**: enabling them is a repository-settings change that this project's automation is refused (HTTP 403), so it is the owner's step. |
| Demo video (Google Drive) | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing: **the owner confirmed it plays in a signed-out window** (4 December 2026). This project's automation cannot reach Google Drive. |
| Technical report | **FINAL**: `capstone/submission/technical_report.pdf`, 12 A4 pages, built with `build_report.js all --final`. The build checked the repository signed out (HTTP 200) and recorded the owner's signed-out check of the Drive link. No draft banner, no placeholder; 9 clickable links (repository, app, trace dashboard, Drive video, model card, reproducibility guide, submission guide, question book, the report itself). The submission guide (5 pages) and the overview (7 pages) were built in the same final run. |
| Daily SEC monitor | Approved (ADR-0021) and scheduled for 06:00 IST, but **not operational yet**: the `production-monitor` environment and its 13 secrets are not configured. The approved helper was run on 4 December 2026 and refused at the first GitHub environment call (HTTP 403); nothing was written. Credentials sent in the conversation were not used or stored: they could not help, because the blockers are GitHub's settings API and the database's network reachability, not missing values. |
| Manual SEC refresh | **Blocked** (the database host does not resolve from the automation). The data remains overdue: last successful check 2026-11-30 00:22 UTC. |


**Re-checked 2026-12-03 at 23:05 UTC:** repository still private (signed out: HTTP 404; the visibility change was attempted once and refused with HTTP 403, so the owner switches it); app and trace dashboard HTTP 200; no Google Drive link exists. Earlier full check: all links were checked on **2026-12-03 at 22:09 UTC** with unauthenticated requests (`curl`, no cookies), plus an authenticated GitHub API check where noted. Each status below is what was actually observed. No link has been invented. The previous check (18:57 UTC) is in this file's git history.

| Deliverable | URL | Access status | How it was verified |
|---|---|---|---|
| Live application | https://cii-web.onrender.com | **Public** | 22:09 UTC: `/` HTTP 200; `/_stcore/health` HTTP 200. It runs commit `59e2b23` (Render deploy `dep-dc8uamjrjlhs739cil00`, live 21:58:04 UTC). After the deploy, fresh unauthenticated Chromium sessions (desktop and iPhone 13) completed five real questions (runs in `completion_evidence.md` §4). |
| Trace dashboard (Track B) | https://cii-web.onrender.com/traces | **Public**. Each visitor sees their own traces in full plus anonymous aggregates of all runs. | 22:09 UTC: HTTP 200. After the deploy, each smoke-test session opened "How was this answer produced? Open its trace", and the page showed the run's spans, tool calls, evidence, tokens and model. A fresh session saw none of those five runs (`docs/verification/final_execution_20261203/live_postdeploy/cross_session_isolation.json`). |
| GitHub repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | **Public since 4 December 2026** (signed out: HTTP 200 at 00:26 UTC). *Earlier status:* **Private.** It does not open without authentication. | Unauthenticated: HTTP 404. GitHub API: `private: true`. The owner authorized publication once the release review was clean, and the review re-run is clean (`public_release_review.md` §7). The visibility change was refused to this project's automation (HTTP 403, repository settings are owner-only), so the owner switches it. |
| Demonstration video (MP4) | **Presentation copy (4 December 2026, title cards restyled):** `capstone/submission/demo/cii_capstone_demo_final.mp4`, SHA-256 `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62`, 22,628,644 bytes, same 9 min 35 s and footage. **Original (backup):** `capstone/submission/demo/cii_capstone_demo.mp4` (on `main`) | **Recorded; private until the repository is public.** 9 min 35 s, 1920 × 1080, 22,922,381 bytes. Unauthenticated: HTTP 404. **Google Drive link: BLOCKED, owner upload required.** | Authenticated GitHub API on `main`: size 22,922,381 and blob `0cac74ae…`, equal to the local file. SHA-256 `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`, unchanged. Evidence and the owner's upload steps: `demo/demo_evidence.md`. |
| Demonstration video (Google Drive) | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing | **Provided by the owner (4 December 2026, 00:00 UTC)**; signed-out access not verifiable from the automation (Google Drive does not resolve from its network) | The link is in `capstone/report/links.json`, and the report, guide and overview were rebuilt with it. The owner confirms that it opens in a signed-out window. |
| Technical report (the file to upload) | `capstone/submission/technical_report.pdf` | **FINAL** (4 December 2026, 00:30 UTC; *earlier: pre-final draft*) | 12 pages (`pdfinfo`), A4. Every changed page was rendered and inspected. Marked PRE-FINAL DRAFT until the Drive link is added. |
| Submission guide | `capstone/submission/submission_guide.md` and `.pdf` | In the repository | 5 pages. The evaluator's map of every requirement to its link, file and evidence. |
| Non-technical overview | `capstone/submission/project_overview_non_technical.md` and `.pdf` | In the repository | 7 pages. |
| Question book | `capstone/submission/question_book.md` | In the repository (opens publicly once the repository is public) | Example questions by category with live run ids; how questions can be phrased; live paraphrase check of 4 December 2026 (2 of 3 answered fully, 1 partly; no figure invented). |
| Daily SEC monitor | `.github/workflows/daily-sec-monitor.yml`, `docs/operations/` | **Approved (ADR-0021 accepted, 4 December 2026) and scheduled; not yet operational** (environment and secrets not configured; no successful production run yet) | On `main` since PR #65 (`f3b5d49`), with the PR #66 fixes (`59e2b23`). The cron is `30 0 * * *` (06:00 Asia/Kolkata). 72 tests pass. Until the owner adds the 13 secrets, each run stops at its secrets check and writes nothing. |

## How an examiner uses the trace dashboard

Each examiner's own questions produce traces only they can see. Nothing private is exposed, so the dashboard is safe to share.

1. Open https://cii-web.onrender.com. The first load after an idle period takes about a minute (Render Free).
2. Tick the visitor advisory and press **Accept**.
3. Ask a question, for example *Compare Dow and LyondellBasell on revenue, net income, operating margin and debt*.
4. Under the answer, click **How was this answer produced? Open its trace**. Alternatively, open **Trace dashboard** in the sidebar under System.
5. The **All visitors (anonymous)** tab shows production-wide statistics: counts, latency percentiles, per-node and per-tool timings and error codes. It never shows another visitor's question.

Opening https://cii-web.onrender.com/traces directly in a new browser tab starts a new session. The page then asks the visitor to accept the advisory on the Assistant page first, because traces belong to a session.

## Remaining owner actions before submission

1. **Repository visibility:** Settings → General → Danger Zone → Change repository visibility → **Public**. Then enable secret scanning and push protection (Settings → Code security). Check it by opening the repository URL in a signed-out window.
2. **Demo video:** *Drive link provided on 4 December 2026 and built into the report. Remaining: confirm it plays in a signed-out window.* Original steps, kept for reference: the MP4 is recorded; do not re-record it.
   1. Upload `capstone/submission/demo/cii_capstone_demo_final.mp4` (the presentation copy) to Google Drive with "Anyone with the link: Viewer".
   2. Verify the link in a signed-out window.
   3. Send the link. It goes into `capstone/report/links.json`. Then `node capstone/report/build_report.js all --final` rebuilds the report, overview and guide. The build refuses to run if the link or the repository does not open signed out, or if any placeholder wording remains.
3. **Daily SEC monitor:** `RENDER_API_KEY=… uv run --locked python tools/setup_production_monitor_env.py --apply`, signed in to `gh` as the repository admin. It creates `production-monitor` (branch `main` only) with the 13 secrets copied from Render.
4. **Author line:** the report names the GitHub account `kallolbmahapatra-dot`. Add a full name and enrolment number on page 1 if the programme requires them, and rebuild.
5. **Upload `technical_report.pdf`** (after step 2's final build) to the capstone portal.
