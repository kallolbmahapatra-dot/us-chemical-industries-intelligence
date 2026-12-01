# 01. Post-merge CI verification

**Result: VERIFIED SUCCESS.** The post-merge run on the final `main` commit completed, and all five jobs succeeded.
No corrective PR was needed.

## Run

| Field | Value (VERIFIED: `gh api repos/{o}/{r}/actions/runs/46738957997`) |
|---|---|
| Run | [46738957997](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46738957997) |
| Workflow | `Python CI`, `.github/workflows/python-ci.yml` |
| Event / branch | `push` / `main` |
| Head SHA | `3b8d7f4c88c4945e6e9d38a3882e333ab157aff1` (= `main` HEAD) |
| Attempt | 1 |
| Status / conclusion | `completed` / `success` |
| Window | 2026-12-01 20:33:01Z → 20:37:46Z |

## Jobs (VERIFIED: `…/runs/46738957997/jobs` and each job's log, `…/actions/jobs/{id}/logs`)

| Job | Conclusion | Evidence from the log |
|---|---|---|
| `unit-tests` | success | `5822 passed, 197 skipped`. The 197 skips are the PostgreSQL tests, which run in the next two jobs. Ruff: `All checks passed!`. Mypy strict: `Success: no issues found in 244 source files`. Generated contracts are current. |
| `postgres-tests (PostgreSQL 16)` | success | `6019 passed in 247.98s`, **0 skipped**; server `PostgreSQL 16.16`, image `postgres:16-alpine@sha256:f2f98726…afb6d` |
| `postgres-tests (PostgreSQL 17)` | success | `6019 passed in 172.93s`, **0 skipped**; server **`PostgreSQL 17.12`** (= production's minor), image `postgres:17-alpine@sha256:f9cf3e1f…d07d73` |
| `production-image` | success | image built with `VCS_REF` = the commit; runs as UID 10001; the unsafe-config guard exits 78; web role healthy (`{"healthy": true}`) and `validate public` reports no failures except the expected TLS check; clean `SIGTERM` stop |
| `security-scans` | success | pip-audit: `No known vulnerabilities found`; gitleaks: `no leaks found` (full history, and working tree) |

## Trigger, matrix and concurrency (VERIFIED: workflow file at `3b8d7f4`, plus run history)

- **Runs on pushes to `main`:** `on.push.branches` includes `main`, and `workflow_dispatch` is present. Proof by
  history: every merge after #44 has its own `push` run (`gh api …/actions/runs?branch=main`):

  | Merge | Commit | Push run | Conclusion |
  |---|---|---|---|
  | #43 | `e59d978` | none: merged 20:31:26Z, *before* #44 added the `push: main` trigger | – |
  | #44 | `26178ed` | 46738744572 | success |
  | #45 | `adfe8aa` | 46738814195 | success |
  | #46 | `0f98aa8` | 46738886556 | success |
  | #47 | `3b8d7f4` | 46738957997 | success |

- **PostgreSQL 16 and 17 both present:** `strategy.matrix.postgres: ["16", "17"]`, `fail-fast: false`. Both jobs ran.
- **Every commit on `main` keeps its validation:** the concurrency group for `main` is the commit SHA, and
  `cancel-in-progress` is false on `main`. Four merges landed within 69 seconds (20:31:48Z–20:32:57Z); their runs were
  created between 20:31:52Z and 20:33:01Z. All four runs completed, and none was cancelled or dropped. A single shared
  group would have dropped pending runs.

## Not verified here

- That `e59d978` (merge of #43) passes on its own. It has no push run. Its content is contained in `3b8d7f4`, which
  passed.
- Branch protection: `main` has no required checks (F-12 of the final report, unchanged).
