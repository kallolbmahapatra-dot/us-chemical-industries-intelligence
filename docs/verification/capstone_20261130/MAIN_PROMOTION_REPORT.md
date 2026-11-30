# Main promotion report (capstone, 2026-11-30)

**Promotion:** `claude/zen-pascal-ay5u12` → `main`, by pull request, after live acceptance (not because CI is green).
**Preconditions met:** live acceptance passed on the deployed release (`LIVE_ACCEPTANCE_REPORT.md`); every defect
found live fixed, merged through a CI-green PR with its head SHA pinned, and redeployed; the deployed commit is the
code head of `claude/zen-pascal-ay5u12` (later commits on it are documents only).

## Relationship of the branches

`main` (`b199ec4`, PR #1 merge of the v0.9.3 architecture package) is an **ancestor** of `claude/zen-pascal-ay5u12`:
the promotion is a pure addition of history; nothing on `main` is rewritten or lost, and no force-push is involved.

| Figure (at the promotion PR head) | Value |
|---|---|
| Commits on zen-pascal not on main | 300 |
| Files changed | 1,143 (1,139 added, 4 modified, 0 deleted) |
| Lines | +386,844 / −15 |

## Full-diff review

| Check | Method | Result |
|---|---|---|
| Files on `main` that change | `git diff --diff-filter=MDR` | 4: `.gitignore` (+`*.egg-info/`), `README.md` (status sections), `SHA256SUMS.json` (D-38 re-seal of the master-prompt entry, PR #2), `docs/PROJECT_SPECIFICATION.md` (status line pointing to later decision records). **No file deleted.** |
| Sealed architecture `architecture-design/v0.9.3/` | every entry of its `MANIFEST.sha256.json` re-hashed at the zen-pascal head | **99/99 match**; last change 2026-11-23 (before this capstone) |
| Proposed package `architecture-design/v0.9.4/` | manifest re-hashed; status line read | 101/101 match; status "**Proposed corrective revision — owner review required**" — not presented as accepted anywhere in `docs/` or `README.md` |
| Other proposals | status lines of `docs/architecture-proposals/` and the Qdrant v2.0.0 spec | proposals stay "proposed"; the D06 layout selection is recorded as an engineering selection under the owner's delegation (ADR-0019 §2) |
| Original evaluation datasets and policy gold answers | `SHA256SUMS.json` entries re-hashed | `docs/evaluation/evaluation_dataset.json` and `gold_answers_policy.json` match their entries |
| Secrets | gitleaks over every non-merge commit of the range, with the repository's `.gitleaks.toml` | **no leaks** (271 commits at review time; the CI `security-scans` job runs the same scan on every PR) |
| Temporary or local files | path patterns (`.log`, `.tmp`, `.bak`, `.swp`, `__pycache__`, `.pyc`, `node_modules`, `.env`, `.claude/`, worktrees, `*.pem`, `*.key`) over added files | none (one name match, `tests/security/test_secret_handling.py`, is a test) |
| Large or binary files | sizes of added files | largest: `schemas/contracts.json` 1.2 MB (generated contract snapshot), financial reconciliation JSON 0.9 MB, the pinned BGE `tokenizer.json` 0.7 MB (required at runtime), `uv.lock`, the v0.9.3 release zip inside the v0.9.4 package; PNG evidence screenshots |
| Personal data | search for the owner's address and name | the owner-approved SEC User-Agent contact (decision D-32, 2026-11-23, `reports/D32_SEC_USER_AGENT_CONTACT_20261123.md`, `tools/reconcile_financials.py` default) and repository URLs; nothing added by this capstone |
| Environment identifiers | search for provider ids | the Render service id and the Supabase project reference appear in deployment documents and evidence (identifiers, not credentials) |

## Findings recorded, not changed

- **Baseline checksum file drift (owner decision).** `SHA256SUMS.json` lists 16 baseline files. On `main` its
  master-prompt entry was already stale; zen-pascal applies the prepared D-38 re-seal for it (PR #2). Two other
  entries, `README.md` and `docs/PROJECT_SPECIFICATION.md`, no longer match because earlier owner-merged PRs
  (2026-11-23 … 11-29) updated those documents, and this release adds the current-status section to `README.md`.
  Re-sealing a baseline manifest is an owner decision (as D-38 was); it was **not** done here. No test enforces the
  file. Proposed owner action: re-seal the two entries, or record that these two documents are living documents.
- The v0.9.4 package README still lists `README.md` as "unchanged, read-only baseline" — a statement of that
  proposed package, left as is.

## CI and merge

The promotion PR runs the repository's CI (`python-ci.yml` triggers on pull requests into `main`): security scans,
unit tests (ruff, strict mypy, unit/e2e/application suites), PostgreSQL tests and the production image build. The
merge is made only with all four green and with the PR head SHA pinned.

## Render after promotion

Render's `cii-web` tracks `claude/zen-pascal-ay5u12` with auto-deploy off; the deployed commit is unchanged by the
promotion. After the merge, `main` contains that commit, so `main` and the live service run the same code. Switching
the service to track `main` is an owner choice (a dashboard setting) and was not made here.
