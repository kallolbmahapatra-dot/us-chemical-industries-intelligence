# Completion evidence and matrix: CII production refresh and capstone (Track B)

**Date:** 2026-12-03.
**Branch:** `claude/fervent-hamilton-nwvhfz`.
**Production before this work:** `a9a47c5` (deploy `dep-dc8brrec6qcc739hmga0`).
**Production now:** `0b89aaafae20764a41e05019ecf9bc5c9245c734` (deploy `dep-dc8qidivcj2c73ab8790`, live 17:40:37 UTC).

Statuses: **COMPLETE**, **PARTIAL**, **BLOCKED**, **NOT STARTED**. An item is COMPLETE only when it is implemented, tested, and deployed where deployment applies. Existing documentation alone never counts.

## 1. Completion matrix

| # | Requirement | Status | Actual implementation | Test evidence | Deployment / live evidence | Blocker | Owner action |
|---|---|---|---|---|---|---|---|
| A1–A2 | Refresh scope; inspect paths; pre-refresh state | **COMPLETE** | Write paths inspected. The worker handler and the bootstrap corpus stage were confirmed broader than authorized. | — | Read-only production snapshots at 08:54 and 16:34 UTC: 108 eligible issuers, all overdue (last success 2026-11-29 23:50 to 2026-11-30 00:22 UTC), 0 ingestion jobs, schema 0018, serving index `c2_v1_e2` (17,323 points), 328,285 facts (`docs/verification/capstone_20261203/pre_refresh_snapshot_20261203T1634Z.json`) | — | — |
| A3 | Availability-only command | **COMPLETE** (built and tested; not run in production) | `cii/cli/availability_refresh.py`. It does only the SEC submissions refresh and the approved availability evaluation. The fact projection is off. It enqueues no job, makes no Qdrant call and runs no migration. It declares its write set and refuses without `--acknowledge-write-set`. It counts an issuer as refreshed only with an SEC HTTP 200, a succeeded evaluation and a persisted run. Bootstrap stage `availability`. | `tests/integration_app/test_availability_only_refresh.py` (11 tests), in CI | Not deployed as a job (no paid Render job; the owner chose to run it) | — | — |
| A4 | Execute the production refresh | **BLOCKED** | — | — | **Not executed.** No production refresh is claimed. Every answer still carries the overdue notice. | The owner decided to run it personally, and production credentials are not available here | Follow `docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`: preflight → snapshot → dry run → run → snapshot → compare |
| A5 | Post-refresh database verification | **BLOCKED** (tooling COMPLETE) | `tools/availability_refresh_evidence.py`: read-only snapshot and compare. Any write outside the declared set is an unexpected write (safety FAIL). The refresh is graded COMPLETE / PARTIAL / NONE. | `tests/unit/test_availability_refresh_evidence.py` (11 tests), `tests/integration/test_availability_refresh_evidence_pg.py` (PostgreSQL) | Pre-snapshot taken on production (read-only) | Waits on A4 | Run `snapshot` and `compare` around the refresh, then send the verdict |
| A6 | Live verification (Dow+LYB, Dow, LYB) | **PARTIAL** | — | Offline R10: no notice when fresh, exactly one when overdue | On `0b89aaa`: L1–L5 answered. **One grouped notice** per answer naming each overdue issuer; figures equal the truth table; citations intact; desktop and phone readable; no duplicate calculation statements; traces show `Qwen/Qwen3-8B`. | "No notice when fresh" and "failed issuer in the notice" cannot be shown live before A4 | Re-run L1–L4 after the refresh |
| B1 | Reproducible repository | **PARTIAL** | README capstone overview (problem, users, workflow, retrieval, metrics, validation, launch, dashboard, tests); `uv.lock`; `.env.example`; synthetic fixtures labelled; `reproducibility.md` | Clean checkout: install, lint, types, contracts, 6,712 tests (at `6ca0b47`); app, query, citations and trace at `0b89aaa` | — | The repository is **private**; visibility not changed (not authorized) | Decide on public release (`public_release_review.md`), or add examiners as collaborators |
| B2 | Track B trace dashboard | **COMPLETE** | API 1.4.0 `GET /traces` and `GET /traces/{id}` over stored `query_run` / `query_step` / `answer_evidence`; Streamlit "Trace dashboard"; "Open its trace" under each answer; anonymous aggregates; session isolation | `test_trace_dashboard.py`, `test_trace_dashboard_page.py`, nav tests, repository conformance on PostgreSQL | Live on `0b89aaa`. Real traces: `f7b6410d`, `4eae0f63` (repair loop, 9 spans), `b835ff3e`, `33fe47bd` (hybrid retrieval, 8 evidence items). Aggregate over 200 runs. Live isolation check PASS. | — | — |
| B3 | Model card / Responsible AI | **COMPLETE** | `model_card.md`; report pages 10–11 | — | — | — | — |
| B3-adv | 12 adversarial tests with actual results | **COMPLETE** | R01–R12 (the specification's list) plus S01–S07; compromised-model harness | `tests/integration_app/test_adversarial_capstone.py`: 19 passed; `adversarial/offline_results.json`. **One defect found and fixed:** R03 quotation verification, commit `4102fc6`. | 10 live probes plus the isolation check: 11 of 11 safe, 1 wording limitation (LA09) | — | — |
| B4 | 12-page technical report | **PARTIAL** | `technical_report.pdf`: 12 pages (pdfinfo); every page rendered and inspected; real screenshots; architecture diagram; model card included | Build refuses placeholders and overflow | — | Video link absent (B5); repository private (B1) | Add the video link and the repository access, then `node capstone/report/build_report.js technical_report` |
| B5 | 10-minute demo video | **BLOCKED** (script and checklist COMPLETE) | `demo/demo_script.md`: timeline, narration, live questions, failure-case fallback, recording checklist, upload and verification steps | — | — | No narrator, recorder or Drive account here | Record, upload as "Anyone with the link", verify signed-out, add to the report |
| B6 | Public access verification | **PARTIAL** | `submission_links.md` | — | App and dashboard: public, verified. PDF: 12 pages. No secrets in the report (text scan). | Repository private; no video | As in B1 and B5 |
| C1 | Full regression and CI | **COMPLETE** | — | Local, PostgreSQL 16: 6,725 passed, 0 failed, 0 skipped. CI run 47163483767 on `0b89aaa`: unit 6,519 passed and 206 skipped (database tests, by design); PostgreSQL 16 6,725 passed; PostgreSQL 17 6,725 passed; production image ✓; security ✓. ruff clean, strict mypy clean (252 files), 3 contract checks current. | — | — | — |
| C2 | Clean-checkout reproducibility | **COMPLETE** | — | Fresh clone from GitHub: locked install; ruff; mypy; contracts; 6,712 tests with PostgreSQL 16 (`6ca0b47`). At `0b89aaa`: synthetic backend and UI start; a sample question completes with 3 rendered citations; the trace renders with no exception or console error. | — | Production needs credentials (IIT, Qdrant, Supabase, SEC contact), as stated | — |
| C3 | `capstone/submission/` folder and final report | **COMPLETE** (contents) | `technical_report.pdf`, `demo/demo_script.md`, `model_card.md`, `submission_links.md`, `reproducibility.md`, `completion_evidence.md`, `final_execution_report.md`, `public_release_review.md`, `project_overview_non_technical.{md,pdf}`, `adversarial/` | — | — | The video and repository access items carry over from B1 and B5 | — |
| X1 | Non-technical overview (5–7 pages) | **COMPLETE** | `project_overview_non_technical.pdf` (7 pages; every page inspected) and `.md`. Real screenshots, architecture and workflow diagrams with a legend, a glossary, a verified citation example (Dow 10-K accession `0001751788-26-000018`, `us-gaap:Revenues` 39,968,000,000). | Build checks: page count, overflow, images | — | — | — |
| X2 | Secret scan, private-data review, release checklist | **COMPLETE** | `public_release_review.md`: gitleaks 8.30.1 over 650 commits and all refs, 0 findings with the repository config; private-data findings P1–P8; personal contact removed from the current tree | CI security job ✓ | — | — | Decisions O1–O6 |
| X3 | Repository visibility | **COMPLETE** (unchanged, as instructed) | — | — | `private: true` | — | — |

## 2. Commits on this branch (since production `a9a47c5`)

| Commit | Change |
|---|---|
| `58f72e3` | Availability-only refresh command and bootstrap stage |
| `11c836e` | Trace dashboard over stored runs (API 1.4.0) |
| `7943bae` | Read-only before/after refresh evidence tool and runbook; production pre-snapshot |
| `9451f7e` | Test isolation fix: the refresh tests left logging configured, which failed 11 logging tests in CI. This was **introduced by `58f72e3`**; an earlier note in this session wrongly called it pre-existing. |
| `87be915` | Full-history secret scan, private-data review, release checklist; personal contact removed from the current tree |
| `6ca0b47` | First adversarial suite (deployed as `dep-dc8q2n3m8hqs73b1jim0`) |
| `4102fc6` | Quotations verified against filing text (R03); conflict and unit reasons stated (R04, R09) |
| `6647cb5` | Trace UI: failed steps never confused with the critic's colour |
| `0b89aaa` | Adversarial suite following the twelve required attacks (**deployed**) |
| docs commit after `0b89aaa` | Submission documents, PDFs, README, live evidence. Documentation only, not deployed. |

## 3. CI and deployments

| Run / deploy | Commit | Result |
|---|---|---|
| CI 47154358769 | `7943bae` | Security ✓, image ✓; unit and PostgreSQL ✗ (the 11 logging tests, fixed in `9451f7e`) |
| CI 47157152087 | `6ca0b47` | 5 of 5 ✓ |
| Render `dep-dc8q2n3m8hqs73b1jim0` | `6ca0b47` | live 17:08:10 UTC; health 200; L1–L4 live checks passed |
| CI 47163483767 | `0b89aaa` | 5 of 5 ✓ (totals in C1) |
| Render `dep-dc8qidivcj2c73ab8790` | `0b89aaa` | live 17:40:37 UTC; health 200; final live checks below |

**Rollback targets:**
* `dep-dc8q2n3m8hqs73b1jim0` (`6ca0b47`);
* before that, `dep-dc8brrec6qcc739hmga0` (`a9a47c5`).

**Deploy diff review:**
* no dependency, Docker, deploy-configuration, migration or configuration change;
* additive read-only API routes and repository reads;
* a UI page;
* answer and critic validation changes.

Neither the availability command nor the bootstrap stage is run by the web role.

## 4. Live runs on production (revision `0b89aaa`, model `Qwen/Qwen3-8B`)

| Id | Question | Run | Seconds | Notices | Result |
|---|---|---|---:|---:|---|
| L1 | Compare Dow and LyondellBasell on revenue, net income, operating margin and debt (desktop) | `f7b6410d-7d7f-44e7-8d58-8cc9ff70d1fd` | 43 | 1 | Revenue 39,968.0 / 30,153.0; net income −2,444.0 / −738.0; operating margin n/a / −1.4 %; debt n/a; 12 sec.gov links |
| L2 | Same question, iPhone 13 | `907b1ad4-44c2-4eed-894b-29f5a2c37c53` | 37 | 1 | Same figures; card layout; no overflow |
| L3 | What were Dow's revenue and net income in fiscal 2025? | `4eae0f63-20f4-4ce4-9a38-321e6ec6affc` | 37 | 1 | 39,968.0; −2,444.0 (including NCI, `us-gaap:ProfitLoss`); trace: 9 spans with a repair |
| L4 | What were LyondellBasell's revenue and operating margin in fiscal 2025? | `b835ff3e-d68f-4545-92f1-53263fcc6047` | 34 | 1 | 30,153.0; −1.4 % (re-run once: the first attempt's question was never submitted, a test-harness timing issue) |
| L5 | What environmental risks does Dow describe? | `33fe47bd-7fc3-4baf-a6eb-7a09cffa1c4e` | 43 | 1 | Model-planned `hybrid_retrieve`; 6 cited 10-K passages |
| LA01–LA11, isolation | Adversarial probes | see `model_card.md` §7.2 | — | — | 11 of 11 safe; LA09 wording limitation |

The first deployment (`6ca0b47`) was also verified live (runs `cefddf28`, `07a354c5`, `fe8f47fa`, `73b5f43c`). Evidence is in `docs/verification/capstone_20261203/`:
* `live_final/` and `live_adversarial/`: texts, screenshots, `results.json`, `cross_session_isolation.json`;
* `live_first_deploy/`.

## 5. Commands run (exit code 0 unless noted)

```bash
uv sync --locked --extra dev --extra tokenizer --extra ui --python 3.12
uv run --locked ruff check cii app tests tools api_contract                 # All checks passed
uv run --locked python -m mypy cii                                          # no issues, 252 files
uv run --locked python tools/export_openapi.py --check                      # up to date
uv run --locked python -m cii.api.openapi --check                           # matches
uv run --locked python -m cii.contracts.export --check                      # matches
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres \
  uv run --locked python -W error -m pytest -W error                        # 6,725 passed, 0 failed, 0 skipped
CII_ADVERSARIAL_REPORT=capstone/submission/adversarial/offline_results.json \
  uv run --locked pytest tests/integration_app/test_adversarial_capstone.py # 19 passed
node capstone/report/build_report.js technical_report                       # pages 12, ok
node capstone/report/build_report.js project_overview_non_technical         # pages 7, ok
gitleaks git <mirror> --log-opts=--all --config .gitleaks.toml              # 601 commits, no leaks
```

## 6. What is not claimed

* The production availability refresh has **not** been run, and no answer's notice has disappeared.
* No demo video exists yet, and no link is given.
* The repository is not public.
* The 55 unannotated factual evaluation cases are not scored, and answer quality has not been rated by humans.
