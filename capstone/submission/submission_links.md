# Submission links and access verification

All links were checked on 2026-12-03. Each status below is what was actually observed. No link has been invented.

| Deliverable | URL | Access status | How it was verified |
|---|---|---|---|
| Live application | https://cii-web.onrender.com | **Public** | `/_stcore/health` answered HTTP 200 after the deploy of `0b89aaa` (Render deploy `dep-dc8qidivcj2c73ab8790`, live 17:40 UTC). Fresh, unauthenticated Chromium sessions completed real questions (runs in `completion_evidence.md`). |
| Trace dashboard (Track B) | https://cii-web.onrender.com/traces | **Public**. Each visitor sees their own traces in full plus anonymous aggregates of all runs. | A fresh session asked a question, then opened "How was this answer produced? Open its trace". The page showed the spans, tool calls, evidence, tokens and model. A second session saw none of the first session's runs (`docs/verification/capstone_20261203/live_adversarial/cross_session_isolation.json`). |
| GitHub repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | **Private.** It does not open without authentication. Visibility was **not** changed: the owner did not authorize it. | GitHub API: `private: true`, `visibility: private`. A full-history secret scan and a private-data review are done (`public_release_review.md`). Making it public, or adding the examiners as collaborators, is the owner's decision. |
| 10-minute demo video | **No link yet** | Not recorded | This environment cannot record narration or upload to Drive, OneDrive or Dropbox. The script, recording checklist and upload and access-check steps are in `demo/demo_script.md`. |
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
2. **Demo video:**
   1. Record it following `demo/demo_script.md`.
   2. Upload it with "Anyone with the link can view".
   3. Verify the link in a signed-out window.
   4. Put it on pages 1 and 12 of the report and rebuild.
3. **Author line:** the report names the GitHub account `kallolbmahapatra-dot`. Add a full name and enrolment number on page 1 if the programme requires them, and rebuild.
4. **Upload only `technical_report.pdf`** to the capstone portal.
