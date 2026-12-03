# Final execution report: CII capstone, production refresh and daily monitoring

**Date:** 2026-12-03. The detailed matrix is in `completion_evidence.md`. The evaluator's guide is `submission_guide.md`.

## Production availability refresh

* **Result: not executed.** Following the owner's decision, the owner runs the refresh. No refresh is claimed, and no overdue notice has been removed.
* **State** (read-only snapshot, 2026-12-03 16:34 UTC):
  * 108 research-eligible, SEC-active issuers, all overdue;
  * last successes from 2026-11-29 23:50 to 2026-11-30 00:22 UTC;
  * tiers: 99 A, 8 B, 1 C;
  * 0 ingestion jobs;
  * schema 0018;
  * serving index `c2_v1_e2` with 17,323 points;
  * 328,285 facts.
* **Ready for the owner:**
  * the availability-only command;
  * the read-only before/after verifier;
  * the runbook (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`).

## Daily SEC monitoring

* **Implemented and tested.** It checks at 06:00 Asia/Kolkata (00:30 UTC), detects changes and processes them only when they matter:
  * **filings:** a new latest 10-K is ingested, indexed and checked for searchability; 10-Qs, 8-Ks and amendments are reported;
  * **Company Facts:** a snapshot that has not delivered facts yet is projected;
  * **outcome:** the day is judged by the stored state.

  Details: `docs/operations/daily_sec_monitoring.md` and the three companion documents.
* **Independent review:** 4 blockers, 8 major and 12 minor findings. All are fixed, or documented with a recommendation. The table is in `docs/verification/daily_monitor_20261203/DAILY_MONITOR_EVIDENCE.md`. The review also caught a workflow file that GitHub rejected, fixed in `1e52b27`.
* **Tests:** 42 offline scenario tests (the 24 required scenarios and two independent reviews' cases), 4 PostgreSQL lock tests and 13 workflow checks. `actionlint` is clean.
* **Activation (owner):**
  1. approve and merge the pull request;
  2. create the GitHub environment `production-monitor` with its 13 secrets (`docs/operations/scheduler_and_security.md`);
  3. confirm the first scheduled run's report.

  No scheduled run has executed yet. The Render service needs no redeploy, because the monitor runs in GitHub Actions.

## Production changes made

* Two Render deploys of CI-tested commits (`6ca0b47`, then `0b89aaa`). No configuration, schema, data, index or provider change.
* Production database access was read-only (the Supabase query endpoint).
* The live verification questions were asked as an ordinary visitor and created normal run records.
* No ingestion, Qdrant write or refresh was run. Nothing was merged into `main`.

## Regression

| Check | Result |
|---|---|
| Full local suite, PostgreSQL 16 | 6,796 passed, 0 failed, 0 skipped (local, PostgreSQL 16, code commit `27d4238`, 6 min 46 s); CI run 47196994279 on that code: 5 of 5 jobs passed |
| CI on the pull request | see the checks of [kallolbmahapatra-dot/us-chemical-industries-intelligence#65](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/65); reported in the PR description |
| Lint, types, contracts | ruff clean; strict mypy clean (253 files); 3 contract checks current |
| Workflows | actionlint 1.7.12: no findings |
| Secrets | gitleaks 8.30.1 over full history: no leaks |
| Adversarial | 19 of 19 offline; 11 of 11 live checks safe |

**Defects found and fixed in this work:**
1. CI test isolation (`9451f7e`).
2. A fabricated quotation attached to a calculation (R03, `4102fc6`).
3. Unclear wording for conflicting or wrong-unit facts (`4102fc6`).
4. Trace colours (`6647cb5`).
5. The invalid daily workflow file (`1e52b27`).
6. A gitleaks false positive (`7159e06`).
7. The daily monitor's lock, Company Facts baseline and outcome rules, per the independent review (`50cdd37`).
8. Acceptance review (`27d4238`). The workflow passed a secret that Render does not define, so every run would have been refused. Also fixed: missing presence checks, a traceback on a database outage before the lock, a lease sweep that could move other requesters' jobs, retry adoption without an ownership check, and an availability re-evaluation without an SEC refresh.

## Capstone deliverables

| Deliverable | Status |
|---|---|
| Git repository | Contents complete and verified from a clean checkout. **Private**, so evaluators need the owner's action. |
| Track B trace dashboard | **Live**: https://cii-web.onrender.com/traces, with real production traces |
| Responsible AI | `model_card.md` and report pages 10–11; 12 required attacks plus 7 supplementary; live probes |
| Technical report | `technical_report.pdf`: **12 pages**, every page inspected. Video link pending. |
| Demonstration | `demo/cii_capstone_demo.mp4`: **recorded** (9 min 35 s), unchanged since recording. Public link pending the owner's Drive upload. |
| Additional | Non-technical overview (7 pages); submission guide (5 pages); document change log |

## Public links (checked 18:57 UTC, signed out)

| Link | Result |
|---|---|
| https://cii-web.onrender.com | HTTP 200 (public) |
| https://cii-web.onrender.com/traces | HTTP 200 (public) |
| https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | HTTP 404 (private) |
| MP4 in the repository | HTTP 404 signed out (private). Signed in, the API shows the same size and blob as the local file. |

## Owner actions

1. Upload the MP4 to Google Drive (Anyone with the link, Viewer), verify it signed out, and send the link. The guide, links and report pages 1 and 12 are then updated.
2. Decide on repository access (public after the release review, or evaluator collaborators).
3. Review, approve and merge the pull request; add the `production-monitor` secrets; confirm the first scheduled run.
4. Run the availability refresh with the runbook, then re-run the A6 checks.
5. Upload `technical_report.pdf` to the portal.
