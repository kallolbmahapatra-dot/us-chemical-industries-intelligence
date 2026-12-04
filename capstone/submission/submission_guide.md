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

The daily SEC monitoring workflow is **approved (ADR-0021), implemented, tested and scheduled for 06:00 IST, but not operational yet**. The GitHub `production-monitor` environment and its 13 secrets are not configured. At the latest check on 4 December 2026, 04:41 UTC, GitHub had created zero workflow runs with event `schedule`. No successful scheduled production run is claimed.

Availability is overdue: the last successful check was 30 November 2026, 00:22 UTC. A read-only production snapshot on 3 December recorded 108 of 108 eligible issuers overdue. The prepared availability-only refresh was not run because the automation could not reach the production database. CII continues to display the overdue notice rather than implying that the information is current.

## Remaining owner actions (not capstone deliverables)

1. Enable GitHub secret scanning and push protection in repository Settings → Code security.
2. Create the `production-monitor` environment and add its 13 secrets using the approved `tools/setup_production_monitor_env.py --apply` procedure.
3. After secret setup, perform the dry run, limited run, read-only before/after verification and confirm an actual successful scheduled run.
4. Run the approved availability-only refresh or verify that a successful monitor run has refreshed the 108 eligible issuers.
5. Rotate credentials exposed in earlier conversation messages.
6. Upload `technical_report.pdf` to the capstone portal. Add a full name or enrolment number only if the programme requires it.

**PDF note:** the currently published PDFs are the 4 December PR #72/#73 builds. The underlying HTML/Markdown sources are being reconciled in this branch. Replacement PDFs must be rebuilt from the revised sources and checked for page count, overflow and stale status wording before replacing the published PDFs.

---

## Historical verification notes (3–4 December 2026)

Previous link checks, implementation status and owner actions from earlier in the execution are retained below as historical records. Any historical statement that the repository was private, the Drive link was pending, or the PDF was pre-final was superseded by the 4 December final release checks described above.

## Link verification log (3 December 2026, 22:09 UTC, signed out)

| URL | Result | Meaning |
|---|---|---|
| `https://cii-web.onrender.com/` | HTTP 200 | public |
| `https://cii-web.onrender.com/_stcore/health` | HTTP 200 | healthy (revision `59e2b23`) |
| `https://cii-web.onrender.com/traces` | HTTP 200 | public |
| `https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence` | HTTP 200 (4 December 00:48 UTC) | public repository |
| `…/blob/main/capstone/submission/demo/cii_capstone_demo_final.mp4` | HTTP 200 (4 December 00:48 UTC) | public |
| `raw.githubusercontent.com/…/cii_capstone_demo_final.mp4` | HTTP 200 (4 December 00:48 UTC) | public download |

## Owner actions before submission

1. **Video:** upload the MP4 to Google Drive (Anyone with the link, Viewer), verify the link while signed out, and send it.
2. **Repository access:** switch visibility to public (the review is clean), then enable secret scanning and push protection.
3. **Daily monitor:** create the GitHub environment `production-monitor` with its 13 secrets: `RENDER_API_KEY=… uv run --locked python tools/setup_production_monitor_env.py --apply` (`docs/operations/scheduler_and_security.md`). Then confirm the next scheduled run.
4. **Data freshness:** the first monitor run with secrets refreshes every eligible issuer; alternatively, run the prepared availability refresh (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`). Until then, every answer carries the overdue notice.
5. **Report:** after action 1, the final build adds the link and removes the draft marks. Add a full name or enrolment number if the programme requires it.

**Not claimed:** no availability refresh has run since 2026-11-30; no scheduled daily run has written to production (without its secrets, a run stops at the secrets check).
