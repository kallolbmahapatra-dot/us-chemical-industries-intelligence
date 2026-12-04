# Submission links and current access status

**Status check:** 4 December 2026, 11:32 UTC (release closeout).
**Repository:** https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence

| Deliverable | Location | Current access / status |
|---|---|---|
| Live application | https://cii-web.onrender.com | Public; HTTP 200 signed out at 11:32 UTC (deploy `59e2b23`). |
| Trace dashboard | https://cii-web.onrender.com/traces | Public; HTTP 200 signed out at 11:32 UTC. |
| Source repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | Public; HTTP 200 signed out at 11:32 UTC. |
| Technical report | `capstone/submission/technical_report.pdf` | 12 A4 pages, rebuilt in final mode at the release closeout; SHA-256 in `release_manifest.md`. |
| Submission guide | `capstone/submission/submission_guide.pdf` and `.md` | Rebuilt at the release closeout; page count and SHA-256 in `release_manifest.md`. |
| Non-technical overview | `capstone/submission/project_overview_non_technical.pdf` and `.md` | Rebuilt at the release closeout; page count and SHA-256 in `release_manifest.md`. |
| Demo presentation copy | `capstone/submission/demo/cii_capstone_demo_final.mp4` | Public repository (raw download HTTP 200 at 11:32 UTC, hash matches); 9 min 35 s; SHA-256 `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62`. |
| Original demo backup | `capstone/submission/demo/cii_capstone_demo.mp4` | Preserved unchanged; SHA-256 `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`. |
| Google Drive demo | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing | Owner-provided link; owner confirmed it plays in a signed-out window. This automation cannot independently access Google Drive. |
| Question book | `capstone/submission/question_book.md` | Public repository; example questions and live run identifiers. |

## Operational status (not a capstone completion blocker)

The daily SEC monitor (ADR-0021) is implemented, tested and configured, and was **demonstrated on manual production runs** on 4 December 2026: on `d9add90` a full run over all 107 issuers eligible at its start succeeded (run 47299479987). **No scheduled run has been observed yet** (GitHub created none for the 4 December 00:30 UTC slot; the next slot is 5 December 00:30 UTC, and scheduled events may be delayed or skipped), so recurring reliability is **not established**. Details: `docs/verification/daily_monitor_activation_20261204/REMEDIATION_AND_VALIDATION.md`.

SEC availability freshness: every eligible issuer was checked successfully by that run. The 48-hour overdue notice returns for any issuer not checked again within 48 hours.

## Owner actions

1. Review secret-scanning alerts (scanning and push protection are enabled; this automation cannot read the alert list).
2. Disable and re-enable the Daily SEC monitor workflow from your own account so that scheduled-run notifications reach you; confirm scheduled runs from 5 December; confirm the environment is restricted to `main`.
3. Review the deregistration rule's effect on Magnera Corp (now tier C).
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

