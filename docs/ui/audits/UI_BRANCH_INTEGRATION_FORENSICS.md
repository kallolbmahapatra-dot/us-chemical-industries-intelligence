# UI Branch Integration Forensics

**Date:** 2026-11-24
**Status:** Analysis only. No source branch was merged, rebased, cherry-picked, retargeted or modified. This report does not change `docs/ui/UI-01_IMPLEMENTATION_REPORT.md` and does not approve any integration.
**Author scope:** Git integration and codebase forensic review, read-only with respect to all existing refs.

---

## 0. Summary

- The UI implementation branch (`origin/claude/clever-noether-d0dzb6`) is **one commit** on top of `main` (`b199ec4`). It adds 75 files and modifies `README.md` (append-only). Nothing is deleted.
- The architecture branch (`origin/feat/amb08-qdrant-reconciliation`) is **73 commits** beyond the same base. It adds 22 files and modifies 2 (`README.md`, `SHA256SUMS.json`).
- Only **three paths** collide: `README.md` (content conflict), `cii/__init__.py` (add/add) and `pyproject.toml` (add/add). A path-level trial merge (`git merge-tree --write-tree`) reports exactly these three and nothing else.
- The collisions are not the main risk. The main risks are **semantic**, and they were reproduced:
  1. The UI architecture test forbids `urllib.request` anywhere in `cii/`. The architecture branch's `cii/preflight.py` imports it. In a simulated overlay, that single test fails (`1 failed, 238 passed`).
  2. The two `pyproject.toml` files are structurally incompatible (build backend, package name, Python pin, pytest and ruff pins, ruff line length). The architecture branch's CI installs `.[dev]`, which the UI's PEP 735 layout does not provide. In a simulated CI install, pytest is missing.
  3. The architecture-design test suite (847 passed, 130 skipped) requires PyYAML. Only the UI `pyproject.toml` declares it. Under the architecture branch's own dependency set, that suite fails at collection.
- The UI branch's own checks reproduce: 219 tests pass, `ruff check` and `ruff format --check` pass, `uv lock --check` resolves 46 packages, and the app serves a health check on an isolated export.
- The UI layout does not follow `architecture-design/v0.9.3/M_REPOSITORY_STRUCTURE.md` §1 in several places (contract module set, app-service layout, page set, test layout, placement of demo implementations). Some of these are also deviations on the architecture branch (config and preflight placement).
- **Recommendation:** keep the UI branch as a standalone synthetic demo track, unchanged. Integrate into the architecture line only through a **staged selective transfer** onto a new integration branch cut from the architecture tip, gated by owner decisions listed in §9. Do not merge or cherry-pick the single UI commit as-is.

---

## 1. Commit graph facts

### 1.1 Refs compared (verified 2026-11-24 with `git fetch origin --prune`)

| Ref | SHA | Role |
|---|---|---|
| `origin/main` (= `ls-remote` HEAD) | `b199ec4bbf7c7b911131a1d98c70c8aeb8dd5adc` | Base. Merge of kallolbmahapatra-dot/us-chemical-industries-intelligence#1 (`architecture/revision-0.9.3`). |
| `origin/claude/clever-noether-d0dzb6` | `accf63d70b215a46e2d069e8e088ef12f4d4b64f` | UI implementation branch |
| `origin/feat/amb08-qdrant-reconciliation` | `5963dbd3177859f4acf8ea6ead2f05c74cc40135` | Architecture branch |
| `docs/ui-integration-forensics-20261124` | cut from `origin/feat/amb08-qdrant-reconciliation` at `5963dbd` | This report's branch |

The brief's starting values were rechecked. The architecture SHA matches. The UI branch's base matches (`b199ec4`). Its head is `accf63d`, which the brief did not record.

### 1.2 Ancestry and divergence

- `merge-base(UI, ARCH)` = `b199ec4` = `main`. Verified with `git merge-base`.
- `b199ec4` is an ancestor of both branches (`merge-base --is-ancestor`).
- `git rev-list --left-right --count UI...ARCH` = **1 / 73**. The UI branch has 1 commit that ARCH lacks. ARCH has 73 commits that UI lacks.
- UI commit: `accf63d` (parent `b199ec4`), subject `feat(ui): UI-01 glassmorphism research workspace with demo app services`, dated 2026-11-24 11:11 UTC.
- ARCH tip: `5963dbd` (commit date 2026-11-24 13:49 +0530). Recent commits are `docs:` changes to AMB-08 and kallolbmahapatra-dot/us-chemical-industries-intelligence#5 traceability.
- Ancestor check: the v0.9.2 baseline `54d7b07` is an ancestor of `b199ec4`, which confirms the report's "v0.9.2 → v0.9.3 → merge" description of main.

### 1.3 Ref movement

No movement was detected during this analysis. The refs were read at the start and again before branch creation (SHAs above). **Re-verify immediately before any integration stage** (see §8, gate G0).

### 1.4 Open pull requests touching these branches

| PR | State | Head → Base | Notes |
|---|---|---|---|
| kallolbmahapatra-dot/us-chemical-industries-intelligence#1 | merged | `architecture/revision-0.9.3` → `main` | Produced `main` at `b199ec4`. |
| kallolbmahapatra-dot/us-chemical-industries-intelligence#2, kallolbmahapatra-dot/us-chemical-industries-intelligence#3 | merged | `review/d26-…`, `chore/d32-…` → `implementation/m1-foundation` | Recorded for context. |
| kallolbmahapatra-dot/us-chemical-industries-intelligence#7 | **open, draft** | `feat/amb08-qdrant-reconciliation` → `feat/d39-qdrant-cloud-retrieval-decision` | The architecture branch has its own draft PR, **not targeted at `main`**. |
| kallolbmahapatra-dot/us-chemical-industries-intelligence#4, kallolbmahapatra-dot/us-chemical-industries-intelligence#5, kallolbmahapatra-dot/us-chemical-industries-intelligence#6, kallolbmahapatra-dot/us-chemical-industries-intelligence#8, kallolbmahapatra-dot/us-chemical-industries-intelligence#9, kallolbmahapatra-dot/us-chemical-industries-intelligence#10, kallolbmahapatra-dot/us-chemical-industries-intelligence#11, kallolbmahapatra-dot/us-chemical-industries-intelligence#12, kallolbmahapatra-dot/us-chemical-industries-intelligence#13 | open, draft | M1 / PR5 / M6–M8 / AMB-08 branches | Unmerged parallel work on the remote. kallolbmahapatra-dot/us-chemical-industries-intelligence#10, kallolbmahapatra-dot/us-chemical-industries-intelligence#11, kallolbmahapatra-dot/us-chemical-industries-intelligence#12, kallolbmahapatra-dot/us-chemical-industries-intelligence#13 target `feat/amb08-qdrant-reconciliation`. |
| — | none | `claude/clever-noether-d0dzb6` | **No pull request exists for the UI branch.** |

Implication: the UI-01 report's statement that the work was "not pushed" is stale (see §6). Its "no unmerged work" statement is true only relative to `main`. The remote holds unmerged architecture and AMB-08 work, and the UI branch has no PR.

---

## 2. Changed-file inventory

### 2.1 UI branch (`accf63d` vs `b199ec4`): 76 paths

- Status: **75 A (added), 1 M (modified: `README.md`)**. No D or R entries.
- Lines: **+11,837 / −0**.
- Per-directory counts:

| Directory | Paths | Directory | Paths |
|---|---:|---|---:|
| `cii/contracts/` | 14 | `tests/unit/` | 7 |
| `app/components/` | 12 | `tests/e2e/` | 2 |
| `docs/ui/` (incl. 10 screenshots) | 11 | `app/theme/` | 3 |
| `cii/app_services/` (incl. `demo/`) | 9 | `tests/` root files | 2 |
| `app/pages/` | 9 | root: `pyproject.toml`, `uv.lock`, `README.md`, `cii/__init__.py`, `app/main.py`, `app/__init__.py`, `.streamlit/config.toml` | 7 |

Full path list: Appendix A.

### 2.2 Architecture branch (`5963dbd` vs `b199ec4`): 24 paths

- Status: **22 A, 2 M** (`README.md`, `SHA256SUMS.json`).
- Lines: **+7,274 / −4**.
- Paths: `.env.example`; `.github/workflows/python-ci.yml`; `README.md` (M); `SHA256SUMS.json` (M); `cii/__init__.py`; `cii/config.py`; `cii/preflight.py`; `pyproject.toml`; `tests/test_config.py`; `tests/test_preflight.py`; `docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/` (6 files); `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md`; `docs/evaluation/` (3 files); `docs/infrastructure/` (2 files); `reports/D32_…md`, `reports/D38_…md`.

### 2.3 Overlap

Paths touched by both branches (verified by `git show`/`ls-tree` on each ref):

| Path | UI | ARCH | Base |
|---|---|---|---|
| `README.md` | M | M | exists |
| `cii/__init__.py` | A | A | absent |
| `pyproject.toml` | A | A | absent |

No other path is touched by both. `cii/` and `tests/` are both used by both branches, but with different internal layouts (see §3).

### 2.4 Deleted or renamed paths

None on either branch.

### 2.5 Directory conflicts

- `cii/`: UI uses `cii/contracts/`, `cii/app_services/`. ARCH uses top-level modules `cii/config.py`, `cii/preflight.py`. No file-level collision beyond `cii/__init__.py`, but the namespace is shared and the boundary rules in §4 apply across it.
- `tests/`: UI uses a package (`tests/__init__.py`, `tests/conftest.py`, `tests/unit/`, `tests/e2e/`). ARCH adds flat `tests/test_*.py` files. These merge cleanly at the path level. Importing `tests.conftest` from `tests/unit/test_architecture.py` depends on the package layout.
- `docs/`: both add new subdirectories (`docs/ui/` on UI; `docs/architecture-proposals/`, `docs/decisions/`, `docs/evaluation/`, `docs/infrastructure/` on ARCH). No file collision.

---

## 3. Conflict matrix

Legend: **Git** = result of `git merge-tree --write-tree` (a read-only trial; no ref or worktree was written). **Verified** = reproduced in an isolated scratch copy (see Appendix B).

| # | Path / area | Git result | Semantic finding | Severity | Required resolution |
|---|---|---|---|---|---|
| C1 | `pyproject.toml` | **CONFLICT (add/add)** | Incompatible. UI: name `cii`, hatchling, `requires-python == 3.12.*`, runtime deps `streamlit==1.66.1`, `pydantic`, dev group (PEP 735) `pytest>=9,<10`, `ruff>=0.15,<0.18`, `pyyaml`; ruff line length 120. ARCH: name `chemical-industries-intelligence`, setuptools, `requires-python >=3.12`, no runtime deps, `[project.optional-dependencies] dev` (`pytest>=8.3,<9`, `ruff>=0.8,<1`), ruff line length 100, `[project.scripts] cii-preflight`. | **Blocking** | Single root project owned by architecture owner. Choose backend, name, Python pin, pytest and ruff pins, line length. Keep `cii-preflight` entry point. Add PyYAML to the dev set. Regenerate `uv.lock` if the UI lock is kept. |
| C2 | `README.md` | **CONFLICT (content)** | UI appends a "Research workspace UI" section with `uv` run instructions after the baseline's last paragraph. ARCH rewrites the top, removes the baseline paragraph "No application code … has been generated", and adds implementation status plus PowerShell `pip` instructions. Two conflicting "how to run" sections would result. ARCH also has a literal `\n\n` at line 39 (see §8). | Medium | Architecture owner decides one run section per toolchain. Editorial merge, then the manifest rule in C7 applies. |
| C3 | `cii/__init__.py` | **CONFLICT (add/add)** | UI: docstring only. ARCH: docstring plus `__version__ = "0.1.0"`. | Low | Keep ARCH content (includes `__version__`). |
| C4 | `tests/` layout | Clean merge | UI tests are a package with subfolders. ARCH tests are flat at `tests/`. Both pass in isolation. Combined layout differs from M §1 (`tests/unit/<module>/`). | Low–Medium | Adopt one layout (M §1 suggests `unit/<module>/`). |
| C5 | `cii/` boundary rule | Clean merge | UI `tests/unit/test_architecture.py` forbids `urllib.request`, `socket`, `subprocess`, `requests`, `httpx` and others in every module under `cii/` and `app/`. ARCH `cii/preflight.py` imports `urllib.request` and `ssl`, and performs HTTPS checks against IIT, Qdrant and SEC. **Verified: overlay produces `FAILED tests/unit/test_architecture.py::test_no_network_database_or_model_clients[cii/preflight.py]`** (`1 failed, 238 passed`). | **Blocking** | Architecture and contracts owners decide the rule. Options: restrict the rule to `app/`, `cii/contracts/` and `cii/app_services/demo/`; or relocate preflight to a platform package that is allowed network access (M §1 places preflight under `cii/app_services/preflight/`, which then needs the rule to be scoped). Changing the rule's scope is a boundary decision and needs owner approval. |
| C6 | CI workflow | Clean merge (ARCH only) | `.github/workflows/python-ci.yml` runs `python -m pip install -e ".[dev]"`, then `python -m pytest`, then `python -m ruff check cii tests`. **Verified:** with the UI `pyproject.toml`, `uv pip install -e ".[dev]"` (same extras resolution as `pip`) installs without error but pytest is absent (`No module named pytest`), because UI declares dev deps as a dependency group, not an extra. The workflow triggers only on `implementation/m1-foundation` (PR and push), so it does not run for kallolbmahapatra-dot/us-chemical-industries-intelligence#7 or for this report's PR. | **Blocking** for any merged state | Update the CI install step to the chosen dependency mechanism (for example `uv sync --locked`). Extend trigger branches. Architecture owner approval required. |
| C7 | `SHA256SUMS.json` | Clean merge (ARCH only) | Root manifest. **Verified:** `README.md` entry is `02b9bc…` (matches `main`). Actual README hashes are `f32776…` on ARCH and `135f74…` on UI, so **both branches leave the README entry stale**. On `main`, the prompt entry `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md` is `ce7c67…` but the file is `1483c6…` (stale on `main`). ARCH commit `859f128` corrects it to `1483c6…` as a "D-38 one-value SHA-256 manifest correction"; the file itself is unchanged. The enforcement mechanism for the root manifest was not located. | Medium | Owner confirms the D-38 approval covers the prompt entry. Reseal the README entry on whichever branch carries the README change. |
| C8 | `uv.lock` | UI only | Lock exists only for the UI project. ARCH has no lockfile. M §1 requires "uv.lock or requirements lock with hashes (D-30)". Reproduced: `uv lock --check` → "Resolved 46 packages". | Low | Regenerate after C1 is resolved. |
| C9 | `.streamlit/config.toml` | UI only | Sets XSRF on, usage stats off, headless, uploads limited. Theme fonts load from `fonts.googleapis.com`, so **each viewer's browser contacts Google**. Server-side connections are blocked during AppTest runs by the `no_network` fixture; the browser request itself was not tested. The UI report discloses this (limitation 7). No spec rule was found that prohibits it, but K does not address third-party browser requests either. | Low–Medium | Security/privacy owner decision. Options: accept, or self-host the font files. |
| C10 | `docs/` placement | Clean merge | M §1 describes `docs/` as "baseline documentation (unchanged)". Both branches add content under `docs/`. | Low | Architecture owner decision on `docs/ui/` placement. |
| C11 | `cii/app_services/demo/` in shipped package | Clean merge | Demo implementations of finance, research and catalogue live in the packaged `cii/` (the UI pyproject's wheel includes `cii`). F §8 says fakes are shared via `tests/fakes/`, and M §1 places fakes there. `CII_SERVICE_MODE` **defaults to `demo`** (verified in `bundle.py`). A deployment without configuration serves synthetic answers, labelled as synthetic. | Medium | Owner decision: move demo to test fakes or an explicitly non-default package; and/or change the default. |
| C12 | Architecture-design test suite | Clean merge | 847 passed, 130 skipped under the UI environment (reproduced). Under ARCH's environment: **2 collection errors, `ModuleNotFoundError: No module named 'yaml'`** (`test_nt_part2_parser.py`, `test_rule_12b25.py`). The suite requires PyYAML. | Blocking for reproducibility | Declare PyYAML (test scope) on the root project. |
| C13 | `.gitignore` | Not touched | `.venv/` is already ignored on `main`. `uv sync` does not leave untracked files. | None | — |

### 3.1 Deleted or renamed-path risk

None. Neither branch removes or renames a path, so the integration does not need rename detection.

---

## 4. Architecture compatibility matrix

Specification references are to `architecture-design/v0.9.3/` (identical on `main`, ARCH and UI, as no change is in that folder).

| Area | Spec requirement | UI branch | ARCH branch | Status |
|---|---|---|---|---|
| App layer (M §1) | `app/` calls `cii.app_services` only | Imports only `cii.app_services.api`, `…bundle`, `cii.contracts` (tested) | n/a | **Compatible** |
| App pages (M §1) | `1_catalogue`, `2_issuer`, `3_research`, `4_financials`, `5_sources`, `9_admin` | 1–8: adds `6_comparison`, `7_history`, `8_settings`; no `9_admin` | n/a | **Deviation** (J §6A lists comparison, history and settings; M does not — J and M are inconsistent, so the owner must choose) |
| Shared contracts (M §1) | Named modules: `ids, enums, errors, issuer, filing, artifact, availability, facts, calc, documents, retrieval, citations, agent, tools, jobs, payload, sec_payloads` (17) | 14 modules. Matches 9 of the 17. Missing 8 (`artifact, availability, documents, retrieval, tools, jobs, payload, sec_payloads`). Adds 4 not in M: `answers`, `app_views`, `warning_texts`, `sec_links` | none yet | **Deviation** |
| Contract version (F §4.1, F §7) | `CONTRACT_VERSION = "2.0.0"` in `cii/contracts/__init__.py` | Present, `"2.0.0"` (verified). New modules and types were added without a version decision | none | **Owner decision** (F §7: additive optional fields → minor bump; other changes → major + ADR amendment) |
| Identifier patterns (F §4.1) | CIK, Accession, Sha256, SIC, Ticker, DocumentName, IndexId, EvidenceLabel, SecUrl, ArchiveUrl | Pattern strings match F §4.1 character-for-character (verified by inspection of `ids.py`) | none | **Compatible** |
| Enumerations (F §4.8, conventions §3) | Values per conventions §3 | 37 `StrEnum` classes; every class name appears in conventions §3 (verified). UI report says 33 (see §6) | none | **Compatible**, count to correct |
| App-service protocols (F §2.10) | `CatalogueAppService`, `ResearchAppService`, `FinanceAppService`, `AdminAppService` | First three present with F's method signatures. `AdminAppService` omitted and documented | none | **Compatible**, with omission documented |
| Proposed extensions (not in F) | None | Five additional protocols: `StreamingResearchAppService` (P-UI-01), `ResearchHistoryAppService` (P-UI-02), `MetricCatalogueAppService` (P-UI-03), `LineageAppService` (P-UI-04), `SystemStatusAppService` (P-UI-05) | none | **Requires contracts-owner approval** |
| Provisional types (F §2.10, F §4.8) | Referenced but undefined in F | Defined in UI as PROVISIONAL in `app_views.py` and `answers.py` (see §6 for which are actually referenced by F) | none | **Requires contracts-owner approval** |
| Module boundaries (M §3) | import-linter contracts (`layers`, `contracts-pure`, `no-direct-sec-from-ui-or-agents`) plus `tools/check_public_api.py` | No import-linter configuration. Custom AST test only | No import-linter configuration | **Gap on both** (neither branch meets M §3) |
| Dependency group (M §1 pyproject) | `pyproject.toml` holds dependencies, ruff, mypy, pytest and import-linter config | Ruff and pytest present. No mypy, no import-linter | Ruff and pytest present. No mypy, no import-linter | **Gap on both** |
| Config and preflight placement (M §1) | `platform/config.py` (pydantic-settings). Preflight under `app_services/preflight/` (R1-44 also says "preflight in app_services") | No config module | `config.py` at top-level `cii/`, `preflight.py` at top-level `cii/`. Not `platform/` or `app_services/` | **ARCH deviation** |
| Test layout (M §1) | `tests/unit/<module>/`, `tests/e2e/`, `tests/contract/`, `tests/fakes/` | `tests/unit/test_*.py` (flat within unit), `tests/e2e/` present | `tests/test_*.py` at root | **Both deviate**; UI matches M in having `e2e/` |
| Python version (D-30, decided 2026-11-23) | Python 3.12; locked dependencies with hashes | `requires-python == 3.12.*`; `uv.lock` | `requires-python >=3.12`; no lock | **Partially compatible**; pin choice needs one value |
| Industry cap (D-37, ADR-0011, H §5) | All research-ready issuers, capped at 12, per-issuer quotas; `final_k = min(max(8, 2n), 24)` | `industry_final_k` in `cii/contracts/agent.py` implements the formula (verified). Ordering of the 12 is undefined in spec (verified) | n/a | **Compatible**; ordering needs owner decision (D-37 gap) |
| Admin access (D-22) | **OPEN** with recommended default "shared passcode"; not in owner-approved list | Admin not implemented; report describes passcode as if settled | n/a | **Open decision**; UI report wording must change |
| Persistence (J §3) | Selection saved to `chat_session` | No persistence (documented deviation) | n/a | **Deviation** needs owner acceptance |
| Composer rule (J §5) | Disabled without research-ready selection except catalogue/help and industry questions | Scope-based interpretation, documented (report §9.3) | n/a | **Deviation** needs owner acceptance |
| Worker deadline (J §11) | 90 s graph deadline; ≤2 concurrent LLM calls | Not implemented (no model; documented) | n/a | Deferred, documented |
| Streamlit hardening (K, bullet at line 124) | XSRF on; usage stats off; no upload widgets; headless | `.streamlit/config.toml` matches; no uploader widgets; tests check the config | n/a | **Compatible** |
| Citation URL warning (H §8.2 V4a) | Unverified basis URL → `CITATION_URL_UNVERIFIED` warning | V4a present in H (verified). UI implements it per report (not re-audited) | n/a | Compatible (partial verification) |
| Shared-kernel ownership (F §8) | `contracts`, `platform` first (shared); `app_services`, `app/` after the M6 gate (M8–M9) | UI implements app-layer and partial contracts before the M6 gate | Shared stream in progress | **Sequencing decision** for the owner |
| Reference implementation (`architecture-design/v0.9.3/reference/cii_ref/`) | Separate package name `cii_ref` | No overlap (`cii_ref` holds SEC/calendar helpers, no contracts) | n/a | **No collision** |

Architecture boundary observations that depend on owner action are in §7 and §9.

---

## 5. Is the UI work additive or a reimplementation?

**Path level: additive.** 75 of 76 paths are new. The one modified file is `README.md`, and that change adds text without deleting any line (verified: 0 deletions). Nothing in `architecture-design/`, `docs/` baseline, `config/`, `prompts/`, `reports/` or `REPOSITORY_STRUCTURE.md` is touched by the UI commit.

**Content level: partly a reimplementation of spec-owned artifacts.** The UI commit includes local copies of content the specification owns:

| UI artifact | Spec-owned source | Duplication risk |
|---|---|---|
| `cii/contracts/enums.py` (37 enums) | conventions §3 | Test checks values against the document text. Once F §4 contracts are generated (F §4 says "contracts package first"), this becomes a second source of truth. |
| `cii/contracts/ids.py` patterns | F §4.1 | Patterns verified identical. |
| `cii/contracts/warning_texts.py` | J §6 | Test checks texts verbatim. |
| `cii/app_services/demo/metrics.py` (catalogue) | `specs/metric_catalogue.v1.0.yaml` | Test reads the YAML and fails on drift (verified). |
| `cii/contracts/agent.py` cap formula | H §5 | Formula matches. |
| `cii/app_services/demo/research.py` (planner, critic, writing) | H §5, H §8.2, I §4 | Deterministic stand-in for future agent, retrieval and finance modules. The report calls it a stand-in for `cii.finance`. |

**No collision with existing implementation.** No module on ARCH implements contracts, catalogue, retrieval, finance or agents. `reference/cii_ref/` contains only SEC/calendar helpers. The UI therefore does not duplicate an existing module on the architecture line. It does pre-empt the shared-kernel stream (F §8), and it duplicates spec-owned text in code. Both need owner treatment before integration.

---

## 6. Corrections required to `docs/ui/UI-01_IMPLEMENTATION_REPORT.md`

This report does not edit that file. Corrections are listed for the report's owners.

| # | Report location | Claim (abridged) | Status | Evidence | Required correction |
|---|---|---|---|---|---|
| R1 | Header, "Status" | "Not merged, not pushed." | **Stale** | `origin/claude/clever-noether-d0dzb6` = `accf63d`; no PR exists | "Pushed to origin at `accf63d`. Not merged. No pull request." |
| R2 | §1 "Ancestry" | "No divergence, no unmerged work" | **Incomplete** | True relative to `main` (`b199ec4`). Remote holds 73 unmerged ARCH commits and open PRs kallolbmahapatra-dot/us-chemical-industries-intelligence#7, kallolbmahapatra-dot/us-chemical-industries-intelligence#9, kallolbmahapatra-dot/us-chemical-industries-intelligence#10, kallolbmahapatra-dot/us-chemical-industries-intelligence#11, kallolbmahapatra-dot/us-chemical-industries-intelligence#12, kallolbmahapatra-dot/us-chemical-industries-intelligence#13 | Scope the statement to `main`. Note parallel work. |
| R3 | §1 "Prior UI code: None. No `pyproject.toml`, `cii/`…" | As of base | **Verified at `main`**; **stale for integration** | ARCH adds `cii/__init__.py` and `pyproject.toml` | Add a "known conflicts" note listing C1 and C3. |
| R4 | §1 "Sealed artefacts … untouched" | No change | **Verified** (name-status) | — | None. |
| R5 | §1 "M (repository structure, import-linter layers)"; §2 "enforced by tests/unit/test_architecture.py" | Layers enforced | **Incomplete** | M §3 requires import-linter contracts; none configured. The AST test's forbidden list breaks ARCH `cii/preflight.py` (C5) | State that import-linter is not configured. Document C5. |
| R6 | §2.1 "33 enumerations … identical to conventions §3" | 33 | **Incorrect count** | `cii/contracts/enums.py` defines **37** `StrEnum` classes; all 37 names appear in conventions §3 | Correct to 37, or state which subset is tested. |
| R7 | §2.2 "F §2.10 references these types without defining them" (list of 8) | All 8 referenced in F §2.10 | **Partly incorrect** | Six appear in F §2.10: `CatalogueSearch`, `Page[T]`, `IssuerProfile`, `QueryFilters`, `SessionState`, `JobRef`. `IssuerFreshness` and `RefusalInfo` appear in F §4.8 (`AnswerEnvelope`), not §2.10. `EligibilitySummary` and `AvailabilitySummary` appear nowhere in the spec | Move the two into the right section. State that the two summary types are UI-invented sub-structures with no spec reference. |
| R8 | §2.3 and §10: P-UI-01 to 05 | Proposed extensions | **Verified** | `cii/app_services/api.py` defines the five protocols | None. |
| R9 | §2.4 "19 fictional issuers" | 19 | **Verified** | `len(ISSUERS) == 19` | None. |
| R10 | §2.4 "14 research-ready issuers" | 14 | **Partly verified** | 14 issuers have `readiness == "indexed"`. The code gates research-readiness on `chat_enabled` (`demo/research.py`), which was not counted separately | Define "research-ready" in the report by the code's gate, or by readiness. |
| R11 | §2.4 "H §8.2 V1–V5", "V4a" | Critic implements checks | **V4a verified in H**; V1–V5 not re-audited | H table row `V4a` present | Mark V1–V5 as unverified in this review. |
| R12 | §2.4 "17 metrics … drift fails a test" | 17 metrics; drift test | **Drift test verified; count not re-counted** | `test_demo_metrics.py` loads the YAML | None beyond marking the count as unverified. |
| R13 | §3 implementation note 2 (DOMPurify drops `<style>` with tag-like text) | Streamlit behaviour | **Not verified** | Streamlit runtime behaviour not reproduced here. The guard test passes | Cite Streamlit documentation or mark as observed. |
| R14 | §5 "Files" | Inventory | **Verified** | Inventory matches the 76-path list (Appendix A) | None. |
| R15 | §5 "README.md … original baseline text unchanged" | No baseline deletion | **Verified** | 0 deletions in UI diff | None. |
| R16 | §6 "New project (there was no previous pyproject.toml)" | At base | **Verified at `main`; stale vs ARCH** | ARCH adds `pyproject.toml` (C1) | Add a conflict note. |
| R17 | §6 "Python `==3.12.*` (D-30)" | Pin attributed to D-30 | **Partly incorrect attribution** | D-30 says "Python 3.12". The exact `==3.12.*` pin is the UI's choice. ARCH uses `>=3.12` | Attribute the exact pin to the UI and flag for owner decision. |
| R18 | §7 `uv run pytest` 219, `ruff check`, `ruff format --check` 69, `uv lock --check` 46 | Results | **Verified** (reproduced in an isolated export) | 219 passed (5.5 s here vs 3.5 s in report); "All checks passed"; "69 files already formatted"; "Resolved 46 packages" | Timing differs; none else. |
| R19 | §7 architecture suite "847 passed, 130 skipped" | Result | **Verified under the UI environment only** | Under the ARCH environment: 2 collection errors (missing PyYAML) | Add that the suite needs PyYAML and that the result depends on the UI dependency set (C12). |
| R20 | §7 "The 22 AppTest flows run with `socket.connect` patched" | Guard | **Verified** | `conftest.py` `no_network` patches `socket.socket.connect`, `connect_ex`, `create_connection`. 22 tests collected; all 15 functions depend on `at` or `no_network` | None. |
| R21 | §8 "launched … health endpoint `ok`" | Run | **Verified** | Isolated export: `/_stcore/health` → `ok`; `/` → HTTP 200 | None. |
| R22 | §8 browser verification (1440/834/390 px, overflow, reduced motion, screenshots) | Visual checks | **Not re-run** | 10 screenshot files present; rendering not re-executed | Mark as not independently re-run. |
| R23 | §8 "Fonts … load" | Font load | **Not re-run** | Fonts come from `.streamlit/config.toml` Google URLs (verified) | Mark as not re-run. |
| R24 | §9.2 "the brief forbids persisting visitor conversations" | Reason for no persistence | **Unverifiable from the repository** | The brief is not in the repository. J §3 says the selection is saved to `chat_session` (line 59) | Cite the source of the brief, and record the J §3 deviation as needing owner acceptance. |
| R25 | §9.3 composer rule | Scope-based rule | **J §5 text verified** (line 73) | Interpretation documented | Mark as deviation needing owner acceptance. |
| R26 | §9.5 "D-37 … does not say which 12" | Gap | **Verified** | ADR-0011 line 19 and H §5 line 172 define cap and formula, not ordering; `demo/research.py` comment confirms the choice | None. |
| R27 | §9.6 "Not implemented from J: … 90-s deadline / semaphore (J §11)" | Deferred | **Verified** | J line 140 | None. |
| R28 | §2.3 "passcode-protected (D-22)"; §9.6 "D-22 passcode" | D-22 as settled | **Incorrect** | D-22 is **OPEN**, recommended default "shared passcode gate", not in the owner-approved list (`UNRESOLVED_DECISIONS_REGISTER.md`) | Describe D-22 as open. |
| R29 | README "Python 3.12 is selected automatically per D-30" | Auto-selection | **Not verified** | In this environment `UV_PYTHON` was set to the system 3.12 interpreter; behaviour without it was not tested | Remove "automatically" or test it. |
| R30 | Whole report | Integration relationship | **Missing** | No mention of the ARCH branch, C1–C13, the M §1 deviations, or F §8 sequencing | Add an "Integration impacts" section referencing this report. |

---

## 7. Architecture-branch observations (for the architecture owner; not fixed here)

1. **Config and preflight placement deviates from M §1.** `cii/config.py` and `cii/preflight.py` sit at top level. M §1 places config at `cii/platform/config.py` and preflight at `cii/app_services/preflight/`. R1-44 in the defect ledger also says "preflight in `app_services`".
2. **README literal `\n\n`.** `README.md` line 39 contains the two characters `\` and `n` where line breaks are intended ("…IIT CA bundle.\n\nConfiguration is read…"). Verified by `grep`.
3. **README manifest entry stale** (see C7).
4. **Declared dependencies do not cover the architecture-design test tree.** PyYAML is required (C12). Verified.
5. **CI does not cover this line.** The workflow triggers only on `implementation/m1-foundation`. kallolbmahapatra-dot/us-chemical-industries-intelligence#7 (`feat/amb08` → `feat/d39`) and any integration PR are not covered.
6. **M §3 tooling absent.** No import-linter contracts and no `tools/check_public_api.py`.
7. **Prompt manifest correction.** The `SHA256SUMS.json` change to the prompt entry (commit `859f128`) is documented as a "D-38 one-value SHA-256 manifest correction". The owner should confirm the D-38 approval record covers it. This review did not verify that approval.
8. The architecture branch's own tests pass (18 passed) and its lint passes (`ruff check cii tests`). These were reproduced.

---

## 8. Recommended integration strategy

### 8.1 Options considered

| Option | Description | Assessment |
|---|---|---|
| A. Merge UI into ARCH | `git merge --no-ff` of `accf63d` | Yields C1–C3 conflicts in one step, then C5, C6, C12 failures. Creates a merge commit that is hard to review in parts. **Not recommended.** |
| B. Cherry-pick `accf63d` onto ARCH | Single commit | Same conflicts. Simpler revert, but one large unreviewable commit. **Not recommended as a single step.** |
| C. Rebase UI onto ARCH | Replay UI commit on ARCH tip | Requires rewriting the UI branch's history if done in place (forbidden). A rebased copy has no advantage over B for a single commit. **Not recommended.** |
| D. **Selective staged transfer** | New integration branch cut from ARCH tip. Bring UI paths in stages, reconciling C1–C13 at each stage. Keep provenance trailers. | Only three collisions. Keeps ARCH history untouched. Each stage has a checkpoint. **Recommended.** |
| E. Rebuild on current base | Re-implement the UI against ARCH layout (M §1) | Highest cost. Not needed for function (219 tests pass). Layout deviations are fixable by moving files (stage 3–4). Use only if owners reject the UI layout outright. |
| F. Keep UI as standalone demo | No integration; UI branch stays on `main` base | Zero risk. Supports demos immediately. **Recommended in parallel** with D. |

### 8.2 Recommendation and justification

1. **Track 1 (now): standalone demo.** Keep `origin/claude/clever-noether-d0dzb6` unchanged as the synthetic demo baseline. It runs without network, database or provider keys (verified: 219 tests; `streamlit run` health `ok`). Do not merge it into `main` before the architecture line lands: a `main` merge would make the architecture branch's own `pyproject.toml` and `cii/__init__.py` conflict again, from a different base.
2. **Track 2 (gated): selective staged transfer (option D)** onto a new `integration/` branch cut from `origin/feat/amb08-qdrant-reconciliation` at the SHA verified on the day. Reasons:
   - Only three paths collide, so the transfer has a small reconciliation surface.
   - ARCH never touches UI paths, so bringing them over preserves ARCH's history exactly.
   - Each stage is independently testable and revertible without history rewrite.
   - The UI's behaviour is already verified, so the transfer needs reconciliation and boundary decisions, not re-implementation.

### 8.3 Ordered procedure

Every stage uses a new branch. No stage writes to `main`, `origin/claude/clever-noether-d0dzb6` or `origin/feat/amb08-qdrant-reconciliation`. Record the three SHAs at the start of each stage (gate G0).

| Stage | Action | Exit checkpoint | Tests required |
|---|---|---|---|
| **S0 — Decisions** | Owners record decisions in §9. No code. | G1 satisfied | None |
| **S1 — Branch cut** | `git checkout -b integration/ui-into-amb08-<date> origin/feat/amb08-qdrant-reconciliation` | Branch tip equals the ARCH SHA verified on the day | `git rev-parse` checks; ARCH suite (18) |
| **S2 — Build and CI reconciliation** | One root `pyproject.toml` (C1 decisions); PyYAML in dev set; ruff config single value; lockfile regenerated if kept; CI install step matched to the chosen mechanism; CI trigger branches extended (C6); README run section reconciled (C2) | `uv lock --check` passes; CI install installs pytest | `pip install -e ".[dev]"` (or the chosen command) then `pytest` (ARCH 18 + architecture-design 847/130 with PyYAML); `ruff check`; `ruff format --check` if adopted |
| **S3 — Layout reconciliation (ARCH side)** | Move `config.py` → `cii/platform/config.py`, `preflight.py` → `cii/app_services/preflight/` per M §1, or amend M by ADR (owner decision). Keep `cii-preflight` entry point. `cii/__init__.py` keeps ARCH content (C3). | Imports updated; no behaviour change | ARCH tests (18) pass after moves; `ruff check` |
| **S4 — Contracts** | Import `cii/contracts/` **excluding** `app_views.py` and `answers.py` (PROVISIONAL) unless the contracts owner approves. Reconcile module names to M §1 where the owner so decides. Check F §7 version decision. | Contract tests pass; no provisional types merged | UI `test_contracts.py`, `test_warning_texts`, `test_enums` (against conventions); `test_architecture.py` with **scoped** rule (C5 decision) |
| **S5 — Services and app** | Import `cii/app_services/api.py`, `bundle.py`, `demo/` (or relocate demo per C11 decision); `app/`; `tests/unit/`, `tests/e2e/`; `.streamlit/config.toml` (C9 decision). Default `CII_SERVICE_MODE` per owner decision. | UI suite passes (219, or justified delta) | Full UI suite; AppTest e2e (22); `uv run ruff check .`; `ruff format --check`; isolated `streamlit run` health check; `no_network` guard active |
| **S6 — Documentation and manifests** | README merged (C2). UI report corrections R1–R30 applied in a **separate** docs commit or branch (not this report's). `SHA256SUMS.json` README entry resealed per owner rule (C7). `docs/` placement per C10. Remove the literal `\n\n` (§7.2). | Manifest matches files; README has one run section | Manifest check per owner's rule; markdown link check |
| **S7 — Integration gate** | Open PR against the architecture line. Run CI on the integration branch. Owner review. | G2–G5 satisfied | Full matrix: arch 18; architecture-design 847/130 (with PyYAML); UI 219; `ruff`; `uv lock --check`; health check; no-network guard |

### 8.4 Checkpoints

- **After each stage:** record the integration branch SHA; re-verify source refs (G0); run the stage's tests; confirm no file outside the stage's path list changed (`git diff --name-only`).
- **Path-list check at every stage:** the only paths allowed to change are those listed for the stage plus the owner-approved ones.

### 8.5 Rollback

- Integration work lives on a new branch. Rollback = delete the integration branch (no source ref changes) or `git revert` the stage commit(s) on it.
- If an integration PR is merged after owner approval, roll back with a new revert commit. Do not rewrite history on any branch.
- Pre-stage SHAs are recorded in the stage's PR description so the state can be reconstructed.

---

## 9. Stop / Go gates and owner decisions

### 9.1 Gates

| Gate | Condition | If not met |
|---|---|---|
| **G0 — Refs** | `origin/main` = `b199ec4…`, `origin/claude/clever-noether-d0dzb6` = `accf63d…`, `origin/feat/amb08-qdrant-reconciliation` = the SHA verified for the stage. | **STOP.** Re-run §1 and this report's analysis against the new SHAs. |
| **G1 — Decisions** | Owner decisions in §9.2 are recorded with owner names and dates. | **STOP** before S2. |
| **G2 — Build** | `uv lock --check` passes (if lock kept); CI-equivalent install installs pytest; ARCH tests pass. | **STOP** at S2. |
| **G3 — Count** | UI suite count unchanged from 219, or each delta is justified in the PR. ARCH count unchanged from 18. Architecture-design suite 847/130 with PyYAML. | **STOP** on unexplained deltas. |
| **G4 — Boundary** | No `cii/` module imports a forbidden library except where the owner has scoped the rule. `no_network` guard active in e2e. | **STOP** at S4/S5. |
| **G5 — Defaults** | `CII_SERVICE_MODE` default is an owner decision. No silent synthetic data in a configuration an owner has not approved. | **STOP** at S5. |

**Stop conditions at any time:**
- Any source ref moves.
- A conflict appears on a path not listed in §3.
- Any change to sealed architecture-design or baseline content (`architecture-design/`, `docs/` baseline, `config/`, `prompts/`, `reports/`, `REPOSITORY_STRUCTURE.md`).
- A test fails and the cause is not understood.

### 9.2 Owner decisions required before integration

| # | Decision | Owner | Blocks |
|---|---|---|---|
| D1 | Single root `pyproject.toml`: backend, name, Python pin (`==3.12.*` vs `>=3.12`), pytest and ruff pins, ruff line length (100 vs 120), `cii-preflight` entry point | Architecture | S2 |
| D2 | CI install mechanism and trigger branches | Architecture | S2 |
| D3 | Boundary rule scope (C5): forbidden imports for which packages; relocation of preflight | Architecture + Contracts | S3, S4 |
| D4 | Config and preflight locations vs M §1 (move or amend M by ADR) | Architecture | S3 |
| D5 | Provisional types P-UI-01…05 and the 8 provisional types (`answers.py`, `app_views.py`): approve, rename, or reject | Contracts | S4, S5 |
| D6 | Contract version bump under F §7 for added modules and types | Contracts | S4 |
| D7 | Contract module set vs M §1 (8 missing, 4 extra) | Contracts + Architecture | S4 |
| D8 | Demo services placement (C11) and default `CII_SERVICE_MODE` | Architecture + Security | S5 |
| D9 | Page set: M §1 (no comparison, history, settings) vs J §6A (includes them) | Product (UI) + Architecture | S5 |
| D10 | J §3 persistence deviation and J §5 composer interpretation | Product (UI) | S5 |
| D11 | D-37 ordering of the 12 industry issuers (spec is silent) | Product | S5 (only if scope shipped) |
| D12 | D-22 access control status (currently OPEN) | Architecture + Security | Any Admin page |
| D13 | Browser-side Google Fonts request (C9): accept or self-host | Security / privacy | S5 |
| D14 | `SHA256SUMS.json` README entry and the prompt entry (C7); confirmation that D-38 covers the prompt correction | Architecture | S6 |
| D15 | `docs/ui/` placement under M §1 "docs/ unchanged" (C10) | Architecture | S6 |
| D16 | Test layout: flat vs `unit/<module>/` (C4) | Architecture | S4 |

### 9.3 Go condition

All of G0–G5 are satisfied, D1–D16 are recorded, and S7 passes on the integration branch. Then open the integration PR for owner review.

---

## 10. Standalone demo staging

### 10.1 Can be staged independently of live CII integration

- **The UI branch as it stands**, on its own base (`main`). Verified in an isolated export:
  - `uv sync --locked` succeeds.
  - `uv run pytest` → 219 passed.
  - `uv run ruff check .` → clean.
  - `uv run ruff format --check .` → 69 files formatted.
  - `uv lock --check` → 46 packages resolved.
  - `uv run streamlit run app/main.py --server.headless true` → `/_stcore/health` returns `ok`; `/` returns HTTP 200.
- The demo uses deterministic synthetic data (19 fictional issuers; the synthetic CIK range is `0099000101–0099000199`). Per UI report §2.4 it labels itself as synthetic, disables SEC links for synthetic filings and refuses refresh requests in demo mode. Those behaviours were not individually re-tested here.
- The app's socket guard is tested: 22 end-to-end flows run with network connections patched to fail.
- It can be presented, reviewed for UX, and shown with its screenshots (`docs/ui/screenshots/`).

**Caveat:** the demo must be presented from the UI branch as-is or from a branch that does not change the `cii` namespace. If it is ever merged to `main` before the architecture line, expect the same three conflicts again.

### 10.2 Cannot be staged without live CII integration

- Any live research answer, citation, or financial figure. The demo answers are templates over synthetic passages. The UI's own claim is that there is no LLM, retrieval index, database or SEC data (report §9.1).
- Any `CII_SERVICE_MODE=live` path. It raises `ServiceModeError` by design.
- Any SEC, IIT, Qdrant or PostgreSQL interaction. The architecture branch's preflight can check provider reachability, but that needs live HTTPS calls and governance approval, which this review did not run.
- Chat persistence and session restoration (J §3).
- Admin, jobs and refresh requests (D-22 open; no job queue).
- Anything labelled as real SEC data. Stakeholder materials must keep the synthetic labels.

---

## 11. Verification log

### 11.1 Read-only git operations (no ref was written)

| Command | Result |
|---|---|
| `git fetch origin --prune` | Refs updated; a remote-tracking ref for a deleted remote branch was pruned. No local branch changed. |
| `git rev-parse` on the three refs | As in §1.1 |
| `git merge-base`, `--is-ancestor`, `rev-list --left-right --count` | `b199ec4`; `b199ec4` ancestor of both; 1 / 73 |
| `git show --name-status`, `git diff --name-status`, `numstat` | UI 76 paths (75 A, 1 M), +11,837 / −0. ARCH 24 paths (22 A, 2 M), +7,274 / −4 |
| `git merge-tree --write-tree --name-only --messages` (ARCH, UI) | Exit 1 (conflicts). Conflicts: `README.md` (content), `cii/__init__.py` (add/add), `pyproject.toml` (add/add). All other paths merged cleanly |
| `git ls-tree`, `git cat-file -e` | Overlap verified |
| `git log -- <path>` | `SHA256SUMS.json` changed on ARCH in commit `859f128` |
| GitHub MCP `list_pull_requests` (read-only, all states) | PR list as in §1.4 |

### 11.2 Isolated executions (scratch exports via `git archive`; no ref written)

| Check | Environment | Result |
|---|---|---|
| `uv sync --locked` | UI export | Success |
| `uv lock --check` | UI export | "Resolved 46 packages" |
| `uv run pytest` | UI export | 219 passed |
| `uv run ruff check .` | UI export | All checks passed |
| `uv run ruff format --check .` | UI export | 69 files already formatted |
| `cd architecture-design/v0.9.3 && uv run --project <ui> python -m pytest -q tests` | UI environment | 847 passed, 130 skipped (skips: `CII_TEST_PG` not set) |
| `uv venv` + `uv pip install -e ".[dev]"` | ARCH export | Success |
| `python -m pytest` | ARCH export | 18 passed |
| `python -m ruff check cii tests` | ARCH export | All checks passed |
| `python -m pytest` (architecture-design) | ARCH environment | **2 collection errors** (`No module named 'yaml'`) |
| `uv venv` + `uv pip install -e ".[dev]"` with UI `pyproject.toml` | UI export | Installs; **`No module named pytest`** |
| Overlay: ARCH `cii/config.py`, `cii/preflight.py`, `tests/test_config.py`, `tests/test_preflight.py` into UI export; `uv run --locked pytest` | Scratch overlay | **1 failed, 238 passed**: `test_no_network_database_or_model_clients[cii/preflight.py]` (`preflight.py imports urllib.request`) |
| `uv run streamlit run app/main.py --server.headless true --server.port 8599` | UI export | `/_stcore/health` → `ok`; `/` → HTTP 200. Process stopped after check |
| `git archive` of the three refs | Scratch | Exports used for all isolated runs |

### 11.3 Not executed (deliberately)

- `python -m cii.preflight` on the ARCH branch. It performs live HTTPS requests to IIT, Qdrant and SEC, which this review was not authorised to make.
- Any live provider, database, Qdrant or SEC call.
- Browser screenshots and the visual checks in UI report §8.
- Any merge, rebase, cherry-pick, force push, PR retargeting, or write to the UI or architecture branches.

---

## Appendix A. UI branch path inventory (`accf63d` vs `b199ec4`)

```
A .streamlit/config.toml
M README.md
A app/__init__.py
A app/components/__init__.py
A app/components/answer.py
A app/components/badges.py
A app/components/context_panel.py
A app/components/evidence.py
A app/components/finance_ui.py
A app/components/format.py
A app/components/nav.py
A app/components/safe.py
A app/components/shell.py
A app/components/state.py
A app/components/theme.py
A app/main.py
A app/pages/1_catalogue.py
A app/pages/2_issuer.py
A app/pages/3_research.py
A app/pages/4_financials.py
A app/pages/5_sources.py
A app/pages/6_comparison.py
A app/pages/7_history.py
A app/pages/8_settings.py
A app/pages/__init__.py
A app/theme/base.css
A app/theme/components.css
A app/theme/tokens.css
A cii/__init__.py
A cii/app_services/__init__.py
A cii/app_services/api.py
A cii/app_services/bundle.py
A cii/app_services/demo/__init__.py
A cii/app_services/demo/dataset.py
A cii/app_services/demo/metrics.py
A cii/app_services/demo/policy.py
A cii/app_services/demo/research.py
A cii/app_services/demo/services.py
A cii/contracts/__init__.py
A cii/contracts/agent.py
A cii/contracts/answers.py
A cii/contracts/app_views.py
A cii/contracts/calc.py
A cii/contracts/citations.py
A cii/contracts/enums.py
A cii/contracts/errors.py
A cii/contracts/facts.py
A cii/contracts/filing.py
A cii/contracts/ids.py
A cii/contracts/issuer.py
A cii/contracts/sec_links.py
A cii/contracts/warning_texts.py
A docs/ui/UI-01_IMPLEMENTATION_REPORT.md
A docs/ui/screenshots/desktop-catalogue.jpg
A docs/ui/screenshots/desktop-comparison.jpg
A docs/ui/screenshots/desktop-financial-analysis.jpg
A docs/ui/screenshots/desktop-issuer-details.jpg
A docs/ui/screenshots/desktop-research-empty.jpg
A docs/ui/screenshots/desktop-research-industry-answer.jpg
A docs/ui/screenshots/desktop-research-metric-answer.jpg
A docs/ui/screenshots/desktop-settings-status.jpg
A docs/ui/screenshots/mobile-research-answer.jpg
A docs/ui/screenshots/tablet-research-answer.jpg
A pyproject.toml
A tests/__init__.py
A tests/conftest.py
A tests/e2e/__init__.py
A tests/e2e/test_app_flows.py
A tests/unit/__init__.py
A tests/unit/test_architecture.py
A tests/unit/test_contracts.py
A tests/unit/test_demo_metrics.py
A tests/unit/test_demo_services.py
A tests/unit/test_safe_rendering.py
A tests/unit/test_theme.py
A uv.lock
```

## Appendix B. Scratch artefacts (not committed)

Scratch exports, virtual environments and logs were created under the session scratchpad (`/tmp/claude-0/-home-user-us-chemical-industries-intelligence/7e6c4f0e-e45b-5185-8c39-82660dc7aeae/scratchpad/`): `ui/`, `arch/`, `base/`, `sim/`, `ci-ui-venv/`, `streamlit-run.log`, `merge-tree-arch-ui.txt`. None of these is part of the repository.
