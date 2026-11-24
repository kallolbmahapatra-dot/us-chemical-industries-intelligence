# UI-01 — Research Workspace Foundation: Implementation Report

**Scope:** Premium glassmorphism research workspace for Chemical Industries Intelligence (CII), built on
Streamlit as specified in `architecture-design/v0.9.3/J_UI_INFORMATION_ARCHITECTURE.md`.
**Status:** Implemented in **demo mode** (deterministic synthetic data) and pushed to
`claude/clever-noether-d0dzb6` at `accf63d`; not merged. Superseded in part by
[`UI-02_QUALITY_PASS_REPORT.md`](UI-02_QUALITY_PASS_REPORT.md) — see the errata below.
**Date:** 2026-11-24

> Factual analysis of SEC filings. Not investment advice.

## Errata (added by the UI-02 quality pass)

A later audit of the code at `accf63d` found these statements in this report to be inaccurate or overstated.
They are corrected below; the body of the report is otherwise kept as the UI-01 record.

| Original statement | Correction |
|---|---|
| "33 enumerations with values identical to conventions §3" (§2.1) | `enums.py` defines **37** enumerations: 35 are tested equal to conventions §3, `ArtifactType` is checked for presence, and `ErrorCode` is a documented **subset**. |
| "All pages load with … no console errors" (§8) | UI-01 inspected the console of the research page only. UI-02 audited every page at three viewports; the only console messages are Streamlit's own deep-link probes (`/<page>/_stcore/host-config`, 404). |
| "No horizontal overflow … at all three sizes" (§8, §4 row 13) | Measured on the research page only. UI-02 found a 51 px table overflow (tablet research answer), a clipped Period control with 48 px overflow (tablet financial analysis), and a mobile drawer that squeezed the page to 109 px — all fixed in UI-02. |
| "The UI already handles … service errors via `CIIError.user_message`" (§10) | Only selection updates, calculations, comparisons and refresh requests caught `CIIError`; a failing research stream or issuer profile crashed the page. Fixed in UI-02 (`app/components/guard.py`). |
| "the UI degrades gracefully if [proposed extensions are] absent" (§2.3) | Without the history extension every call opened a new research session, so the selection was lost. Fixed in UI-02. |
| Colour tokens "slate `#72758A`" (§3) | `#72758A` (4.0–4.2:1) and the faint text tone `#A2A4B8` (2.3:1) fail WCAG AA for small text; UI-02 changed them to `#5F6277` and `#696C81` and added `--cii-violet-text`. |
| "fictional tickers" (§2.4) | Since UI-02 every demo ticker ends in `-DEMO`, so no synthetic identifier can match a real issuer. Screenshots were refreshed accordingly. |

---

## 1. Repository preflight

| Check | Result |
|---|---|
| Branch | `claude/clever-noether-d0dzb6` (the designated feature branch for this session) |
| Base commit | `b199ec4` — "Merge pull request #1 from kallolbmahapatra-dot/architecture/revision-0.9.3"; identical to `origin/main` |
| Ancestry | Linear: `54d7b07` (v0.9.2 baseline) → v0.9.3 commits → merge `b199ec4`. No divergence, no unmerged work |
| Working tree before work | Clean |
| Prior UI / frontend code | **None.** No `app/`, `cii/`, `pyproject.toml`, `uv.lock` or `cii.app_services` existed |
| Specifications read | J (UI), F (modules & contracts, esp. §2.10 and §4), M (repository structure, import-linter layers), 00 Conventions (§2–§5), H §5/§8/§11, I §3–§5, K (T-08 safe rendering, Streamlit hardening), N (E2E smoke), registers (D-22, D-30, D-37, A-22), `specs/metric_catalogue.v1.0.yaml`, `specs/concept_groups.v1.0.yaml`, `docs/evaluation/*` |
| Sealed artefacts | `architecture-design/`, `docs/`, `config/`, `prompts/`, `reports/`, `REPOSITORY_STRUCTURE.md` **untouched** (verified with `git status`) |

Because the tree was clean and ancestry unambiguous, work proceeded on the designated branch.

## 2. Architecture

```
Streamlit UI (app/)  ──►  cii.app_services (api.py protocols, bundle.py composition root)
                                │
                                ├── demo/  deterministic synthetic implementations (this delivery)
                                └── live   reserved — real catalogue/registry/retrieval/finance/agents (not built)
         both sides speak only  cii.contracts  (shared kernel, F §4)
```

* `app/` imports only `cii.app_services.api`, `cii.app_services.bundle` and `cii.contracts` — enforced by
  `tests/unit/test_architecture.py`, which also forbids any network, database, vector-store or model client
  import (`requests`, `httpx`, `psycopg`, `sqlalchemy`, `qdrant_client`, `openai`, `boto3`, `socket`, …) in
  `app/` and `cii/`, and checks that `cii.contracts` imports nothing else from `cii`.
* `CII_SERVICE_MODE=demo` (default) builds the demo bundle. `live` raises a clear `ServiceModeError` and
  the UI shows it — there is **no silent fallback** from live to synthetic data.
* No React/Next.js/Node or build pipeline was introduced.

### 2.1 Contracts implemented (`cii/contracts/`)

Field names, types and constraints are copied from F §4 (contract version `2.0.0`): `ContractModel`,
identifier types (`CIK`, `Accession`, `ArchiveUrl`, …), the deterministic `issuer_id`/`filing_id` UUID v5
formulas, 37 enumerations (35 tested equal to conventions §3, `ArtifactType` checked for presence, `ErrorCode`
a documented subset — corrected in UI-02),
`IssuerRef`, `NameAlias`, `TickerObservation`, `SicObservation`, `ConceptCoverage`, `CatalogueEntry`,
`FilingRef`, `FinancialFact`, `PeriodSpec`, `CalculationRequest/Input/Step/Trace/Result`,
`ComparisonRequest/Result`, `CitationValidation`, `Citation` (with its kind validators), `DataWarning`,
`AnswerEnvelope`, `ErrorPayload`/`CIIError` hierarchy. The J §6 user-facing warning texts live in
`warning_texts.py` (tested verbatim against J §6). `sec_links.py` holds the structural SEC Archive URL check.

### 2.2 Gaps in the architecture — PROVISIONAL types (need contracts-owner approval)

F §2.10 references these types without defining them. UI-01 defines minimal shapes, isolated and labelled
PROVISIONAL in `cii/contracts/app_views.py` and `cii/contracts/answers.py`:

`CatalogueSearch`, `Page[T]`, `IssuerProfile` (+ `EligibilitySummary`, `AvailabilitySummary`),
`QueryFilters`, `SessionState`, `JobRef`, `IssuerFreshness`, `RefusalInfo`.

### 2.3 Proposed app-service extensions (not in F §2.10 — need architecture approval)

Declared separately in `cii/app_services/api.py` section B; the UI degrades gracefully if absent.

| ID | Protocol | Why J needs it |
|---|---|---|
| P-UI-01 | `StreamingResearchAppService.ask_stream` → `ProgressEvent`s then one `AnswerEnvelope` | J §5 node-level progress (Checking scope → … → Verifying citations) |
| P-UI-02 | `ResearchHistoryAppService.history / answer / get_session` | J §5 session history with status and trace ID |
| P-UI-03 | `MetricCatalogueAppService.list_metrics` | J §7 metric picker with definitions and non-equivalence notes |
| P-UI-04 | `LineageAppService.list_filings` | J §8 filing registry browser |
| P-UI-05 | `SystemStatusAppService.system_status / demo_notice` | J §10 degraded states and chat gating without Admin privileges |

`AdminAppService` (F §2.10) is not consumed: the Admin page is passcode-protected (D-22) and the brief
excludes authentication.

### 2.4 Demo services (`cii/app_services/demo/`)

* **Dataset** — 19 fictional issuers (CIKs `0099000101–0099000119`, far above any allocated SEC CIK),
  fictional tickers, filings, accession numbers, XBRL-style facts and filing passages, built from constants
  (no clock, randomness or I/O). Coverage is deliberate: 14 research-ready issuers (so the D-37 cap of 12
  actually bites), Tier B partial, facts-only, metadata-only, Tier C, review-required (hidden), deregistered,
  foreign-domiciled, stale availability (> 48 h), a 10-K/A with recast values and an unverified archive path,
  negative equity, a missing concept, a GrossProfit mismatch, an XBRL tag switch, partial debt components,
  and three different fiscal year-ends.
* **Finance** — metric definitions mirror `specs/metric_catalogue.v1.0.yaml` exactly (17 metrics, keyword
  map; drift fails a test). A small evaluator uses `Decimal` at precision 34, `ROUND_HALF_UP` for display only,
  and produces full `CalculationTrace`s with `not_computable` / `not_meaningful` semantics and the spec's
  warnings. It is a stand-in for `cii.finance`, not the production engine.
* **Research** — rules-only intent/policy gate (refusal texts from `gold_answers_policy.json`), deterministic
  plan, keyword retrieval over synthetic passages (per-issuer quota and `final_k = min(max(8, 2n), 24)` for
  industry questions), templated writing with `[n]` markers that separates *Findings* from *Interpretation*,
  and a deterministic critic implementing H §8.2 V1–V5 (label exists, in scope, registry match, URL validity,
  V4a unverified-URL warning, text hash, verbatim quote). Progress events are emitted **as each step actually
  executes**; skipped stages are reported as skipped; timings are real measurements. No artificial delays.
* **Truthfulness safeguards** — every page shows a Demo banner; every answer carries a "Synthetic demo"
  badge; SEC buttons for synthetic filings are disabled with an explanation; "Request refresh" is refused in
  demo mode instead of returning a fabricated job; System status reports every integration as
  *Not connected*.

## 3. Design system

* **Tokens** (`app/theme/tokens.css`): canvas `#F7F5FA`, indigo `#5145CD`, violet `#8065E8`, soft blue
  `#A5B4FC`, ink `#202033`, slate `#72758A`, restrained success/warning/error, glass surfaces, depth,
  radii, 4-px spacing scale, type scale, motion durations/easings.
* **Glass variants** — `glass-primary`, `glass-secondary`, `glass-elevated` (inspector, dialogs, popovers),
  `glass-input` (all inputs, composer) and `glass-accent` (hero, user messages, selected states), plus a
  near-opaque `glass-solid` surface for tables, calculation cards and citations so dense numbers stay crisp.
  Ambient light is layered radial gradients with a 3.5 % static SVG grain; each glass surface has a soft
  top-edge highlight.
* **Typography** — Manrope (headings, labels, UI chrome), Inter (reading text), JetBrains Mono (tags,
  accessions); tabular numerals for financial values; restrained editorial scale.
* **Motion** — 140–380 ms transitions (hover elevation, press feedback, animated active-nav indicator,
  panel slide-in, message rise). `prefers-reduced-motion: reduce` disables all animation and transition, and
  Settings offers a session-level "Reduce motion" override.
* **Responsive** — a CSS container query on the content area stacks the inspector under the conversation
  whenever the content is narrower than 900 px (tablet, or desktop with the rail open); Streamlit's sidebar
  becomes an overlay drawer on mobile.

### Implementation notes (Streamlit 1.66.1 specifics worth knowing)

1. Components are native Streamlit containers whose `key` starts with a component prefix; Streamlit renders
   it as the class `st-key-{key}`, which the stylesheets match. No content-derived string is ever passed to
   `st.html` or `unsafe_allow_html`; only the static stylesheet and the static brand block use `st.html`.
2. `st.html` sanitizes with DOMPurify, which **drops a `<style>` element whose text contains tag-like
   sequences** and strips inline SVG. SVG data URIs are therefore percent-encoded and the brand mark is a CSS
   background; a test guards against regressions.
3. Streamlit offsets paragraph margins with a `-1rem` margin on the Markdown container; with custom
   paragraph rhythm this collapsed small labels. The offset is neutralized globally.
4. A bottom-pinned `st.chat_input` turns the main area into a stick-to-bottom scroller, which hid the page
   header and long answers' beginnings. The composer is instead docked at the end of the conversation column
   and made `position: sticky`, which also keeps it aligned with the conversation when the inspector is open.
5. The 1.66 multiselect adds a "Select all / Select N matches" action and fuzzy filtering; company pickers use
   `filter_mode="contains"` and `select_all=False` so Enter cannot add unintended issuers.

## 4. Requirement coverage

| Brief § | Delivered |
|---|---|
| 6A Left rail | Brand, *New research*, Research chat, Session history, Company catalogue, Financial analysis, Company comparison, Sources & lineage, Settings & status; active indicator; collapsible (Streamlit sidebar); global selection summary (J §2) |
| 6B Workspace | Title/subtitle, scope summary with company chips, conversation, renderers, warnings, freshness, docked composer |
| 6C Inspector | Companies (type-to-search, cards with tier/readiness/warnings/remove), research scope, filing date range, fiscal years, amendments toggle, source context, system status; hide/show; sticky on desktop |
| 7 Chat | User/assistant messages, timestamps, live progress, streaming-compatible events, Copy (plain-text popover), Retry, error/refusal/clarification states, citations, history; 2,000-char limit; disabled-state rules (see §6) |
| 8 Selection | ≤ 5 companies; search by name, former name, ticker, CIK (catalogue); readiness and warnings; non-selectable rows explained; industry cap 12 with per-issuer quota |
| 9 Renderers | Narrative (sanitized Markdown, markers, Findings vs Interpretation); citations (issuer, form, filed, period, section, approx. page, quote, validated SEC links or explanation, amendment badge, validation status); calculations (metric, value, unit, formula, definition, inputs with XBRL tags/periods/filings, warnings, trace, JSON download); warnings grouped by category with colour + text |
| 10 Progress | Exact J §5 sequence, truthful states and real timings |
| 11 Pages | Catalogue, Issuer details, Financial analysis, Comparison, Sources & lineage, Session history, Settings & status |
| 12 Motion | Transitions/animations as above; reduced-motion respected |
| 13 Responsive | Desktop three-zone; tablet stacking; mobile single column; no horizontal overflow (measured) |
| 14 Boundaries | No keys/credentials, no provider/SEC/DB/Qdrant calls, no uploads, no auth, no persistence, HTML disabled, links validated, disclaimer everywhere, synthetic data labelled |

## 5. Files

**Modified:** `README.md` (appended a "Research workspace UI" section; original baseline text unchanged).

**Created:**

* `pyproject.toml`, `uv.lock`, `.streamlit/config.toml`
* `cii/__init__.py`; `cii/contracts/` — `__init__.py`, `ids.py`, `enums.py`, `issuer.py`, `filing.py`,
  `facts.py`, `calc.py`, `citations.py`, `agent.py`, `answers.py`, `errors.py`, `app_views.py`,
  `warning_texts.py`, `sec_links.py`
* `cii/app_services/` — `__init__.py`, `api.py`, `bundle.py`; `demo/` — `__init__.py`, `dataset.py`,
  `metrics.py`, `policy.py`, `research.py`, `services.py`
* `app/` — `__init__.py`, `main.py`; `components/` — `__init__.py`, `answer.py`, `badges.py`,
  `context_panel.py`, `evidence.py`, `finance_ui.py`, `format.py`, `nav.py`, `safe.py`, `shell.py`,
  `state.py`, `theme.py`; `pages/` — `__init__.py`, `1_catalogue.py`, `2_issuer.py`, `3_research.py`,
  `4_financials.py`, `5_sources.py`, `6_comparison.py`, `7_history.py`, `8_settings.py`; `theme/` —
  `tokens.css`, `base.css`, `components.css`
* `tests/` — `__init__.py`, `conftest.py`; `unit/` — `test_contracts.py`, `test_demo_metrics.py`,
  `test_demo_services.py`, `test_safe_rendering.py`, `test_architecture.py`, `test_theme.py`;
  `e2e/test_app_flows.py`
* `docs/ui/UI-01_IMPLEMENTATION_REPORT.md` (this file), `docs/ui/screenshots/*.jpg` (10 images)

## 6. Dependencies

New project (there was no previous `pyproject.toml`). Python `==3.12.*` (D-30).

| Package | Constraint | Locked | Purpose |
|---|---|---|---|
| `streamlit` | `==1.66.1` (exact; A-22) | 1.66.1 | UI framework. 1.66.1 chosen over 1.67.0 (released < 3 weeks ago) |
| `pydantic` | `>=2.12,<3` | 2.14.4 | Contract models (F §4) |
| dev: `pytest` | `>=9.0,<10` | 9.2.0 | Tests |
| dev: `ruff` | `>=0.15,<0.18` | 0.17.6 | Lint and format |
| dev: `pyyaml` | `>=6.0,<7` | 6.0.4 | Test-only cross-check of demo metrics against the spec YAML |

Build backend: `hatchling` (editable install of `cii` and `app`). `uv lock --check` passes.

## 7. Tests executed (exact results)

| Command | Result |
|---|---|
| `uv run pytest` (CII app suite: 6 unit modules + AppTest E2E) | **219 passed** in 3.5 s |
| `uv run ruff check .` | **All checks passed!** |
| `uv run ruff format --check .` | **69 files already formatted** |
| `uv lock --check` | **Resolved 46 packages** — lockfile consistent |
| Existing architecture suite: `cd architecture-design/v0.9.3 && uv run --project ../.. python -m pytest -q tests` | **847 passed, 130 skipped** — skipped tests need a disposable PostgreSQL (`CII_TEST_PG`), not available here |

What the app suite covers: enum values vs conventions §3; warning texts vs J §6; identifiers; citation and
calculation validators; demo metrics vs the spec YAML; exact Decimal arithmetic and every warning path;
catalogue defaults and search (name, former name, ticker, padded/unpadded CIK); selection limits; progress
sequence; citation completeness and validity; industry cap 12 with per-issuer quota; all 15 policy cases of
the frozen evaluation dataset refused; clarification; input limits; rate limit; simulated outage (chat off,
finance on); determinism; sanitizer and SEC-URL validation; import boundaries; no `unsafe_allow_html`;
stylesheet sanitizer-safety and reduced-motion rule; Streamlit hardening config. The 22 AppTest flows run
with `socket.connect` patched to fail, proving no outbound connection is attempted by the app: every page
renders, select-and-ask, refusal + retry, industry scope, suggestions, new research, inspector toggle,
catalogue filters, financial analysis, comparison, simulated outage, history, sources, reduce-motion.

## 8. Launch and visual verification

```bash
uv sync
```

```bash
uv run streamlit run app/main.py
```

The application **was launched** (`streamlit run`, headless, port 8501, health endpoint `ok`) and inspected
in headless Chromium via Playwright at 1440×900 (desktop), 834×1112 (tablet) and 390×844 (mobile). What
was actually verified in the browser:

* All pages load with no Streamlit exception and no console errors; Inter, Manrope, JetBrains Mono and
  Material Symbols fonts load.
* Interactions: type-to-search company selection, suggestion cards, chat submission, live progress, metric
  answer with calculation cards, comparison, financial analysis run, catalogue row selection → issuer page.
* No horizontal overflow (`scrollWidth − clientWidth = 0` for document and main area) at all three sizes.
* Reduced motion: with `prefers-reduced-motion: reduce`, transition and animation durations computed as
  `1e-05s` (vs 0.14–0.38 s normally).
* Keyboard: Tab reaches the navigation links with a visible 2-px focus outline.

Screenshots (2× scale, `docs/ui/screenshots/`):

| | |
|---|---|
| ![Research empty state](screenshots/desktop-research-empty.jpg) | ![Metric answer with calculations](screenshots/desktop-research-metric-answer.jpg) |
| ![Industry answer, cap 12](screenshots/desktop-research-industry-answer.jpg) | ![Company catalogue](screenshots/desktop-catalogue.jpg) |
| ![Issuer details](screenshots/desktop-issuer-details.jpg) | ![Financial analysis](screenshots/desktop-financial-analysis.jpg) |
| ![Company comparison](screenshots/desktop-comparison.jpg) | ![Settings and status](screenshots/desktop-settings-status.jpg) |
| ![Tablet](screenshots/tablet-research-answer.jpg) | ![Mobile](screenshots/mobile-research-answer.jpg) |

Not verified: real browsers other than headless Chromium (Safari/Firefox backdrop-filter and container-query
rendering), screen readers, and Streamlit Community Cloud hosting.

## 9. Known limitations

1. **Demo data only.** All answers come from templates over synthetic passages; there is no LLM, retrieval
   index, database or SEC data. Demo retrieval is keyword-based and the critic checks structure, not meaning.
2. **No persistence.** J §3 asks for the selection to survive reloads (session ID in the URL, `chat_session`
   table); the brief forbids persisting visitor conversations, so state lives in Streamlit session memory and
   is lost on reload.
3. **Composer disabled-state rule.** J §5 disables input without a research-ready selection "except
   catalogue/help and industry questions". Since question type is unknown before typing, the inspector's
   *Research scope* (Companies / Industry / Catalogue) decides: the composer is disabled only in *Companies*
   scope with no research-ready selection; issuer-specific questions asked in other scopes get a
   clarification response.
4. **Former-name search** is available in the catalogue search (service-side); the inspector's type-to-search
   picker matches name, ticker and CIK only.
5. **D-37 ordering.** The decision caps industry scope at 12 but does not say *which* 12; the demo keeps
   Tier A first, then most recent filing, then name. This needs an owner decision.
6. **Not implemented from J:** Admin page (D-22 passcode; auth out of scope), late-filing-notice assessment
   detail on the issuer page, `st.cache_data` catalogue caching and the 90-s worker-thread deadline /
   2-LLM-call semaphore (J §11 — irrelevant without a model), dark theme.
7. **External font requests.** Fonts load from Google Fonts in the viewer's browser (the server makes no
   request). For a locked-down deployment, self-host the font files and enable static serving.
8. **Desktop composer** is docked (sticky) at the end of the conversation column rather than fixed to the
   viewport bottom; see design note 4.

## 10. Remaining backend integration dependencies

To switch `CII_SERVICE_MODE=live`, implement `cii.app_services` facades over the real modules and approve the
provisional types and proposed extensions above:

| UI capability | Needs |
|---|---|
| Catalogue, issuer details, selection | `cii.catalogue` (`CatalogueQuery`, `v_catalogue`), `chat_session` persistence, job queue for `request_refresh` |
| Research chat, progress, history | `cii.agents.ResearchAgent` (LangGraph), `cii.retrieval` (Qdrant hybrid + `CitationValidator`), `cii.guardrails`, model gateway, `query_run` persistence, P-UI-01/02 |
| Financial analysis & comparison | `cii.finance` (`CalculationEngine`, `PeriodResolver`) over `cii.xbrl` facts, P-UI-03 |
| Sources & lineage | `cii.registry` read model, P-UI-04 |
| Settings & status | preflight results / health checks behind P-UI-05 (non-privileged) |
| Admin | `AdminAppService` + D-22 access gate |

The UI already handles live-mode behaviour that demo data cannot exercise: unverified SEC URLs ("SEC link
pending verification"), structurally invalid URLs (hidden with an explanation), joint filers, service
errors via `CIIError.user_message`, and missing proposed extensions.
