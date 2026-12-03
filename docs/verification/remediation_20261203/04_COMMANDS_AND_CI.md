# 04 — Commands, exit statuses, test totals, CI

All local commands ran in the locked environment (`uv 0.11.32`, Python 3.12; `uv sync --locked --extra dev
--extra tokenizer --extra ui`), the same one CI uses. The PostgreSQL runs used a disposable local PostgreSQL 16
(`CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres`); nothing touched the production database.

## Test totals

| Revision | `pytest -W error` (no database) | with PostgreSQL 16 |
|---|---|---|
| `bff77b6` (starting `main`, baseline) | 6412 passed, 203 skipped, exit 0 | — |
| `ba3f867` (PR #61 head) | 6463 passed, 203 skipped, exit 0 | 6666 passed, exit 0 |
| `d17e561` (PR #62 head, wording follow-up) | 6464 passed, 203 skipped, exit 0 | 6667 passed, exit 0 |
| `c2069a8` (PR #63 head, phone label follow-up) | 6464 passed, 203 skipped, exit 0 | 6667 passed, exit 0 (clean `git worktree` of `c2069a8`, so no uncommitted file was in the tested tree) |

The 203 tests skipped without a database are the PostgreSQL integration tests (`CII_TEST_DATABASE_URL is not set`).
All of them run in the PostgreSQL column and in CI's `postgres-tests` jobs. #61 added 51 tests; #62 added 1; #63 extended an existing test (CSS rule and table class).

## Static checks and contracts

`c2069a8` changed only CSS and a test: `ruff check` was run locally (exit 0); mypy and the contract checks ran in its
CI `unit-tests` job, which runs them as separate steps.

| Command | `ba3f867` | `d17e561` |
|---|---|---|
| `uv lock --check` | 0 | 0 |
| `uv run --locked ruff check cii app tests tools api_contract` | 0 (after fixing 3 `FURB167` `re.S` → `re.DOTALL` findings in the new test, which the first run reported with exit 1) | 0 |
| `uv run --locked python -m mypy cii` (strict) | 0 (after renaming a redefined local in `availability_notice.py`, which the first run reported with exit 1) | 0, "no issues found in 249 source files" |
| `uv run --locked python tools/export_openapi.py --check` | 0 | 0 |
| `uv run --locked python -m cii.api.openapi --check` | 0 | 0 |
| `uv run --locked python -m cii.contracts.export --check` | 0 | — (no contract file touched) |

The public API contract (`docs/api/cii-api-v1.yaml`) and the exported JSON schemas are unchanged: both OpenAPI checks
and the contracts export check compare the generated files byte for byte.

## CI (GitHub Actions, "Python CI")

| Run | Event | SHA | unit-tests | postgres-tests 16 | postgres-tests 17 | security-scans | production-image | Conclusion |
|---|---|---|---|---|---|---|---|---|
| [47001402301](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/47001402301) | pull_request (#61) | `ba3f867` | 6463 passed, 203 skipped | 6666 passed | 6666 passed | success | success | success |
| [47002200007](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/47002200007) | push to `main` | `57477a8` | 6463 passed, 203 skipped | 6666 passed | 6666 passed | success | success | success |
| [47004936091](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/47004936091) | pull_request (#62) | `d17e561` | 6464 passed, 203 skipped | 6667 passed | 6667 passed | success | success | success |
| [47005635507](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/47005635507) | push to `main` | `d5d8f5c` | 6464 passed, 203 skipped | 6667 passed | 6667 passed | success | success | success |
| [47006425222](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/47006425222) | pull_request (#63) | `c2069a8` | 6464 passed, 203 skipped | 6667 passed | 6667 passed | success | success | success |
| [47007173598](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/47007173598) | push to `main` | `a9a47c5` | 6464 passed, 203 skipped | 6667 passed | 6667 passed | success | success | success |

The totals are copied from each job's log (`gh api repos/{owner}/{repo}/actions/jobs/{id}/logs`).

## Tested SHA = merged SHA = deployed SHA

* #61: `main` did not move between the CI run and the merge (`ba3f867`'s parent is `bff77b6`). The merge commit
  `57477a8` has the same tree as the tested head `ba3f867` (`d643a3b9…` for both), and the push run on `57477a8`
  passed again. `57477a8` was deployed and verified live (L1–L4).
* #62: `main` was `57477a8`, the parent of the tested head `d17e561`. The merge commit `d5d8f5c` has the same tree as
  `d17e561` (`c0ebe53b…`), and its push run passed. `d5d8f5c` was deployed and verified live (L5).
* #63: `main` was `d5d8f5c`, the parent of the tested head `c2069a8`. The merge commit `a9a47c5` has the same tree as
  `c2069a8` (`c4c93c1e…`), and its push run passed. **`a9a47c5` is the deployed revision** (L1b, L5b).
* Each PR was merged through the REST merge endpoint with `sha=<tested head>`, so a head that moved after CI would
  have been refused.

## Commands used for production evidence (read-only)

```bash
# Render: service, deploys, logs (proxy-authenticated)
curl -s https://api.render.com/v1/services/srv-dc4p0q4ipgvc738euof0
curl -s "https://api.render.com/v1/services/srv-dc4p0q4ipgvc738euof0/deploys?limit=3"
curl -s -G https://api.render.com/v1/logs --data-urlencode ownerId=<owner> --data-urlencode resource=srv-dc4p0q4ipgvc738euof0 \
  --data-urlencode startTime=<t0> --data-urlencode endTime=<t1> --data-urlencode limit=100 --data-urlencode direction=forward
# Supabase: read-only SQL endpoint only
curl -s -X POST https://api.supabase.com/v1/projects/<project>/database/query/read-only -d '{"query": "select ..."}'
# Health
curl -s https://cii-web.onrender.com/_stcore/health
```

The live UI questions were asked with Playwright (Chromium, a 1366 px desktop viewport and an iPhone 13 viewport)
through the public page, as a visitor. Each answer is a real run of the production model; the run ids are in
`05_DEPLOYMENT_AND_LIVE.md`.
