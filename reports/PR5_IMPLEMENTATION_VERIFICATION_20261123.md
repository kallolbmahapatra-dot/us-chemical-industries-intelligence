# PR #5 Implementation Verification Report — 2026-11-23

**Subject:** Integration and Persistence Foundation, branch `feat/pr5-integration-persistence-foundation`
**Base:** `47e765825ac221908fbcca6b86c3d37f1fa25f18` (PR #4 head, `feat/d39-qdrant-cloud-retrieval-decision`)
**Verified head:** `aece5475f78aa8e8416489f38535e29def0370fa` (round 2). This report is added in the
next commit, which changes no code; its own CI result is recorded on the pull request.
**Previous verification:** round 1 at `d226b99` (report commit `28a60c1`).
**Design, traceability and conflicts:** `docs/implementation/pr5-integration-persistence-foundation.md`,
`docs/implementation/qdrant-schema-reconciliation-proposal.md`,
`docs/implementation/pr5-live-verification-procedure.md`.

Every result below comes from a command actually executed, either in a Linux container for this
report or by GitHub Actions on the pull request. Nothing is reported as passed that was not run.
No live IIT, Qdrant, Supabase or SEC endpoint was contacted.

## 1. Environment

| Item | Value |
|---|---|
| Python | 3.12.3 locally; 3.12.16 on GitHub Actions; 3.13.18 local compatibility run |
| OS | Linux x86_64 (container: glibc 2.39; Actions: `ubuntu-latest`) |
| uv | 0.11.32 |
| pytest / ruff | 9.2.0 / 0.17.6 (from the lock) |
| libpq bundled with psycopg-binary | 18.0.6 (`180006`) |
| Lock | `uv.lock`, 29 packages, every artifact hashed; unchanged in round 2 |

## 2. Branch governance

| Check | Result |
|---|---|
| State before round 2 | PR #5 open and draft; remote head `28a60c1` equal to the local head; no commits, comments or reviews by anyone else since; working tree clean |
| PR #4 / `main` | Unchanged: `47e7658…` / `b199ec4…` |
| Ancestry | `git merge-base HEAD origin/feat/d39-qdrant-cloud-retrieval-decision` = `47e7658…`; 13 commits ahead of PR #4 at the verified head; every push a fast-forward |
| Round-2 commits | `ebd26f8`, `036eee6`, `58ae16a`, `76955d7`, `aece547` |

## 3. Test execution

Local command: `.venv/bin/python -m pytest -q -W error -p no:cacheprovider` (warnings are errors).
CI command: `uv run --locked python -m pytest`.

| Area | Tests | Result |
|---|---:|---|
| `tests/test_config.py` (PR #4, unchanged) | 6 | passed |
| `tests/test_preflight.py` (PR #4, unchanged) | 12 | passed |
| `tests/unit/contracts/` | 47 | passed |
| `tests/unit/platform/` | 240 | passed |
| `tests/unit/test_settings_pr5.py` | 10 | passed |
| `tests/unit/test_live_checks.py` | 8 | passed |
| `tests/contract/` | 23 | passed |
| `tests/security/` | 9 | passed |
| **Total, Python 3.12.3 (local)** | **355** | **355 passed, 0 warnings** |
| Total, Python 3.12.16 (GitHub Actions run 20) | 355 | 355 passed |
| Total, Python 3.13.18 (local, hash-locked install) | 355 | 355 passed |
| Total under a runner-like trust store (`SSL_CERT_FILE` = certifi bundle) | 355 | 355 passed |

Per-commit check: each round-2 commit was checked out in a clean worktree; all pass tests and Ruff
(`ebd26f8`: 347; later commits: 355).

Mutation checks (round 2): removing `load_verify_locations` from `context_with_private_ca` makes
both CA-bundle tests fail. Round 1's mutation checks (deadline hooks; URL validation) still apply.

## 4. GitHub Actions

| Run | Head | Result | Notes |
|---|---|---|---|
| [#19](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45240381547) (`45240381547`) | `76955d7` | **failure**: 2 failed, 353 passed | First run ever on PR #5, enabled by the trigger change. Two tests assumed loading certifi's bundle increases the CA count; on the runner the system store already holds those certificates (120 → 120). Test defect, not a code defect; reproduced locally with `SSL_CERT_FILE` set to certifi |
| [#20](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45240753440) (`45240753440`) | `aece547` | **success** | Merge commit `9732994` (`aece547` into `47e7658`); CPython 3.12.16; `uv lock --check` current; `uv sync --locked --extra dev`; 355 passed; `ruff check cii tests`: all checks passed |

Non-blocking runner warning: GitHub reports that `actions/checkout@v4` and `actions/setup-python@v5`
target the deprecated Node.js 20 runtime and are being run on Node.js 24.

Workflow validation before pushing: PyYAML parse; `actionlint` 1.7.7 (exit 0); the workflow
references no secrets and runs no live check, preflight or database command.

## 5. Lint, dependency and packaging checks

| Check | Command | Result |
|---|---|---|
| Ruff | `ruff check cii tests` | All checks passed (locally and in CI) |
| Lock current | `uv lock --check` | Resolved 29 packages, unchanged |
| Build | `uv build` | sdist and wheel built; wheel contains 26 `cii/` modules including `cii/live_checks.py` |
| Reproducible install | fresh venv: `pip install --require-hashes -r <uv export>`, then the wheel with `--no-deps` | Installed; `pip check` clean; isolated import of all new modules succeeded; installed `python -m cii.live_checks iit-chat` refuses to run without `--allow-iit-quota` (exit 2) |
| Vulnerabilities | `pip-audit==2.10.1 --require-hashes` over the locked runtime + dev set | No known vulnerabilities found |

## 6. Security and secret-handling report

| Check | Result |
|---|---|
| `detect-secrets==1.5.0` over all 74 files changed against the base | 6 files with hits, all reviewed false positives: labelled canary placeholders (`*-DO-NOT-LEAK-*`, `upstream-detail-must-not-leak`), documentation naming variables (`IIT_LLM_API_KEY`), the documented placeholder `deliberately-invalid`, and one intentionally malformed test URL built from a canary |
| High-risk pattern scan (OpenAI/AWS keys, PEM blocks, JWTs) | No hits |
| `.env`, key or certificate files | None in the diff or working tree |
| `cii/live_checks.py` output | Statuses, versions, booleans, counts and error codes only; tests assert no secret appears; the chat completion requires explicit quota consent |
| TLS, timeouts, error redaction, network guard | Unchanged from round 1 and re-verified by the suite |

## 7. Sealed-artifact verification

| Check | Result |
|---|---|
| Files changed under `architecture-design/`, `docs/evaluation/`, `docs/decisions/`, `docs/infrastructure/`, `config/`, `prompts/`, `README.md`, `SHA256SUMS.json` | None; `git diff --quiet 47e7658 aece547 -- …` succeeds |
| `architecture-design/v0.9.3/MANIFEST.sha256.json` | 99 entries, 0 mismatches |
| 80-case dataset | Unchanged; SHA-256 `5f7adea6…f65f0` equals its seal |
| 20-case supplemental set | Unchanged (`bc47a19c…d2b47`) |
| `SHA256SUMS.json` | 15/16; the `README.md` mismatch is pre-existing on the PR #4 head (AMB-13) |
| Qdrant spec v1.0.1 | Unchanged; the schema validator is unchanged in round 2 |

## 8. Operations not performed

No database migration, DDL, write query or live database connection; no Qdrant request, collection,
index or point change; no embeddings; no SEC fetch or ingestion; no IIT request; no deployment; no
change to PR #4, `main`, CardWise or unrelated projects; no secrets requested; no merge.

## 9. Changed-file inventory

Base → `aece547`: 74 files, +6848 / −105. Round 2 (`28a60c1` → `aece547`): 13 files, +764 / −41.

| Round 2 | Files |
|---|---|
| Added | `cii/live_checks.py`; `tests/unit/test_live_checks.py`; `docs/implementation/qdrant-schema-reconciliation-proposal.md`; `docs/implementation/pr5-live-verification-procedure.md` |
| Modified | `.github/workflows/python-ci.yml`; `cii/platform/models/iit_chat.py`; `cii/platform/db.py`; `docs/implementation/pr5-integration-persistence-foundation.md`; `tests/conftest.py`; `tests/unit/platform/test_iit_chat.py`; `tests/unit/platform/test_db.py`; `tests/unit/platform/test_tls.py`; `tests/unit/platform/test_httpx_guards.py` |

This report itself (`reports/PR5_IMPLEMENTATION_VERIFICATION_20261123.md`) is updated in the
following commit.
