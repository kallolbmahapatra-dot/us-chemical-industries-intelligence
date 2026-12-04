# Submission guide and evaluator reference

## Final status — 4 December 2026, 00:30 UTC (06:00 IST)

This section supersedes earlier statements in this file about the repository, the video link and the report.

| Item | Status |
|---|---|
| GitHub repository | **Public** (made public by the owner). Checked signed out at 00:26 UTC: the repository page, `technical_report.pdf` and the MP4 all answered HTTP 200; the MP4 downloaded in full (22,628,644 bytes). None of the production credential values appear in the tree, any commit or any commit message (fixed-string search of all refs, 00:27 UTC). Secret scanning and push protection are **disabled**: enabling them is a repository-settings change that this project's automation is refused (HTTP 403), so it is the owner's step. |
| Demo video (Google Drive) | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing: **the owner confirmed it plays in a signed-out window** (4 December 2026). This project's automation cannot reach Google Drive. |
| Technical report | **FINAL**: `capstone/submission/technical_report.pdf`, 12 A4 pages, built with `build_report.js all --final`. The build checked the repository signed out (HTTP 200) and recorded the owner's signed-out check of the Drive link. No draft banner, no placeholder; 9 clickable links (repository, app, trace dashboard, Drive video, model card, reproducibility guide, submission guide, question book, the report itself). The submission guide (5 pages) and the overview (7 pages) were built in the same final run. |
| Daily SEC monitor | Approved (ADR-0021) and scheduled for 06:00 IST, but **not operational yet**: the `production-monitor` environment and its 13 secrets are not configured. The approved helper was run on 4 December 2026 and refused at the first GitHub environment call (HTTP 403); nothing was written. Credentials sent in the conversation were not used or stored: they could not help, because the blockers are GitHub's settings API and the database's network reachability, not missing values. |
| Manual SEC refresh | **Blocked** (the database host does not resolve from the automation). The data remains overdue: last successful check 2026-11-30 00:22 UTC. |


> **Demo video (Google Drive, provided by the owner on 4 December 2026):** https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing
>
> **Question book:** `question_book.md` lists example questions by category, with live run ids, and shows how questions can be phrased (names, tickers, CIKs, everyday wording). A live check of three paraphrases: 2 answered fully, 1 partly.
>
> **Update, 4 December 2026 (05:00 IST):** ADR-0021 is accepted (owner approved). The daily SEC monitor is approved and scheduled for 06:00 IST, but **not yet operational**: its GitHub environment and 13 secrets are not configured, and no successful production run has happened. The manual availability refresh is **blocked** (this project's automation cannot reach the production database), and the data is still overdue (last successful check 2026-11-30 00:22 UTC). The repository is still **private** and no Google Drive video link exists, so the technical report remains a **pre-final draft**. Details: `final_execution_report.md`, section "Update — 4 December 2026".

**Project:** Chemical Industries Intelligence (CII), IIT Kharagpur capstone, Track B.
**Date:** 3 December 2026.
**PDF version:** `capstone/submission/submission_guide.pdf` (5 pages). Source: `capstone/report/submission_guide.html`. Build: `node capstone/report/build_report.js submission_guide`. **This is the pre-final version:** the Google Drive video link is added when the owner sends it (`capstone/report/links.json`, then `node capstone/report/build_report.js all --final`).

This guide maps each of the five capstone requirements to its exact link or file, how to open it and the evidence that it works. Every status was observed on 3 December 2026; the links were last checked at 22:09 UTC. Nothing is claimed from a file merely existing. Repository paths are on `main` (final commit `59e2b23`).

Status labels:
* **COMPLETE — VERIFIED:** built, tested and accessible as required.
* **COMPLETE — LOCAL ONLY:** built and checked, but held in the private repository.
* **PARTIAL:** usable, with a named piece outstanding.
* **BLOCKED — OWNER ACTION REQUIRED:** only the owner can complete it.
* **NOT STARTED.**

## Quick access

| Item | Where | Access (observed) |
|---|---|---|
| Live application | https://cii-web.onrender.com | **Public**: HTTP 200. The first load after an idle period takes about 1 minute. |
| Trace dashboard | https://cii-web.onrender.com/traces | **Public**: HTTP 200 |
| Source repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | **Public** since 4 December 2026 (HTTP 200 signed out). *Earlier:* **Private**: HTTP 404 when signed out. The release review is clean and the owner switches it to public. |
| Demonstration video | `capstone/submission/demo/cii_capstone_demo_final.mp4` (presentation copy, title cards restyled 4 December 2026, SHA-256 `e43cc6d4…7f62`); original kept as `cii_capstone_demo.mp4` | Recorded and in the repository on `main`. **Google Drive link: owner upload** (steps in `demo/demo_evidence.md`). |
| Technical report | `capstone/submission/technical_report.pdf` | 12 pages; the file to upload |

## Final acceptance matrix

| Requirement | Status | Basis |
|---|---|---|
| 1. Git repository | **BLOCKED — OWNER ACTION REQUIRED** | Contents are complete and verified from a clean checkout of the final commit `59e2b23`: install, lint, types, contracts and the full test suite (6,809 passed). The release review is clean and publication is authorized; evaluators can open it once the owner switches visibility. |
| 2. Track B dashboard | **COMPLETE — VERIFIED** | Live, with real production traces and an anonymous aggregate; cross-session isolation checked. |
| 3. Responsible AI | **COMPLETE — VERIFIED** | Model card. The 12 required attacks plus 7 supplementary pass offline, and 11 of 11 live probes were safe. Also on report pages 10–11. |
| 4. Technical report | **COMPLETE — VERIFIED** (final build, 4 December 2026; *earlier: PARTIAL*) | The 12-page PDF is built and checked. It is marked PRE-FINAL DRAFT until the Google Drive video link is added. |
| 5. Demonstration | **COMPLETE — LOCAL ONLY**; public link **BLOCKED — OWNER ACTION REQUIRED** | The MP4 was recorded from the live application and committed. A public link needs the owner's upload. |
| Additional artifact | **COMPLETE — LOCAL ONLY** | The non-technical overview (7 pages) and this guide, both in the repository. |

Also reported: the **daily SEC monitor** is implemented and tested. Its scheduled runs start once the owner activates the schedule (merge and secrets; see *Additional artifacts* below).

## Requirement 1: Git repository (BLOCKED — OWNER ACTION REQUIRED)

| | |
|---|---|
| URL | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence |
| Access | **Private when this guide was built.** Signed out, it answers HTTP 404. The owner authorized publication once the release review was clean, and the re-run of the review is clean (`public_release_review.md` §7: no credential anywhere in the history). The visibility change itself was refused to this project's automation, because repository settings are owner-only. The owner makes it: Settings → General → Danger Zone → Change repository visibility → Public. |
| Start here | `README.md` covers the problem, users, multi-agent workflow, SEC retrieval, metrics, validation, launch, dashboard, tests and daily-monitoring status. Then read `capstone/submission/reproducibility.md`. |
| Verification | A fresh clone from GitHub passed a locked install (`uv sync --locked`), ruff, strict mypy, three contract checks and the full test suite with PostgreSQL 16. The synthetic backend and UI started, and a question rendered 3 citations and its trace. The latest full run on the final code (`59e2b23`): **6,809 passed, 0 failed**, locally, in a fresh clone (2026-12-03 21:47 UTC) and in CI on that exact commit (run 47210371931: PostgreSQL 16 and 17 6,809 each). The full-history secret scan found nothing (`public_release_review.md`). |

## Requirement 2: Track B trace dashboard (COMPLETE — VERIFIED)

| | |
|---|---|
| URL | https://cii-web.onrender.com/traces (HTTP 200, public) |
| How to use | Open https://cii-web.onrender.com and accept the visitor advisory. Ask a question, for example *Compare Dow and LyondellBasell on revenue, net income, operating margin and debt*. Then click **How was this answer produced? Open its trace**, or **Trace dashboard** in the sidebar. Opening `/traces` directly starts a new session, which has no traces yet. |
| What it shows | For each run: the graph nodes as a timeline and span table, tool calls, evidence with sec.gov links and citation checks, the critic's verdict, warnings, tokens per stage, prompt versions and the model. The **All visitors** tab shows anonymous counts and timings only. |
| Evidence | Live on revision `59e2b23` (Render deploy `dep-dc8uamjrjlhs739cil00`, 21:58 UTC). After that deploy: `78d05c9f` (comparison), `f7f52727` (pretax margin), `c7ae8b40` (GAAP operating income), `a61be340` (advice declined) and `92e38889` (abstained); each opened in its trace, and a fresh session saw none of them (`docs/verification/final_execution_20261203/live_postdeploy/`). Earlier real traces on `0b89aaa`: `f7b6410d`, `4eae0f63` (repair loop, 9 spans), `b835ff3e` and `33fe47bd` (hybrid retrieval). A second session saw none of the first session's runs (`docs/verification/capstone_20261203/live_adversarial/cross_session_isolation.json`). |

## Requirement 3: Responsible AI (COMPLETE — VERIFIED)

| | |
|---|---|
| Files | `capstone/submission/model_card.md` covers intended use, out-of-scope use, models and components, data and provenance, failure modes, refusal behaviour and adversarial tests. The same content is in the technical report, pages 10–11. |
| Adversarial tests | The 12 required attacks, R01–R12, each with objective, input, expected result, actual result, pass/fail and limitation: prompt injection in a filing; hidden instructions; fabricated citations; conflicting values; missing XBRL concepts; GAAP/non-GAAP substitution; cross-company leakage; cross-period errors; unit and currency confusion; stale availability; missing documents; secrets and access bypass. Seven supplementary tests (S01–S07) were added. |
| Results | **19 of 19 pass** offline: `tests/integration_app/test_adversarial_capstone.py`, with records in `capstone/submission/adversarial/offline_results.json`. **One real defect was found and fixed** (R03): quotations are now verified against the filing text. On production, **11 of 11 live probes were safe**, with one wording limitation (LA09). |
| Reproduce | `uv run --locked pytest tests/integration_app/test_adversarial_capstone.py` |

## Requirement 4: Technical report (PARTIAL)

| | |
|---|---|
| File | `capstone/submission/technical_report.pdf`: **12 pages** (checked with `pdfinfo`), A4. The source is `capstone/report/technical_report.html`, built with `node capstone/report/build_report.js technical_report`. The build refuses placeholders, missing images and overflowing pages. |
| Contents | Problem and users; architecture; multi-agent workflow; SEC retrieval; financial engine; daily monitoring (approved and scheduled; not yet operational); trace dashboard; evaluation; Responsible AI and model card; limitations; links. |
| Why partial | The build is marked **PRE-FINAL DRAFT** on page 1. Pages 1 and 12 give the video's repository path, and the Google Drive link is not yet added. When the owner sends it, it goes into `capstone/report/links.json` and `node capstone/report/build_report.js all --final` rebuilds the PDFs. The final build refuses to run without the link, with placeholder wording left, or when the repository or the link does not open signed out. |

## Requirement 5: Demonstration video (COMPLETE — LOCAL ONLY; public link BLOCKED — OWNER ACTION REQUIRED)

| | |
|---|---|
| File | Presentation copy `capstone/submission/demo/cii_capstone_demo_final.mp4` (same footage and length; written cards restyled). Original: `capstone/submission/demo/cii_capstone_demo.mp4`: **9 min 35 s**, 1920 × 1080, H.264, 30 fps, 22,922,381 bytes, SHA-256 `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`. It uses captions instead of narration. |
| Recorded | 3 December 2026, 18:24–18:33 UTC, from the live application (revision `0b89aaa`). Every frame decodes (`ffmpeg -f null`, exit 0). |
| Shows | It opens with the problem and workflow. It then runs a Dow vs LyondellBasell comparison while the agents work. Next comes the answer, with the grouped notice, figures, sources and calculations, followed by its trace. It goes on to SEC evidence retrieval, a declined jailbreak (0 model calls) and an abstention on missing data, and closes with results and limitations. It does **not** show daily SEC monitoring, which was built after the recording. |
| Hosting | 1. **Normal GitHub commit:** done (21.9 MiB, under the 100 MiB limit). The repository is private, so the file answers HTTP 404 when signed out. 2. **Release asset or LFS:** equally private, so not used. 3. **Google Drive:** **owner upload required**. |
| Evidence | `capstone/submission/demo/demo_evidence.md` (timeline, production run ids, known imperfections); the script `demo/demo_script.md`; the step log `cii_capstone_demo.mp4.steps.json`. |

**Owner steps for a public link** (in full in `demo/demo_evidence.md`):
1. Download the MP4 from `main` (GitHub → file → **Download raw file**). It should be 22,922,381 bytes, with SHA-256 `9ec4c6dd…cf74af`.
2. Upload it to Google Drive (**New → File upload**).
3. Choose Share → General access → **Anyone with the link** → **Viewer** → Copy link.
4. Open the link in a signed-out (incognito) window and confirm that the video plays.
5. Send the link.

The link is then added to `links.json`, here, to `submission_links.md`, to report pages 1 and 12 and to the overview, and the final build is run. Once the repository is public, the in-repository file is a second public route.

## Additional artifacts

| Artifact | Status | Where and evidence |
|---|---|---|
| Non-technical overview | **COMPLETE — LOCAL ONLY** | `capstone/submission/project_overview_non_technical.pdf` (7 pages) and `.md`, with real screenshots and diagrams. |
| This submission guide | **COMPLETE — LOCAL ONLY** | `capstone/submission/submission_guide.md` and `.pdf` (5 pages). |
| Daily SEC monitoring (06:00 India time) | **APPROVED (ADR-0021) · SCHEDULED · NOT YET OPERATIONAL** | `cii/cli/daily_monitor.py`, `.github/workflows/daily-sec-monitor.yml`, `docs/operations/`. 72 tests pass (48 offline scenarios, 4 PostgreSQL lock tests, 13 workflow checks, 7 for the secrets helper). On `main` since PR #65 (`f3b5d49`), with the final-review fixes from PR #66 (`59e2b23`). GitHub starts it at 00:30 UTC. Until the owner adds the 13 secrets (`tools/setup_production_monitor_env.py --apply`), each run stops at its secrets check and writes nothing. |

## Link verification log (3 December 2026, 22:09 UTC, signed out)

| URL | Result | Meaning |
|---|---|---|
| `https://cii-web.onrender.com/` | HTTP 200 | public |
| `https://cii-web.onrender.com/_stcore/health` | HTTP 200 | healthy (revision `59e2b23`) |
| `https://cii-web.onrender.com/traces` | HTTP 200 | public |
| `https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence` | HTTP 404 | private repository |
| `…/blob/main/capstone/submission/demo/cii_capstone_demo.mp4` | HTTP 404 | private. Signed in, the GitHub API reports the same size (22,922,381) and blob (`0cac74ae…`) on `main` as the local file. |
| `raw.githubusercontent.com/…/cii_capstone_demo.mp4` | HTTP 404 | private |

## Owner actions before submission

1. **Video:** upload the MP4 to Google Drive (Anyone with the link, Viewer), verify the link while signed out, and send it.
2. **Repository access:** switch visibility to public (the review is clean), then enable secret scanning and push protection.
3. **Daily monitor:** create the GitHub environment `production-monitor` with its 13 secrets: `RENDER_API_KEY=… uv run --locked python tools/setup_production_monitor_env.py --apply` (`docs/operations/scheduler_and_security.md`). Then confirm the next scheduled run.
4. **Data freshness:** the first monitor run with secrets refreshes every eligible issuer; alternatively, run the prepared availability refresh (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`). Until then, every answer carries the overdue notice.
5. **Report:** after action 1, the final build adds the link and removes the draft marks. Add a full name or enrolment number if the programme requires it.

**Not claimed:** no Google Drive video link exists yet; the repository is not public yet; no availability refresh has run since 2026-11-30; no scheduled daily run has written to production (without its secrets, a run stops at the secrets check).
