# UI-02 — Quality pass: accessibility, responsive layout, resilience and state

**Scope:** Improve the existing CII Streamlit workspace (UI-01) — defects with reproducible evidence first, no
redesign. **Status:** synthetic-data UI demonstration only. Not production-ready: integrations, security review,
access control (D-22) and deployment are not approved or implemented.
**Branch:** `claude/clever-noether-d0dzb6` · **Base:** `accf63d` · **Date:** 2026-11-24

> Factual analysis of SEC filings. Not investment advice.

## 1. Initial state

| Check | Result |
|---|---|
| Branch / HEAD | `claude/clever-noether-d0dzb6` at `accf63d` (parent `b199ec4` = `origin/main`) |
| Upstream | `origin/claude/clever-noether-d0dzb6` at `accf63d`; 0 ahead / 0 behind; working tree clean |
| Existing UI | present (`app/`, `cii/app_services/`, `cii/contracts/`, tests, docs) |
| Baseline tests | app suite **219 passed**; ruff clean (format check: 69 Python + Markdown files); `uv lock --check` OK; architecture-package suite **847 passed, 130 skipped** (DB tests need `CII_TEST_PG`) |
| Other remote branches | 16 other branches exist (not modified). `feat/pr5-integration-persistence-foundation` and `feat/m8-agent-skeleton-json-extraction` each define their own `cii/contracts/` (`base.py`, `enums.py`, `errors.py`, `ids.py`, …) and `pyproject.toml`/`uv.lock` — see §7 |
| Read-only UI architecture audit | No other session was reachable, so its baseline could not be confirmed. Shared contracts (`cii/contracts/`), the service protocols (`cii/app_services/api.py`), the composition root (`bundle.py`), `pyproject.toml`, `uv.lock` and `.streamlit/config.toml` were therefore **left untouched** in this pass (verified with `git diff`) |

## 2. Method

1. Re-ran all suites at `accf63d` and checked UI-01 report claims against the code (§3).
2. Launched the app and audited **9 page states × 3 viewports** (1440×900, 834×1112 with the rail open, 390×844)
   with Playwright: Streamlit exceptions, console errors, page and main-area horizontal overflow, elements beyond
   the viewport, and an **axe-core 4.10.2** scan (WCAG 2.0/2.1 A and AA rules). The session selects two companies,
   asks a metric question, runs financial analysis and comparison, then visits every page.
3. Keyboard Tab-order audit; accessible names read from Chromium's accessibility tree (CDP); WCAG contrast computed
   for every text token on every light surface.
4. Reproduced suspected defects in Streamlit `AppTest` (injected failing services) and compared layout behaviour
   with an unstyled stock-Streamlit probe app.

Playwright and axe-core ran from a scratch directory; they are not project dependencies.

## 3. UI-01 report vs code

| UI-01 claim | Finding |
|---|---|
| 33 enumerations | 37 (35 tested equal to conventions §3; `ArtifactType` presence; `ErrorCode` subset) |
| No console errors on any page | only the research page had been checked |
| No horizontal overflow at three sizes | only the research page had been measured; tablet overflows existed |
| Service errors handled via `CIIError.user_message` | true only for selection, calculations, comparison, refresh |
| Graceful degradation without proposed extensions | false without the history extension (new session on every call) |
| Header "not pushed" | outdated (pushed at `accf63d`) |

The UI-01 report now carries an errata section with these corrections.

## 4. Defects fixed (prioritized, with evidence)

| # | Sev. | Defect | Evidence before | After |
|---|---|---|---|---|
| D1 | High | Mobile: opening the menu drawer squeezed the page into a 109 px column (CSS forced `position: relative` on Streamlit's main area, defeating its mobile overlay) | main width 109 px with drawer open; stock Streamlit 390 px | 390 px at x = 0 (overlay); grain moved into the background layers; test guard |
| D2 | High | A `CIIError` from the research stream or `catalogue.profile` crashed the page to Streamlit's generic error; 7 other service calls unguarded | reproduced in AppTest (`ModelError` → "This app has encountered an error") | all UI → service calls go through `guard.service_call` (shows `user_message`, returns a fallback); the research run also catches unexpected errors, logs them and shows a generic message with Retry; 7 resilience tests |
| D3 | High | Text contrast below WCAG AA: faint `#A2A4B8` 2.3:1 (per-answer disclaimer, timestamps, placeholders, rail labels), muted `#72758A` 4.0–4.2:1, violet eyebrows 3.9:1, caption code 2.3:1, skipped-stage chip dimmed to ~3:1 | computed ratios; axe `color-contrast` on caption code | muted `#5F6277` (≥ 5.2:1), faint `#696C81` (≥ 4.5:1), new `--cii-violet-text` `#6A4FD8` (≥ 4.9:1), warning `#8A5A10`, success `#276E52`, caption-code override, no opacity dimming; ratios asserted in `test_styles.py` |
| D4 | Med. | Icon-only buttons announced as "close icon" / "right_panel_close icon"; the remove button did not name the company | CDP accessible names | "Remove Meridian Polymers Corp. from the selection", "Hide the research context panel" (label visually hidden, icon via CSS with empty alt text); AST test: no empty button labels |
| D5 | Med. | Tablet: calculation-input tables overflowed the column by 51 px | main `scrollWidth − clientWidth = 51` | cells may break long tokens (`overflow-wrap: anywhere`): 0 px |
| D6 | Med. | Tablet: the Period control was clipped — "Latest quarter" / "As of date" hidden; 48 px overflow | screenshot + overflow 48 px | controls stacked and segmented controls wrap: all options visible, 0 px |
| D7 | Med. | Mobile: tables made horizontally scrollable were not keyboard-focusable | axe `scrollable-region-focusable` (serious) | scroll regions removed (D5 fix); 0 violations |
| D8 | Low | Streamlit's focusable main region had no visible focus indicator | keyboard audit | inset 2 px outline on `:focus-visible` |
| D9 | Low | Mobile catalogue KPI/toggle labels clipped | audit | symptom of D1; none after the fix |
| D10 | Low | Rail demo badge truncated ("Demo mode · synthetic…") | screenshots | "Demo · synthetic data" fits |
| D11 | Med. | Without the proposed history extension, `state.research_session()` opened a new session on every call (selection lost) | code review | last `SessionState` from the F §2.10 calls is reused; AppTest with every extension absent |
| D12 | Med. | A failed comparison left the previous comparison on screen below the error; results on both finance pages stayed after inputs changed with no indication | code review + AppTest | failure clears the result; results carry their inputs and show "inputs changed … select Calculate/Compare to update" |
| D13 | Low | Finance period controls hard-coded demo dates (FY2026–2024, as-of 2026-06-30) in UI code | code review | derived from the services' catalogue date |

### Improvements (optional, done)

* **Synthetic-data safeguard:** every demo ticker now ends in `-DEMO` (e.g. `MRDP-DEMO`), so — together with the
  unallocated CIK range — no synthetic identifier can match a real issuer; the demo notice says so; test added.
* Loading states: `st.spinner` around catalogue, issuer, lineage, calculation and comparison calls (Streamlit
  shows it only after 0.5 s, so fast demo calls do not flash).
* Picker hint once companies are selected; five redundant "Help" tooltip buttons removed from the inspector's
  status rows (details remain on Settings), cutting unlabelled tab stops.
* `docs/ui/DEVELOPMENT.md` (setup, conventions, tests, browser checks, troubleshooting); README links.

### Audit summary (27 page states)

| Metric | Baseline (`accf63d`) | After |
|---|---|---|
| axe WCAG 2.1 AA violations | 1 rule (`scrollable-region-focusable`, mobile) + contrast/name defects found manually | **0** |
| Page / main-area horizontal overflow | 0 / **2 states** (51 px, 48 px) | 0 / **0** |
| Streamlit exceptions | 0 (in the happy path; crashes reproduced with failing services) | 0 |
| Console errors | only Streamlit deep-link probes on `/issuer` | unchanged (framework) |
| Main width with mobile drawer open | 109 px | 390 px |

## 5. Files changed

| File | Change |
|---|---|
| `app/theme/tokens.css` | WCAG-compliant text tokens; `--cii-violet-text` |
| `app/theme/base.css` | grain as background layer, no `stMain` positioning (D1); table wrapping (D5/D7); segmented-control wrap (D6); main focus ring (D8); caption-code colour (D3) |
| `app/theme/components.css` | eyebrow colour, skipped-chip style, icon-button pattern (D4), mobile table padding |
| `app/components/guard.py` (new) | `service_call` / `error_message` (D2) |
| `app/components/state.py` | guarded helpers, session reuse without the history extension (D11), `catalogue_date`, `demo_notice`, `Turn.error` |
| `app/components/answer.py` | research run error handling and error panel (D2) |
| `app/components/context_panel.py` | icon-button labels (D4), picker hints, status rows without tooltip buttons |
| `app/components/finance_ui.py` | stacked period controls with service-derived dates (D6, D13) |
| `app/components/shell.py` | badge text (D10), guarded demo notice |
| `app/pages/1_catalogue.py`, `2_issuer.py`, `3_research.py`, `4_financials.py`, `5_sources.py`, `6_comparison.py`, `7_history.py`, `8_settings.py` | guarded service calls and spinners (D2); stale-result handling (D12) |
| `cii/app_services/demo/dataset.py`, `services.py` | `-DEMO` tickers and notice text (fixtures only — no contract or protocol change) |
| `tests/unit/test_styles.py` (new) | contrast, mobile layout, overflow, focus, accessible-name guards |
| `tests/e2e/test_resilience.py` (new) | failing services, extensions absent, stale comparison |
| `tests/e2e/test_ui_behaviour.py` (new) | remove from card, picker hints, filters → service, history reopen, guidance and empty states, stale inputs, derived period options |
| `tests/unit/test_demo_services.py`, `test_demo_metrics.py`, `tests/e2e/test_app_flows.py` | `-DEMO` ticker lookups; synthetic-identifier test |
| `docs/ui/DEVELOPMENT.md` (new), `docs/ui/UI-02_QUALITY_PASS_REPORT.md` (new), `docs/ui/UI-01_IMPLEMENTATION_REPORT.md` (errata), `README.md` (links) | documentation |
| `docs/ui/screenshots/*.jpg` (refreshed), `docs/ui/screenshots/ui-02/` (new before/after images) | evidence |

## 6. Tests executed

| Command | Result |
|---|---|
| `uv run pytest` | **258 passed** (220 unit, 38 AppTest E2E) — baseline 219 |
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 75 files already formatted (Ruff 0.17 counts Python and Markdown files) |
| `uv lock --check` | Resolved 46 packages (unchanged lockfile) |
| `cd architecture-design/v0.9.3 && uv run --project ../.. python -m pytest -q tests` | 847 passed, 130 skipped (PostgreSQL-dependent tests; `CII_TEST_PG` unavailable) |
| Browser audit (Playwright + axe-core, 27 states) | results in §4 |

Not executed: real Safari/Firefox, screen readers, the PostgreSQL-backed architecture tests.

## 7. Remaining issues

1. **Mobile drawer stays open after choosing a page.** Stock Streamlit 1.66 behaviour, also with its built-in
   navigation (verified with a probe app); closing it needs custom JavaScript, which the security guard forbids.
2. **Streamlit deep-link probes** (`/<page>/_stcore/host-config`, `/health` → 404) on direct page loads; framework.
3. **Dataframe grids** (catalogue, sources, finance summary) are Streamlit's canvas-based component with limited
   screen-reader support; key values are repeated in text elsewhere (cards, calculation details).
4. Streamlit's own tooltip triggers are announced as "Help"; field help keeps its field name.
5. **Contracts overlap with other branches.** `feat/pr5-integration-persistence-foundation` and
   `feat/m8-agent-skeleton-json-extraction` add `cii/contracts/{base,enums,errors,ids}.py` and a different
   `pyproject.toml` (setuptools, project name `chemical-industries-intelligence`). Here `ContractModel` lives in
   `ids.py`, there in `base.py`. Merging will conflict and needs a deliberate reconciliation by the contracts
   owner — not attempted here (architecture-sensitive, other branches not modified).
6. Fonts load from Google Fonts in the viewer's browser; self-host for locked-down deployments.
7. Everything listed as a limitation in UI-01 still applies (synthetic data, no persistence, no Admin/auth,
   D-37 ordering undefined, composer scope rule).

## 8. Architecture approvals still required

* **PROVISIONAL contract types** (`cii/contracts/app_views.py`, `answers.py`): `CatalogueSearch`, `Page[T]`,
  `IssuerProfile`, `QueryFilters`, `SessionState`, `JobRef`, `IssuerFreshness`, `RefusalInfo`.
* **PROPOSED service extensions** P-UI-01…05 (`cii/app_services/api.py` section B). They remain proposals; the UI
  now verifiably works without them (AppTest), but the J features they back (progress, history, metric picker,
  lineage, status) need them or an approved alternative.
* **D-37** rule for choosing 12 of more research-ready issuers; **D-22** access control before any exposure.
* Reconciliation of `cii/contracts` and `pyproject.toml` with the PR5/M8 branches (§7.5).

## 9. Screenshots

Before/after (before images captured during the audit, 1×; after images 2×):

| Before | After |
|---|---|
| ![Before: drawer squeezes the page to 109 px](screenshots/ui-02/before-mobile-drawer.png) | ![After: drawer overlays the page](screenshots/ui-02/after-mobile-drawer.jpg) |
| ![Before: Period options clipped on tablet](screenshots/ui-02/before-tablet-financials.png) | ![After: all period options visible](screenshots/ui-02/after-tablet-financials.jpg) |
| Tablet calculation table — 51 px overflow (measured) | ![After: table fits the column](screenshots/ui-02/after-tablet-calculation-table.jpg) |

The ten UI-01 screenshots in `docs/ui/screenshots/` were regenerated from this build (new contrast tokens,
`-DEMO` tickers, fixed layouts).
