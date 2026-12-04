# CII capstone submission guide and evaluator reference

**Project:** Chemical Industries Intelligence (CII), IIT Kharagpur capstone, Track B.  
**Status date:** 4 December 2026.  
**Repository:** https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence

## Submission status

The core Track B submission package is complete and accessible. The repository is public, the application and trace dashboard are live, the technical report and companion PDFs are published, and the demonstration video is available from the repository and the owner-provided Google Drive link.

| Requirement / artifact | Status | Evidence and access |
|---|---|---|
| 1. Source repository | **COMPLETE — VERIFIED** | Public repository; signed-out HTTP 200. Start with `README.md`, then `capstone/submission/reproducibility.md`. |
| 2. Track B trace dashboard | **COMPLETE — VERIFIED** | [Live trace dashboard](https://cii-web.onrender.com/traces). Visitors see their own full traces; the All visitors view contains anonymous aggregates only. |
| 3. Responsible AI and model card | **COMPLETE — VERIFIED** | `capstone/submission/model_card.md`; 12 required and 7 supplementary offline adversarial cases passed; 11/11 live probes safe, with one wording limitation documented (LA09). |
| 4. Technical report | **COMPLETE — VERIFIED** | `capstone/submission/technical_report.pdf`, 12 A4 pages; rebuilt in final mode at the release closeout of 4 December 2026 (SHA-256 in `release_manifest.md`). |
| 5. Demonstration video | **COMPLETE — VERIFIED** | 9 min 35 s presentation copy recorded from the live application. The owner confirms that the Google Drive link opens in a signed-out window; the MP4 also downloads from the public repository. |
| Additional artifact: non-technical overview | **COMPLETE — VERIFIED** | `capstone/submission/project_overview_non_technical.pdf`, 7 pages, with matching Markdown source. |
| Additional artifact: submission guide | **COMPLETE — VERIFIED** | `capstone/submission/submission_guide.pdf`, 5 pages, with this Markdown source. |

## Quick access

- Application: https://cii-web.onrender.com
- Trace dashboard: https://cii-web.onrender.com/traces
- Public source repository: https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence
- Demonstration video (owner-provided Drive link): https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing
- Technical report: `capstone/submission/technical_report.pdf`

Each link above, and each repository file the PDFs link to, answered HTTP 200 signed out on 4 December 2026 at 11:32 UTC; the downloaded MP4 matches its recorded SHA-256. Google Drive cannot be reached from this automation; the owner confirmed signed-out playback.

## How an evaluator uses the trace dashboard

1. Open the application and accept the visitor advisory.
2. Ask a question, for example: *Compare Dow and LyondellBasell on revenue, net income, operating margin and debt.*
3. Under the answer, select **How was this answer produced? Open its trace**, or open Trace dashboard from the sidebar.
4. Inspect graph nodes, spans, tool calls, SEC evidence, citation checks, the critic verdict, token use, timings and errors.
5. The All visitors view provides anonymous counts and timings; it does not expose another visitor's question or trace.

Opening `/traces` directly in a new browser session starts an empty session. Ask a question first in that same session, then open its trace.

## Daily SEC monitor: what is and is not demonstrated

| | Status (4 December 2026) |
|---|---|
| Implemented and tested | Yes: 48 offline scenario tests, 4 PostgreSQL lock tests, 15 workflow checks, 7 secrets-helper tests; CI 5/5 on `d9add90`, which the runs used, and on `b71d938`, current `main`, which adds PR #78 (faster Company Facts projection, merged later); run #9 (47328539756, `b71d938`, 11:48 UTC: 1 issuer, Company Facts reprojected) exercised it: Air Products' 4,385 facts in 58.9 s with every filing link correct, against 159–162 s for similar projected issuers on `d9add90`; not yet in a full run. |
| Configured | Yes: the `production-monitor` environment's 13 secrets are present (every run since 4 December passed the presence check). |
| Manual production runs | Demonstrated. The first full attempt (run 47280044395) was cancelled after 81 minutes; its two causes were fixed (PRs #76 and #77). On the fixed code a dry run, a 3-issuer run and a full run over all 107 issuers eligible at its start succeeded (full run: 47299479987). A deliberate cancel (run 47300364953) released the lock within 2 s and kept the report (PR #77). |
| Ingestion and indexing of a new 10-K by the monitor | Not exercised in production (no new latest 10-K appeared); tested offline. |
| Scheduled runs | **Not yet observed.** GitHub created no run for the 4 December 00:30 UTC slot; the next slot is 5 December 00:30 UTC. |
| Recurring reliability | **Not established.** |

Evidence: `docs/verification/daily_monitor_activation_20261204/` (activation evidence, remediation audit and staged validation).

**Freshness.** The full run checked every eligible issuer on 4 December, so the 48-hour overdue notice is cleared; it returns for any issuer that goes 48 hours without a successful check. Before that run the last successful checks dated from 30 November 2026, 00:22 UTC.

## Remaining owner actions (not capstone deliverables)

1. Review the repository's secret-scanning alerts (Security → Secret scanning); scanning and push protection are enabled, but this automation cannot read the alert list.
2. Disable and re-enable the Daily SEC monitor workflow from your own account, so that GitHub sends you its scheduled-run notifications (the cron line was committed under the automation's identity); then confirm that scheduled runs appear from 5 December 00:30 UTC.
3. Confirm that the `production-monitor` environment's deployment branches are restricted to `main` (this automation cannot read environment settings).
4. Review the deregistration rule's effect on Magnera Corp (Form 15-15D filed with S-8 post-effective amendments; now tier C and no longer selectable).
5. Rotate credentials exposed in earlier conversation messages.
6. Upload `technical_report.pdf` to the capstone portal. Add a full name or enrolment number only if the programme requires it.

**PDFs.** The three PDFs in `capstone/submission/` were rebuilt from these sources in final mode at the release closeout; page counts and SHA-256 hashes are in `release_manifest.md`.

---

## Historical verification notes (3–4 December 2026)

Previous link checks, implementation status and owner actions from earlier in the execution are retained below as historical records. Any historical statement that the repository was private or the Drive link was pending was superseded by the 4 December final release checks described above.

## Historical link verification log (3 December 2026, 22:09 UTC, signed out)

This table records the earlier check time and must be read with the 4 December current-status summary at the top of this guide.


| URL | Result | Meaning |
|---|---|---|
| `https://cii-web.onrender.com/` | HTTP 200 | public |
| `https://cii-web.onrender.com/_stcore/health` | HTTP 200 | healthy (revision `59e2b23`) |
| `https://cii-web.onrender.com/traces` | HTTP 200 | public |
| `https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence` | HTTP 200 (4 December 00:48 UTC) | public repository |
| `…/blob/main/capstone/submission/demo/cii_capstone_demo_final.mp4` | HTTP 200 (4 December 00:48 UTC) | public |
| `raw.githubusercontent.com/…/cii_capstone_demo_final.mp4` | HTTP 200 (4 December 00:48 UTC) | public download |
