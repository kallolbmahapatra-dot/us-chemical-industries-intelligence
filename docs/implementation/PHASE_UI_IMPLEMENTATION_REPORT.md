# Phase UI — Implementation Report

| | |
|---|---|
| Phase | 1 — complete user interface (Streamlit), built against a documented API contract |
| Repository | `kallolbmahapatra-dot/us-chemical-industries-intelligence` |
| Branch | `feat/ui-full-application-20261125` (mirrored on the session branch `claude/inspiring-lovelace-9z9kcf`) |
| Parent and PR base | `remediation/consolidated-audit-20261125` @ `7b33303c62647825453e4a5597454215ce2aeabc` (PR [#20](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/20), draft) |
| Code commit tested | `71e268d578d92e355a4d4deef8ea1b4e59cb80e6`; later commits are documentation only |
| Related documents | [File change register](PHASE_UI_FILE_CHANGE_REGISTER.md) · [Test evidence](PHASE_UI_TEST_EVIDENCE.md) · [API contract](../api/cii-api-v1.yaml) and [notes](../api/README.md) |

> Factual analysis of SEC filings. Not investment advice. Everything the UI shows in this phase comes from **synthetic fixtures**;
> no live SEC, IIT, Qdrant, Supabase or database call was made, and no live data or infrastructure was changed.

## 1. Summary

The baseline contained no user interface. An earlier, unmerged UI exists on branch `claude/clever-noether-d0dzb6` (UI-01…UI-06: a
synthetic in-process demo with its own `cii.contracts`/`cii.app_services`, 219 tests, no pull request). Two analysis PRs
(#14 forensics, #15 contract-gap register) record that it collides with the baseline in `pyproject.toml`, `cii/__init__.py`
and the README and conflicts with the architecture's layering. I kept it untouched, reused its proven safe-rendering and
URL-validation code and its recorded Streamlit lessons, and built the application the owner's brief describes: a **Streamlit
front end that talks to the CII backend only through a documented HTTP API**, with a mock backend so the whole journey works today.

What now exists (7,166 lines of Python and 200 of CSS in `app/`; 354 new tests; 18-operation OpenAPI contract):

* **Nine pages** — research dashboard, issuer explorer, issuer detail, research workspace, company comparison, financial analysis,
  filings & evidence, system & data status, visitor advisory — in a self-hosted-font institutional "research terminal" theme.
* **One API client** (`app/api/client.py`) with typed models, consistent errors, timeouts, bounded retry/polling, explicit-freshness
  caching and stale-if-error; **two interchangeable backends** (real `HttpBackend`; complete synthetic `MockBackend`) chosen by configuration.
* **A generated OpenAPI 3.1 contract** (`docs/api/cii-api-v1.yaml`) that cannot drift from the code (test and CI check), plus a loopback
  **reference server** so the real HTTP path can be exercised before a product backend exists.
* Visible **evidence discipline**: every page labels its data live / cached / demo fixture with its age; *unavailable* is never zero;
  answers separate filing facts, calculations, model interpretation, missing and contradictory evidence, and re-check each claim.

The UI has **not** been connected to a product backend (none exists). Live mode was verified only against the reference server.

## 2. Acceptance criteria (brief §F)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | All pages and workflows implemented | **Met**, with the limitations in §9 | §4; `tests/e2e/*` (130 tests) |
| 2 | The UI launches locally | **Met** | `uv run streamlit run app/main.py` served and was driven in Chromium |
| 3 | Mock mode demonstrates the complete user journey | **Met** | Test evidence §2; screenshots in §10 |
| 4 | API integration isolated behind a stable client | **Met** | `tests/unit/test_ui_architecture.py` (no `cii` import; only `http_backend.py` imports `httpx`; pages use only the client surface) |
| 5 | Responsive layout and visual consistency verified | **Met** for desktop (1440 px) and tablet (820 px) in Chromium; phones and other browsers not tested | Test evidence §2, §4 |
| 6 | Automated tests cover navigation, filters, selection, query submission, errors and citations | **Met** | Test evidence §1 (927 passed) |
| 7 | Documentation and file-change register complete | **Met** | this report, the register, the test evidence, `docs/api/README.md`, README |
| 8 | Draft PR against `remediation/consolidated-audit-20261125` | **Met** — draft PR [#21](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/21) | — |

## 3. Architecture as built

```text
Streamlit pages (app/views)  ──►  components (app/components)  ──►  state (app/state.py, st.session_state)
        │                                   │
        └───────────────  CiiApiClient  (app/api/client.py)  ◄── domain rules (app/domain: D-04 order, answer audit)
                              │  typed models (app/api/models) · errors · TTL cache · bounded polling
                 ┌────────────┴────────────┐
           HttpBackend (httpx)         MockBackend (synthetic fixtures)   ← chosen by CII_UI_API_MODE
        verified TLS, no redirects,      round-trips every response through the wire models;
        timeouts, size cap, retry        session, advisory, rate-limit and fault injection
                 │
        HTTP/JSON  /api/v1  — docs/api/cii-api-v1.yaml (generated from app/api/routes.py + models)
```

* **Boundary.** `app/` imports nothing from `cii`. The HTTP API is the interface; the route table is the single source for the client,
  the mock, the reference adapter and the documentation.
* **Provenance and freshness.** Every response carries `meta.provenance` (`live`, `cached`, `demo_fixture`); the client adds its own
  cache age and a *stale copy* state when a refresh fails. Pages render both as text chips.
* **No UI arithmetic.** Money, growth, margins and ratios arrive as decimal strings from the (mock) finance engine; `app/components/format.py`
  only formats them and `charts.py` only draws them. A value that cannot be computed is a dash with a reason.
* **State.** Per browser session in memory only (selection order, scope, anonymous session id, last 20 turns). Nothing is persisted,
  no credential is stored, the shared client holds no visitor state, and one visitor cannot read another's run (404).
* **Provider credentials.** The UI reads four environment variables (`CII_UI_API_MODE`, `CII_API_BASE_URL`, `CII_UI_API_TIMEOUT_S`,
  `CII_UI_CA_BUNDLE_PATH`) and none of the `CII_IIT_*`/`CII_QDRANT_*`/database variables; a test enforces it. IIT chat and embedding
  credentials, CA bundles and the separate service configuration remain the backend's concern.

## 4. Requirements, page by page

### 4.1 Research dashboard (`views/dashboard.py`)
Total discovered, research-ready, partial (tier B), unavailable (tier C) and review-required counts; latest catalogue refresh, latest
ingestion activity; filing coverage by form (tracked/indexed/issuers); latest SEC filings; ingestion running/queued/failed with recent
jobs; aggregate research activity (counts only, no questions or visitor identifiers) with a chart and table view; provider health.
Each count is a `Measure`: the demo deliberately makes "failed queries" *unavailable* to show that state. Real, cached, demo and
unavailable are labelled distinctly.

### 4.2 Issuer explorer (`views/explorer.py`)
Searchable catalogue (name, former name, ticker, CIK) and a type-to-search multi-select. Columns: company, CIK, ticker (exchange),
business category, SIC, domicile, classification, tier, research readiness, last availability check, latest filing, 10-K/10-Q/8-K counts,
selectability. Filters: core / adjacent / review-required; US- versus foreign-domiciled US-listed (default US, with a note on how to include
foreign-domiciled issuers); research-ready; SIC and business category; filing availability. **D-04** is implemented as `plan_research_context`
(`app/domain/ordering.py`): user-selected first in selection order, then most recent qualifying filing date, then CIK ascending, capped at
12 research-ready issuers (the cap is read from `/capabilities`). The explorer explains the rule, shows the current order, offers "add most
recent research-ready" using the same rule, and blocks a 13th selection (the picker enforces the cap and a banner explains it).

### 4.3 Issuer detail (`views/issuer.py`)
Identity (CIK, dated ticker aliases, former names, category, SIC, domicile, filer category, fiscal year end, latest reporting period),
business description with its source, eligibility decision and rationale with reason codes, 10-K/10-Q/8-K availability, Company Facts
coverage by concept, data-quality and ingestion status, source references (links only if they are SEC hosts), filing history and a jump
to the lineage view. Foreign domicile is never called US.

### 4.4 Research workspace (`views/research.py`)
Selected issuers and scope (selected only, or industry-wide filled by recency), date/fiscal-year/form/amendment filters, research mode
(from capabilities; unavailable modes listed with their reason), suggested questions, composer (≤ 2,000 characters), progress steps,
follow-ups, evidence panel with locator, SHA-256, quoted excerpt, SEC links only when verified, and surrounding-section preview. **Answers are
typed blocks** and are re-audited by the UI (`app/domain/answer_audit.py`): *filing fact* needs a validated citation, *calculated value* a
computed result with inputs, *model-generated interpretation* is always labelled, *missing* and *contradictory evidence* are stated, and anything
unsupported is shown as *unverified* — never as a fact. Refusals (investment advice), out-of-scope and insufficient-evidence abstentions state
why and offer in-scope alternatives. Rate-limit refusals show the wait and pause the composer.

### 4.5 Company comparison (`views/comparison.py`)
2–12 issuers; revenue, gross profit and margin, operating income and margin, net income and margin, total assets, total debt, cash, operating
cash flow, capex, leverage, liquidity and coverage ratios; period bases (latest FY, a fiscal year, latest quarter, as-of date). Reporting-period,
unit and currency consistency are shown as chips and warnings; when the backend marks a set not directly comparable (periods > 120 days apart,
or mixed currency) charts are withheld until the visitor overrides. Every value has a source row (form, filing date, accession, concept, link).

### 4.6 Financial analysis (`views/financials.py`)
Growth, profitability and margins, leverage, liquidity, cash flow, capital intensity, returns — annual or quarterly, 3–8 periods — as one-hue
line charts with end labels and a table view, a period matrix, gaps with reasons, and a sources table. Growth is the backend's metric; the UI
does not derive it.

### 4.7 Filings & evidence (`views/filings.py`)
Registry filters (issuer, form, filing dates, processing); per filing: accession, form, dates, SEC URL (if verified), artifacts with kind, size,
preserved flag and **full SHA-256**, processing stages, XBRL summary, parsed sections with parse confidence and citation locator, excerpt preview.
Unprocessed filings say so rather than invent sections.

### 4.8 System & data status (`views/status.py`)
Provider/component health (SEC EDGAR, chat model, embeddings, vector index, database, object storage — "not checked" differs from healthy),
last successful refresh times, ingestion jobs, processing failures, embedding/index/retrieval readiness, limits. No key, host, certificate or
configuration is exposed (tested).

### 4.9 Anonymous public experience (`components/advisory.py`, `views/advisory.py`)
No login or passcode. Before the first submission the visitor sees what is sent to which processor, what the service itself processes, that
**retention is not yet documented**, and must explicitly tick and accept; acceptance is recorded per advisory version against an opaque anonymous
session. The UI never claims that no visitor data is processed (a test scans for such claims). Rate-limit feedback, session expiry and renewal,
and clear error messages are implemented and tested.

## 5. API contract and development mode

* [`docs/api/cii-api-v1.yaml`](../api/cii-api-v1.yaml): 18 operations, 113 schemas, **generated** from `app/api/routes.py` and `app/api/models`;
  responses are documented in serialization mode (every declared field present). `tests/unit/test_ui_openapi_contract.py` fails if it drifts,
  validates all 18 mock responses against the schemas and rejects any secret or provider detail in the document.
* [`docs/api/README.md`](../api/README.md): operation inventory, the rules the UI relies on, and seven **open questions for the backend owner**
  (A1–A7). The contract is **proposed**; nothing was agreed with a backend developer in this session, so it is flagged rather than imposed.
* **Switching modes is configuration only** (`CII_UI_API_MODE=mock|live`, `CII_API_BASE_URL`); `CII_ENVIRONMENT=production` refuses mock mode.
  `tools/mock_api_server.py` serves the mock over real HTTP so live mode runs today; `tests/unit/test_ui_http_contract_loop.py` runs the real
  `HttpBackend` against the same handlers without a socket.

## 6. Engineering requirements (brief §E)

| Requirement | How it is met |
|---|---|
| Reusable components, separation of pages / API / models / styles | `app/views`, `app/components`, `app/api`, `app/domain`, `app/theme`; no page contains backend logic |
| No giant script, no duplicated API logic | Every page calls only `CiiApiClient`; shared builders in `components/` |
| No hard-coded production data or credentials | Fixtures are synthetic and confined to `app/api/mock`; tests scan for credentials |
| Error boundaries | `components/guard.py` degrades one panel; every page survives a fully unreachable backend (8 pages tested) |
| Session state handled safely | Namespaced `cii.` keys; callbacks for widget-bound state; bounded history |
| No unbounded polling | Server-declared deadline, backoff ceiling (5 s), no `while True`/`time.sleep` in pages (tested) |
| Accessible labels and keyboard use | Native Streamlit widgets with labels; text+glyph chips; visible focus ring; reduced motion; **axe-core 0 violations in 10 states** |
| Typed responses, consistent errors, timeouts, loading states, caching with freshness | Pydantic wire models; `ApiError` family; connect 5 s / read 20 s / write 10 s / pool 5 s; spinners and a progress status; TTLs 30 s (status) / 5 min (catalogue) / 1 h (static) |

## 7. Problems met and how they were resolved

| # | Problem and root cause | Decision and resolution | Regression guard |
|---|---|---|---|
| 1 | An older UI exists, with its own contracts, that conflicts with the baseline (#14, #15). | Considered (a) merge it, (b) staged transfer, (c) a new API-driven package reusing proven pieces. Chose (c): the brief requires an HTTP contract and the baseline owns `cii.contracts`. | Architecture test: `app/` never imports `cii`. |
| 2 | Deep links such as `/explorer` ran the page script **without** `main.py` (no theme, navigation or selection panel). Cause: Streamlit auto-discovers a `pages/` folder next to the entry file. | Renamed the folder to `app/views/` and declared navigation in `main.py`. (Deviates from `M §1`'s `app/pages/`.) | Real-browser journey; e2e navigation tests. |
| 3 | The whole theme vanished silently. Cause: `st.html` drops a `<style>` element that contains tag-like text, and a CSS comment contained `<key>`. | Removed it; documented the rule. | `test_stylesheets_have_no_external_resources_and_no_tag_like_text`. |
| 4 | Substring tests passed vacuously because the injected stylesheet contains every class name. | Helpers exclude the `<style>` element; positive and negative assertions were re-run. | `tests/ui_support.html_text`. |
| 5 | Follow-up buttons on a superseded answer stayed enabled during the run that superseded it. | Render history after the composer is read (container), so the page knows a run will start. | `test_only_the_latest_answer_offers_follow_ups`. |
| 6 | axe-core found Streamlit's caption colour at 2.5:1, success-alert text at 4.18:1 and a dimmed disabled label at 2.45:1 — missed by the token-level contrast test. | Theme forces the AA ink on captions and alert text; the comparison page shows only the period input the basis needs. | Theme tests + recorded axe results (0 violations). |
| 7 | Research layout cramped at tablet width (evidence column unreadable). | Columns wrap below 1100 px; the research split stacks; long hashes wrap. | Tablet screenshots. |
| 8 | Missing values showed as the text "None"; accession and concept columns were clipped. | ISO-text dates with an em dash; empty link column dropped; explicit column widths. | `test_issuer_page_lists_filing_history…`. |
| 9 | `python -W error` (CI) raised a ResourceWarning at exit from `streamlit.testing`'s module-level temp dir. | Closed explicitly via `atexit` in `tests/ui_support.py`. | Whole suite runs under `-W error`. |
| 10 | Streamlit 1.66 multiselect tags use `[data-tag]`, not `[data-baseweb="tag"]`; and my first icon-button rule hid the "✕" glyph along with its label (a blank box in the browser). | Updated the selector; the remove buttons now use a Material icon with a visually-hidden (not removed) label. | Browser screenshots. |
| 11 | The generated YAML silently drifted when a model gained a field. | A test regenerates and compares; CI repeats it. | `test_committed_yaml_matches_the_generator` (it fired once during development). |

## 8. Deviations from the architecture documents, and owner decisions needed

`ADR-0017` and the owner's brief are followed. Where they differ from older proposed documents the UI follows the brief and records it here.

| # | Deviation or open point | Options | Recommendation |
|---|---|---|---|
| **O-1** | **Contract not yet agreed with a backend developer.** v1.0.0 is proposed. | (a) adopt as is; (b) adopt as the baseline and answer A1–A7 before the backend phase starts; (c) redesign around streaming | **(b).** Cheap to change: edit models, regenerate, mock and client follow. |
| **O-2** | **UI/backend boundary.** `M §1` says `app/` calls `cii.app_services`; the brief requires an HTTP API. | (a) in-process app services; (b) HTTP API v1 with `cii.app_services` as the server-side implementation | **(b)**, recorded as an additive ADR (suggest ADR-0018). The sealed v0.9.3 files are not edited. |
| **O-3** | **Visitor advisory and retention (ADR-0017 D-01).** The text is backend-owned; the mock ships a *draft* that says retention is undocumented. | Final wording after logging/retention is verified; or ship the draft with the "Draft" label | Do not release publicly until the backend documents and verifies logging, retention and processor sharing, then flip `status` to `final`. |
| **O-4** | **Selection cap.** `J §3.2` allows 5 selected issuers; D-04 and the brief say 12 research-ready. | follow J; follow the brief | The UI follows the brief (cap from `/capabilities`); amend J additively. |
| **O-5** | **Pages.** `J §9` Admin (passcode) is not built: D-22's passcode is superseded by D-01 and the brief lists no admin page. The status page is public and non-sensitive. History is the per-session conversation, not a page. | add an operator console later | Defer; plan it with the backend phase if needed. |
| **O-6** | **Default mode is `mock`.** A deployment with no configuration serves synthetic data (clearly labelled), but production refuses it. | default to `live` | Keep `mock` for development, enforce the production guard (done). |
| **O-7** | **New dependencies and assets:** `streamlit==1.66.1`, `pandas==3.1.1`, `altair==6.3.0` (new `ui` extra), `jsonschema==4.26.0`, `pyyaml==6.0.4` (dev), and ~91 KB of OFL fonts (licences included). | accept; or self-host nothing and use system fonts | Accept — zero third-party browser requests were observed. |
| **O-8** | **Earlier UI branch** `claude/clever-noether-d0dzb6` has no PR and conflicts with the baseline. | merge; archive | Archive after this PR merges; do not merge it. |
| **O-9** | **Scope not requested:** dark theme, phone layouts below ~640 px (Streamlit stacks columns itself), accounts/saved history. | build later | Defer; D-01 direction is no long-term visitor history. |

## 9. Known limitations and unresolved issues

1. **No product backend.** Live mode ran only against the reference server; field-level behaviour against the real catalogue, XBRL engine, retrieval and IIT services is untested.
2. **Accessibility is automated only** (axe-core, 0 violations in 10 states; some `incomplete` items need a human). No screen-reader or keyboard-only walkthrough was run.
3. **Selection and conversation do not survive a browser reload** (per-session, in memory). `J §3.2` expects the selection to survive reloads; D-01's retention direction argues against server-side history. Needs an owner call if reload persistence matters.
4. The type-to-search picker shows Streamlit's built-in "Select all"; the selection is clamped to the cap in selection order by `apply_selection`, but the button was not exercised in a browser.
5. Research polling blocks one Streamlit script thread per active question; the real constraint will be the backend queue (IIT allows one active request per key).
6. Comparison thresholds (45 / 120 days; mixed currency) live in the mock; the backend must own them (A4). `capex_to_revenue_fy` is a proposed metric id (A3).
7. Charts offer hover tooltips and a table view, not crosshairs. Table cells are plain text by design; only the SEC-link column is a link.
8. Deep-linking to the default page works at `/`, not `/dashboard` (Streamlit treats the default page's path as empty).
9. Only Chromium at 1440 px and 820 px was exercised.
10. The fiscal-year filter offers the last seven calendar years (static); the backend does not yet tell the UI which years exist.

## 10. Evidence (Chromium, mock mode, final code)

| | |
|---|---|
| Dashboard | ![Dashboard](evidence/ui/01-dashboard-1440.png) |
| Explorer (3+1 companies selected, order shown) | ![Explorer](evidence/ui/02-explorer-selected-1440.png) |
| Advisory gate before the first question | ![Gate](evidence/ui/03-research-gate-1440.png) |
| Research answer with evidence classes and citations | ![Answer](evidence/ui/05-research-answer-1440.png) |
| Comparison with period-alignment warning | ![Comparison](evidence/ui/06-comparison-1440.png) |
| Financial analysis | ![Financials](evidence/ui/07-financials-1440.png) |
| Filings & evidence | ![Filings](evidence/ui/08-filings-1440.png) |
| System & data status | ![Status](evidence/ui/09-status-1440.png) |
| Issuer detail | ![Issuer](evidence/ui/10-issuer-1440.png) |
| Tablet (820 px): dashboard, answer, comparison | ![](evidence/ui/01-dashboard-820.png) ![](evidence/ui/05-research-answer-820.png) ![](evidence/ui/06-comparison-820.png) |

## 11. Commands, services and changes

Commands, results and the tests not executed are in the [test evidence](PHASE_UI_TEST_EVIDENCE.md). External services contacted: PyPI, the npm
registry and github.com for build tooling only; **no CII provider or database**. Live data or infrastructure changed: **none**.

## 12. Follow-up dependencies for the next phases

| Next phase needs | From this phase |
|---|---|
| Backend API | Implement `docs/api/cii-api-v1.yaml` (or amend it, regenerating from `routes.py`/models). `tools/mock_api_server.py` is a runnable reference of every route; `test_ui_openapi_contract.py` is a ready conformance harness (feed it real responses). |
| Catalogue | `IssuerSummary.research_ready` and `latest_qualifying_filing_date` must come from the registry; `/issuers/facets` route order. |
| SEC ingestion and Supabase Storage | `FilingDetail.artifacts[].sha256` is over the original uncompressed bytes; `sec_document_url` must be sent only once the archive CIK/accession are verified (the UI re-validates structurally). |
| XBRL / finance | The UI expects decimal strings, per-value `sources`, `not_computable` with a reason, and the metric ids in `app/api/mock/finance.py` (spec ids plus the proposed `capex_to_revenue_fy`). |
| Retrieval / IIT | `ResearchAnswer` typed blocks with citation labels, `validation` per citation, `context` with the D-04 outcome, and a queue position when one IIT request is active. |
| Operations | Honest `SystemStatus`: "not checked" when a provider was not probed; no hosts or keys. A final, verified advisory and a documented logging/retention policy (O-3) before any public release. |
