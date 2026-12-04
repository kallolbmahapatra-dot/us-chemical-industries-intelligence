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
| 4. Technical report | **COMPLETE — VERIFIED** | `capstone/submission/technical_report.pdf`, 12 A4 pages; final-mode build documented on 4 December 2026 in PR #72/#73. |
| 5. Demonstration video | **COMPLETE — VERIFIED** | 9 min 35 s presentation copy recorded from the live application. The owner confirms that the Google Drive link opens in a signed-out window; the MP4 also downloads from the public repository. |
| Additional artifact: non-technical overview | **COMPLETE — VERIFIED** | `capstone/submission/project_overview_non_technical.pdf`, 7 pages, with matching Markdown source. |
| Additional artifact: submission guide | **COMPLETE — VERIFIED** | `capstone/submission/submission_guide.pdf`, 5 pages, with this Markdown source. |

## Quick access

- Application: https://cii-web.onrender.com
- Trace dashboard: https://cii-web.onrender.com/traces
- Public source repository: https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence
- Demonstration video (owner-provided Drive link): https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing
- Technical report: `capstone/submission/technical_report.pdf`

## How an evaluator uses the trace dashboard

1. Open the application and accept the visitor advisory.
2. Ask a question, for example: *Compare Dow and LyondellBasell on revenue, net income, operating margin and debt.*
3. Under the answer, select **How was this answer produced? Open its trace**, or open Trace dashboard from the sidebar.
4. Inspect graph nodes, spans, tool calls, SEC evidence, citation checks, the critic verdict, token use, timings and errors.
5. The All visitors view provides anonymous counts and timings; it does not expose another visitor's question or trace.

Opening `/traces` directly in a new browser session starts an empty session. Ask a question first in that same session, then open its trace.

## Important operational limitation

*Updated 4 December 2026, 11:40 UTC (17:10 IST).* The daily SEC monitoring workflow is **approved (ADR-0021), implemented, tested, scheduled for 06:00 IST and configured**: the owner created the GitHub `production-monitor` environment and its 13 secrets on 4 December 2026.

* **Limited-scope validation succeeded:** dry runs 47277273210 and 47292946317; limited runs 47277641940 and 47299476968 (all owner-dispatched).
* **One full production run succeeded:** manual run 47299479987 checked 107 of 107 eligible issuers with 0 failures (08:44–11:18 UTC). It recorded 16 new 8-K filings; no new 10-K arrived, so nothing was ingested or indexed. Read-only before/after snapshots show every write inside the declared write set.
* **Availability is current** as of 4 December 2026, so answers no longer carry the overdue notice. CII shows it again if no successful check happens for 48 hours.
* **Scheduled execution is not evidenced:** GitHub has created zero runs with event `schedule`. No successful scheduled run is claimed, and one manual run does not establish recurring reliability.

*Earlier status (4 December 2026, 04:41 UTC), kept for history:* the environment and secrets were not configured, and the last successful availability check was 30 November 2026, 00:22 UTC, so answers carried the overdue notice.

## Remaining owner actions (not capstone deliverables)

1. ~~Enable GitHub secret scanning and push protection.~~ Done (4 December 2026).
2. ~~Create the `production-monitor` environment and its 13 secrets.~~ Done (4 December 2026).
3. ~~Dry run, limited run, read-only before/after verification and an availability refresh.~~ Done (runs above). **Remaining:** confirm an actual successful scheduled run after 5 December 2026, 00:30 UTC.
4. Rotate credentials exposed in earlier conversation messages.
5. Upload `technical_report.pdf` to the capstone portal. Add a full name or enrolment number only if the programme requires it.

**PDF note:** the currently published PDFs are the 4 December PR #72/#73 builds. The underlying HTML/Markdown sources are being reconciled in this branch. The published 4 December PR #72/#73 PDFs remain the submission versions until a replacement build is generated. Source edits in this reconciliation do not change those PDFs; a replacement must be rebuilt and checked for page count, overflow and stale status wording before use.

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

## Owner actions before submission


