# Submission links and current access status

**Status check:** 4 December 2026, 10:11 IST (04:41 UTC).
**Repository:** https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence

| Deliverable | Location | Current access / status |
|---|---|---|
| Live application | https://cii-web.onrender.com | Public; previous post-deploy HTTP 200 check. |
| Trace dashboard | https://cii-web.onrender.com/traces | Public; previous post-deploy HTTP 200 check. |
| Source repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | Public; signed-out HTTP 200 verified on 4 December 2026. |
| Technical report | `capstone/submission/technical_report.pdf` | 12-page final-mode PDF, build recorded 4 December in PR #72/#73. |
| Submission guide | `capstone/submission/submission_guide.pdf` and `.md` | 5 pages; current Markdown evaluator guide is updated in the reconciliation branch. |
| Non-technical overview | `capstone/submission/project_overview_non_technical.pdf` and `.md` | 7 pages; current Markdown overview is updated in the reconciliation branch. |
| Demo presentation copy | `capstone/submission/demo/cii_capstone_demo_final.mp4` | Public repository; 9 min 35 s; SHA-256 `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62`. |
| Original demo backup | `capstone/submission/demo/cii_capstone_demo.mp4` | Preserved unchanged; SHA-256 `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`. |
| Google Drive demo | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing | Owner-provided link; owner confirmed it plays in a signed-out window. This automation cannot independently access Google Drive. |
| Question book | `capstone/submission/question_book.md` | Public repository; example questions and live run identifiers. |

## Operational status (not a capstone completion blocker)

The daily SEC monitor is approved (ADR-0021), implemented, tested and scheduled, but **not operational**. The `production-monitor` GitHub environment and its 13 secrets are not configured. A fresh Actions API query at 4 December 2026, 04:41 UTC returned zero runs with event `schedule`. The next nominal run is 5 December at 00:30 UTC (06:00 IST), but scheduled events may be delayed or skipped and must not be presumed to have run.

SEC availability freshness remains overdue: last successful check 30 November 2026, 00:22 UTC. A read-only production snapshot on 3 December recorded 108/108 eligible issuers overdue. The approved manual availability-only refresh was not run because the automation could not reach the production database.

## Owner actions

1. Enable GitHub secret scanning and push protection.
2. Set up the `production-monitor` environment and its 13 secrets; then complete a dry run, limited run and production verification.
3. Verify freshness after a successful monitor run or perform the approved availability-only refresh.
4. Rotate credentials exposed in earlier conversation messages.
5. Upload the technical report PDF to the capstone portal; add academic identifiers only if required by the programme.

The public repository and Google Drive video link are complete. Historical link observations from 3 December are retained below for audit purposes only.

---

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
