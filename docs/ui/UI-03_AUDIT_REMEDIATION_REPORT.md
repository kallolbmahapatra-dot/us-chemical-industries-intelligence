# UI-03 — Targeted remediation against the UI contract gap audit

**Scope:** Reconcile `docs/ui/audits/UI_CONTRACT_GAP_REGISTER.md` (audit PR
[kallolbmahapatra-dot/us-chemical-industries-intelligence#15](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/15),
audited baseline `accf63d`) against the current UI code, then fix the confirmed defects that can be fixed entirely
inside the UI layer, each with a regression test that fails before and passes after.
**Status:** synthetic-data UI demonstration only. **Not production-ready.** No architecture item is approved by this
work (see §11).
**Branch:** `claude/clever-noether-d0dzb6` · **Start:** `0a2ccfd` · **Date:** 2026-11-24

> Factual analysis of SEC filings. Not investment advice.

## 1. Initial state (verified before any edit)

| Check | Result |
|---|---|
| Branch / HEAD | `claude/clever-noether-d0dzb6` at `0a2ccfd8b992bd0ce499ac6e1e98968d26ef43d4` — matches the expected HEAD |
| Upstream | `origin/claude/clever-noether-d0dzb6` at `0a2ccfd`; 0 ahead / 0 behind; working tree clean |
| Commits since the audited baseline | `fec88f1`, `eb65032`, `9f08625`, `0a2ccfd` (UI-02 quality pass, `-DEMO` tickers, UI-02 docs) |
| Audit register | read in full from `origin/docs/ui-contract-gap-audit-20261124` (`0d39763`); that branch was only read, not checked out or modified |
| UI-02 report and developer guide | read in full (`docs/ui/UI-02_QUALITY_PASS_REPORT.md`, `docs/ui/DEVELOPMENT.md`) |
| Baseline checks | `uv run pytest` **258 passed**; `ruff check` clean; `ruff format --check` 75 files formatted; `uv lock --check` 46 packages |

The session's default branch (`claude/wizardly-faraday-560ao7`) was not used or modified; all work is on the branch
named in the request.

## 2. Method

1. Every UI-DEF finding was re-checked against the code at `0a2ccfd` — never assumed from the audit. Executable
   findings were reproduced with throw-away probes (Streamlit `AppTest` sessions and direct calls with fake services);
   the same probe script was then run unchanged against `0a2ccfd` and the final code (§3, "Probe at `0a2ccfd` →
   final").
2. Rendering questions were settled in **Chromium against Streamlit 1.66.1**, not by reading Streamlit's source:
   which escapes stop badge/colour directives, icons and emoji (§4.1).
3. Fixes in priority order of the request (trust badges → co-registrant links → non-completed answers → service
   errors → remaining UI-layer defects). One logical fix per commit, a targeted test run after each, full suite and
   Ruff before each commit, and a fail-before check (the new tests run against the pre-fix code).
4. Final checks at HEAD (§9) and a before/after browser audit of 33 page states with the same script (§10).

Probes, Playwright and axe-core ran from a scratch directory and are not project dependencies. The browser tooling is
kept as evidence in `docs/ui/evidence/ui-03/`.

## 3. Audit-to-current-code reconciliation

Status values are for the code at `0a2ccfd`, before UI-03 changed anything. Line references are to `0a2ccfd`.
"Approval" = whether the **remediation** needs an architecture-owner decision.

| ID | Original finding (audit, at `accf63d`) | Status at `0a2ccfd` | Evidence at `0a2ccfd` | Reproduction (probe at `0a2ccfd` → final) | Remediation | Approval | UI-03 outcome |
|---|---|---|---|---|---|---|---|
| UI-DEF-01 | SEC links validated against the cited issuer's CIK; co-registrant links suppressed | STILL PRESENT | `app/components/evidence.py:123` (`cik=c.issuer.cik`); `:229`, `:241` (`_cik_from`: fact issuer's CIK as fallback); demo critic `cii/app_services/demo/research.py:880-881` | AppTest, N §2 fixture `0001751788-26-000147` attributed to CIK 0000029915: "SEC link failed validation" in demo; 0 link buttons in live mode → links shown; 2 live link buttons with the archive URLs | UI checks structure, plus the filing's `archive_cik` when `FilingRef` carries it; never the cited issuer's CIK (UI-PRO-07); document and index links must share one archive folder | No (UI only). `Citation.archive_cik` (UI-GAP-06) would need the contracts stream | **FIXED** `2a9d0cd` |
| UI-DEF-02 | Streamlit directives pass the answer sanitizer (look-alike "Verified" badges) | STILL PRESENT | `app/components/safe.py:46-59` (HTML/links/images/math only); `md_escape` `:26-28` lets `:material/…:` icons through | `sanitize_answer_markdown(":green-badge[:material/verified: Verified]")` returned the input; Chromium rendered a real `stMarkdownBadge` + icon; `md_escape(":material/verified:")` rendered an icon → neither renders (§4.1, §10) | Neutralize badge/colour/leaf/container directives, icons and emoji in non-code service Markdown and in `md_escape` | No | **FIXED** `0ade5db` |
| UI-DEF-03 | Non-completed answers drop warnings, freshness, citations, calculations | STILL PRESENT | `app/components/answer.py:139-144` (text only); evidence rendered only in the `else` branch `:145-160`; inspector `app/pages/3_research.py:205` (completed only) | AppTest, `abstained`/`timed_out`/`budget_exhausted`/`failed` envelopes with a warning, freshness and a citation: freshness/warning/sources (False, False, False) → (True, True, True) for each | Render calculations, sources, warnings and freshness for every status; label partial evidence; inspector follows the latest answer of any status | No (UI-GAP-05 for a structured failure field remains) | **FIXED** `43f553d` |
| UI-DEF-04 | Sources page crashes on a 20-character non-accession input | STILL PRESENT | `app/pages/5_sources.py:61-62` | `abcdefghij-kl-mnopqr` → Streamlit exception (Pydantic `ValidationError`); partial input silently ignored → no exception, inline message, filter not applied | Validate with the contract's `ACCESSION_RE` before building `FilingSearch` | No | **FIXED** `92186e2` |
| UI-DEF-05 | Emptied catalogue filters silently replaced | STILL PRESENT | `app/pages/1_catalogue.py:78` (`classes or [CORE]`), `:81` (`tiers or [A]`) | Issuers shown 15 → 9 → 7 with the widgets empty → 15 → 0 → 0 with "Category … has no value selected" | Empty required filter = no rows and a message naming it | No | **FIXED** `fcfedd5` |
| UI-DEF-06 | Selection cannot be saved when P-UI-02 is absent | **FIXED** (UI-02 `fec88f1`, D11) | `app/components/state.py:121-124` reuses the last `SessionState`; `tests/e2e/test_resilience.py:131` | All five extensions `None`: picker keeps the selection across reruns (True → True) | — (UI-03 added an expiry notice when P-UI-02 *is* present, see DEF-07) | Contracts stream only if `get_session` becomes mandatory (P-UI-02) | Already fixed; re-verified |
| UI-DEF-07 | Service errors not caught; `user_message` lost | PARTIALLY FIXED (UI-02 D2) | `app/components/guard.py:28` catches only `CIIError`; `app/components/state.py:119` swallows an expired session (selection silently lost), `:127`, `:155` `CIIError` only; `app/components/answer.py:95` `log.exception` logs the exception message; no error code or correlation reference; `app/pages/7_history.py:32,74` silent reopen failure | `RuntimeError` from `catalogue.search` → whole page replaced by Streamlit's error → panel message with reference; expired session: selection lost without notice → notice | Catch every exception at the service boundary; show `user_message` + code, or a neutral message + reference; log type + frames, not the message; announce a replaced session; explain a failed reopen | No (UI-GAP-05 remains for the envelope) | **FIXED** in the UI layer `9d38f1a`, `d958011` |
| UI-DEF-08 | Lists truncated at 200 rows, no pagination | STILL PRESENT — and reproducible in **demo** mode, not only live | `page_size=200` with no second request: `app/components/state.py:172`, `app/pages/1_catalogue.py:84`, `app/pages/5_sources.py:62` | Sources page, no filters: 200 rows under "Filings · 207" → 207 rows; fakes with 4-row pages: catalogue 4 of 15 → 15, tiles from all rows | Bounded `fetch_all` over the existing `page` field; "Showing the first N of M" if the bound stops early | No (stable sort order for paging is UI-GAP-01) | **FIXED** `b718c93` |
| UI-DEF-09 | Catalogue cached for the whole session | STILL PRESENT | `app/components/state.py:166-179` | Renamed catalogue row never appears in the rail → appears after the 5-minute TTL | J §11 TTL (5 min) | Batch-completion invalidation needs a catalogue version (UI-GAP-08) | **PARTIALLY FIXED** `e637a80`; invalidation BLOCKED |
| UI-DEF-10 | Hard-coded dates, fiscal years, corpus window | PARTIALLY FIXED (UI-02 D13: finance periods derive from the catalogue date, `app/components/finance_ui.py:47`) | Sources years literal `[2026, 2025, 2024, 2023]` `app/pages/5_sources.py:56`; `CORPUS_DAYS` and `date.today()` fallback `app/components/context_panel.py:21,51`; saved years outside the pills dropped `:185` | Status service reporting 2030-01-15: Sources still offers FY2026–2023 → FY2030–2027 | Derive Sources years like the inspector; keep saved years | Corpus window and available periods need a service (UI-GAP-09, D-11) | **PARTIALLY FIXED** `c23e58e`; rest BLOCKED |
| UI-DEF-11 | One constant `user_ref`; `requested_by="ui"` | STILL PRESENT | `app/components/state.py:126` (`"anon:streamlit"`); `app/pages/2_issuer.py:167` | Inspection | HMAC of a per-browser token (K §3) | **Yes** — identity model depends on UI-DEC-01 / D-22 and on provisioning `CII_SESSION_HMAC_KEY`; the request forbids assuming authentication | **BLOCKED** |
| UI-DEF-12 | Catalogue table misstates amendments and unknown domicile | STILL PRESENT | `app/pages/1_catalogue.py:118` ("Incorporated in None · US-listed"), `:122` (10-K + 10-K/A summed), `:123` (no 10-Q/A) | Fixture rows: `us_domiciled=None` → "Unknown"; unlisted foreign → no "US-listed"; 10-K/10-K/A/10-Q/10-Q/A separate | Per J §3.2 and F §4.2 | No | **FIXED** `fcfedd5` |
| UI-DEF-13 | Data-derived strings unescaped in tooltips, flashes, form badges | STILL PRESENT (worse than audited: `md_escape` also let icons through) | `app/components/shell.py:66,80`; `app/pages/3_research.py:133`; `app/components/context_panel.py:43,72,88`; `app/components/badges.py:61-67`; citation check names in `evidence.py` tooltip | Hostile issuer name rendered a badge/icon in the selection card (Chromium) → literal | Escape at every call site; `md_escape` neutralizes directives (DEF-02) | No | **FIXED** `bac1ab6` (+ `0ade5db`) |
| UI-DEF-14 | "Refresh queued" whatever the returned job says | STILL PRESENT | `app/pages/2_issuer.py:167-168` | Queued / deduplicated / running `JobRef`: 3× "Refresh queued" → three distinct messages | Distinguish new, already requested, running, finished, did not run; `CIIError` (cool-down) stays information | No (`requested_by` unchanged, see DEF-11) | **FIXED** `3e33fd7` |
| UI-DEF-15 | UI branch cannot be combined with the base branch | STILL PRESENT | Read-only `git merge-tree` of `origin/feat/amb08-qdrant-reconciliation` and HEAD: conflicts in `README.md`, `cii/__init__.py`, `pyproject.toml`; `tests/unit/test_architecture.py:65-66` applies the network-client ban to all of `cii/` | Executed (read-only) | Reconcile project files, scope the client ban, CI (UI-DEC-08) | **Yes** — base-branch owner and project owner; outside the UI layer; merging/rebasing is out of scope | **BLOCKED** |
| UI-DEF-16 | Demo-only statements hard-coded | STILL PRESENT | `app/pages/7_history.py:17-18`; `app/pages/8_settings.py:66`; `cii/app_services/demo/research.py:463` ("decision D-37") | Live display mode showed "memory only" → no persistence claim; "D-37" in answers → none on any page | Mode-dependent text; no undecided decision IDs in user-facing text | Final wording: UI-DEC-03 / UI-DEC-04 (owner) | **FIXED** `18bc0f8` |
| UI-DEF-17 | Retry offered for every outcome, including refusals | STILL PRESENT | `app/components/answer.py:186-193`; enshrined by `tests/e2e/test_app_flows.py:76` | Retry on refused and completed (True, True) → (False, False) | Retry only for `failed`/`timed_out` and raised errors with `retryable` | What counts toward the limit (UI-DEC-07); `failed` stays retryable while the envelope has no flag (UI-GAP-05) | **FIXED** in the UI layer `9d38f1a` |

### 3.1 Defects found during reconciliation (not in the register)

| ID | Defect | Evidence at `0a2ccfd` | Reproduction | Outcome |
|---|---|---|---|---|
| UI-03-N1 | A saved filing-date range outside the computed window crashed the research page (`StreamlitValueBelowMinError`) | `app/components/context_panel.py:174-178` | Service filter `filing_date_from=2015-01-01` → exception → none; range shown as applied | **FIXED** `c23e58e` |
| UI-03-N2 | Any inspector change reset service-set `form_families` to `None` and dropped saved fiscal years the pills did not show (the audit mentions the first in the UI-GAP-01 `QueryFilters` row) | `app/components/context_panel.py:64-69`, `:185` | `form_families=[10-K]`, then toggle amendments → `None` → kept and shown | **FIXED** `c23e58e` |
| UI-03-N3 | A failed history reopen navigated to the research page with nothing loaded and no message | `app/pages/7_history.py:32` (`quiet=True`), `:74` (`on_click`, then `switch_page` regardless) | Fake `answer()` raising → no feedback → message on the History page, no navigation | **FIXED** `d958011` |
| UI-03-N4 | CSV downloads wrote formula-like text unquoted (audit §11.1, S4 hardening) | `app/components/finance_ui.py:85-108` | Issuer name `=HYPERLINK(…)` → `'=HYPERLINK(…)`; numbers unchanged | **FIXED** `a868891` |

### 3.2 Architecture gaps, proposals and decisions

These are not UI-01/UI-02 coding faults. None was decided or implemented as approved here.

| Item | Status | UI-03 relation |
|---|---|---|
| UI-GAP-01 provisional types (`CatalogueSearch`, `Page`, `IssuerProfile`, `QueryFilters`, `SessionState`, `JobRef`, `IssuerFreshness`, `RefusalInfo`, …) | OPEN — contracts owner | Used as-is; `cii/contracts/` unchanged |
| UI-GAP-02 no principal/role in facade signatures | OPEN — project owner | Untouched (no authentication added) |
| UI-GAP-03 session lifecycle | OPEN | Expired session now announced (UI only) |
| UI-GAP-04 progress mechanism / UI-DEC-06 | OPEN | Untouched |
| UI-GAP-05 no failure field / resolved scope in `AnswerEnvelope` | OPEN | Reason `failed` stays retryable; failure text still comes from `answer_markdown` |
| UI-GAP-06 `Citation` lacks `archive_cik`, anchor responsibility | OPEN | DEF-01 fixed without it (structure-only check, UI-PRO-07) |
| UI-GAP-07 ownership of warning texts | OPEN | Untouched |
| UI-GAP-08 catalogue version for cache invalidation | OPEN | Blocks the rest of DEF-09 |
| UI-GAP-09 corpus window and available periods | OPEN | Blocks the rest of DEF-10 |
| UI-GAP-10 research-scope intent in the request | OPEN | Untouched |
| UI-GAP-11 … UI-GAP-14 | OPEN | Untouched (`CONTRACT_VERSION`, layout, admin) |
| P-UI-01 … P-UI-05 | PROPOSED, unapproved | `cii/app_services/api.py` unchanged; treated as optional as before |
| UI-PRO-07 UI-side structural link check | Applied **inside the UI only**; no contract or F text changed | DEF-01 |
| UI-PRO-08 visitor advisory | Not applied — wording/placement is UI-DEC-04 | — |
| UI-PRO-06, 09, 10, 11 | Not applied — owner / tooling decisions; `bundle.py` unchanged | — |
| UI-DEC-01 … UI-DEC-14 (incl. D-22, D-37, D-24, D-28) | OPEN — none decided | The demo still applies its own cap and ordering; its text now calls the selection "a provisional demo rule" instead of citing D-37 |

## 4. Defects fixed — details and evidence

### 4.1 Trust badges (UI-DEF-02, UI-DEF-13) — `0ade5db`, `bac1ab6`

Browser probe (Chromium, Streamlit 1.66.1) on `st.markdown` output:

| Input variant | Renders |
|---|---|
| raw `:green-badge[:material/verified: Verified]`, and the old sanitizer output | badge + verified icon |
| old `md_escape` output (`\[`, `\]` escaped) | empty badge element + verified icon |
| `\:` only | directive stopped, but `:material/…:` icons and `:emoji:` still render (matched on unescaped text) |
| U+2060 after `:` only | icon/emoji stopped, but the bracketed text vanished |
| `\:` + U+2060 (adopted) | everything literal, no text lost; table alignment rows and code spans unaffected |

* `safe.sanitize_answer_markdown()` and `safe.md_escape()` insert `\:` + U+2060 before any `:` that starts a
  directive, icon or shortcode. Closed unindented fences and inline code spans are left verbatim. Code detection is
  deliberately a subset of CommonMark (no blank line or pipe in a span; unclosed fences are text), so a pseudo span
  can never shield a directive; the worst case is a backslash shown inside code. `$` is no longer escaped inside code.
* Escaping added where data reached Markdown raw: rail and scope-summary tooltips, remove-button tooltip, demo-notice
  tooltip, two flashed service messages, citation check names, and `form_badge` (previously only stripped brackets).

### 4.2 Co-registrant SEC links (UI-DEF-01) — `2a9d0cd`

H §8.2 V4: the Archive URL is built from the filing's verified `archive_cik` and is valid for every filer of a joint
filing. `evidence.sec_links()` now takes `archive_cik` (from `FilingRef`, else `None`) and never the cited issuer's
CIK; the calculation-trace fallback to the fact issuer's CIK is removed. Structural checks are unchanged
(`cii/contracts/sec_links.py` untouched) and a new check requires both links to come from one archive folder.
Live-mode links render as `st.link_button` with `target="_blank"` and `rel="noreferrer"` (browser, §10).
The demo critic (`research.py:880-881`) still compares with the issuer CIK; it is fixture code standing in for
`CitationValidator`, the demo dataset has no co-registrant filings, so it was left unchanged (§7).

### 4.3 Abstained, failed and other non-completed answers (UI-DEF-03) — `43f553d`

`answer._evidence()` renders calculations, sources, warnings and per-issuer freshness for every status; refusals and
clarifications keep their message and suggestion and now also show warnings and freshness. When a non-completed run
carries evidence the card says: "This run ended before a complete answer was written. The sources and calculations
below are what the research service returned; each shows its own validation status."

### 4.4 Service errors and missing capabilities (UI-DEF-04, 07, 14, 17, UI-03-N3) — `9d38f1a`, `d958011`, `92186e2`, `3e33fd7`

* `guard.describe()` / `service_call()`: `CIIError` → `user_message` + error code; anything else → "The service failed
  unexpectedly. Please try again later." + reference. Log: reference, exception type, frames — the regression test
  asserts that the exception message (which can contain typed text) is absent from the log.
* Session open, selection updates, refresh and the research run use the same handling; an expired session is
  announced ("…no longer available, so a new one was started — your company selection and filing filters were
  cleared.").
* Retry: `failed`, `timed_out`, raised errors with `retryable=True` (unexpected errors count as retryable). Not for
  `completed`, `abstained`, `refused`, `needs_clarification`, `budget_exhausted`.

### 4.5 Remaining UI-layer defects — `fcfedd5`, `18bc0f8`, `c23e58e`, `a868891`, `b718c93`, `e637a80`

Catalogue filters and table (DEF-05, DEF-12); mode-dependent persistence text and no undecided decision ID
(DEF-16); inspector filters and Sources years (N1, N2, DEF-10 partial); CSV formula neutralization (N4); bounded
paging (DEF-08); five-minute catalogue TTL (DEF-09 partial). Details in each commit message.

## 5. Findings still open or blocked

| ID | State | Why |
|---|---|---|
| UI-DEF-11 | BLOCKED | Per-visitor `user_ref` needs the identity model (UI-DEC-01 / D-22) and a provisioned `CII_SESSION_HMAC_KEY`; the request forbids adding authentication or deciding D-22 |
| UI-DEF-15 | BLOCKED | Requires reconciling `pyproject.toml`, `cii/__init__.py`, `README.md` and the architecture test's scope with the base branch, plus a tooling decision (UI-DEC-08); merging/rebasing and other branches are out of scope |
| UI-DEF-09 (rest) | BLOCKED | Invalidation on availability-batch completion needs a catalogue version (UI-GAP-08) |
| UI-DEF-10 (rest) | BLOCKED | Corpus window and periods with data are not exposed by any service (UI-GAP-09, D-11); the UI still uses the 1,825-day convention and falls back to today's date when no catalogue date is reported |
| UI-DEF-17 (rest) | Owner | Whether refusals/failures count toward the rate limit (UI-DEC-07); the demo limiter still counts every attempt |
| UI-GAP-01 … 14, P-UI-01 … 05, UI-DEC-01 … 14 | OPEN | Architecture items (§3.2) |
| Visitor advisory (UI-PRO-08) | Owner | Wording and placement (UI-DEC-04) not decided |

## 6. Residual risks observed (not fixed)

* Model text can still use ordinary Markdown headings, bold text or Unicode symbols (for example "### Sources" or
  "✓ Verified" typed as text). These cannot draw Streamlit badge elements, but could imitate section titles; deciding
  the allowed answer formatting is an owner/agents-stream matter (J §5).
* "Copy" copies `[n]` markers without the source list (UI-TST-11).
* UI-02 §7 items still apply (mobile drawer stays open, Streamlit deep-link 404 probes, canvas data grids,
  Google Fonts, contract overlap with other branches).

## 7. Files changed (`0a2ccfd..HEAD`)

| File | Change |
|---|---|
| `app/components/safe.py` | directive/icon/emoji neutralization; code-aware sanitizer |
| `app/components/badges.py` | `form_badge` escapes the form type |
| `app/components/shell.py`, `app/pages/3_research.py`, `app/components/context_panel.py` | escaped tooltips and flashes; inspector filters keep service fields, widened date bounds, `fiscal_year_options()`, latest-answer source context |
| `app/components/evidence.py` | `sec_links(archive_cik=…)`, same-folder check, no issuer-CIK fallback |
| `app/components/answer.py` | evidence for every status, partial note, `can_retry`, failure description |
| `app/components/guard.py` | `ServiceFailure`, `describe()`, all exceptions handled, log without message text |
| `app/components/state.py` | session expiry notice, guarded selection updates, `Turn.retryable`, `fetch_all`/`MAX_PAGES`, catalogue TTL |
| `app/components/finance_ui.py` | `csv_cell` formula neutralization |
| `app/pages/1_catalogue.py` | empty-filter state, domicile/amendment columns, paging |
| `app/pages/2_issuer.py` | refresh outcomes |
| `app/pages/5_sources.py` | accession validation, derived years, paging |
| `app/pages/7_history.py`, `app/pages/8_settings.py` | mode-dependent persistence text; reopen feedback |
| `cii/app_services/demo/research.py` | one fixture string: no "decision D-37" in user-facing text |
| `tests/unit/test_safe_rendering.py`, `tests/unit/test_finance_csv.py` (new) | unit regressions |
| `tests/e2e/test_answer_rendering.py`, `test_data_escaping.py`, `test_service_degradation.py`, `test_catalogue_table.py`, `test_mode_wording.py`, `test_paging.py` (new); `test_ui_behaviour.py`, `test_app_flows.py` | AppTest regressions; `test_refusal_and_retry` → `test_refusal_offers_no_retry` |
| `docs/ui/DEVELOPMENT.md` | conventions updated (safe rendering, SEC links, service errors, lists) |
| `docs/ui/UI-03_AUDIT_REMEDIATION_REPORT.md` (new), `docs/ui/evidence/ui-03/` (new), `docs/ui/screenshots/ui-03/` (new) | this report, browser tooling and results, screenshots |

Unchanged (verified with `git diff --stat 0a2ccfd HEAD -- …`, empty): `architecture-design/`, `cii/contracts/`,
`cii/app_services/api.py`, `cii/app_services/bundle.py`, `pyproject.toml`, `uv.lock`, `.streamlit/`. No ADR,
register, SQL, specification or validator was touched.

## 8. Regression tests added

74 tests (258 → 332). For each fix commit the new tests were run against the pre-fix code (`git stash` of the
`app/` change) and failed:

| Finding | Tests | Failing before the fix |
|---|---|---|
| UI-DEF-02 | `test_safe_rendering.py`: 12 directive payloads (sanitizer), `md_escape`, code/table preservation; `test_answer_rendering.py::test_model_text_cannot_draw_trust_badges` | 15 of 15 |
| UI-DEF-13 | `test_data_escaping.py` (3) | 3 of 3 |
| UI-DEF-01 | `test_answer_rendering.py`: demo + live links, basis-filing archive CIK; 4 negative guards (traversal, accession, query, mixed folders) | 3 positive cases (negatives pass before and after by design) |
| UI-DEF-03 | `test_answer_rendering.py`: 4 non-completed statuses, refused + clarification, completed unchanged | 6 of 7 (the completed control passes) |
| UI-DEF-07 / 17 | `test_service_degradation.py`: retry by status (7) and by `retryable` (2), unexpected error + log content, code display, selection error, expired session; `test_app_flows.py::test_refusal_offers_no_retry` | 12 (the 2 retry cases for `failed`/`timed_out` passed before: Retry was always offered) |
| UI-03-N3 | `test_history_reopen_failure_is_explained_and_stays_on_history` | 1 of 1 |
| UI-DEF-04 | 3 malformed inputs + valid filter | 3 (valid filter passes before) |
| UI-DEF-14 | `test_refresh_outcomes_are_distinguished` | 1 of 1 |
| UI-DEF-05 / 12 | `test_catalogue_table.py` (2) | 2 of 2 |
| UI-DEF-16 | `test_mode_wording.py` (3) | 3 of 3 |
| UI-03-N1 / N2, UI-DEF-10 | `test_ui_behaviour.py` (3) | 3 of 3 |
| UI-03-N4 | `test_finance_csv.py` (9) | collection error (helper absent) |
| UI-DEF-08 | `test_paging.py` (5, incl. the bound and its notice) | 5 of 5 |
| UI-DEF-09 | `test_catalogue_index_refreshes_after_the_j11_ttl` | 1 of 1 |

Audit test gaps now covered: UI-TST-04 (string level, AppTest, and browser probe), UI-TST-05 (live link rendering in
AppTest and Chromium), UI-TST-06, UI-TST-07, UI-TST-10 (pagination and cache expiry; not reload/URL), UI-TST-11 (CSV
contents, partly), UI-TST-13 (log content for unexpected errors, partly). Still uncovered: UI-TST-01/02 (full
browser matrix, screen readers), UI-TST-03, UI-TST-08, UI-TST-12, UI-TST-14, UI-TST-15.

## 9. Commands and actual results (final HEAD of the code)

| Command | Result |
|---|---|
| `uv run pytest` | **332 passed** |
| `uv run ruff check .` | All checks passed! |
| `uv run ruff format --check .` | 84 files already formatted |
| `uv lock --check` | Resolved 46 packages (lockfile unchanged) |
| `cd architecture-design/v0.9.3 && uv run --project ../.. python -m pytest -q tests` | 847 passed, 130 skipped (PostgreSQL tests; `CII_TEST_PG` unavailable) |
| `git merge-tree --write-tree --name-only origin/feat/amb08-qdrant-reconciliation HEAD` (read-only) | conflicts: `README.md`, `cii/__init__.py`, `pyproject.toml` (UI-DEF-15 unchanged) |

Not executed: Safari/Firefox, screen readers, PostgreSQL-backed tests, any live SEC/IIT/Qdrant/Supabase/embedding/
database call or deployment.

## 10. Browser verification

`docs/ui/evidence/ui-03/verify.js` (Playwright, Chromium; axe-core 4.10.2 with WCAG 2.0/2.1 A and AA tags) ran the
same 33 page states at `0a2ccfd` and at the final code: desktop 1440×900, tablet 834×1112, mobile 390×844. Two apps
per run: the probe entry `docs/ui/evidence/ui-03/browser_probe_main.py` (crafted envelopes in live display mode, a
hostile issuer name) and the standard demo app (industry answer, catalogue incl. emptied filter, sources with a
malformed accession, history, financials, comparison, settings). Raw results:
`docs/ui/evidence/ui-03/{before,after}-results.json`.

| Check (identical at all three viewports) | `0a2ccfd` | Final |
|---|---|---|
| Badge elements / icons / emoji drawn by model text in the answer body | 2 / 1 / yes | 0 / 0 / no |
| Citation-marker styling `[1]` in the answer body | 1 | 1 |
| Co-registrant SEC links | none ("SEC link failed validation") | 4 links (2 answers), archive-CIK URLs, `target=_blank`, `rel=noreferrer` |
| "Data freshness" / "Warnings" sections over completed + abstained + refused | 1 / 1 | 3 / 3 |
| Partial-evidence note on the abstained answer | no | yes |
| Retry on completed / abstained / refused | yes | none |
| Hostile issuer name in the selection card | renders a badge/icon | literal text |
| Settings in live display mode claims "memory only" | yes | no |
| Industry answer cites "D-NN" | yes | no (cap still stated: "12 of 14") |
| Catalogue with Category emptied | grid shown (fallback rows) | no grid, message |
| Sources with `0099000101-26` | no message | inline message |
| axe-core violations (33 states) | 0 | 0 |
| Page / main-area horizontal overflow | 0 / 0 | 0 / 0 |
| Streamlit exception elements | 0 | 0 |
| Console errors | 42, all 404s of `/<page>/_stcore/health` and `/<page>/_stcore/host-config` (Streamlit deep-link probes, UI-02 §7) | same 42 |

Screenshots (desktop, 2×; same probe at both commits):

| `0a2ccfd` | Final |
|---|---|
| ![Before: model text draws Verified and Synthetic demo badges; SEC link suppressed; Retry offered](screenshots/ui-03/before-completed-answer-with-model-badges.jpg) | ![After: model text literal; real Verified badge only on the citation; SEC links shown; no Retry](screenshots/ui-03/after-completed-answer-with-model-badges.jpg) |
| ![Before: abstained answer without sources, warning or freshness](screenshots/ui-03/before-abstained-answer.jpg) | ![After: abstained answer with partial-evidence note, sources, warning and freshness](screenshots/ui-03/after-abstained-answer.jpg) |

## 11. Commits and remote branch state

| Commit | Change |
|---|---|
| `0ade5db` | neutralize Streamlit directives, icons and emoji in service text (DEF-02) |
| `bac1ab6` | escape data-derived text in tooltips, flashes and form badges (DEF-13) |
| `2a9d0cd` | validate SEC links by archive CIK, never the cited issuer's CIK (DEF-01) |
| `43f553d` | keep warnings, freshness and partial evidence for every run status (DEF-03) |
| `9d38f1a` | degrade safely on any service error; retry only when it can help (DEF-07, DEF-17) |
| `d958011` | explain a failed history reopen (N3) |
| `92186e2` | validate the Sources accession filter (DEF-04) |
| `3e33fd7` | distinguish refresh outcomes (DEF-14) |
| `fcfedd5` | catalogue filters and table (DEF-05, DEF-12) |
| `18bc0f8` | demo-only persistence claims only in demo mode (DEF-16) |
| `c23e58e` | inspector filters; no hard-coded years (N1, N2, DEF-10 partial) |
| `a868891` | CSV formula neutralization (N4) |
| `b718c93` | bounded paging (DEF-08) |
| `e637a80` | five-minute catalogue TTL (DEF-09 partial) |
| this commit | `docs(ui)`: this report, developer-guide update, browser evidence and screenshots |

All commits are on `claude/clever-noether-d0dzb6` only and are pushed to `origin/claude/clever-noether-d0dzb6`; the
report commit is the branch tip. No merge, rebase, cherry-pick or force-push; no other branch modified; no pull
request opened.

## 12. Approvals and production readiness

**Architecture approvals remain outstanding.** UI-03 approves nothing and decides nothing: J, F, K, M and N stay
PROPOSED; the provisional contract types and P-UI-01 … P-UI-05 remain unapproved; D-22, D-24, D-28, D-35, D-37 and
every UI-DEC item remain open. UI-DEF-11 and UI-DEF-15 are blocked on those decisions.

**The workspace is not production-ready.** It runs only on labelled synthetic data; live services, authentication
or its replacement (D-22), persistence and retention (D-24/D-28), deployment and hosting (D-23), a security review
and the M9 gate are all outstanding.
