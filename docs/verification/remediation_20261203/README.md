# CII remediation, answer UI rework and release — 2026-12-03

Additive record of the "CII — Final end-to-end remediation, UI rework and release" mandate. It does not replace any
earlier report (`../remediation_20261202/` and every earlier verification record are unchanged).

| Document | Content |
|---|---|
| this file | Summary, starting and final state, changed files, results, blockers |
| [01_ROOT_CAUSES_AND_FIXES.md](01_ROOT_CAUSES_AND_FIXES.md) | Availability aggregation, duplicate calculations, planner, layout: root cause, rule, tests |
| [02_METRIC_VALIDATION.md](02_METRIC_VALIDATION.md) | Dow / LyondellBasell FY2025 figures against the SEC truth table; the GAAP operating income boundary |
| [03_AVAILABILITY_REFRESH.md](03_AVAILABILITY_REFRESH.md) | Why every availability check is overdue; the code defect fixed; the production refresh that needs authorization |
| [04_COMMANDS_AND_CI.md](04_COMMANDS_AND_CI.md) | Commands, exit statuses, test totals, CI runs |
| [05_DEPLOYMENT_AND_LIVE.md](05_DEPLOYMENT_AND_LIVE.md) | Deploy, deployed revision, live tests with the production model, screenshots, logs |
| [screenshots/](screenshots/) | Before (live, production) and after (local harness, then live on each released revision) captures, desktop and phone, with page texts |
| [before_live_dow_lyb_text.txt](before_live_dow_lyb_text.txt) | The page text of the live answer before the change (run `6c659a08-…`) |

## Starting state (fetched, not assumed)

| Item | Value |
|---|---|
| `main` | `bff77b6d7763b5d98b44177f11effcc94be4c760` (merge of PR #60, docs only) |
| Deployed revision | `05524f6e906182ad17b21fae51483f217c9d2ddb`, deploy `dep-dc89f5om7kps73dhovmg` (live) — code identical to `bff77b6` |
| Render service | `srv-dc4p0q4ipgvc738euof0` (`cii-web`), branch `claude/zen-pascal-ay5u12`, auto-deploy off, free plan |
| Open PRs | #48 (docs closeout, not merged), #25 (draft, owner-gated, kept draft) |
| Branch protection | not available on this repository's plan (GitHub API 403); no required reviewer |
| Availability data | 109 issuers; last successful checks 2026-11-29 23:50 – 2026-11-30 00:22 UTC; every check overdue; job queue empty |

## Final state

| Item | Value |
|---|---|
| Remediation PR | [kallolbmahapatra-dot/us-chemical-industries-intelligence#61](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/61), head `ba3f867520d0ea6331b6b700b65719568e7e6e8b`, merged as `57477a894458d897776e675e5751fc35d9cc1cc1` (same tree as the tested head) |
| CI on #61 | run 47001402301 (PR head) and 47002200007 (`main` push): unit-tests, postgres-tests 16 and 17, security-scans, production-image — all success |
| Wording follow-up PR | [kallolbmahapatra-dot/us-chemical-industries-intelligence#62](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/62), head `d17e561f3af68317344d7e5d848b7db876c6e7b4`, merged as `d5d8f5c4bf0297f17399e1de6a907cf8cb4a2f2a` (same tree) |
| Phone label follow-up PR | [kallolbmahapatra-dot/us-chemical-industries-intelligence#63](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/63), head `c2069a8e93271642197f27d99ef689ac3d89e0cd`, merged as `a9a47c547b09e0b030788f38a109a08b70245a72` (same tree) |
| CI on #62 and #63 | runs 47004936091 and 47006425222 (PR heads), 47005635507 and 47007173598 (`main` pushes): all jobs success (`04_COMMANDS_AND_CI.md`) |
| Deployed revision | **`a9a47c547b09e0b030788f38a109a08b70245a72`**, Render deploy `dep-dc8brrec6qcc739hmga0`, live 2026-12-03 00:56:41 UTC (details and live evidence in `05_DEPLOYMENT_AND_LIVE.md`) |
| Live result | one availability notice per answer (stored runs: 1 `STALE_AVAILABILITY` warning, before: 2); each figure once; debt stated; figures equal the SEC truth table; desktop and phone layout verified on production with the production model |

## What changed (#61: 22 files; #62: 3 files; #63: 2 files)

Backend: `cii/agents/availability_notice.py` (new), `cii/agents/answer.py`, `cii/agents/nodes/executor.py`,
`cii/agents/planning.py`, `cii/app_services/jobs.py`, `cii/app_services/research.py`.
UI: `app/domain/answer_view.py` (new), `app/components/answer.py`, `app/domain/answer_audit.py`,
`app/theme/components.css`, `app/api/mock/research.py`.
Tests: `tests/unit/agents/test_availability_notice.py` (new), `tests/unit/agents/test_calculation_statements.py` (new),
`tests/e2e/test_answer_layout.py` (new), `tests/ui_answers.py` (new), `tests/unit/agents/test_research_agent.py`,
`tests/unit/agents/test_planning.py`, `tests/unit/finance/test_truth_table_real_sec.py`,
`tests/integration_app/test_refresh_chain.py`, `tests/e2e/test_research_workspace.py`, `tests/e2e/test_hostile_content.py`,
`tests/unit/test_ui_answer_audit.py`.

#62 (found by the live check of #61): `app/domain/answer_view.py`, `app/components/answer.py`,
`tests/e2e/test_answer_layout.py`. Notices end with one full stop after issuer names that carry their own ("DOW INC."),
and a calculation without a value says "Not computable. No value is shown; the reason is listed below." instead of
repeating its status as the reason.

#63 (found by the live check of #62 on a phone): `app/theme/components.css`, `tests/e2e/test_answer_layout.py`. In the
stacked input card of the calculation trace, the labels ("XBRL concept") no longer break mid-word beside a long concept
name.

Not changed: sealed architecture files, ADRs, public API contract (`docs/api/cii-api-v1.yaml`, `schemas/*.json` checks
pass unchanged), metric definitions, concept groups, migrations, evaluation datasets, infrastructure configuration.

## Production safety

No migration, schema or data change; no Qdrant, Storage, retention or provider change; no paid resource; no secret in
any file. Production was read through the Render API (service, deploys, logs), Supabase read-only SQL, and the public UI.
The only production actions were the authorized release steps for #61, #62 and #63 (merge, fast-forward of the deploy
branch, a Render deploy of each merge commit) and visitor-equivalent questions on the public UI (the live tests in
`05_DEPLOYMENT_AND_LIVE.md`, each a stored run of the production model).

## Blockers and open owner decisions

* **Production availability refresh — needs explicit authorization.** Every issuer's check is overdue because nothing
  runs a refresh in production (no worker or scheduler; a worker is a paid resource). Running one writes availability
  runs to the production database. The invocation and the authorization it needs are in `03_AVAILABILITY_REFRESH.md`.
  Until then the (now single) overdue notice stays visible, as it should.
* **Live "failed refresh keeps the warning" test — not run live, for the same reason.** Producing a failed refresh
  means running one against production. Covered by `tests/integration_app/test_refresh_chain.py`.
* **Live "no overdue notice" acceptance test — blocked by the above.** No production issuer has a fresh check, so the
  absence of the notice can only be shown in tests (`tests/unit/agents/test_availability_notice.py`,
  `tests/e2e/test_answer_layout.py::test_no_notice_when_no_availability_check_is_overdue`).
* **Non-GAAP EBIT margin — future owner decision.** Not in the approved metric catalogue; Dow's operating margin stays
  "not available" (no `us-gaap:OperatingIncomeLoss`), and a non-GAAP Operating EBIT value is never substituted.
