# Phase UI — Test Evidence

Every result below was produced by a command actually executed in this session against code commit
`71e268d578d92e355a4d4deef8ea1b4e59cb80e6` (branch `feat/ui-full-application-20261125`, parent
`remediation/consolidated-audit-20261125` @ `7b33303`). Nothing here is inferred. The GitHub Actions run for the pull request
had **not** completed when this was written; its result is not claimed.

Environment: Linux container, Python 3.12 via `uv 0.11.32`, Streamlit 1.66.1, Chromium and Playwright from the image.

## 1. Automated test suite (CI-equivalent)

| Command | Result |
|---|---|
| `uv lock --check` | `Resolved 57 packages` — lock current |
| `uv run --locked python -W error -m pytest -W error` (the CI command) | **927 passed in 40.33 s** (baseline 573 + 354 new) |
| `uv run --locked ruff check cii app tests tools` | `All checks passed!` |
| `uv run --locked python tools/export_openapi.py --check` | `docs/api/cii-api-v1.yaml is up to date` |
| `uv export --locked --extra dev --extra ui --no-emit-project --format requirements-txt` then `pip-audit==2.10.1 --require-hashes --disable-pip -r …` | `No known vulnerabilities found` |
| `gitleaks 8.30.1` (CI's pinned release, checksum verified) `detect --source . --config .gitleaks.toml --redact` | `263 commits scanned … no leaks found` |

Notes on the secret scan: a *working-tree* scan with `--no-git` also reports hits, but only in (a) the ignored local `.venv`
(a third-party pydeck source map) and (b) the six sealed `architecture-design/*/MANIFEST.sha256.json` lines that the repository's
own `.gitleaks.toml` allowlists by path (my scan ran on an exported copy, so the path allowlist did not match). None is in a file
this branch adds or changes. CI scans the checkout, which contains neither.

### New tests by file (354)

| File | Tests | What it proves |
|---|---:|---|
| `tests/unit/test_ui_ordering.py` | 16 | ADR-0017 D-04: selected-first in selection order, then newest qualifying filing, then CIK ascending; cap 12; undated issuers last; toggle/apply-selection rules; not-selectable reasons. |
| `tests/unit/test_ui_answer_audit.py` | 10 | A `fact` without a validated citation is demoted to *unverified*; failed/unknown citations; weak support flagged; calculation needs a computed result with inputs; interpretation is never promoted; contradiction needs two sources. |
| `tests/unit/test_ui_format.py` | 21 | Money/percent/ratio formatting from decimal strings; missing is an em dash, never zero; dates and ages. |
| `tests/unit/test_ui_safe_rendering.py` | 35 | Markdown/HTML escaping, Streamlit directive/icon/emoji neutralisation, SEC archive URL validation (host, scheme, port, userinfo, query, CIK/accession mismatch, traversal). |
| `tests/unit/test_ui_models.py` | 12 | Identifier patterns, strict requests, tolerant responses, decimals are strings, computed values must cite a source, abstentions need a reason, failed runs need an error. |
| `tests/unit/test_ui_config.py` | 20 | Environment parsing, loopback-only plain http, no credentials in URL (and not echoed), production refuses mock mode, UI reads no provider credential. |
| `tests/unit/test_ui_http_backend.py` | 23 | Real `HttpBackend` through `httpx.MockTransport`: query encoding, session header only where documented, status→typed error mapping, bounded retry (reads only, 0.5 s then 1 s), no retry of submissions or 429, redirects refused, 4 MB cap, secrets/bodies never in messages, malformed payload reported by field path only. |
| `tests/unit/test_ui_http_contract_loop.py` | 6 | `HttpBackend` + `CiiApiClient` against the reference HTTP adapter (no socket): catalogue, filings, analysis, session/advisory/research, 429/404/422. |
| `tests/unit/test_ui_client.py` | 23 | TTL cache with explicit age, per-filter keys, stale-if-error (labelled, bounded, never for non-transient errors), research/session never cached, bounded polling with backoff ceiling and deadline, failed-run structure, rate-limit window and recovery, session renewal with acceptance re-applied, session isolation. |
| `tests/unit/test_ui_mock_backend.py` | 17 | Every operation has a handler; every response is labelled `demo_fixture`; synthetic identifiers cannot collide with real ones; filters, paging, comparison consistency (period, currency), every cell cites or explains, every answer outcome and statement kind. |
| `tests/unit/test_ui_openapi_contract.py` | 9 | The committed YAML equals the generator output; valid OpenAPI 3.1 structure and `$ref`s; every schema is valid JSON Schema 2020-12; **all 18 mock responses validate against the documented schemas**; requests validate; no secret/provider detail in the document. |
| `tests/unit/test_ui_architecture.py` | 12 | `app/` imports nothing from `cii`; only `http_backend.py` imports `httpx`; no network library anywhere else; pages use only the client surface; no `unsafe_allow_html`; no credentials; hardened Streamlit config with no third-party host; static dir is fonts only; CSS has no external URL or tag-like text. |
| `tests/unit/test_ui_theme.py` | 20 | WCAG AA contrast of every text token on every surface it is used on, status inks on their tints, sidebar inks on navy, chart mark ≥ 3:1, focus ring, reduced motion, distinct styling per evidence class, caption and alert overrides. |
| `tests/e2e/test_navigation_and_shell.py` | 13 | Every page renders in mock mode with a visible mode chip, provenance and disclaimer; selection panel on every page. |
| `tests/e2e/test_dashboard.py` | 7 | Real counts from the API, *Unavailable* stays unavailable, freshness lines, latest filings newest-first, health distinguishes "not checked" from healthy, chart has a table view, backend failure shows a safe panel. |
| `tests/e2e/test_explorer.py` | 17 | Default and every filter (classification, domicile, tier, readiness, category, SIC, has-filing, search by name/ticker/CIK/former name), empty state, **ordered multi-select**, sidebar removal, **cap of 12**, "add most recent" applies D-04, selection survives filter and page changes, open detail, catalogue failure. |
| `tests/e2e/test_research_workspace.py` | 31 | Advisory gate (composer disabled until explicit acceptance; processors and "retention not documented" shown; no zero-data claim), scope preview and ordering, typed and suggested questions, progress, **fact / calculation / interpretation / missing / contradiction labelled separately**, citations with locator, hash and excerpt, no SEC link without a verified URL, section preview, refusal and abstention with alternatives, follow-ups linked to the previous query, filters sent, industry scope reports the applied context. |
| `tests/e2e/test_research_failures.py` | 19 | Failed run, rate limit (message, wait, composer pauses, recovery), unreachable backend, server error without internals, deadline, server-side advisory requirement, transparent session renewal, **session isolation between two visitors**, every page survives a fully unreachable backend, contract violation, stale cache labelled when refresh fails. |
| `tests/e2e/test_hostile_content.py` | 8 | Markup, directives and links in service text are inert everywhere; unsupported facts are demoted; only validated SEC URLs become links; wrong-filing and wrong-issuer URLs are not linked. |
| `tests/e2e/test_analysis_pages.py` | 35 | Issuer detail (identity, eligibility, availability, Company Facts, quality, sources, history, selection, deep link), comparison (every required metric, per-value sources, misaligned periods and mixed currency warnings, charts withheld until override, dashes with reasons, period bases), financial analysis (all groups, backend values not recomputed, quarterly), filings (lineage, SHA-256, stages, sections, excerpt, unprocessed filings), status (providers, jobs, failures, readiness, **no secrets or hosts**). |

All tests run with the repository's autouse guard that blocks sockets, DNS and libpq, so none can reach a network.

## 2. Real-browser verification (Chromium via Playwright)

| Check | Command / script | Result |
|---|---|---|
| Full user journey in mock mode at 1440 px and 820 px: dashboard → explorer (select 3 companies) → research (gate, accept, ask) → comparison → financials → filings → status → issuer | [`journey.js`](evidence/ui/journey.js); screenshots committed under `docs/implementation/evidence/ui/` | Completed at both widths; **no console errors; no request to any host other than 127.0.0.1** (no third-party fonts, CDNs or analytics) |
| Fonts | `curl http://127.0.0.1:8765/app/static/fonts/Inter-latin-variable.woff2` | HTTP 200, 48,256 bytes (self-hosted) |
| Accessibility, automated | `axe-core 4.14.1`, tags `wcag2a wcag2aa wcag21a wcag21aa`, [`axe_scan.js`](evidence/ui/axe_scan.js) → [`axe_results.json`](evidence/ui/axe_results.json) | **0 violations in 10 UI states** (dashboard, explorer with selection, advisory gate, answer + evidence, comparison, financials, filings, status, advisory, issuer). The first run found real defects — Streamlit's caption colour measured 2.5:1, its success-alert text 4.18:1 and a disabled label 2.45:1 — which were fixed in the theme and in the comparison page, then re-scanned. |
| Palette | data-viz `validate_palette.js "#257de0" --mode light` | every applicable check passes for the chart series blue (CVD and normal-vision separation are n/a for a single hue). The neutral gray used to de-emphasise bars is not a series colour; it is relieved by direct value labels and a table view |

`axe-core` reports `incomplete` items (it cannot decide some contrast cases over gradients/images); they are included in the JSON and
are **not** claimed as passed.

## 3. Live-mode smoke test over real loopback sockets

`python tools/mock_api_server.py --port 8010` and `CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8010 streamlit run app/main.py`:

* `curl /api/v1/health` → 200 envelope with `provenance: demo_fixture`; `/capabilities` 200; unknown issuer 404 with a structured error;
  submitting without a session → 410 `SESSION_EXPIRED`.
* The browser journey ran in live mode with no page change: server log shows `POST /sessions` 201 → `POST …/advisory-acceptance` 200 →
  `POST /research/queries` 202 → four `GET /research/queries/{id}` 200.
* With the reference server then **stopped**, reloading the dashboard rendered the cached copy labelled *"Stale copy · 55 s old · refresh failed"*
  and *"Showing an older copy"* (screenshot reviewed). No crash, no stack trace.

This proves the UI's HTTP client and the contract against a **reference** implementation. It does **not** test any CII product
backend, which does not exist yet.

## 4. Tests and checks not executed, and why

| Not executed | Why |
|---|---|
| Any call to IIT chat/embeddings, Qdrant, Supabase, SEC EDGAR, or a database | Out of scope for the UI phase and not authorised (ADR-0017); the UI holds no provider credential. |
| GitHub Actions on the pull request | Pending at the time of writing; the same commands passed locally (section 1). |
| Manual keyboard-only and screen-reader walkthrough (NVDA/VoiceOver/JAWS) | No such tooling in this environment; only automated axe-core was run. Streamlit's native widgets provide the keyboard behaviour; custom HTML (chips, answer blocks) is plain text with ARIA groups. |
| Safari, Firefox, mobile phones | Chromium only; layouts verified at 1440 px and 820 px. Below ~640 px Streamlit stacks columns itself. |
| Load, soak and rate-limit capacity tests | No backend to load; the mock enforces the documented rules only. |
| Dark theme | Not implemented (light theme only). |
| Visual regression baselines | Screenshots are evidence, not golden files. |

## 5. External services actually contacted

* **PyPI** (dependency resolution/download and `pip-audit` vulnerability data) and the **npm registry** (fonts, axe-core) — build tooling only,
  through the session's egress proxy.
* **github.com** (gitleaks release download, checksum verified).
* **No CII provider** (IIT chat/embeddings, Qdrant, Supabase, SEC EDGAR) and no database was contacted. The browser contacted only 127.0.0.1.

## 6. Live data or infrastructure changes

None. No migration, bucket, collection, deployment, spend or production resource was touched.
