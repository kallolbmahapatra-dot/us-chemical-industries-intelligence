# Submission links and access verification

All links were last checked on 2026-12-03 at 18:57 UTC with unauthenticated requests (`curl`, no cookies), plus an authenticated GitHub API check where noted. Each status below is what was actually observed. No link has been invented.

| Deliverable | URL | Access status | How it was verified |
|---|---|---|---|
| Live application | https://cii-web.onrender.com | **Public** | 18:57 UTC: `/` HTTP 200; `/_stcore/health` HTTP 200 after a 63 s cold start (Render Free). Earlier, `/_stcore/health` answered HTTP 200 after the deploy of `0b89aaa` (Render deploy `dep-dc8qidivcj2c73ab8790`, live 17:40 UTC). Fresh, unauthenticated Chromium sessions completed real questions (runs in `completion_evidence.md`). |
| Trace dashboard (Track B) | https://cii-web.onrender.com/traces | **Public**. Each visitor sees their own traces in full plus anonymous aggregates of all runs. | 18:57 UTC: HTTP 200. A fresh session asked a question, then opened "How was this answer produced? Open its trace". The page showed the spans, tool calls, evidence, tokens and model. A second session saw none of the first session's runs (`docs/verification/capstone_20261203/live_adversarial/cross_session_isolation.json`). |
| GitHub repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | **Private.** It does not open without authentication. Visibility was **not** changed: the owner did not authorize it. | Unauthenticated: HTTP 404. GitHub API: `private: true`, `visibility: private`. A full-history secret scan and a private-data review are done (`public_release_review.md`). Making it public, or adding the examiners as collaborators, is the owner's decision. |
| Demonstration video (MP4) | In the repository: `capstone/submission/demo/cii_capstone_demo.mp4` (branch `claude/fervent-hamilton-nwvhfz`) | **Recorded; private.** 9 min 35 s, 1920 × 1080, 22,922,381 bytes. Unauthenticated: HTTP 404, because the repository is private. **Public link: BLOCKED, owner upload required** (Google Drive). | Authenticated GitHub API: size 22,922,381 and blob `0cac74ae…` equal to the local file; SHA-256 `9ec4c6dd…74af`. Evidence and the owner's upload steps: `demo/demo_evidence.md`. |
| Submission guide | `capstone/submission/submission_guide.md` and `.pdf` | In the repository (private) | The evaluator's map of every requirement to its link, file and evidence. |
| Daily SEC monitor | `.github/workflows/daily-sec-monitor.yml`, `docs/operations/` | **Implemented and tested; activation pending** | 59 tests pass (42 offline scenarios, 4 PostgreSQL lock tests, 13 workflow checks). Scheduled workflows run only from `main`: the first scheduled run follows the owner's merge and secrets. |
| Technical report (the file to upload) | `capstone/submission/technical_report.pdf` | In the repository | 12 pages (checked with `pdfinfo`). Every page was rendered and inspected. |

## How an examiner uses the trace dashboard

Each examiner's own questions produce traces only they can see. Nothing private is exposed, so the dashboard is safe to share.

1. Open https://cii-web.onrender.com. The first load after an idle period takes about a minute (Render Free).
2. Tick the visitor advisory and press **Accept**.
3. Ask a question, for example *Compare Dow and LyondellBasell on revenue, net income, operating margin and debt*.
4. Under the answer, click **How was this answer produced? Open its trace**. Alternatively, open **Trace dashboard** in the sidebar under System.
5. The **All visitors (anonymous)** tab shows production-wide statistics: counts, latency percentiles, per-node and per-tool timings and error codes. It never shows another visitor's question.

Opening https://cii-web.onrender.com/traces directly in a new browser tab starts a new session. The page then asks the visitor to accept the advisory on the Assistant page first, because traces belong to a session.

## Remaining owner actions before submission

1. **Repository access:** choose one option.
   * Make the repository public after the decisions in `public_release_review.md` (history rewrite or not; infrastructure identifiers; screenshots).
   * Or keep it private and add the examiners as collaborators.

   Then replace the access note on pages 1 and 12 of the report and rebuild it:

   ```bash
   node capstone/report/build_report.js technical_report
   ```
2. **Demo video:** the MP4 is recorded; do not re-record it.
   1. Upload `capstone/submission/demo/cii_capstone_demo.mp4` to Google Drive with "Anyone with the link: Viewer".
   2. Verify the link in a signed-out window.
   3. Send the link. It then goes into the submission guide, this file and pages 1 and 12 of the report, the report is rebuilt and access is re-verified.
   4. Alternatively, if the repository is made public, the in-repository file becomes the public link.
3. **Author line:** the report names the GitHub account `kallolbmahapatra-dot`. Add a full name and enrolment number on page 1 if the programme requires them, and rebuild.
4. **Daily SEC monitor:** review and merge the pull request, create the `production-monitor` environment with its secrets (`docs/operations/scheduler_and_security.md`), and confirm the first scheduled run.
5. **Upload only `technical_report.pdf`** to the capstone portal, unless the portal asks for more.
