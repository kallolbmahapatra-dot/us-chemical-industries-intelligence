# PR #5 Implementation Verification Report — 2026-11-23

**Subject:** Integration and Persistence Foundation, branch `feat/pr5-integration-persistence-foundation`
**Base:** `47e765825ac221908fbcca6b86c3d37f1fa25f18` (PR #4 head, `feat/d39-qdrant-cloud-retrieval-decision`)
**Verified implementation commit:** `d226b99` (this report is added in the next commit and changes no code)
**Design and traceability:** `docs/implementation/pr5-integration-persistence-foundation.md`

Every result below was produced by a command actually executed in a Linux container for this
report. Nothing is reported as passed that was not run. No live IIT, Qdrant, Supabase or SEC
endpoint was contacted.

## 1. Environment

| Item | Value |
|---|---|
| Python | 3.12.3 (primary); 3.13.18 (compatibility run) |
| OS | Linux x86_64, glibc 2.39 |
| uv | 0.11.32 |
| pytest / ruff | 9.2.0 / 0.17.6 (from the lock) |
| libpq bundled with psycopg-binary | 18.0.6 (`180006`) |
| Lock | `uv.lock`, 29 packages, every artifact with a SHA-256 hash |

## 2. Branch governance checks

| Check | Result |
|---|---|
| PR #5 branch equalled PR #4 head before work began | Yes: both `47e7658…` (verified with `git ls-remote` and `git fetch`) |
| Commits only on the PR #5 branch | Yes: 7 commits `d6f72bd` … `d226b99`, fast-forward push |
| PR #4 branch after push | Unchanged at `47e7658…` |
| `main` | Not modified |

## 3. Test execution

Command: `.venv/bin/python -m pytest -q -W error -p no:cacheprovider` (warnings treated as errors).

| Area | Tests | Result |
|---|---:|---|
| `tests/test_config.py` (PR #4, unchanged) | 6 | passed |
| `tests/test_preflight.py` (PR #4, unchanged) | 12 | passed |
| `tests/unit/contracts/` | 47 | passed |
| `tests/unit/platform/` | 235 | passed |
| `tests/unit/test_settings_pr5.py` | 10 | passed |
| `tests/contract/` (port conformance) | 23 | passed |
| `tests/security/` | 9 | passed |
| **Total, Python 3.12.3** | **342** | **342 passed, 0 failed, 0 warnings** |
| Total, Python 3.13.18 (hash-locked install) | 342 | 342 passed |

Additional checks:

* Each test file was also run in isolation; all passed (no order dependence).
* Each of the seven commits was checked out in a clean worktree and tested: the five commits
  before the tests were added pass the 18 pre-existing tests, and the later commits pass the full
  suite. Ruff passes at every commit.
* Mutation checks: disabling the total-deadline hooks makes 3 deadline tests fail; running the new
  URL-validation tests against the pre-review `db.py` makes 13 cases fail. Both were restored.

Provider failure scenarios exercised (all through `httpx.MockTransport`, patched drivers or stubs):
HTTP 401, 403, 404, 400 context overflow, 400, 302 (not followed), 429, 500, 503; connect and
read timeouts; total-deadline expiry on slowly trickling bodies; connection refused; TLS
certificate failure; non-JSON, undecodable (`Content-Encoding` mismatch) and deeply nested
bodies; schema-invalid completion shapes; unreadable CA bundle; Qdrant missing collection,
non-`ok` status, missing version, old server version, schema violations (per required index and
text-index parameter); PostgreSQL authentication failure, statement timeout, connect timeout,
TLS failure, transient SSL drops, missing database, too many connections, admin shutdown, pool
timeout, programming errors, unexpected result rows, missing TLS, unapplied statement timeout.

## 4. Lint, dependency and packaging checks

| Check | Command | Result |
|---|---|---|
| Ruff | `ruff check cii tests` | All checks passed |
| Lock is current | `uv lock --check` | Resolved 29 packages, lock unchanged |
| Build | `uv build` | sdist and wheel built; wheel contains all `cii/contracts` and `cii/platform` modules and the exact pins |
| Reproducible install | fresh venv, `pip install --require-hashes -r <uv export>` then wheel with `--no-deps` | Installed; `pip check`: no broken requirements; isolated import of all new modules succeeded; `cii-preflight` entry point present |
| Vulnerabilities | `pip-audit==2.10.1 --require-hashes` over the locked runtime + dev set | **Initially 1 finding:** pytest 8.4.2, PYSEC-2026-1845 (fixed in 9.0.3). pytest was raised to 9.2.0 and relocked; re-run: **No known vulnerabilities found** |

## 5. Security and secret-handling report

| Check | Result |
|---|---|
| Secret scan (`detect-secrets==1.5.0`) over all 69 files changed against the base | 5 hits, all reviewed as false positives: 3 deliberately labelled canary placeholders (`*-DO-NOT-LEAK-*`, `upstream-detail-must-not-leak`) used to prove non-leakage; 1 documentation line naming environment variables; 1 intentionally malformed test URL built from the canary placeholder |
| High-risk pattern scan (OpenAI/AWS keys, PEM blocks, JWTs, credentialed URLs) | No hits outside labelled test placeholders |
| `.env`, key or certificate files in the diff or working tree | None (also enforced by `test_repository_contains_no_env_files_keys_or_certificates`) |
| `.env.example` | Names and placeholders only; credential variables empty (enforced by test) |
| Secrets in `repr`, errors and logs | Asserted for every adapter and config; DEBUG log capture includes SDK and httpx loggers |
| Chained library exceptions | None: every translated error asserts `__cause__ is None` and `__context__ is None` |
| TLS | Verification always on (`CERT_REQUIRED`, hostname check, TLS ≥ 1.2); IIT private CA in its own context only; PostgreSQL always `sslmode=verify-full`; no setting can disable verification (tested) |
| Network during tests | Sockets, DNS (`getaddrinfo`, `gethostbyname[_ex]`) and psycopg sync/async connects blocked for every test; guard proven by `tests/security/test_no_network.py` |

An independent read-only review of the diff (separate context, no network) produced seven findings
(one high). All were reproduced and fixed with regression tests in `942ee97`; details are in §7 of
the implementation document.

## 6. Sealed-artifact verification

| Check | Result |
|---|---|
| Files changed under `architecture-design/`, `docs/evaluation/`, `docs/decisions/`, `docs/infrastructure/`, `config/`, `prompts/`, `README.md`, `REPOSITORY_STRUCTURE.md`, `SHA256SUMS.json` | None (`git diff --name-only 47e7658 d226b99`) |
| `architecture-design/v0.9.3/MANIFEST.sha256.json` | 99 entries, 0 mismatches |
| Original 80-case dataset `docs/evaluation/evaluation_dataset.json` | Unchanged; SHA-256 `5f7adea6…f65f0` equals its `SHA256SUMS.json` seal |
| Supplemental 20-case set `docs/evaluation/forward_looking_extension.v1.0.0.json` | Unchanged against the base (SHA-256 `bc47a19c…d2b47`) |
| `SHA256SUMS.json` | 15/16 match. The `README.md` mismatch is **pre-existing** on the PR #4 head (README changed in `94954c3`/`bde8571`); PR #5 touches neither file (AMB-13) |

## 7. Operations not performed

No database migration, DDL or live database connection; no Qdrant collection, index or point was
created, modified or deleted, and no Qdrant request was sent; no embeddings were generated; no
SEC document was fetched or ingested; no IIT request was sent; nothing was deployed; no CardWise or
unrelated project was touched; no secret was requested from the owner.

## 8. Changed-file inventory (base → `d226b99`)

69 files, +6001 / −105 lines.

| Status | Files |
|---|---|
| Modified (6) | `.env.example`, `.github/workflows/python-ci.yml`, `.gitignore`, `cii/config.py`, `cii/preflight.py`, `pyproject.toml` |
| Added — contracts (7) | `cii/contracts/{__init__,base,enums,errors,ids,model_gateway,storage}.py` |
| Added — platform (15) | `cii/platform/{__init__,db,httpx_guards,tls}.py`; `cii/platform/models/{__init__,gateway,iit_chat,sanitize}.py`; `cii/platform/objectstore/{__init__,base,keys}.py`; `cii/platform/vectorstore/{__init__,base,qdrant,qdrant_schema}.py` |
| Added — tests (39) | `tests/{__init__,conftest,helpers}.py`; `tests/contract/` (5); `tests/fakes/` (7); `tests/fixtures/qdrant/` (4); `tests/security/` (3); `tests/unit/` (17) |
| Added — other (2) | `uv.lock`, `docs/implementation/pr5-integration-persistence-foundation.md` |

6 + 7 + 15 + 39 + 2 = 69. `.github/workflows/python-ci.yml` now verifies the lock and installs
from it. This report adds one further file, `reports/PR5_IMPLEMENTATION_VERIFICATION_20261123.md`.
