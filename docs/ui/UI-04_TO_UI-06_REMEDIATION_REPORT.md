# UI-04 to UI-06 — Controlled functional remediation

**Scope:** fix the outstanding UI correctness and reliability defects listed in the UI-04 … UI-06 request, in three
separately identifiable commits, each with regression tests that fail on the pre-fix code and pass afterwards.
This is product-correctness work, not a security-hardening exercise.
**Status:** synthetic-data UI demonstration only. **Not production-ready. No architecture item is approved by this
work** (§12).
**Branch:** `claude/clever-noether-d0dzb6` · **Date:** 2026-11-24

> Factual analysis of SEC filings. Not investment advice.

| | SHA |
|---|---|
| Starting point (verified as the remote HEAD before any edit) | `b8b03ec3b1f2307d94c4b7208b14b41ba0940e72` |
| UI-04 — rendering and citation correctness | `673b941ab971806a08e37958ff56f24497573531` |
| UI-05 — application state and service reliability | `309f5759556771b9b2e127ab688f7820ecc1468d` |
| UI-06 — paging, cache and presentation correctness | `3d536d522e037ba157124cf1eb773d4e6986e72d` |
| Final code SHA (all fixes) | `3d536d522e037ba157124cf1eb773d4e6986e72d` |
| This report, browser evidence and screenshots | the documentation commit that adds this file, directly on top of `3d536d5` (the branch tip) |

## 1. Starting state

| Check | Result (executed in this session) |
|---|---|
| Remote branch HEAD | `origin/claude/clever-noether-d0dzb6` = `b8b03ec` — matches the stated UI-03 baseline; working tree clean |
| `uv run pytest` | 332 passed |
| `uv run ruff check .` / `uv run ruff format --check .` | All checks passed / 84 files already formatted |
| `uv lock --check` | Resolved 46 packages; `uv.lock` sha256 `9e632416…737b`, `pyproject.toml` sha256 `d50807c0…87da` |

The session's default branch (`claude/peaceful-gauss-mgzvno`) was not used; all work is on the branch named in the
request.

## 2. Inputs and method

* **The Haiku and Fable review documents were not available** — they are not in the repository, on any remote branch,
  or in this session. The defect list was taken from the request itself, and every item was first reproduced against
  `b8b03ec` (or the previous UI commit) before it was changed. Where an item could not be reproduced, this report says
  so (the dollar-sign item, §5.3).
* Rendering questions were settled in **Chromium against Streamlit 1.66.1**, not by reading Streamlit's source: a render
  probe draws every payload raw, through the pre-fix sanitizer and through the fixed one, and counts what Streamlit
  actually draws (badges, icons, KaTeX, links, images, checkboxes).
* For each commit: regression tests written first; the defect demonstrated by running them against the pre-fix
  `app/` code (`git stash push -- app/`, tests unchanged); fix; targeted then full test run; Ruff; full diff review;
  check that no excluded path changed. Fail-before logs: `docs/ui/evidence/ui-0{4,5,6}/fail-before.txt`.
* No live SEC, IIT, Qdrant, Supabase, embedding or database call was made. Every test runs with the `no_network`
  fixture (any outbound socket fails the test); all fixtures are synthetic.

**Executed versus author-reported.** Every result in this report was executed in this session by the author (Claude
Code) with the commands in §8 and is reproducible from the committed tests and tooling. None has been independently
re-run by a reviewer. Statements about UI-03 that were not re-run here are marked "(UI-03 report)".

## 3. Scope 1 — rendering and citation correctness (UI-04, `673b941`)

### 3.1 Model text drawing application-owned trust badges

**Cause.** `sanitize_answer_markdown()` leaves code verbatim and neutralizes everything else, so its decision about what
is code has to match the renderer's exactly. At `b8b03ec` it did not:

* inline code spans were found with a regular expression that, when it rejected one span (pipe, newline, escaped
  backslash), paired the *next* backticks differently from CommonMark — so text the renderer drew as text was left
  verbatim as "code";
* fences were found with Python's `str.splitlines()`, which also splits on U+2028/2029, NEL, VT, FF and FS/GS/RS (one
  line for CommonMark), while inline spans accepted a lone CR (a line break for CommonMark);
* an indented fence opener (1–3 spaces) and the HTML blocks `<?`, `<!X`, `<![CDATA[` (not removed by the tag filter)
  changed which later fence lines the renderer paired;
* the `$` escape ignored backslash parity, so an escaped backslash before `$` left math active.

**Before / after in Chromium** (`docs/ui/evidence/ui-04/render-probe-{before,after}.json`; payload ids are
`BOUNDARY_PAYLOADS` in `tests/unit/test_safe_rendering.py`):

| Payload class | Ids | Through the `b8b03ec` sanitizer | After UI-04 |
|---|---|---|---|
| Inline-code boundary | `pipe-span`, `escaped-backslash`, `multiline-span`, `cr-heading`, `escaped-opener-run`, `nested-link-dest` | real "Verified" badge + verified icon in each; `nested-link-dest` also drew a model-controlled link (`href="x%60y"`) | 0 badges, 0 icons, 0 model links |
| Alternative fence separators | `u2028-fence`, `u2029-fence`, `nel-fence`, `vt-fence`, `ff-fence`, `fs-fence` | badge + icon in each | 0 / 0 |
| Fence boundaries | `indented-opener`, `indented-opener-3`, `html-pi-block`, `html-decl-block`, `cdata-block` | badge + icon in each | 0 / 0 |
| Other look-alikes | `katex-box` (KaTeX `\colorbox{lime}{Verified}`), `task-list` (checked box + "Verified"), `ref-image-in-quote` (reference-style image, e.g. a "Verified" badge image) | 1 KaTeX box, 1 checkbox, 1 `<img>` | none |
| Regression guards (already safe at `b8b03ec`) | `html-pi-inline`, `crlf-fence`, `list-fence-closer`, `quote-fence-closer`, `unclosed-tilde`, `tilde-fence-info`, `double-run`, entity-encoded icons, fence info strings, `~5%` | nothing drawn | nothing drawn |
| Legitimate sample (`LEGIT`) | headings, bold, lists, table with alignment row, inline code `us-gaap:Revenues`, fenced block, `[1]` markers, `$6,420.5M` | rendered | rendered identically: same 2 inline code spans, fenced block, table, 3 code-styled citation markers, dollar amounts, heading anchor |

In total, **17 payloads drew a badge plus icon through the pre-fix sanitizer; after the fix none does.** The only links
left in any probe output are Streamlit's own heading anchors (`#findings`).

**Fix (`app/components/safe.py`).** Line separators are normalized to `\n` first. Only an unindented fence with a
closing fence is code; inside text lines, only a code span that closes on the same line and contains no pipe is code.
Every other `` ` ``, `<`, `[`, `]`, `$` and `~` in answer text is escaped with correct backslash parity (they render as
the same character), and Streamlit colon tokens are neutralized as before (`\:` + U+2060). The renderer is left with no
unescaped delimiter it could pair differently from the sanitizer — whatever block structure it builds.
Application-owned badges are unaffected: they come only from `badges.py` constants, never from service text.
Accepted degradations, all in the safe direction: a fence inside a list item or quote, a code span containing a pipe,
and a code span that crosses a line are shown as text with literal backticks.

**Tests.** `canonical_violations()` in `tests/unit/test_safe_rendering.py` checks the output form independently of the
implementation (only CommonMark line breaks; every fence unindented and closed; every unescaped backtick run opens a
same-line, pipe-free span; nothing outside code can start HTML, a link, an image, math, a tilde fence or a directive).
It flags all 27 boundary payloads in the pre-fix output. Added: 27 sanitizer cases, 27 `md_escape` guards, 12 UI-03
directive payloads re-checked against the stricter form, exact-output cases, a legitimate-content case, and 27 app-level
cases (`test_model_text_cannot_draw_badges_through_code_or_fence_boundaries`, completed and abstained runs, asserting
that the genuine citation "Verified" badge still renders).

### 3.2 SEC citation links and the archive CIK

**Before (`b8b03ec`).** `render_citation()` called `sec_links(..., archive_cik=None)`, so a citation link was checked
for structure only: any well-formed URL with the right accession was shown, whatever CIK folder it pointed to. A
citation marked **failed validation** still showed its links.

**Fix (`evidence.py`, `answer.py`, `state.py`).**

* The cited issuer's CIK is never used for links. The archive CIK comes from **filing metadata**: the `FilingRef`s in the
  answer's own calculations, and the filing registry (proposed P-UI-04) looked up by accession and cached for five
  minutes.
* A link is shown only when that archive CIK is established, every source agrees, it is a well-formed 10-digit CIK,
  and both URLs validate against it in one archive folder — using the shared validator unchanged
  (`cii/contracts/sec_links.py`).
* Missing, malformed or conflicting archive CIK → no link, with the caption "SEC link not shown: the filing's archive
  CIK is not established by the filing metadata, so the link cannot be validated."
* `validation.status == invalid` → no link: "SEC links are not shown because this citation failed validation."
  (weak-support citations keep a validated link).
* A `FilingRef` carrying URLs but no `archive_cik` is no longer linked either.

**Consequence to note:** with a live research service that does not provide the filing registry (P-UI-04) or a
calculation `FilingRef` for the cited filing, citations show no SEC link until `Citation` carries its archive CIK
(UI-GAP-06). The demo registry supplies every demo filing, so demo citations keep their (disabled) links.

**Acceptance tests** (`tests/e2e/test_sec_archive_links.py`, 25 cases):

| Required case | Test(s) | Pre-fix |
|---|---|---|
| Valid issuer filing | `test_valid_issuer_filing_links_when_registry_confirms_its_archive_cik` | passed (control) |
| Valid co-registrant filing | `test_valid_co_registrant_filing_links_with_the_parent_archive_cik`, `…from_the_answers_calculation_filing_ref`, `…several_registry_rows_agreeing…` | passed (control) |
| Incorrect archive CIK | `test_incorrect_archive_cik_withholds_the_link`, `test_conflicting_archive_ciks_withhold_the_link` | **failed** (links shown) |
| Missing archive CIK | `test_missing_archive_cik_withholds_the_link[no-registry, unknown-accession, archive-cik-unverified, registry-error]`, `…no_disabled_demo_buttons…`, `test_filing_ref_without_archive_cik_is_not_linked` | **failed** (links shown) |
| Malformed accession numbers | `test_malformed_accession_in_the_url_is_not_linked[short, letters, dashed]`, malformed-accession branch of `test_archive_cik_for_…` | URL cases passed (structural check already caught them); unit case failed (helper absent) |
| Malformed archive CIK | `test_malformed_archive_cik_from_metadata_is_never_trusted` ×4 | **failed** |
| Failed-validation citations | `test_citation_marked_failed_validation_never_links[live, demo]` | **failed** (links shown) |

Six UI-03 link tests were updated to establish the archive CIK through a registry fake (they asserted the old
structure-only behaviour).

**UI-04 fail-before:** 81 of the new or updated tests fail against the pre-fix `app/` code (39 unit, 27 app-level
rendering, 15 SEC-link); the remaining new tests are positive controls or guards that pass before and after.

## 4. Scope 2 — application behaviour (UI-05, `309f575`)

Tests: `tests/e2e/test_app_reliability.py` (20 cases). **Fail-before:** 15 of 20 fail on the UI-04 code, plus the
updated `test_history_reopen_failure_is_explained_and_stays_on_history`; the other 5 are controls.

| # | Defect (reproduced on the pre-fix code) | Fix | Evidence after |
|---|---|---|---|
| 1 | **Composer gating when status fails:** a configured status service that raised was treated like "not reported": composer and suggestions enabled, nothing said | `state.status_check()` separates not-provided / reported / failed. A failed check pauses research chat with "System status could not be checked, so research chat is paused. Try again in a moment."; inspector and Settings say "System status could not be retrieved" with a reference. No status service at all still means no status gate (F §2.10). | `test_composer_is_paused_when_the_status_service_fails`, `…without_a_status_service_follows_the_scope_only` (control), `test_live_mode_status_failure_is_also_explained_on_settings`; Chromium, 3 viewports: composer disabled with that placeholder |
| 2 | **History reopen replaced the open conversation** silently | "Open" asks first when the chat has questions of its own ("N questions are open … Opening this answer replaces that conversation"), with "Open in a new conversation" / "Cancel"; a thread made only of reopened answers needs no confirmation; a failed reopen replaces nothing | 3 history tests; Chromium screenshot `docs/ui/screenshots/ui-04-06/history-reopen-confirmation.jpg` |
| 3 | **Stale sources:** after an envelope-less failed run, the inspector listed the previous answer's filings as "cited in the latest answer" | the inspector follows only the latest turn and says "The latest question returned no cited filings." | `test_envelope_less_latest_run_does_not_show_an_older_answers_sources` |
| 4 | **Unexpected exceptions:** Financial Analysis and Company Comparison caught only `CIIError` — any other exception replaced the page with Streamlit's error; messages lacked the error code | both use `guard.describe()` (message + code, or neutral message + reference; exception text not shown or logged); Financial Analysis reports per cell and keeps the other results; Comparison clears the old result. Sources already did this (control). | 4 tests; no exception elements in 30 Chromium states |
| 5 | **Retry gating:** Retry stayed clickable while chat was unavailable or no research-ready company was in scope, and a pending question ran behind the gate | one gate decision per run covers composer, suggestions, Retry and pending questions; Retry is shown disabled with "Retry is unavailable: <reason>"; a pending question is dropped with "Your question was not sent: …" | 4 tests (incl. control that Retry still runs when allowed) |
| 6 | **Session expiry vs generic failure:** any `get_session` exception was treated as expiry (new session, selection cleared); a session reported `expired` was kept and reused | only `expired`/`closed`, or a non-retryable `CIIError`, starts a new session (announced); an unexpected exception or retryable error keeps the last known session, selection and filters ("could not be refreshed") | 4 tests |
| 7 | **Errors clearing state:** with the catalogue down, the rail and inspector said "None selected" / "No company selected" although the service still held the selection | "N selected companies cannot be shown because the company catalogue is unavailable. The selection is kept."; the companies-scope composer explains why it is paused | `test_catalogue_failure_does_not_present_the_selection_as_empty`; rail covered in UI-06 (§5.2 note) |

## 5. Scope 3 — data and presentation (UI-06, `3d536d5`)

Tests: `tests/e2e/test_data_presentation.py` (26 cases). **Fail-before:** 23 of 26 fail on the UI-05 code, plus the
updated `test_sources_fiscal_years_follow_the_catalogue_date`; 3 are controls.

### 5.1 Multi-page retrieval, duplicate pages, truncation

| Defect (reproduced) | Fix | Tests |
|---|---|---|
| A service that ignores `page` had its first page listed repeatedly: 16 catalogue rows, every issuer four times, under "Issuers shown 15" | `fetch_all(fetch, key=…)` de-duplicates by key and stops when a page brings nothing new or is not the page asked for; `stop_reason` = `bounded` / `repeated` / `short` | 5 `fetch_all` / catalogue tests |
| Rows shifted between page requests were duplicated | de-duplication across pages | `test_fetch_all_drops_rows_repeated_across_shifted_pages` |
| Every early stop said "narrow the filters to see the rest", also when the service returned fewer rows than its total | `listing_note()` names the reason (bound reached / repeated rows / service returned fewer rows) | `test_fetch_all_reports_a_service_that_returns_fewer_rows_than_its_total` |
| Totals above truncated lists: Sources heading "Filings · 207" over 150 rows; catalogue KPI "Issuers shown" counted the service total | Sources heading "Filings · 150 of 207"; the KPI counts the rows shown (its help gives "N of M") | 2 tests |

### 5.2 Catalogue cache (no catalogue version invented)

| Defect (reproduced) | Fix | Tests |
|---|---|---|
| With the catalogue down, one run of the research page made **7 catalogue requests and showed 7 identical error boxes** (Financial Analysis: 2), some in the sidebar | loading is quiet; the failure is reported once by a banner at the top of the page (`shell.page_header`) and the service is asked again after `CATALOGUE_RETRY_S` (5 s, an internal throttle) | `test_catalogue_failure_is_requested_and_reported_once_per_run` |
| A failed refresh kept the old index silently for another 5 minutes | the last index is kept, the banner says "could not be refreshed … may be out of date", retry after seconds | `test_failed_catalogue_refresh_keeps_the_last_index_…` |
| Newer catalogue snapshots waited for the TTL | besides the J §11 five-minute TTL, a changed `SystemStatus.catalogue_as_of` (an existing field) reloads the index. J §11's batch-completion invalidation still needs a catalogue version (UI-GAP-08, open) | `test_catalogue_index_reloads_when_the_catalogue_snapshot_changes` |

Note on test coverage: AppTest renders the rail (it lives in `app/main.py`) only on an app's first run, so rail
assertions on later runs see nothing. The UI-05 rail check (`"None selected" not in text`) was therefore not
meaningful after the first run; UI-06 adds real rail tests that render `shell._rail_selection()` directly
(`test_rail_counts_…`, `test_rail_does_not_show_an_empty_selection_when_the_catalogue_fails`).

### 5.3 Issuers missing from a refreshed catalogue

| Defect (reproduced) | Fix |
|---|---|
| A selected issuer the refreshed catalogue no longer listed vanished from the rail count and inspector without explanation | rail and inspector name it: "Halvorsen Specialty Chemicals Inc. is no longer listed in the company catalogue (removed or reclassified). It stays selected until you remove it …"; rail count includes it |
| Changing the picker silently dropped it from the service selection | `_on_picker_change` keeps selected issuers the picker cannot show; an explicit "Remove companies no longer listed" button removes them |
| **Sources crashed** (`StreamlitDefaultNotInOptionsError`) | widget defaults are filtered to the options |
| Issuer details showed "Choose an issuer…" | "… is no longer listed in the company catalogue"; while the catalogue is down it says "cannot be shown while the company catalogue is unavailable" instead (never "removed") |

Financial Analysis and Comparison already survived (controls).

### 5.4 Financial dollar-sign rendering

**The regression as described could not be reproduced at `b8b03ec`.** Checked in Chromium (Streamlit 1.66.1): the
Financial Analysis page (calculation cards, expander labels, input tables) and Company Comparison (table, cells,
expanders) with all five currency metrics, and the demo financial answers through both sanitizers (46 dollar signs on
the analysis pages, no visible `\$`, no KaTeX). If the reviewers' reproduction differs, their exact steps are needed.
Three concrete dollar-sign defects were found and fixed:

1. **Backslash parity** — an escaped backslash before `$` left math active, so KaTeX consumed text between two amounts
   (fixed in UI-04, `katex-box` and `test_specific_boundary_outcomes`).
2. **Unit-blind inputs** — the calculation inputs table formatted every fact as US-dollar millions, so share counts and
   per-share amounts would read as "$…M" (latent with demo data, which is all USD). `evidence.fmt_fact_value(value,
   unit)` gives a dollar sign only to USD values: "$6,420.5M", "152.4M shares", "$2.37 per share", "0.25" (pure).
3. **Unescaped amounts** — those input values were the only numbers placed in Markdown unescaped; now escaped.

### 5.5 Corpus window

J §5 makes the corpus window the default filing-date range. The conventions glossary defines the corpus window per
corpus manifest with a default of 1,825 dates; **D-11 (corpus window) is open** — 1,825 is its recommended default, not
an approved value. At `b8b03ec` the UI called it "the five-year corpus window", ended it on `date.today()` when no
catalogue date was reported, and offered only the last four fiscal years.

Now: `PROVISIONAL_CORPUS_DAYS = 1825`, labelled provisional in code and in the help text ("Defaults to the last 1,825
days up to the catalogue date. This is a provisional corpus window: the services do not report the actual window
yet."). The window ends on the reported catalogue date, else on the newest availability check in the catalogue —
never the wall clock. Without either, no default range is applied, and the panel says so. Fiscal-year options cover
every year the window touches (six labels for 2021-11-24 → 2026-11-23). No owner value was invented; D-11 and UI-GAP-09
stay open.

## 6. Developer guide

`docs/ui/DEVELOPMENT.md` was updated in each commit: the sanitizer's code/text split, SEC links from filing metadata,
"unknown is not available", Retry gating, list notes, the catalogue banner and retry, missing issuers, the provisional
window, unit-aware values, and the AppTest rail limitation.

## 7. Files changed (`b8b03ec..3d536d5`)

| Commit | Files |
|---|---|
| UI-04 | `app/components/{safe,evidence,answer,state}.py`; `docs/ui/DEVELOPMENT.md`; `tests/unit/test_safe_rendering.py`; `tests/e2e/test_answer_rendering.py`; `tests/e2e/test_sec_archive_links.py` (new); `docs/ui/evidence/ui-04/` (render probe, before/after JSON, fail-before) |
| UI-05 | `app/components/{answer,context_panel,shell,state}.py`; `app/pages/{3_research,4_financials,6_comparison,7_history,8_settings}.py`; `docs/ui/DEVELOPMENT.md`; `tests/e2e/test_app_reliability.py` (new); `tests/e2e/test_service_degradation.py`; `docs/ui/evidence/ui-05/fail-before.txt` |
| UI-06 | `app/components/{context_panel,evidence,shell,state}.py`; `app/pages/{1_catalogue,2_issuer,5_sources}.py`; `docs/ui/DEVELOPMENT.md`; `tests/e2e/test_data_presentation.py` (new); `tests/e2e/test_ui_behaviour.py`; `docs/ui/evidence/ui-06/fail-before.txt` |
| Report | this file; `docs/ui/evidence/ui-04-06/` (browser probe entry, `verify.js`, `browser-results.json`); `docs/ui/screenshots/ui-04-06/` (3 screenshots) |

## 8. Commands and results (final code `3d536d5`, executed in this session)

| Command | Result |
|---|---|
| `uv run pytest` | **499 passed** (332 at start → 453 after UI-04 → 473 after UI-05 → 499 after UI-06) |
| `uv run pytest tests/unit` / `uv run pytest tests/e2e` | 312 passed / 187 passed |
| `uv run ruff check .` | All checks passed! |
| `uv run ruff format --check .` | 88 files already formatted (90 with the documentation commit: its probe entry and this report) |
| `uv lock --check` | Resolved 46 packages; `uv.lock` and `pyproject.toml` sha256 identical to the start |
| `cd architecture-design/v0.9.3 && uv run --project ../.. python -m pytest -q tests` | 847 passed, 130 skipped (PostgreSQL tests; no `CII_TEST_PG`) |
| `architecture-design/v0.9.3/MANIFEST.sha256.json` re-hashed | 99 of 99 files match |
| Root `SHA256SUMS.json` re-hashed | 14 match, 2 mismatch — both pre-existing and outside this work: `README.md` changed by UI-01 (`main..b8b03ec`), `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md` already differs on `main` |
| Fail-before per commit (`git stash push -- app/`, then `uv run pytest -q <file>`) | UI-04: 81 failing · UI-05: 16 failing · UI-06: 24 failing (logs in `docs/ui/evidence/`) |

New tests: 121 (UI-04) + 20 (UI-05) + 26 (UI-06) = 167 new test cases; 8 existing tests updated where they pinned
the corrected behaviour (6 link tests, the reopen-failure test, the fiscal-year options test).

## 9. Browser verification (Chromium, Playwright; axe-core 4.10.2 WCAG 2.0/2.1 A + AA)

`docs/ui/evidence/ui-04-06/verify.js` drove three apps at desktop 1440×900, tablet 834×1112 and mobile 390×844: the
live probe (`browser_probe_main.py`, `CII_PROBE=live`), the standard demo app, and the degraded probe
(`CII_PROBE=degraded`). Raw results: `docs/ui/evidence/ui-04-06/browser-results.json`.

| Check (identical at all three viewports) | Result |
|---|---|
| Model text in the crafted answer: badges / icons / KaTeX / checkboxes / images / links drawn | 0 / 0 / 0 / 0 / 0 / 0 |
| Citation markers styled by code / `$6,420.5M` shown | 4 / yes |
| Genuine "Verified" badges | on citations [1] and [3] only (code-owned) |
| SEC links | 2 — citation [1] only (archive CIK confirmed by the registry), `target="_blank"`, `rel="noreferrer"`; [2] "not shown because this citation failed validation"; [3] "archive CIK is not established" |
| Demo industry answer | 4 disabled demo SEC buttons; no "not established" caption |
| History reopen with an open conversation | confirmation with "Open in a new conversation" / "Cancel" |
| Financial Analysis with a currency metric | dollar signs shown, no visible `\$`, no KaTeX |
| Degraded app (status and catalogue failing) | composer disabled with the status message; exactly 1 catalogue banner; Settings says status could not be retrieved |
| axe-core violations (30 page states) | 0 |
| Page / main-area horizontal overflow | 0 / 0 |
| Streamlit exception elements | 0 |
| Console errors | 24, all 404s of `/<page>/_stcore/health` and `/_stcore/host-config` (Streamlit's deep-link probes, UI-02 §7) |

Screenshots (desktop, 2×): `docs/ui/screenshots/ui-04-06/live-answer-payloads-and-citation-links.jpg`,
`history-reopen-confirmation.jpg`, `degraded-status-and-catalogue.jpg`.
Not executed: Safari/Firefox, screen readers, PostgreSQL-backed tests, any live integration.

## 10. Deferred findings (recorded, not fixed)

| Finding | State |
|---|---|
| **Remote images** | **Deferred**, not assessed or fixed as a class (other render paths, content security policy, service-provided URLs). Incidental effect of UI-04: in answer Markdown, `[`/`]` are now escaped outside code, so the reference-style image form seen in the probe no longer renders; this is a side effect of the code-boundary fix, not a remote-image policy. |
| **Arbitrary external links** | **Deferred**, not fixed as a class. Still possible: a bare e-mail address in answer text renders as a `mailto:` link (verified in Chromium); live SEC links open sec.gov by design. Incidental effect of UI-04: inline/reference links missed by the link filter (e.g. nested brackets) no longer form. |
| Demo critic compares URLs with the cited issuer's CIK (`cii/app_services/demo/research.py:880`) | Left unchanged: demo fixture standing in for `CitationValidator`; the demo dataset has no co-registrant filings |
| Model text can still use headings, bold or Unicode symbols ("### Sources", "✓ Verified" as text) | Unchanged (UI-03 §6); the allowed answer formatting is an owner/agents-stream decision (J §5) |
| Fences inside lists/quotes, code spans with pipes or across lines | Shown as text with literal backticks (safe degradation of UI-04) |
| Unit names other than USD, shares, USD/shares, pure | Shown as "value unit" |
| As-of / fiscal-year picker on the analysis pages | Still falls back to today's date without a catalogue date (not the corpus window) |
| Input values "$6,420.5M" vs service display values "$6,420.5 million" | Format difference left as is |
| UI-DEF-11 (per-visitor `user_ref`), UI-DEF-15 (base-branch reconciliation) | Still blocked (UI-03 report) |

## 11. Remaining owner and architecture decisions

* **D-11** corpus window (open): the UI uses 1,825 dates only as a labelled provisional default.
* **UI-GAP-06** `Citation.archive_cik`: until it exists, citation links depend on P-UI-04 or calculation `FilingRef`s.
* **P-UI-04** filing registry: UI-04 relies on it for citation archive CIKs; it remains a proposed, unapproved extension.
* **UI-GAP-08** catalogue version for batch-completion invalidation; the snapshot time is used meanwhile.
* **UI-GAP-09** corpus window and periods with data.
* **UI-GAP-03** session lifecycle: `ErrorCode` has no session-expired code; the UI treats a non-retryable `CIIError`
  from `get_session` as the service rejecting the session. The contracts owner should confirm or define a code.
* **J §10 interpretation:** the UI pauses chat when a configured status service fails (unknown availability). Owner
  confirmation of this fail-closed choice is advisable.
* Allowed answer formatting, visitor advisory wording (UI-DEC-04), retry accounting (UI-DEC-07).
* **D-22, D-24, D-28, D-37** — not resolved, not touched.

## 12. Architecture, sealed artifacts, approvals

**Confirmed untouched:** `git diff --stat b8b03ec 3d536d5 -- architecture-design cii pyproject.toml uv.lock .streamlit
SHA256SUMS.json docs/decisions docs/architecture docs/PROJECT_SPECIFICATION.md docs/REQUIREMENTS_TRACEABILITY.md
architecture-design-0.9.2.zip` is empty. No ADR, contract, SQL, validator (`cii/contracts/sec_links.py` included),
register, specification or decision-register entry was modified. The architecture package's manifest verifies 99/99,
and its test suite gives the same 847 passed / 130 skipped as before.

All commits are on `claude/clever-noether-d0dzb6` and pushed to `origin/claude/clever-noether-d0dzb6`. No merge,
rebase, force-push or pull request; no other branch modified; no deployment.

**This work approves nothing.** J, F, K, M and N remain proposed; the provisional contract types and P-UI-01 … P-UI-05
remain unapproved; every open decision stays open. **The workspace is not production-ready**: it runs only on labelled
synthetic data, and live services, authentication or its replacement (D-22), persistence and retention (D-24/D-28),
deployment, a security review and the M9 gate are outstanding.
