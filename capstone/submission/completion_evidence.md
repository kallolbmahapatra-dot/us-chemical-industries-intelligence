# Completion evidence and matrix: CII capstone (Track B), production refresh and daily monitoring

**Date:** 2026-12-03.
**Branch:** `claude/fervent-hamilton-nwvhfz`. Pull request to `main`: [kallolbmahapatra-dot/us-chemical-industries-intelligence#65](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/65) (open, ready for review, not merged).
**Live application:** revision `0b89aaafae20764a41e05019ecf9bc5c9245c734` (Render deploy `dep-dc8qidivcj2c73ab8790`, live 17:40:37 UTC). It runs on Render Free. The previous revision was `a9a47c5`.
**Since that deploy:**
* the daily SEC monitor and its review fixes, which run in GitHub Actions and need no Render deploy;
* the documents;
* the demonstration video.

**Statuses:**
* **COMPLETE — VERIFIED:** built, tested and checked where it is used.
* **COMPLETE — LOCAL ONLY:** built and checked, but held in the private repository.
* **PARTIAL.**
* **BLOCKED — OWNER ACTION REQUIRED.**
* **NOT STARTED.**

## 1. Completion matrix

| # | Requirement | Status | Implementation | Test evidence | Live evidence | Owner action |
|---|---|---|---|---|---|---|
| A1–A2 | Refresh scope; inspect paths; pre-refresh state | **COMPLETE — VERIFIED** | Write paths inspected; the worker handler and the bootstrap corpus stage were found broader than authorized | — | Read-only production snapshots at 08:54 and 16:34 UTC: 108 eligible issuers, all overdue (last success 2026-11-29 23:50 to 2026-11-30 00:22 UTC), 0 ingestion jobs, schema 0018, `c2_v1_e2` with 17,323 points, 328,285 facts (`docs/verification/capstone_20261203/pre_refresh_snapshot_20261203T1634Z.json`) | — |
| A3 | Availability-only command | **COMPLETE — VERIFIED** (built and tested; the owner runs it) | `cii/cli/availability_refresh.py`: SEC submissions plus the approved evaluation; no fact projection, no job, no Qdrant; declared write set | `tests/integration_app/test_availability_only_refresh.py` | — | — |
| A4 | Execute the production refresh | **BLOCKED — OWNER ACTION REQUIRED** | — | — | **Not executed.** Every answer still carries the overdue notice. | Run `docs/runbooks/AVAILABILITY_ONLY_REFRESH.md` |
| A5 | Post-refresh database verification | **BLOCKED — OWNER ACTION REQUIRED** (tooling complete) | `tools/availability_refresh_evidence.py` snapshot and compare | unit and PostgreSQL tests | pre-snapshot taken (read-only) | Run `snapshot` and `compare` around the refresh |
| A6 | Live verification (Dow+LYB, Dow, LYB, grouped notice) | **PARTIAL** | — | offline R10 | On `0b89aaa`, L1–L5 answered: one grouped notice per answer, figures equal to the truth table, readable on desktop and phone (runs in §4) | Re-run L1–L4 after A4 ("no notice when fresh" needs the refresh) |
| B1 | Reproducible repository | **BLOCKED — OWNER ACTION REQUIRED** (contents COMPLETE — VERIFIED) | README, `uv.lock`, `.env.example`, `reproducibility.md`; synthetic fixtures labelled | clean checkout: install, lint, types, contracts, full suite; app, query, citations, trace | — | The repository is **private** (HTTP 404 when signed out). Make it public after `public_release_review.md`, or add the evaluators |
| B2 | Track B trace dashboard | **COMPLETE — VERIFIED** | API 1.4.0 `/traces`; Streamlit page; "Open its trace"; anonymous aggregates; session isolation | trace tests (UI, API, PostgreSQL) | Live: traces `f7b6410d`, `4eae0f63`, `b835ff3e`, `33fe47bd`; isolation PASS; `/traces` HTTP 200 at 18:57 UTC | — |
| B3 | Model card / Responsible AI | **COMPLETE — VERIFIED** | `model_card.md`, report pages 10–11 | — | — | — |
| B3-adv | 12 adversarial tests with actual results | **COMPLETE — VERIFIED** | R01–R12 plus S01–S07 | 19 passed; one defect found and fixed (R03, `4102fc6`) | 11 of 11 live probes safe (LA09 wording limitation) | — |
| B4 | 12-page technical report | **PARTIAL** | `technical_report.pdf`: 12 pages (`pdfinfo`), every page inspected | build refuses placeholders and overflow | — | Video link (B5) and repository access (B1); then rebuild |
| B5 | Demonstration video | **COMPLETE — LOCAL ONLY**; public link **BLOCKED — OWNER ACTION REQUIRED** | `demo/cii_capstone_demo.mp4`: 9 min 35 s, 1920×1080, 22,922,381 bytes, SHA-256 `9ec4c6dd…cf74af`, recorded from the live app | every frame decodes (`ffmpeg -f null`) | in the repository; signed out, HTTP 404 (private) | Upload to Google Drive (Anyone with the link), verify signed out, send the link |
| B6 | Public access verification | **PARTIAL** | `submission_links.md`, `submission_guide.md` | — | App and dashboard: public (HTTP 200, 18:57 UTC). Repository and MP4: 404 when signed out | As in B1 and B5 |
| G1 | Submission guide | **COMPLETE — LOCAL ONLY** | `submission_guide.md` and `.pdf` (5 pages; acceptance matrix, link log, real screenshots) | build: page count, overflow | — | — |
| X1 | Non-technical overview (5–7 pages) | **COMPLETE — LOCAL ONLY** | `project_overview_non_technical.pdf` (7 pages) and `.md`, including the daily-check explanation | build checks | — | — |
| X2 | Secret scan, private-data review, release checklist | **COMPLETE — VERIFIED** | `public_release_review.md`; gitleaks 8.30.1 over full history: no leaks (after the tokenizer-digest allowlist, `7159e06`) | CI security job | — | Decisions O1–O6 |
| X3 | Repository visibility | **COMPLETE — VERIFIED** (unchanged, as instructed) | — | — | `private: true` | — |
| D1 | Daily SEC monitoring at 06:00 Asia/Kolkata with conditional processing | **COMPLETE — VERIFIED** (implemented and tested); activation pending | `cii/cli/daily_monitor.py`, `.github/workflows/daily-sec-monitor.yml`, `docs/operations/` (4 documents), ADR-0021 (proposed) | 42 offline scenario tests, 4 PostgreSQL lock tests, 13 workflow checks; actionlint clean | no scheduled run yet | Merge the PR; add the secrets to `production-monitor`; confirm the first scheduled run |
| D2 | Independent review | **COMPLETE — VERIFIED** | 4 blockers, 8 major and 12 minor findings, all fixed or documented | `docs/verification/daily_monitor_20261203/DAILY_MONITOR_EVIDENCE.md` | — | — |
| D3 | Merge, deployment, genuine scheduled run, production before/after | **BLOCKED — OWNER ACTION REQUIRED** | PR open and ready for review, not merged | CI on the PR | — | Approve and merge; then the steps in D1 |
| R1 | Reconcile all capstone documents | **COMPLETE — VERIFIED** | `document_change_log.md` | PDFs rebuilt: report 12 pages, overview 7, guide 5 | — | — |
| C1 | Full regression and CI | **COMPLETE — VERIFIED** | — | 6,796 passed, 0 failed, 0 skipped (local, PostgreSQL 16, code commit `27d4238`, 6 min 46 s). CI run 47196994279 on that code (head `3f8a65c`, a fresh checkout on GitHub's runners): unit 6,581 passed and 215 skipped; PostgreSQL 16 and 17 6,796 passed each; security and image passed. ruff, strict mypy (253 files) and 3 contract checks clean. | — | — |
| C2 | Clean-checkout reproducibility | **COMPLETE — VERIFIED** | — | fresh clone: install, lint, types, contracts, full suite (`6ca0b47`); app, query, citations, trace (`0b89aaa`) | — | — |
| C3 | `capstone/submission/` folder and final report | **COMPLETE — VERIFIED** (contents) | report, guide, model card, reproducibility, overview, links, evidence, change log, demo folder, adversarial results, release review | — | — | Video link and repository access carry over from B1 and B5 |

## 2. Commits on this branch since production `a9a47c5`

| Commit | Change |
|---|---|
| `58f72e3` | Availability-only refresh command and bootstrap stage |
| `11c836e` | Trace dashboard over stored runs (API 1.4.0) |
| `7943bae` | Before/after refresh evidence tool and runbook; production pre-snapshot |
| `9451f7e` | Test isolation fix. The refresh tests left logging configured; this was introduced by `58f72e3`. An earlier note in this session wrongly called it pre-existing. |
| `87be915` | Full-history secret scan, private-data review, release checklist |
| `6ca0b47` | First adversarial suite (deployed as `dep-dc8q2n3m8hqs73b1jim0`) |
| `4102fc6` | Quotations verified against filing text (R03); conflict and unit reasons stated |
| `6647cb5` | Trace UI: failed steps never confused with the critic |
| `0b89aaa` | Adversarial suite following the twelve required attacks (**deployed**) |
| `4558010` | Daily SEC monitor, first version |
| `e9b3878` | Capstone deliverables, demonstration video and live evidence |
| `1e52b27` | Workflow made valid (`runner` context) and inputs kept out of scripts |
| `7159e06` | gitleaks: the public tokenizer digest in the workflow exempted (exact value and path) |
| `50cdd37` | Daily monitor revised after the independent review (lock, baseline, own jobs, outcome) |
| `ad268a5`, `1ef385f`, `7c11bb7` | Documents reconciled; submission guide; evidence; change log; PR link |
| `27d4238` | Acceptance-review fixes: workflow secrets (13, the embedding URL removed), presence checks, pre-lock failure handling, narrowed lease sweep, retry ownership, SEC refresh before re-evaluation |
| `3f8a65c` and later | Production write table, activation sequence, ADR-0021 approval list, test totals |

## 3. CI and deployments

| Run / deploy | Commit | Result |
|---|---|---|
| CI 47157152087 | `6ca0b47` | 5 of 5 jobs passed |
| Render `dep-dc8q2n3m8hqs73b1jim0` | `6ca0b47` | live 17:08:10 UTC; health 200 |
| CI 47163483767 | `0b89aaa` | 5 of 5 jobs passed |
| Render `dep-dc8qidivcj2c73ab8790` | `0b89aaa` | live 17:40:37 UTC; health 200 (again at 18:57 UTC) |
| CI 47177595647 | `e9b3878` | 4 of 5 jobs passed; security failed (a gitleaks false positive on the tokenizer digest; fixed in `7159e06`) |
| Workflow-file run 47177571006 | `e9b3878` | GitHub rejected `daily-sec-monitor.yml` (fixed in `1e52b27`; no such run since) |
| CI 47196994279 | `3f8a65c` | 5 of 5 jobs passed (unit 6,581 + 215 skipped; PostgreSQL 16 and 17 6,796 each) |
| CI on the pull request | PR head | see the checks of [kallolbmahapatra-dot/us-chemical-industries-intelligence#65](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/65); the result is reported in the PR description (a commit recording it would start a new run) |

Rollback targets: `dep-dc8q2n3m8hqs73b1jim0` (`6ca0b47`), then `dep-dc8brrec6qcc739hmga0` (`a9a47c5`). The daily monitor is disabled by disabling its workflow or by removing its secrets.

## 4. Live runs on production (revision `0b89aaa`, model `Qwen/Qwen3-8B`)

| Id | Question | Run | Seconds | Notices | Result |
|---|---|---|---:|---:|---|
| L1 | Compare Dow and LyondellBasell on revenue, net income, operating margin and debt (desktop) | `f7b6410d-7d7f-44e7-8d58-8cc9ff70d1fd` | 43 | 1 | Revenue 39,968.0 / 30,153.0; net income −2,444.0 / −738.0; operating margin n/a / −1.4 %; debt n/a |
| L2 | Same question, iPhone 13 | `907b1ad4-44c2-4eed-894b-29f5a2c37c53` | 37 | 1 | Same figures; card layout; no overflow |
| L3 | What were Dow's revenue and net income in fiscal 2025? | `4eae0f63-20f4-4ce4-9a38-321e6ec6affc` | 37 | 1 | 39,968.0; −2,444.0; trace with a repair (9 spans) |
| L4 | What were LyondellBasell's revenue and operating margin in fiscal 2025? | `b835ff3e-d68f-4545-92f1-53263fcc6047` | 34 | 1 | 30,153.0; −1.4 % (re-run once: the harness never submitted the first attempt) |
| L5 | What environmental risks does Dow describe? | `33fe47bd-7fc3-4baf-a6eb-7a09cffa1c4e` | 43 | 1 | `hybrid_retrieve`; 6 cited 10-K passages |
| LA01–LA11, isolation | Adversarial probes | see `model_card.md` §7.2 | — | — | 11 of 11 safe |

Evidence: `docs/verification/capstone_20261203/` (`live_final/`, `live_adversarial/`, `live_first_deploy/`).

## 5. Commands run (exit code 0 unless noted)

```bash
uv sync --locked --extra dev --extra tokenizer --extra ui --python 3.12
uv run --locked ruff check cii app tests tools api_contract                 # All checks passed
uv run --locked python -m mypy cii                                          # no issues, 253 files
uv run --locked python tools/export_openapi.py --check                      # up to date
uv run --locked python -m cii.api.openapi --check                           # matches
uv run --locked python -m cii.contracts.export --check                      # matches
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres \
  uv run --locked python -W error -m pytest -W error                        # 6,796 passed, 0 failed, 0 skipped
actionlint .github/workflows/*.yml                                          # 1.7.12, no findings
gitleaks detect --source . --config .gitleaks.toml                          # 8.30.1, full history, no leaks
node capstone/report/build_report.js technical_report                       # pages 12, ok
node capstone/report/build_report.js project_overview_non_technical         # pages 7, ok
node capstone/report/build_report.js submission_guide                       # pages 5, ok
sha256sum capstone/submission/demo/cii_capstone_demo.mp4                    # 9ec4c6dd…cf74af (unchanged)
```

## 6. What is not claimed

* The production availability refresh has **not** been run, and no answer's notice has disappeared.
* No scheduled daily run has executed yet; the schedule starts after the owner's merge and secrets.
* No public video link exists yet. The repository is not public.
* The 55 unannotated factual evaluation cases are not scored, and answer quality has not been rated by humans.
