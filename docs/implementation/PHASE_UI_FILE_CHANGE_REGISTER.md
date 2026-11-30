# Phase UI — File Change Register

| | |
|---|---|
| Repository | `kallolbmahapatra-dot/us-chemical-industries-intelligence` |
| Feature branch | `feat/ui-full-application-20261125` (mirrored on `claude/inspiring-lovelace-9z9kcf`) |
| Parent / PR base | `remediation/consolidated-audit-20261125` @ `7b33303c62647825453e4a5597454215ce2aeabc` |
| Code commit tested | `71e268d578d92e355a4d4deef8ea1b4e59cb80e6` |
| Later commits | documentation only (this register, the implementation report, the test evidence) |

Commits on the branch, oldest first: `782b68f` (API client, mock backend, views, contract, tests), `0520b83` (tablet layout,
reference HTTP server, issuer-page and table fixes, CI, evidence screenshots), `71e268d` (WCAG contrast fixes found by
axe-core, as-of input, axe evidence). The register below is generated from `git diff --numstat/--name-status` against the
parent and was checked to list every changed path.

**Totals against the parent:** 105 paths — 100 added, 5 modified, **0 deleted**; about 17,000 lines (of which 4,727 are the
generated YAML and 1,084 the lock file).

**Deliberately not changed:** `architecture-design/` (sealed v0.9.3 and its evidence), `cii/` (the backend foundation), `config/`,
`schemas/`, `reports/`, `docs/decisions/`, `docs/remediation/`, `docs/archive/`, `docs/infrastructure/`. Verified with
`git diff --name-only origin/remediation/consolidated-audit-20261125 -- architecture-design cii config schemas reports docs/decisions docs/remediation docs/archive`
(empty output). The UI does not import `cii` (enforced by `tests/unit/test_ui_architecture.py`).

**Reused from earlier UI work** (branch `claude/clever-noether-d0dzb6`, UI-01…UI-06, not merged, not modified): the escaping rules
and SEC-URL validation (`app/components/safe.py`, `app/components/sec_links.py`, with their Chromium-verified behaviour), the
`st.html`/stylesheet pitfalls recorded in its developer guide, and the AppTest and no-network test patterns. Its in-process
`cii.app_services`/`cii.contracts` design was **not** carried over: the owner's brief requires an HTTP contract, and the baseline
already owns `cii.contracts`.

Legend: **A** added, **M** modified. `+/−` are added/deleted lines (`bin` = binary).

| Path | Status | +/− | Why |
|---|---|---|---|
| `.env.example` | M | +9 / −0 | Documents the four UI variables (mode, backend URL, timeout, optional CA bundle). No credential variable is added. |
| `.github/workflows/python-ci.yml` | M | +6 / −4 | CI installs the `ui` extra, lints `app` and `tools`, checks the generated API contract, and audits the UI dependency set too. |
| `.streamlit/config.toml` | A | +53 / −0 | Streamlit hardening (XSRF on, usage stats off, error details hidden, no uploads) and the self-hosted font faces; no third-party host. |
| `README.md` | M | +23 / −1 | Implementation-status paragraph and a 'Streamlit research workspace' section (run, mock/live switch, contract regeneration). |
| `app/__init__.py` | A | +0 / −0 | Package marker. |
| `app/api/__init__.py` | A | +0 / −0 | Package marker. |
| `app/api/backend.py` | A | +34 / −0 | The one seam between UI and backend: the `Backend` protocol. |
| `app/api/cache.py` | A | +63 / −0 | Thread-safe bounded TTL cache that remembers when each entry was stored. |
| `app/api/client.py` | A | +372 / −0 | `CiiApiClient`: typed methods, explicit-freshness caching, stale-if-error, bounded research polling, session recovery. |
| `app/api/errors.py` | A | +110 / −0 | Typed API errors with user-safe messages (no secrets, bodies or stack traces). |
| `app/api/factory.py` | A | +24 / −0 | Chooses mock or HTTP backend from settings; the only place that knows both. |
| `app/api/http_backend.py` | A | +239 / −0 | Real HTTP backend over httpx: verified TLS, no redirects or ambient proxies, timeouts, size cap, bounded retry of idempotent reads, error mapping. |
| `app/api/mock/__init__.py` | A | +5 / −0 | Mock backend package export. |
| `app/api/mock/backend.py` | A | +655 / −0 | In-process implementation of every operation with session, advisory, rate-limit and fault injection; every response round-trips through the wire models. |
| `app/api/mock/data.py` | A | +340 / −0 | Deterministic synthetic issuers, filings and financial figures (fictional CIKs, `-DEMO` tickers, no SEC URLs). |
| `app/api/mock/finance.py` | A | +173 / −0 | The mock's stand-in for the backend finance engine (metric catalogue and cells); the UI never imports it. |
| `app/api/mock/http_adapter.py` | A | +105 / −0 | Serves the mock over the documented HTTP contract as a pure request->response function. |
| `app/api/mock/research.py` | A | +300 / −0 | Deterministic structured answers covering every outcome and evidence class. |
| `app/api/models/__init__.py` | A | +128 / −0 | Re-exports the wire models. |
| `app/api/models/analysis.py` | A | +200 / −0 | Metric catalogue, comparison and series with per-value sources and consistency flags. |
| `app/api/models/common.py` | A | +162 / −0 | Envelope, provenance, errors, identifier patterns, decimal-string values, `Measure` (unavailable is not zero). |
| `app/api/models/filings.py` | A | +123/0 | Filing list / −detail, artifacts with SHA-256, stages, sections and excerpts. |
| `app/api/models/issuers.py` | A | +222/0 | Issuer summary / −detail, filters, facets, eligibility, Company Facts coverage, data quality. |
| `app/api/models/research.py` | A | +308 / −0 | Capabilities, request, polling state, citations, calculations, typed answer blocks, context. |
| `app/api/models/system.py` | A | +249 / −0 | Dashboard, system status, advisory, session, health. |
| `app/api/openapi.py` | A | +187 / −0 | Builds the OpenAPI 3.1 document from the route table and the pydantic models. |
| `app/api/routes.py` | A | +311/0 | Route table (operation id, method, path, request / −response models): single source for client, mock, adapter and documentation. |
| `app/components/__init__.py` | A | +0 / −0 | Package marker. |
| `app/components/advisory.py` | A | +86 / −0 | Visitor advisory notice and explicit acceptance gate (text comes from the backend). |
| `app/components/answer.py` | A | +215 / −0 | Structured answer renderer (evidence classes), citation cards, calculations, evidence panel. |
| `app/components/charts.py` | A | +134 / −0 | Altair charts to the data-viz rules (one hue, thin marks, direct labels, table view). |
| `app/components/chips.py` | A | +129 / −0 | Text-plus-glyph status chips, provenance chips and banners (escaped, code-owned markup only). |
| `app/components/format.py` | A | +133 / −0 | Display formatting only; never computes a value. |
| `app/components/guard.py` | A | +59 / −0 | Error boundary: one failing call degrades one panel with a safe message. |
| `app/components/layout.py` | A | +47 / −0 | Theme injection, page header, footer. |
| `app/components/safe.py` | A | +63 / −0 | Escaping that also neutralises Streamlit directives, icons and emoji shortcodes (ported from UI-01, Chromium-verified). |
| `app/components/sec_links.py` | A | +64/0 | SEC archive URL validation; only validated https:/ / −www.sec.gov URLs become links (ported from UI-01). |
| `app/components/selection.py` | A | +82/0 | Ordered selection state, picker / −sidebar callbacks and the global 'Selected companies' panel. |
| `app/components/tables.py` | A | +95 / −0 | DataFrame builders for dense, sortable, plain-text tables. |
| `app/config.py` | A | +101 / −0 | UI settings from environment only; base-URL validation; production refuses mock mode; reads no provider credential. |
| `app/domain/__init__.py` | A | +0 / −0 | Package marker. |
| `app/domain/answer_audit.py` | A | +91 / −0 | Re-checks each answer statement's evidence class; unsupported facts are demoted to 'unverified'. |
| `app/domain/ordering.py` | A | +123 / −0 | ADR-0017 D-04 research-context ordering and the 12-issuer cap; selection rules. |
| `app/main.py` | A | +79 / −0 | Entry point: page config, hand-drawn navigation (hidden native nav), theme injection, mode chip, global selection panel. |
| `app/runtime.py` | A | +23 / −0 | Process-wide settings and the shared API client (no visitor state). |
| `app/state.py` | A | +158 / −0 | Typed access to per-session state (selection, scope, visitor session, turns); test injection hook for the client. |
| `app/static/fonts/Inter-latin-variable.woff2` | A | binary | Self-hosted OFL font (or its licence): no browser request to a third-party font host. |
| `app/static/fonts/JetBrainsMono-latin-400.woff2` | A | binary | Self-hosted OFL font (or its licence): no browser request to a third-party font host. |
| `app/static/fonts/JetBrainsMono-latin-500.woff2` | A | binary | Self-hosted OFL font (or its licence): no browser request to a third-party font host. |
| `app/static/fonts/LICENSE-Inter-OFL.txt` | A | +93 / −0 | Self-hosted OFL font (or its licence): no browser request to a third-party font host. |
| `app/static/fonts/LICENSE-JetBrainsMono-OFL.txt` | A | +93 / −0 | Self-hosted OFL font (or its licence): no browser request to a third-party font host. |
| `app/theme/base.css` | A | +59 / −0 | Canvas, type, sidebar, focus, caption and alert contrast fixes. |
| `app/theme/components.css` | A | +99 / −0 | Chips, banners, KPI tiles, evidence-class blocks, tablet wrapping. |
| `app/theme/tokens.css` | A | +42 / −0 | Design tokens (WCAG AA text inks, one chart blue). |
| `app/views/advisory.py` | A | +18 / −0 | Visitor advisory page. |
| `app/views/comparison.py` | A | +145 / −0 | Company comparison: period, unit and currency consistency, sources for every value. |
| `app/views/dashboard.py` | A | +120 / −0 | Research dashboard: counts, coverage, latest filings, ingestion, activity, health. |
| `app/views/explorer.py` | A | +176 / −0 | Issuer explorer: filters, ordered multi-select, D-04 explanation, table. |
| `app/views/filings.py` | A | +117 / −0 | Filing and evidence explorer: lineage, SHA-256, stages, sections. |
| `app/views/financials.py` | A | +116 / −0 | Financial analysis: backend series by group, period matrix, sources. |
| `app/views/issuer.py` | A | +141 / −0 | Issuer detail: identity, eligibility, availability, Company Facts, quality, sources, filings. |
| `app/views/research.py` | A | +243 / −0 | Research workspace: scope, filters, gate, composer, progress, answers, evidence. |
| `app/views/status.py` | A | +98 / −0 | System and data status: providers, refresh, jobs, failures, readiness. |
| `docs/api/cii-api-v1.yaml` | A | +4727 / −0 | Generated OpenAPI 3.1 contract (proposed v1.0.0) for the backend implementers. |
| `docs/implementation/evidence/ui/01-dashboard-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/01-dashboard-820.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/02-explorer-selected-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/03-research-gate-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/05-research-answer-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/05-research-answer-820.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/06-comparison-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/06-comparison-820.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/07-financials-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/08-filings-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/09-status-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/10-issuer-1440.png` | A | binary | Browser screenshot evidence (Chromium, mock mode), cropped and palette-compressed. |
| `docs/implementation/evidence/ui/axe_results.json` | A | +133/0 | Recorded axe-core WCAG 2.0/2.1 A / −AA results for ten UI states. |
| `docs/implementation/evidence/ui/axe_scan.js` | A | +45 / −0 | Reproducible script for the axe-core scan. |
| `pyproject.toml` | M | +12 / −1 | New `ui` extra (streamlit 1.66.1, pandas 3.1.1, altair 6.3.0, exact pins), `jsonschema`/`pyyaml` in `dev`, and `app*` in package discovery. |
| `tests/e2e/__init__.py` | A | +0 / −0 | Package marker. |
| `tests/e2e/conftest.py` | A | +21 / −0 | Tests: conftest. |
| `tests/e2e/test_analysis_pages.py` | A | +350 / −0 | Tests: analysis pages. |
| `tests/e2e/test_dashboard.py` | A | +61 / −0 | Tests: dashboard. |
| `tests/e2e/test_explorer.py` | A | +172 / −0 | Tests: explorer. |
| `tests/e2e/test_hostile_content.py` | A | +156 / −0 | Tests: hostile content. |
| `tests/e2e/test_navigation_and_shell.py` | A | +55 / −0 | Tests: navigation and shell. |
| `tests/e2e/test_research_failures.py` | A | +171 / −0 | Tests: research failures. |
| `tests/e2e/test_research_workspace.py` | A | +304 / −0 | Tests: research workspace. |
| `tests/ui_support.py` | A | +149 / −0 | Fixed clocks, deterministic clients, scripted fake backend, AppTest helpers; closes streamlit.testing's temp dir for `-W error`. |
| `tests/unit/test_ui_answer_audit.py` | A | +110 / −0 | Tests: answer audit. |
| `tests/unit/test_ui_architecture.py` | A | +132 / −0 | Tests: architecture. |
| `tests/unit/test_ui_client.py` | A | +237 / −0 | Tests: client. |
| `tests/unit/test_ui_config.py` | A | +57 / −0 | Tests: config. |
| `tests/unit/test_ui_format.py` | A | +61 / −0 | Tests: format. |
| `tests/unit/test_ui_http_backend.py` | A | +265 / −0 | Tests: http backend. |
| `tests/unit/test_ui_http_contract_loop.py` | A | +110 / −0 | Tests: http contract loop. |
| `tests/unit/test_ui_mock_backend.py` | A | +200 / −0 | Tests: mock backend. |
| `tests/unit/test_ui_models.py` | A | +125 / −0 | Tests: models. |
| `tests/unit/test_ui_openapi_contract.py` | A | +169 / −0 | Tests: openapi contract. |
| `tests/unit/test_ui_ordering.py` | A | +122 / −0 | Tests: ordering. |
| `tests/unit/test_ui_safe_rendering.py` | A | +101 / −0 | Tests: safe rendering. |
| `tests/unit/test_ui_theme.py` | A | +98 / −0 | Tests: theme. |
| `tools/export_openapi.py` | A | +43/0 | Writes or checks docs/api / −cii-api-v1.yaml. |
| `tools/mock_api_server.py` | A | +63 / −0 | Loopback reference server over the mock so live mode can run before a product backend exists. |
| `uv.lock` | M | +1084 / −1 | Regenerated lock for the new pins (hashes preserved by uv); streamlit and its transitive packages added. |

## Reproduce this register

```bash
git diff --name-status origin/remediation/consolidated-audit-20261125
git diff --numstat origin/remediation/consolidated-audit-20261125
```
