# CII research workspace — developer guide

The workspace is a **synthetic-data UI demonstration**. It is not production-ready: integrations, security
review, access control (D-22) and deployment are not approved or implemented.

> Factual analysis of SEC filings. Not investment advice.

## 1. Setup and run

Prerequisite: [uv](https://docs.astral.sh/uv/). It installs Python 3.12 automatically (`requires-python = "==3.12.*"`, D-30).

```bash
uv sync
```

```bash
uv run streamlit run app/main.py
```

* Run from the **repository root**. Streamlit reads `.streamlit/config.toml` from the working directory; started
  elsewhere, the theme fonts, XSRF protection, `showErrorDetails = "none"` and the hidden default navigation are
  not applied.
* `uv sync` installs the project in editable mode, which is what makes `import app…` and `import cii…` work.
  Plain `streamlit run app/main.py` without the project installed fails with `ModuleNotFoundError: app`.
* Open <http://localhost:8501>. Deep links work: `/catalogue`, `/financials`, `/comparison`, `/sources`,
  `/history`, `/settings`, `/issuer`. A full page load starts a **new** session (nothing is persisted), so the
  company selection and conversation are not kept across reloads by design.
* `CII_SERVICE_MODE=demo` (default). `live` is reserved and stops the app with an explanatory error — there is no
  silent fallback to synthetic data.

## 2. Layout of the code

| Path | Role | Notes |
|---|---|---|
| `app/main.py` | page config, theme, rail, routing (`st.navigation`, hidden) | entry point |
| `app/pages/` | one script per page (`1_catalogue` … `8_settings`; `9` reserved for Admin) | names follow M §1 |
| `app/components/` | shell, inspector, renderers, state, guards, formatting | UI only |
| `app/theme/*.css` | design tokens, base chrome, components | static CSS, injected each run |
| `cii/app_services/api.py` | **F §2.10 protocols** + PROPOSED extensions P-UI-01…05 | architecture-sensitive |
| `cii/app_services/bundle.py` | composition root (`build_services`) | architecture-sensitive |
| `cii/app_services/demo/` | deterministic synthetic implementations | fixture data only |
| `cii/contracts/` | shared kernel subset (F §4) + PROVISIONAL view types | architecture-sensitive |

`app/` may import only `cii.app_services.api`, `cii.app_services.bundle` and `cii.contracts`
(`tests/unit/test_architecture.py` enforces this and forbids network/DB/model client imports).

## 3. Conventions that matter

**Styling.** Components are native Streamlit containers with a `key` prefix (`cii-glass-primary-…`,
`cii-calc-…`, `cii-iconbtn-close-…`). Streamlit renders the key as the class `st-key-{key}`, which the stylesheets
match by prefix — so a new key that accidentally starts with an existing prefix inherits that style.

* `st.html` sanitizes with DOMPurify, which **drops a `<style>` element containing tag-like text** (`<svg`,
  `<b>`). Percent-encode SVG data URIs and never write `<…>` in CSS comments. A test guards this.
* Streamlit offsets paragraph margins with a negative margin on the Markdown container; `base.css` neutralizes it.
  Don't reintroduce margins on `p` inside small labels without checking heights.
* Do not set `position` on `[data-testid="stMain"]`: on mobile Streamlit positions it absolutely so the sidebar
  drawer overlays the page; overriding it squeezes the content to ~100 px (fixed in UI-02, guarded by a test).
* Text colours come from tokens that meet WCAG 2.1 AA (≥ 4.5:1) on every light surface; `test_styles.py`
  computes the ratios. Use `--cii-violet-text`, not `--cii-violet`, for small violet text.
* Icon-only buttons: give `st.button` a full descriptive label and a `cii-iconbtn-<icon>-…` key; the label is
  visually hidden but remains the accessible name. Never pass an empty label (a test checks every call).

**Safe rendering.** Escape data with `safe.plain()` / `safe.md_escape()` — also in `help=` tooltips, flashed
messages, badge labels and expander labels, which Streamlit renders as Markdown too; put identifiers in code spans
with `safe.code()` (escapes are literal inside code spans); sanitize service Markdown with
`safe.sanitize_answer_markdown()`. Both escaping paths neutralize Streamlit's own extensions (`:green-badge[…]`,
`:red[…]`, `::leaf`, `:material/…:` icons, `:emoji:` shortcodes) by inserting `\:` plus an invisible U+2060, so
service text can never draw a badge identical to a code-owned one (UI-03, UI-DEF-02). The answer sanitizer keeps
code verbatim, so it decides what is code exactly as the renderer will (UI-04): line separators (CR, U+2028, NEL,
VT, FF …) become `\n`, only unindented closed fences and same-line, pipe-free code spans are code, and every other
`` ` ``, `<`, `[`, `]`, `$` and `~` in answer text is escaped (they render unchanged). Check new sanitizer behaviour
with `tests/unit/test_safe_rendering.py::canonical_violations` and, for rendering questions, in Chromium with
`docs/ui/evidence/ui-04/render_probe.py`. Build trust badges only from the constants in `badges.py`.

**SEC links.** Render them only through `evidence.sec_links()`, passing the archive CIK that filing metadata
establishes: `FilingRef.archive_cik`, or for a citation `answer.citation_archive_ciks()` (the answer's calculation
`FilingRef`s plus the filing registry, P-UI-04). Never pass the cited issuer's CIK, which differs for co-registrant
filings (UI-DEF-01). No archive CIK (missing, malformed or conflicting) means no link, and a citation marked
`invalid` never links (UI-04). No `unsafe_allow_html`, no content in `st.html`.

**State.** All UI state lives in `st.session_state` under `cii.*` (see `components/state.py`). The research
session belongs to `ResearchAppService`; the UI stores only presentation state (turns with progress events, scope
mode, preferences). Widgets that mirror service state are re-seeded from the service before they render and write
back in `on_change` callbacks.

**Service errors.** Call services through `guard.service_call(...)`: a `CIIError` shows its `user_message` and
error code; any other exception shows a neutral message with a short reference, and the server log records that
reference with the exception type and frames but not the exception message (which can contain user input). Use
`guard.describe(exc, what=…)` where a call needs custom handling (research run, session, selection, refresh). Never
let an exception reach Streamlit's generic error page (F §6 rule 5) — catch `Exception`, not only `CIIError`, also
in page-level loops such as the financial and comparison runs (UI-05). Validate user input against the contract
pattern before building a request (e.g. the Sources accession filter). Offer Retry only where a new run can change
the outcome (`answer.can_retry`), and only while the composer is enabled: a new run is gated like the composer
(`composer_state()`), and a pending question is dropped with an explanation when chat is unavailable.

**Unknown is not available (UI-05).** `state.status_check()` separates "no status service" (nothing to gate on),
"status reported" and "status check failed"; a failed check pauses research chat with a clear message. Only a
session the service reports `expired`/`closed`, or rejects with a non-retryable `CIIError`, is replaced by a new
one; a transient failure keeps the last known session and selection and says so. When the catalogue cannot be
loaded, selected companies are reported as "cannot be shown", never as an empty selection. Reopening an answer
from the history asks before it replaces a conversation that has questions of its own.

**Lists.** Load paged lists with `state.fetch_all(fetch, key=…)` (bounded at `MAX_PAGES` requests). Pass a row key:
rows are de-duplicated and loading stops when a page repeats rows or is not the page asked for (UI-06). Show
`state.listing_note(listing, noun)` when a list is shorter than its total — it names the reason (bound, repeated
rows, short service listing) — and never show a total above a truncated list: headings and KPIs count the rows
shown ("N of M") (UI-DEF-08, UI-06).

**Catalogue index (UI-06).** `state.catalogue_index()` loads quietly: a failure is reported once, by the banner in
`shell.page_header`, and retried after `CATALOGUE_RETRY_S`; a failed refresh keeps the last index and the banner
says it may be out of date. Besides the J §11 five-minute TTL, a changed `SystemStatus.catalogue_as_of` reloads the
index (no catalogue version exists, UI-GAP-08). Selected issuers the index cannot describe are never dropped
silently: `context_panel.unresolved_selection_note()` explains why (catalogue unavailable, list incomplete, no
longer listed), they stay selected until removed explicitly, and widget defaults are filtered to the options.

**Dates and values (UI-06).** The default filing-date range is `PROVISIONAL_CORPUS_DAYS` (1,825) dates ending on the
catalogue date — the conventions' default and D-11's recommended default, not an approved value (D-11 is open) —
and never ends on the wall clock; without any catalogue date no default range is applied. Format fact values with
`evidence.fmt_fact_value(value, unit)`: only US-dollar amounts get a dollar sign, and escape the result like any
other value placed in Markdown. AppTest renders the rail (it lives in `app/main.py`) only on an app's first run;
test rail behaviour by rendering `shell._rail_selection()` with `AppTest.from_function`.

## 4. Tests

```bash
uv run pytest
```

```bash
uv run ruff check . && uv run ruff format --check .
```

* `tests/unit/` — contracts vs the architecture documents, demo engine vs `metric_catalogue.v1.0.yaml`, demo
  services, safe rendering, architecture boundaries, theme, style/accessibility regressions.
* `tests/e2e/` — Streamlit `AppTest` flows. The `no_network` fixture patches `socket.connect` so any outbound
  connection fails the test. Inject alternative services with
  `at.session_state["cii.services"] = replace(build_services(), …)` before the first `at.run()`.
* AppTest cannot exercise browser-only behaviour (CSS layout, focus rings, the dataframe grid, the mobile drawer);
  check those in a real browser (§5).
* The architecture-package suite is separate:
  `cd architecture-design/v0.9.3 && uv run --project ../.. python -m pytest -q tests` (its database tests skip
  without a disposable PostgreSQL in `CII_TEST_PG`).

## 5. Browser verification

For visual or layout changes, check desktop (1440×900), tablet (834×1112, rail open) and mobile (390×844):

* no horizontal overflow of the page or the main area (`scrollWidth − clientWidth = 0`);
* no Streamlit exception blocks and no console errors other than Streamlit's own deep-link probes (see §6);
* axe-core WCAG 2.1 AA scan of each page; keyboard Tab order with a visible focus indicator;
* `prefers-reduced-motion: reduce` removes transitions/animations (Settings also has a session toggle).

UI-02 used Playwright (pre-installed in the cloud environment) with axe-core 4.10 installed in a scratch
directory — neither is a project dependency. Results are summarized in `UI-02_QUALITY_PASS_REPORT.md`.

## 6. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Python edits have no effect | Imported modules are cached by the running server — restart `streamlit run`. CSS edits apply on the next rerun. |
| Unstyled page, default fonts | Started outside the repo root (config not found), or a stylesheet contains tag-like text that DOMPurify dropped. |
| 404s for `/<page>/_stcore/host-config` and `/health` in the console | Streamlit's frontend probing for a base path on deep links; harmless framework behaviour. |
| Mobile: the menu drawer stays open after choosing a page | Streamlit 1.66 behaviour (also with its built-in navigation); close it with « . No supported API closes it. |
| `ModuleNotFoundError: app` | Run through `uv run` after `uv sync` (editable install). |
| Fonts fall back to system fonts | Google Fonts unreachable from the browser; layout still works. Self-host fonts for locked-down deployments. |
