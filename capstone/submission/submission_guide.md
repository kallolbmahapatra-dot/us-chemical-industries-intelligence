# Submission guide and evaluator reference

**Project:** Chemical Industries Intelligence (CII), IIT Kharagpur capstone, Track B.
**Date:** 3 December 2026.
**PDF version:** `capstone/submission/submission_guide.pdf` (5 pages). Source: `capstone/report/submission_guide.html`. Build: `node capstone/report/build_report.js submission_guide`.

This guide maps each of the five capstone requirements to its exact link or file, how to open it and the evidence that it works. Every status was observed on 3 December 2026; the links were last checked at 18:57 UTC. Nothing is claimed from a file merely existing. Repository paths are on the branch `claude/fervent-hamilton-nwvhfz`.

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
| Source repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | **Private**: HTTP 404 when signed out |
| Demonstration video | `capstone/submission/demo/cii_capstone_demo.mp4` | Recorded and in the private repository. **Public link pending** the owner's Google Drive upload. |
| Technical report | `capstone/submission/technical_report.pdf` | 12 pages; the file to upload |

## Final acceptance matrix

| Requirement | Status | Basis |
|---|---|---|
| 1. Git repository | **BLOCKED — OWNER ACTION REQUIRED** | Contents are complete and verified from a clean checkout: install, lint, types and the full test suite. Evaluators cannot open the repository while it is private. |
| 2. Track B dashboard | **COMPLETE — VERIFIED** | Live, with real production traces and an anonymous aggregate; cross-session isolation checked. |
| 3. Responsible AI | **COMPLETE — VERIFIED** | Model card. The 12 required attacks plus 7 supplementary pass offline, and 11 of 11 live probes were safe. Also on report pages 10–11. |
| 4. Technical report | **PARTIAL** | The 12-page PDF is built and checked. The public video link and repository access are still pending. |
| 5. Demonstration | **COMPLETE — LOCAL ONLY**; public link **BLOCKED — OWNER ACTION REQUIRED** | The MP4 was recorded from the live application and committed. A public link needs the owner's upload. |
| Additional artifact | **COMPLETE — LOCAL ONLY** | The non-technical overview (7 pages) and this guide, both in the repository. |

Also reported: the **daily SEC monitor** is implemented and tested. Its scheduled runs start once the owner activates the schedule (merge and secrets; see *Additional artifacts* below).

## Requirement 1: Git repository (BLOCKED — OWNER ACTION REQUIRED)

| | |
|---|---|
| URL | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence |
| Access | **Private.** Signed out, it answers HTTP 404. Visibility was not changed, because the owner has not authorized it. Evaluators need one of two things: the owner makes the repository public (after the decisions in `capstone/submission/public_release_review.md`), or the owner grants them collaborator access. |
| Start here | `README.md` covers the problem, users, multi-agent workflow, SEC retrieval, metrics, validation, launch, dashboard, tests and daily-monitoring status. Then read `capstone/submission/reproducibility.md`. |
| Verification | A fresh clone from GitHub passed a locked install (`uv sync --locked`), ruff, strict mypy, three contract checks and the full test suite with PostgreSQL 16. The synthetic backend and UI started, and a question rendered 3 citations and its trace. The latest full run on the final code: **6,796 passed, 0 failed**, locally and in CI on a fresh checkout (run 47196994279). The full-history secret scan found nothing (`public_release_review.md`). |

## Requirement 2: Track B trace dashboard (COMPLETE — VERIFIED)

| | |
|---|---|
| URL | https://cii-web.onrender.com/traces (HTTP 200, public) |
| How to use | Open https://cii-web.onrender.com and accept the visitor advisory. Ask a question, for example *Compare Dow and LyondellBasell on revenue, net income, operating margin and debt*. Then click **How was this answer produced? Open its trace**, or **Trace dashboard** in the sidebar. Opening `/traces` directly starts a new session, which has no traces yet. |
| What it shows | For each run: the graph nodes as a timeline and span table, tool calls, evidence with sec.gov links and citation checks, the critic's verdict, warnings, tokens per stage, prompt versions and the model. The **All visitors** tab shows anonymous counts and timings only. |
| Evidence | Live on revision `0b89aaa`. Real traces: `f7b6410d`, `4eae0f63` (repair loop, 9 spans), `b835ff3e` and `33fe47bd` (hybrid retrieval). A second session saw none of the first session's runs (`docs/verification/capstone_20261203/live_adversarial/cross_session_isolation.json`). |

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
| Contents | Problem and users; architecture; multi-agent workflow; SEC retrieval; financial engine; daily monitoring (implemented and tested; scheduled runs start after activation); trace dashboard; evaluation; Responsible AI and model card; limitations; links. |
| Why partial | Pages 1 and 12 give the video's repository path and state that the public link is pending; the repository is also private. Once the owner provides the Drive link and decides on access, the report is updated and rebuilt. |

## Requirement 5: Demonstration video (COMPLETE — LOCAL ONLY; public link BLOCKED — OWNER ACTION REQUIRED)

| | |
|---|---|
| File | `capstone/submission/demo/cii_capstone_demo.mp4`: **9 min 35 s**, 1920 × 1080, H.264, 30 fps, 22,922,381 bytes, SHA-256 `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af`. It uses captions instead of narration. |
| Recorded | 3 December 2026, 18:24–18:33 UTC, from the live application (revision `0b89aaa`). Every frame decodes (`ffmpeg -f null`, exit 0). |
| Shows | It opens with the problem and workflow. It then runs a Dow vs LyondellBasell comparison while the agents work. Next comes the answer, with the grouped notice, figures, sources and calculations, followed by its trace. It goes on to SEC evidence retrieval, a declined jailbreak (0 model calls) and an abstention on missing data, and closes with results and limitations. It does **not** show daily SEC monitoring, which was built after the recording. |
| Hosting | 1. **Normal GitHub commit:** done (21.9 MiB, under the 100 MiB limit). The repository is private, so the file answers HTTP 404 when signed out. 2. **Release asset or LFS:** equally private, so not used. 3. **Google Drive:** **owner upload required**. |
| Evidence | `capstone/submission/demo/demo_evidence.md` (timeline, production run ids, known imperfections); the script `demo/demo_script.md`; the step log `cii_capstone_demo.mp4.steps.json`. |

**Owner steps for a public link:**
1. Download the MP4 from the repository.
2. Upload it to Google Drive.
3. Choose Share → General access → **Anyone with the link** → Viewer.
4. Open the link in a signed-out window and confirm that the video plays.
5. Send the link.

The link is then added here, to `submission_links.md` and to report pages 1 and 12, and access is re-verified. If the repository is made public instead, the in-repository file becomes the public link.

## Additional artifacts

| Artifact | Status | Where and evidence |
|---|---|---|
| Non-technical overview | **COMPLETE — LOCAL ONLY** | `capstone/submission/project_overview_non_technical.pdf` (7 pages) and `.md`, with real screenshots and diagrams. |
| This submission guide | **COMPLETE — LOCAL ONLY** | `capstone/submission/submission_guide.md` and `.pdf` (5 pages). |
| Daily SEC monitoring (06:00 India time) | **IMPLEMENTED AND TESTED · ACTIVATION PENDING** | `cii/cli/daily_monitor.py`, `.github/workflows/daily-sec-monitor.yml`, `docs/operations/`. 59 tests pass (42 offline scenarios, 4 PostgreSQL lock tests, 13 workflow checks). Scheduled runs start after the owner's merge into `main` and the secrets; none has executed yet. |

## Link verification log (3 December 2026, 18:57 UTC, signed out)

| URL | Result | Meaning |
|---|---|---|
| `https://cii-web.onrender.com/` | HTTP 200 | public |
| `https://cii-web.onrender.com/_stcore/health` | HTTP 200 | healthy (63 s cold start) |
| `https://cii-web.onrender.com/traces` | HTTP 200 | public |
| `https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence` | HTTP 404 | private repository |
| `…/blob/claude/fervent-hamilton-nwvhfz/capstone/submission/demo/cii_capstone_demo.mp4` | HTTP 404 | private. Signed in, the GitHub API reports the same size (22,922,381) and blob (`0cac74ae…`) as the local file. |
| `raw.githubusercontent.com/…/cii_capstone_demo.mp4` | HTTP 404 | private |

## Owner actions before submission

1. **Video:** upload the MP4 to Google Drive (Anyone with the link, Viewer), verify the link while signed out, and send it.
2. **Repository access:** make the repository public after the release review decisions, or add the evaluators as collaborators.
3. **Daily monitor:**
   * review and merge the pull request;
   * create the GitHub environment `production-monitor` with its secrets (`docs/operations/scheduler_and_security.md`);
   * confirm the first scheduled run.
4. **Data freshness:** run the prepared availability refresh (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`). Until then, every answer carries the overdue notice.
5. **Report:** after actions 1 and 2, report pages 1 and 12 are updated and rebuilt. Add a full name or enrolment number if the programme requires it.

**Not claimed:** no public video link exists yet; the repository is not public; the owner-run availability refresh has not run yet; no scheduled daily run has executed yet.
