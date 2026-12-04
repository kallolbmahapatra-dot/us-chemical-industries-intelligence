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

**4 December 2026, 11:40 UTC (17:10 IST).** The daily SEC monitor is approved (ADR-0021), implemented, tested, scheduled and **configured**: the owner created the `production-monitor` environment and its 13 secrets on 4 December 2026.

* **Limited-scope validation succeeded:** owner-dispatched dry runs 47277273210 and 47292946317; limited runs 47277641940 and 47299476968.
* **One full production run succeeded:** manual run 47299479987 (revision `d9add90`, 08:44–11:18 UTC) checked 107 of 107 eligible issuers with 0 failures. It recorded 16 new 8-K filings and found no new 10-K, so nothing was ingested or indexed. Read-only before/after snapshots show every write inside the monitor's declared write set.
* **SEC availability is current** as of 4 December 2026 (checks 08:44–11:11 UTC). The overdue notice returns 48 hours after the last successful check if no further run succeeds.
* **Scheduled execution is not evidenced:** GitHub has created no run with event `schedule`. The next slot is 5 December 2026, 00:30 UTC (06:00 IST). Scheduled events may be delayed or skipped and must not be presumed to have run.
* **Recurring reliability is not established** by a single run. PR #78 (Company Facts batching) has run in production for one issuer (limited run 47328539756), not yet in a full run.

Evidence: `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md`.

*Earlier status (4 December 2026, 04:41 UTC), kept for history:* the monitor was not operational because the environment and secrets were not configured; zero `schedule` runs; availability overdue, last successful check 30 November 2026, 00:22 UTC (108 of 108 eligible issuers overdue on 3 December).

## Owner actions

1. ~~Enable GitHub secret scanning and push protection.~~ Done (repository API, 4 December 2026, 10:40 UTC).
2. ~~Set up the `production-monitor` environment and its 13 secrets; then complete a dry run, limited run and production verification.~~ Done on 4 December 2026 (runs above).
3. ~~Verify freshness after a successful monitor run.~~ Done: run 47299479987. **Remaining:** confirm an actual scheduled run after 5 December 2026, 00:30 UTC (Actions → Daily SEC monitor, event `schedule`).
4. Rotate credentials exposed in earlier conversation messages.
5. Upload the technical report PDF to the capstone portal; add academic identifiers only if required by the programme.

The public repository and Google Drive video link are complete. Historical link observations from 3 December are retained below for audit purposes only.

---

## Historical link and execution notes (dated 3–4 December 2026)

The link statuses in this section were collected at the stated times. The repository and Google Drive link are now public/owner-confirmed as stated in the current status above. This history is retained for audit only.

## How an examiner uses the trace dashboard


Each examiner's own questions produce traces only they can see. Nothing private is exposed, so the dashboard is safe to share.

1. Open https://cii-web.onrender.com. The first load after an idle period takes about a minute (Render Free).
2. Tick the visitor advisory and press **Accept**.
3. Ask a question, for example *Compare Dow and LyondellBasell on revenue, net income, operating margin and debt*.
4. Under the answer, click **How was this answer produced? Open its trace**. Alternatively, open **Trace dashboard** in the sidebar under System.
5. The **All visitors (anonymous)** tab shows production-wide statistics: counts, latency percentiles, per-node and per-tool timings and error codes. It never shows another visitor's question.

Opening https://cii-web.onrender.com/traces directly in a new browser tab starts a new session. The page then asks the visitor to accept the advisory on the Assistant page first, because traces belong to a session.

