# Document change log: reconciliation with daily monitoring (2026-12-03)

This log records the reconciliation of the capstone documents with two later developments:
* the daily SEC monitor, as revised after its independent review;
* the recorded demonstration video.

Every claim below was checked against the code, the tests or a live observation listed as its evidence.

**Wording rule (owner instruction, 2026-12-03).** Documents describe the daily monitor as **implemented and tested**, with scheduled runs that start once the owner activates the schedule. They do not use the phrases "not production-verified" or "not production-ready". The project is ready for the capstone. The documents still state, accurately, that no scheduled daily run has executed yet. The dated phase reports under `docs/implementation/` record earlier states and are unchanged.

**Capability classification used throughout:**

| Capability | Classification |
|---|---|
| Research assistant, trace dashboard, financial engine, guardrails (deployed revision `0b89aaa`) | implemented, tested and live |
| Availability-only refresh command and verifier | implemented and tested; the owner runs it |
| Daily SEC monitor and conditional processing | implemented and tested; activation pending (owner merge and secrets) |
| Demonstration video | recorded; in the repository; public link pending (owner Drive upload) |
| Quarterly reports, older 10-Ks and human answer rating | planned |

## Changes per document

The previous version of every document is commit `e9b3878`, except the operations documents (`4558010`) and new files.

| Document | Change summary | Claims added | Claims corrected or downgraded | Evidence |
|---|---|---|---|---|
| `README.md` | daily monitoring section and status; links to the guide and video; reliability bullets match the revised lock | daily monitor at 00:30 UTC; conditional processing; the day judged by stored state; own jobs only | the "lock keyed by date" and "resumes after its lease" wording was replaced by the actual design; an outdated 2026-11-25 "not deployed" sentence became a dated note | `cii/cli/daily_monitor.py`; `tests/integration_app/test_daily_monitor.py` |
| `capstone/report/technical_report.html` → `technical_report.pdf` (12 pages) | daily monitoring subsection (page 4); evaluation row (page 9); known issue reworded (page 11); regression totals | 52 daily-monitor tests; activation steps | "Company Facts projected only when the snapshot changed" became "only for a snapshot not yet delivered" (review B3); the old "22/22" figure updated | test logs; `pdfinfo` 12 pages |
| `capstone/report/project_overview_non_technical.html` → `.pdf` (7 pages), `.md` | "Every morning: the daily SEC check" with flow diagram and librarian analogy; status row; video row; next steps | the daily check as built and tested, started by the owner | the video was "not recorded"; it is now recorded, with a public link pending | the MP4's SHA-256; the tests |
| `capstone/submission/model_card.md` | data freshness, amendments, failure and retry behaviour, human oversight, privacy of the monitor's secrets, robustness tests | the monitor's failure modes and controls | the projection baseline and retry rules updated after the review | `docs/operations/*.md`; tests |
| `capstone/submission/reproducibility.md` | section 7: architecture, scheduler, variables (14 secrets), permissions, run identity, outcomes, recovery, safe local execution | `--dry-run`, offline tests, the PostgreSQL lock test | 15 secrets became 14 (the session key is not needed); run identity and recovery match the revised lock | workflow file; `settings_for_refresh` check |
| `capstone/submission/submission_guide.md` and `.pdf` (5 pages, new) | the evaluator's map of the five requirements, with the acceptance matrix and the link-check log | new document | — | `curl` checks at 18:57 UTC; GitHub API blob check |
| `capstone/submission/submission_links.md` | link statuses re-checked; video and guide rows; daily monitor row | MP4 in the repository; 404 when signed out | the video row ("not recorded") was corrected | `curl`; GitHub API |
| `capstone/submission/demo/demo_script.md` | an "as recorded" note only | the video exists, with captions instead of narration | it does not show daily monitoring | `demo_evidence.md` |
| `capstone/submission/completion_evidence.md`, `final_execution_report.md` | rewritten for the final state | daily monitor, review fixes, guide, video | the old video "BLOCKED" status became "recorded; public link pending" | this session's logs and CI |
| `docs/operations/daily_sec_monitoring.md`, `conditional_filing_processing.md`, `sec_refresh_failure_recovery.md`, `scheduler_and_security.md` | rewritten for the revised design | lock row, own jobs only, outcome table, daily retries, `--retry-failed-ingests`, `--reproject-companyfacts`, per-step secrets | "jobs untouched / deferred", "resume with attempt 2", the `cii.cli.worker` advice, the session key and "missing document recovers automatically" were all corrected (review findings) | independent review; tests |
| `docs/decisions/ADR-0021-daily-sec-monitor-20261203.md` (new, proposed) | records the scheduler, the write path and the deviations from the sealed G §5.7/§11 | — | — | sealed spec G §5.7 |

## Unchanged

* `capstone/submission/demo/cii_capstone_demo.mp4`. Its SHA-256, `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`, was checked before and after this work. Two still frames were read from it for the guide; the file itself was not modified.
* `demo/demo_evidence.md` (its hosting status is still accurate), `public_release_review.md` and `adversarial/offline_results.json`.
* The sealed architecture documents (`architecture-design/`) and ADR-0001 to ADR-0020.
