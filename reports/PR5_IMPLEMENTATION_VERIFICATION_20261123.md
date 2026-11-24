# PR #5 Implementation Verification Report — 2026-11-23

**Subject:** Integration and Persistence Foundation, branch `feat/pr5-integration-persistence-foundation`
**Base:** `47e765825ac221908fbcca6b86c3d37f1fa25f18` (PR #4 head, `feat/d39-qdrant-cloud-retrieval-decision`)
**Verified head:** `aece5475f78aa8e8416489f38535e29def0370fa` (round 2). This report is added in the
next commit, which changes no code; its own CI result is recorded on the pull request.
**Previous verification:** round 1 at `d226b99` (report commit `28a60c1`).
**Round 3** (independent-review findings F-01 … F-14) is §10 and **supersedes** statements in §§3–6
that it corrects (listed in §10.2).
**Round 4** (2026-11-24, independent re-review R4-01 … R4-06) is §11 and **supersedes** statements in
§10 that it corrects (listed in §11.2). Code verified in round 4: `95482780e99e150966889319fd4354aa2ee0e1ec`. Round 3's results come from the working tree at review time;
the commit that adds them changes the CI result recorded on the pull request.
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

---

## 10. Round 3: independent review findings F-01 … F-14

Same rule as above: every result comes from a command that was run. Nothing live was contacted.
The review report's own numbering for F-04 … F-14 was not available in the repository; those items
are reported by topic. Design details are in `docs/implementation/pr5-integration-persistence-foundation.md`
§4.3, §4.5 and §7.1.

### 10.1 Branch governance

| Check | Result |
|---|---|
| Head before editing | `84b9cc79d575370920902d2d01653b15a4332e4c`; the remote branch, a fresh `git fetch` and the PR head (via the GitHub API) were the same commit |
| PR state | #5 open, **draft**, base `feat/d39-qdrant-cloud-retrieval-decision` (`47e7658…`), mergeable state clean |
| Concurrent work | None found at the start: the remote head, the PR head and the reviewed head were the same commit. Re-checked immediately before pushing (§10.12) |
| Push target | Only `feat/pr5-integration-persistence-foundation`; no merge, no PR state change |

### 10.2 Statements in earlier rounds that this round corrects

| Earlier statement | Where | Correction |
|---|---|---|
| "Total deadline hooks on both HTTP adapters", "a slowly trickling response cannot run unbounded" | PR description, round-1 table, `httpx_guards`, `iit_chat` docstrings, procedure §1 | A deadline is *checked* after the headers and between body chunks. Header trickling is not bounded; measured below. Not a strict total deadline |
| "SQLSTATE-first classification" of database errors | Procedure §2 | True only after the connection exists. Connect-time failures carry `sqlstate=None`; a missing database was classified retryable |
| "Error classification … U" for the database | Procedure §2 | Unit tests used psycopg classes with an SQLSTATE, a shape the driver never produces while connecting. Now **R** (recorded) |
| `require_ready` "satisfies the approved collection contract" | `qdrant.py` | It checks Qdrant spec v1.0.1 only, which conflicts with the architecture (AMB-08) |
| CI "runs the locked Python 3.12 tests" next to a report whose local command used `-W error` | §3 | CI did not use `-W error`; it now does |
| `pip-audit` and secret scanning as verification results | §§5–6 | Run by hand only; now CI gates (`security-scans`) |
| Wheel "contains 26 `cii/` modules" | §5 | 27 files under `cii/` now (adds `cii/contracts/export.py`) |

### 10.3 Test execution

Command: `.venv/bin/python -W error -m pytest -q -W error -p no:cacheprovider` (warnings are errors).
CI command is now `uv run --locked python -W error -m pytest -W error`.

| Area | Tests | Result |
|---|---:|---|
| `tests/test_config.py`, `tests/test_preflight.py` (PR #4, unchanged) | 6 + 12 | passed |
| `tests/unit/contracts/` | 52 (was 47) | passed |
| `tests/unit/platform/` | 414 (was 240) | passed |
| `tests/unit/test_settings_pr5.py`, `tests/unit/test_live_checks.py` | 10 + 8 | passed |
| `tests/contract/` | 23 | passed |
| `tests/security/` | 9 | passed |
| **Total, Python 3.12.3 (local, locked environment)** | **534** (was 355) | **534 passed, 0 warnings** |
| Total, Python 3.13.18 (separate locked environment) | 534 | 534 passed |

`ruff check cii tests`: all checks passed. `uv lock --check`: resolved 29 packages, unchanged
(`pyproject.toml` and `uv.lock` untouched in round 3).

Per-commit check: each round-3 commit was checked out in a clean worktree (import path confirmed to
resolve inside it) and ran `ruff check` and the full suite with `-W error`; all pass:
`0d51615` (F-01) 409, `9d36616` (F-02) 448, `ae92cbf` (CI) 448, `cf14fd9` (HTTP hardening) 529,
`455cf16` (CT-01) 534, `74e50d9` (documents) 534. The commit that adds this paragraph changes only
this report.

### 10.4 Mutation checks (each new test class fails against the pre-fix or neutralised code)

| Change under test | Mutation | Result |
|---|---|---|
| F-01 `sanitize.py` | Restore the pre-fix file | 45 failed, 18 passed (the ASCII differential and the pre-existing cases pass on both, as they should) |
| F-02 `db.py` | Restore the pre-fix file | 13 of the new tests fail, including `nonexistent_database`, `role_missing`, a database named like a marker and the combined-message case; the fix passes all 108 DB tests |
| Response limits | Disable the encoding check, the declared-length check and the streaming count | 10 failed |
| Proxy isolation | `trust_env=True` on both clients | 1 failed (`test_neither_adapter_takes_a_proxy_from_the_environment`); its premise test (a default client does use the proxy) passes |
| CT-01 | Change `"maximum": 4096` to `8192` in `schemas/contracts.json` | 2 failed with the regeneration instructions |

One test-harness trap found along the way: `httpx.Response(content=bytes)` decodes the body when it
is *constructed*, inside the fake transport and before any response hook runs. The first versions of
the compression tests therefore passed for the wrong reason. They now use streamed responses and
assert that no decoder was called.

### 10.5 F-02: what the real driver raises (recorded, `tests/fixtures/postgres/`)

Recorded by `tests/tools/record_libpq_connect_errors.py` from the real libpq 18.0.6 / psycopg
3.3.9 / SQLAlchemy 2.0.58 stack against a loopback wire-protocol stand-in (no PostgreSQL server, no
provider). `--check` reproduces the fixture byte for byte. The wrapper is
`sqlalchemy.exc.OperationalError` in every case.

| Case | Driver class | `sqlstate` | CII failure | Retryable |
|---|---|---|---|---|
| Nonexistent database | `OperationalError` | `None` | `database_missing` | no |
| Nonexistent database named `certificate` | `OperationalError` | `None` | `database_missing` | no |
| Bad credentials | `OperationalError` | `None` | `authentication` | no |
| Bad credentials, role named `ssl error` | `OperationalError` | `None` | `authentication` | no |
| Role does not exist | `OperationalError` | `None` | `authentication` | no |
| Connection refused | `OperationalError` | `None` | `unavailable` | yes |
| Connection timeout (silent server) | `ConnectionTimeout` | `None` | `connect_timeout` | yes |
| Transient drop before startup | `OperationalError` | `None` | `unavailable` | yes |
| Transient drop during startup | `OperationalError` | `None` | `unavailable` | yes |
| Server starting up (57P03 text) | `OperationalError` | `None` | `unavailable` | yes |
| Too many connections (53300 text) | `OperationalError` | `None` | `unavailable` | yes |
| Permanent: pooler refuses `options` | `OperationalError` | `None` | `configuration` | no |
| Permanent: unusable root certificate | `OperationalError` | `None` | `tls` | no |
| Permanent: server without TLS | `OperationalError` | `None` | `tls` | no |

Limits, as recorded in the fixture README: server message texts come from the PostgreSQL source and
PgBouncer's documented behaviour, not from Supabase; TLS handshake failures were not exercised
(the stand-in speaks no TLS); libpq's per-address concatenated message was not observed (the
container resolves `localhost` to one address), so that case is constructed; messages are English.
Also observed: libpq refuses `sslmode=disable` with `sslrootcert=system` before connecting, and
`connect_timeout=1` waits 2.00 s (`--measure-timeouts`: 1 s → 2.00 s, 2 s → 2.00 s, 3 s → 3.00 s).

### 10.6 F-03 / F-05: measured timeout bounds

`tests/tools/measure_http_deadlines.py`, loopback only, the adapters' hooks on an httpx client, read
timeout = deadline budget = 1.0 s, two samples:

| Peer behaviour | Sample 1 | Sample 2 | Ended by |
|---|---:|---:|---|
| Accepts, never answers | 1.09 s | 1.08 s | read timeout |
| TCP accepted, TLS handshake never answered | 1.04 s | 1.04 s | connect timeout |
| Body trickle, 1 byte / 0.5 s | 1.05 s | 1.05 s | deadline check |
| Body trickle, 1 byte / 0.9 s | 1.84 s | 1.86 s | deadline check, one blocked read late |
| **Header trickle, 1 byte / 0.5 s** | **12.05 s** | **12.05 s** | **experiment cap (12 s), not the client** |
| **Header trickle, 1 byte / 0.9 s** | **12.65 s** | **12.66 s** | **experiment cap (12 s), not the client** |

A strict total deadline was **not** implemented: it needs a read timeout that shrinks to the remaining
budget (a custom httpcore network layer, an async client, or a watchdog), a transport architecture
decision recorded as AMB-19. The claims now say exactly this. Connect and TLS handshake each use the
connect timeout in httpcore (read from source); twice that in the worst case was not measured.

### 10.7 F-04 … F-14 by topic

| Topic | Result | Evidence |
|---|---|---|
| Response size and decompression | Identity encoding only; any other `Content-Encoding` refused before decoding; 2 MiB cap (declared length first, undeclared counted) | `test_httpx_guards.py`: at/over the limit, declared and undeclared, 64 MiB bomb in ~64 KiB refused with zero decoder calls, `br`/`deflate`/`zstd`/`GZIP`/`gzip, identity` refused, identity accepted |
| URL user information, query, fragment | Rejected for `Settings`, `IITChatConfig`, `QdrantConfig`; also invalid ports, whitespace, control characters, backslash | `test_config_validation.py`; no message echoes the value |
| Collection name | Conventions §6 allowlist (`cii_` + lower-case slug, ≤ 64) in `QdrantConfig`, `Settings` and `collection_info()` before any request | 26 rejected names (`..`, `%2e%2e`, separators, whitespace, Unicode digits, case) and 4 accepted |
| `trust_env` / proxy | `trust_env=False` on both clients (AMB-20); httpx reads proxy variables and, for a default `verify`, `SSL_CERT_FILE`/`DIR` (read from source; no netrc) | Premise test and adapter test with all six proxy variables set |
| `require_ready` wording | States spec v1.0.1 only, temporary, not the M6 gate | `test_schema_mismatch_raises_index_not_ready_with_the_failures` (asserts the message names spec v1.0.1, "temporary" and AMB-08, and not "approved") |
| CI gates | `security-scans` job: `pip-audit==2.10.1 --require-hashes` over the exported lock; `gitleaks` 8.30.1 (checksum-pinned) over history and tree; CI tests with `-W error` | §10.8; workflow parsed with PyYAML. **The workflow has not run on GitHub yet; its first run is the pull request's next CI result.** `actionlint` was not run this round |
| CT-01 | Implemented, not deferred | `schemas/contracts.json` (8 models, 5 enums), `python -m cii.contracts.export [--check]`, `test_schema_snapshot.py`; an installed wheel reproduces the snapshot |

### 10.8 Security scans

| Check | Command | Result |
|---|---|---|
| Vulnerabilities | `uv export --locked --extra dev --no-emit-project` then `pip-audit==2.10.1 --require-hashes --disable-pip -r …` | 28 locked packages, hashes enforced: **no known vulnerabilities found** |
| Secrets, history | `gitleaks` 8.30.1 (release checksum verified) `detect --source . --config .gitleaks.toml --redact`, run on the committed state `74e50d9` | 62 commits scanned: no leaks (the interim run at `84b9cc7` scanned 56 commits with the same result) |
| Secrets, working tree | same with `--no-git`, at `74e50d9` | no leaks |
| Without the allowlist | same, default rules only | 6 findings, all `generic-api-key` in the sealed `architecture-design/v0.9.{1,2,3}/MANIFEST.sha256.json` files (a file name containing "access" next to a SHA-256 digest); no other finding |
| Negative control | scratch directory with a random fake GitHub token, a random `access_key = …` line in an `architecture-design` file, and a manifest-named file | The token and the `access_key` line are **still reported**; only the manifest file is allowlisted: the allowlist is one rule on those paths |

### 10.9 Packaging

| Check | Result |
|---|---|
| `uv build` | sdist and wheel built; wheel has 27 files under `cii/`, no `tests/` or `schemas/` |
| Reproducible install | fresh venv, `pip install --require-hashes` over the exported runtime lock, then the wheel with `--no-deps`: installed; `pip check`: no broken requirements; all 26 modules import in isolated mode; `python -I -m cii.contracts.export --check --path <repo>/schemas/contracts.json` from the installed wheel matches |

### 10.10 Sealed artifacts and operations not performed

`git diff --quiet 47e7658 -- architecture-design docs/evaluation docs/decisions docs/infrastructure
config prompts README.md SHA256SUMS.json` succeeds (working tree included); the v0.9.3 manifest
matches 99/99. New files only: `.gitleaks.toml`, `schemas/`, the fixture and tools under `tests/`.

Not performed: any live IIT, Qdrant, Supabase or SEC request; any database connection other than
to a loopback stand-in; any migration, DDL or collection change; any merge, retarget or PR state
change; any change to PR #4 or `main`. Network access was used only for PyPI (dependency
installation and vulnerability data) and for downloading the pinned gitleaks release, whose
checksum was verified.

### 10.11 Final-state checks at `74e50d9`

`pip-audit` (CI invocation): no known vulnerabilities. `uv lock --check`: unchanged. The recorder's
`--check` reproduces the fixture; `python -m cii.contracts.export --check` matches the snapshot;
`pyproject.toml` and `uv.lock` are byte-identical to `84b9cc7`.

### 10.12 Push

Before pushing, `git fetch` showed the remote branch still at `84b9cc7` (nothing to merge). The push
is a fast-forward of `feat/pr5-integration-persistence-foundation` only; PR #5 stays a draft.

### 10.13 Owner decisions this round adds

* **AMB-19** — strict total deadline: accept the documented bound, or choose a mechanism.
* **AMB-20** — `trust_env=False` is a behaviour change: behind a mandatory proxy the live checks fail
  as `connection` until an explicit proxy setting exists.
* The PR description still says "per-operation timeouts plus a total deadline"; it should be edited
  to the wording of §10.6.

---

## 11. Round 4 (2026-11-24): independent re-review R4-01 … R4-06

Same rule: every result below comes from a command run in this round, in a Linux container, unless
it is labelled as a GitHub Actions result. No live IIT, Qdrant, Supabase or SEC endpoint was
contacted. Dispositions are in `docs/implementation/pr5-integration-persistence-foundation.md` §7.2;
the owner decisions of 2026-11-24 and their effect on PR #5 are in §6.1 of that document.

### 11.1 Branch governance

| Check | Result |
|---|---|
| Head before editing | `660f08f91a007cb23ac5d695b2fe1fdca17030e3`: the remote branch after `git fetch`, the PR head reported by the GitHub API, and the reviewed commit were the same |
| PR state | #5 open, **draft**, base `feat/d39-qdrant-cloud-retrieval-decision` at `47e765825ac221908fbcca6b86c3d37f1fa25f18` (merge base, unchanged), mergeable state clean; one owner comment (metadata correction request), no review threads |
| PR #4 / `main` | Unchanged: `47e7658…` / `b199ec4…` |
| Stacked PR #9 | Head `1f53567…`, based on `660f08f`; not modified in this phase |
| Round-4 commits | `0670267` (code wording), `bf8983a` (logging test), `80e56ae` (local PostgreSQL tool), `9548278` (documents), then the commit that adds this section |

### 11.2 Statements in earlier rounds that this round corrects

| Earlier statement | Where | Correction |
|---|---|---|
| "The workflow has not run on GitHub yet; its first run is the pull request's next CI result" | §10.7, CI gates row | It ran: GitHub Actions run #22 (`45255137393`) on `660f08f`, event `pull_request`, jobs `unit-tests` **success** and `security-scans` **success** (pip-audit and gitleaks steps both succeeded) |
| "Current head: `84b9cc7`"; "Verified code head: `aece547`, CI run #20"; "355 passed"; "Per-operation timeouts plus a total deadline" | PR description | Stale since round 3. The description is rewritten from §11 after the final push |
| "timeouts (including the total deadline)" | Implementation document §4.2 | Deadline *check* after the headers and between body chunks; not a strict total deadline (AMB-19). Fixed |
| "the adapters log only code, retryable flag and failure category … the key and upstream body are absent" (complete as far as it went) | Implementation document §5 | True for CII's adapters, but the OpenAI SDK logs request options, including prompt text, at DEBUG (§11.5). Now stated (AMB-21) |
| Read-only ordering, rollback, client TLS and statement timeout: "U (stub)" and "S" only | Procedure §2 | Now also **G**: observed against a genuine PostgreSQL 16 server (§11.4) |
| "A4 supersedes the IIT-embeddings assumption", phrase matching "if compatible", per-chunk `embed_text` | Reconciliation proposal §2.4, §2.5, §3, §4 | Marked superseded/corrected against the owner record of 2026-11-24 (no provider selected; `AMB08-D07` B; `AMB08-D06`) |

### 11.3 Test execution

Command (local): `uv run --locked python -W error -m pytest -W error -q -p no:cacheprovider`.

| Run | Result |
|---|---|
| Baseline at `660f08f` before any change, Python 3.12.3 | 534 passed |
| Final code `9548278`, Python 3.12.3 (locked environment) | **535 passed**, 0 warnings (534 + `test_prompts_and_completions_are_not_logged_at_info`) |
| Final code `9548278`, Python 3.13.18 (separate locked environment) | 535 passed |
| Per commit, clean worktree, import path confirmed inside the worktree, Ruff + full suite with `-W error` | `0670267` 534 · `bf8983a` 535 · `80e56ae` 535 · `9548278` 535; Ruff clean on each |

Mutation check: adding `_log.info('mutation %s', body)` to `IITChatModel.complete` makes the new
logging test fail (1 failed); the source was restored and re-verified unchanged with `git diff`.

These are mocked/unit results (httpx `MockTransport`, stub engine, recorded driver fixtures,
synthetic Qdrant payloads). They are not evidence about the live IIT, Qdrant or Supabase services.

### 11.4 Health check against a genuine PostgreSQL server (evidence level G)

`tests/tools/check_db_health_local_postgres.py --pg-bin /usr/lib/postgresql/16/bin`, run as the
unprivileged `postgres` user with the repository's locked environment. Server: PostgreSQL
16.15 (Ubuntu build) on `127.0.0.1`, throwaway CA, server certificate with the single name
`localhost`, `pg_hba.conf` = `hostssl` + SCRAM only (non-TLS TCP rejected), `log_statement = all`.
The directory was deleted afterwards. Two runs (before and after a lint-only edit), same result,
exit code 0.

| Expectation | Observed |
|---|---|
| `DatabaseHealth.ok` | `true` (`server_version_num` 160015) |
| TLS on CII's own connection | `tls_in_use: true` |
| Configured statement timeout applied by the server | 4,321 ms configured, 4,321 ms reported, `statement_timeout_applied: true` |
| Statement sequence of CII's session (server log) | `BEGIN`, `select pg_catalog.version()`, `select current_schema()`, `show transaction isolation level`, `show standard_conforming_strings`, `SAVEPOINT`/`RELEASE` (SQLAlchemy/psycopg first-connect initialisation), `ROLLBACK`; then `BEGIN`, `SET TRANSACTION READ ONLY`, the health query, `ROLLBACK` |
| Write or DDL statements in CII's session | none |
| Unrelated CA | `STORE_READ_FAILED`, `failure: tls`, not retryable |
| Host-name mismatch (`127.0.0.1` against the `localhost` certificate) | `STORE_READ_FAILED`, `failure: tls`, not retryable (proves `verify-full` checks the host name) |
| Wrong password | `failure: authentication`, not retryable |
| Missing database | `failure: database_missing`, not retryable |

Not established: anything about Supabase (server version, session pooler, CA chain, message
texts, the `options` parameter through its pooler). Those stay **L** (owner-run).

### 11.5 Logging probe

With the IIT test doubles (no network), a root logger at DEBUG captured the prompt canary in an
`openai._base_client` "Request options" record; the completion canary did not appear. At INFO
neither appeared (1 record: httpx's request line). The INFO behaviour is now a unit test; the
DEBUG behaviour is AMB-21 (K §7's `prod` control needs a logging configuration CII does not have).

### 11.6 Lint, lock, snapshot and security scans (local)

| Check | Result |
|---|---|
| `ruff check cii tests` | All checks passed |
| `uv lock --check` | Resolved 29 packages; `pyproject.toml` and `uv.lock` unchanged in round 4 |
| `python -m cii.contracts.export --check` | `schemas/contracts.json` matches the contracts (no contract change in round 4) |
| `pip-audit==2.10.1 --require-hashes --disable-pip` over `uv export --locked --extra dev --no-emit-project` | No known vulnerabilities found (28 packages) |
| `gitleaks` 8.30.1 (release checksum `551f6fc8…70eb` verified), history, `.gitleaks.toml` | No leaks found |
| `gitleaks` 8.30.1, `--no-git`, clean worktree at `9548278` (no local `.venv`) | No leaks found |

### 11.7 Sealed and protected artifacts

| Check | Result |
|---|---|
| `git diff --quiet 47e7658 9548278 -- architecture-design docs/evaluation docs/decisions docs/infrastructure config prompts README.md SHA256SUMS.json docs/PROJECT_SPECIFICATION.md docs/REQUIREMENTS_TRACEABILITY.md docs/RESEARCH_REFERENCES.json docs/data docs/architecture` | Succeeds: byte-identical to the PR #4 head |
| `architecture-design/v0.9.1`, `v0.9.2`, `v0.9.3` against `main` | Byte-identical |
| `architecture-design/v0.9.3/MANIFEST.sha256.json` | 99 match, 0 mismatch |
| `SHA256SUMS.json` | 15/16; `README.md` mismatch pre-existing on the PR #4 head (AMB-13) |
| 80-case dataset / 20-case forward-looking extension | `5f7adea6…f65f0` / `bc47a19c…d2b47`, unchanged |
| Qdrant spec v1.0.0 / v1.0.1 | Unchanged (`b70e265f…` / `353d3ee5…`); validator unchanged |

### 11.8 Operations not performed

No IIT, Qdrant, Supabase or SEC request; no collection, index, point, embedding or upsert; no
migration, DDL or write against any provider database (the only database server contacted was the
throwaway loopback PostgreSQL of §11.4, created and deleted by the tool); no deployment; no merge,
retarget or PR state change; no change to PR #4, `main` or PR #9 in this phase; no credentials or
`.env` files used. Network use: PyPI (dependency installation, vulnerability data) and github.com
(the pinned gitleaks release, checksum verified).

### 11.9 Changed files in round 4 (`660f08f` → `9548278`)

8 files, +371 / −29: `cii/platform/httpx_guards.py`, `cii/platform/vectorstore/qdrant.py`,
`docs/implementation/pr5-integration-persistence-foundation.md`,
`docs/implementation/pr5-live-verification-procedure.md`,
`docs/implementation/qdrant-schema-reconciliation-proposal.md`,
`tests/tools/check_db_health_local_postgres.py` (new), `tests/tools/measure_http_deadlines.py`,
`tests/unit/platform/test_iit_chat.py`; plus this report in the following commit. Base → `9548278`:
85 files, +9833 / −112.

### 11.10 GitHub Actions

The commit that adds this section changes only this report; its CI run (and therefore the run on
the final PR head) is recorded in the PR description, which is written after that run completes.

### 11.11 Remaining owner decisions and evidence gates (unchanged by round 4 unless stated)

* **Owner-run live checks** (`uv run python -m cii.live_checks all`; optional `iit-chat
  --allow-iit-quota`) — not run. Real Qdrant 1.20.2 collection read-back (AMB-17) — not captured.
* **Embedding provider** — unresolved conflict (AMB-05; owner record 2026-11-24). PR #5 selects none.
* **AMB-08** — PR #7: `AMB08-D01 … D05`, `D08 … D12` open; `D06` (dense units) and `D07` (no phrase
  matching) have owner-selected *directions* whose amendments are not drafted or approved; spec
  v1.0.1 governs.
* **AMB-19** strict total deadline; **AMB-20** explicit proxy setting; **AMB-21** K §7 logging
  controls (new).
* AMB-01, AMB-02/03, AMB-07, AMB-10/11, AMB-12, AMB-13, AMB-14; **D-28** and **D-34** open.
