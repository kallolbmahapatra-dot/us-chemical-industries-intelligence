# J — Streamlit User Experience and Information Architecture

**Status:** PROPOSED. Streamlit pages call only `cii.app_services` (ADR-0004). Widget names are indicative; exact APIs are verified against the pinned Streamlit version at M1 (A-22).

## 1. Principles

1. **Everything comes from the database.** The issuer list, categories, tiers, counts and warnings are read from `v_catalogue` through `CatalogueAppService`; adding an issuer never needs a UI change.
2. **Support is earned, not implied.** Every issuer shows its classification, tier, research readiness and freshness; a catalogue entry alone never looks "supported".
3. **Every number and claim is traceable.** Answers show numbered citations with direct SEC links; calculations show formula, inputs, units, periods and source filings.
4. **Freshness and gaps are explicit.** Stale, overdue, partial and missing-data warnings use the catalogue in §6 — with text, not colour alone.
5. **Safe rendering.** Model output is rendered as Markdown with HTML disabled; links are built by code from validated SEC URLs; no file uploads in MVP.

## 2. Page map

```mermaid
flowchart LR
  home["Catalogue and selection<br/>search, filters, multi-select"] --> detail["Issuer details<br/>availability, identity, decision"]
  home --> chat["Research chat<br/>cited answers"]
  home --> fin["Financial analysis<br/>metrics and traces"]
  fin --> cmp["Comparison view<br/>aligned periods"]
  chat --> src["Sources and lineage<br/>filing registry browser"]
  fin --> src
  admin["Admin - passcode<br/>jobs, reviews, preflight, usage"] --> home
```

Global elements on every page: the **Selected companies** panel in the sidebar (chips with tier badge, readiness and a remove button; max 5), the date and period controls, and a footer with the disclaimer and the data-freshness summary.

## 3. Catalogue and selection (home)

### 3.1 Filters (sidebar)

| Filter | Default | Values |
|---|---|---|
| Search | empty | name, former name, ticker or CIK (case-insensitive; alias table) |
| Category | Core + Adjacent | Core, Adjacent (Excluded and Review Required only on Admin) |
| Business category | all | from `BusinessCategory` values present in data |
| Domicile | US-domiciled only | toggle "include foreign-domiciled US-listed issuers" |
| Availability tier | A + B | A, B, C |
| Reporting status | active | active; toggle "include inactive/deregistered" |
| Research readiness | all | Indexed, Facts only, Metadata only |

### 3.2 Results table

| Column | Source | Notes |
|---|---|---|
| Company | `current_name` | link to Issuer details |
| Ticker(s) | current observations | shown as "observed"; blank when not listed |
| CIK | `cik` | |
| Category | `classification` + `business_category` | e.g. "Adjacent · Paints & coatings" |
| Domicile | `incorporation_jurisdiction`, `us_domiciled` | e.g. "Delaware, US" or "Incorporated in Ireland · US-listed" |
| Tier | `published_tier` | badge with text: **A Ready**, **B Partial**, **C Unavailable**, **Review required** |
| Latest filing | `latest_tracked_form`, `latest_tracked_filing_date` | |
| 10-K / 10-Q / 8-K (365 d) | counts | tooltip lists dates; amendments shown separately |
| XBRL coverage | `xbrl_coverage_ratio` | percentage + "required concepts present/missing" |
| Research | `research_readiness` | Indexed / Facts only / Metadata only |
| Last checked | `last_success_at` | relative and absolute (ET); "stale" badge after 48 h |
| Issues | `failure_reasons` | icon with count; expands to §6 texts |

Selection: multi-row selection or a type-to-search multi-select; maximum 5 issuers; rows with `selectable = false` (Tier C, inactive, review required) cannot be selected and say why. The selection is saved to `chat_session` immediately and survives page reloads (session ID in the URL query parameters).

## 4. Issuer details

| Panel | Content |
|---|---|
| Identity | CIK, current and former names (with SEC from/to dates), ticker/exchange observations ("observed from … to …"), SIC observations (with source and dates), filer category, fiscal year end, incorporation and business-address countries, relationships (co-registrant, successor, …) |
| Eligibility | classification, business category, decision basis (rule/manual), rules version, rationale, reviewer, decision date, reason codes |
| Availability | window start/end (ET, 365 dates), counts and dates per form, latest filing, expected next report with statutory, adjusted and regulatory due dates (and the operational date after which it is flagged overdue), late-filing notice assessment when present (notice date vs notice deadline, each Part II representation and the layout, evidence gaps, whether and when the report was filed, the `LateNoticeOutcome`, extension applied or the reason it was not, labelled "CII evidence classification — not a legal determination"), download test results with SEC links, Company Facts status, required-concept coverage table (present/missing, tag used, period), period/unit consistency, tier and reasons, last checked / last success, "Request refresh" button (enqueues a job; 15-minute cool-down) |
| Corpus | indexed filings in the serving index (form, period, filed date, link), document count, last ingestion status |

## 5. Research chat

* **Scope bar**: selected companies (chips), filing-date range (default = corpus window), fiscal-year multi-select, include-amendments toggle.
* **Input**: text box (≤ 2,000 characters) with example questions drawn from the evaluation categories; disabled when no research-ready issuer is selected (except catalogue/help questions and industry questions, which may run on all research-ready issuers — D-37).
* **Progress**: node-level progress (Checking scope → Planning → Retrieving evidence → Calculating → Writing → Verifying citations).
* **Answer card**:
  * answer text with `[n]` citation markers;
  * **Citations** list: `[n] Issuer — Form — filed YYYY-MM-DD — period ending YYYY-MM-DD — Item/section — "quote…"` with **Open on SEC.gov** (document, anchored when possible) and **Filing index** links, both built from the filing's verified archive CIK; "filed jointly with …" for co-registrant filings; a fact/calculation citation whose filing path is not yet verified shows the accession number with "SEC link pending verification" instead of a link; amendment badge when relevant; page hints labelled "approx.";
  * **Calculations** block (when used): metric name and definition, value with unit and period, formula, inputs table (concept, tag, value, unit, period, accession with SEC link), selection policy, warnings, "Download trace";
  * **Warnings** (§6) and **data freshness** per issuer;
  * disclaimer: "Factual analysis of SEC filings. Not investment advice."
* **Refusals/abstentions** use the policy templates (aligned with `docs/evaluation/gold_answers_policy.json`) and suggest an in-scope alternative.
* History of the session's questions and answers (from `query_run`), each with status and trace ID for support.

## 6. Warning and status catalogue (user-facing texts)

| Code | Text |
|---|---|
| `STALE_AVAILABILITY` | Availability was last confirmed more than 48 hours ago; recent filings may be missing. |
| `OVERDUE_FILING` | A periodic report expected by {due_date} has not been found on EDGAR. |
| `PARTIAL_TIER` | Partial data (Tier B): some forms, periods or financial concepts are missing; affected calculations are disabled. |
| `FACTS_MISSING` | Reported XBRL values needed for this metric are not available for the requested period. |
| `AMENDMENT_EVIDENCE` | Part of this answer relies on an amended filing ({form}). |
| `RECAST_VALUES` | The issuer reported different values for this period in later filings; the value shown follows the {policy} basis. |
| `NON_ALIGNED_FISCAL_PERIODS` | Fiscal years end on different dates ({dates}); comparison is approximate. |
| `NON_USD_UNITS` | Values are not reported in USD; no currency conversion is performed. |
| `PARSE_LOW_CONFIDENCE` | Section boundaries in this filing were detected with low confidence. |
| `NOT_INDEXED` | Filings for this issuer are not yet indexed for research. |
| `FOREIGN_DOMICILE` | Incorporated outside the US ({jurisdiction}); listed on a US exchange. |
| `TAG_SWITCH` / `CONCEPT_VARIANT_USED` | The issuer used a different XBRL element for this concept ({tag}); see the trace. |
| `NEGATIVE_DENOMINATOR` | The ratio is not meaningful because the denominator is negative. |
| `DEBT_COMPONENTS_PARTIAL` | Some debt components are not reported separately; total debt may be understated. |
| `CALCULATED_NOT_ADJUSTED` | Calculated from reported line items; this is not the issuer's adjusted (non-GAAP) figure. |
| `GROSS_PROFIT_MISMATCH` | Revenue minus cost of revenue differs from the reported gross profit by more than 0.5 %; both values are shown in the trace. |
| `INCORPORATED_BY_REFERENCE` | This section is incorporated by reference from another document. |
| `EVIDENCE_BROADENED` | Search filters were widened to find enough evidence. |
| `REQUIRES_FILING_LEVEL_XBRL` | This requires segment or company-specific XBRL data, which is not enabled yet. |
| Availability reasons (`ANNUAL_OVERDUE`, `COMPANYFACTS_NOT_FOUND`, `UNSUPPORTED_FORM_FAMILY`, …) | One sentence each, generated from the reason code and the run's details (e.g. "Files annual reports on Form 20-F, which CII does not support yet."). |

## 7. Financial analysis and comparison

* Inputs: issuer(s) from the selection, metrics (multi-select from the metric catalogue with one-line definitions and non-equivalence notes), period (`latest FY`, `FY N`, `latest quarter`, `as of date`), optional selection policy (advanced).
* Output table: one row per issuer × metric: value, unit, period label with dates, status, warnings; expander per cell with the full calculation trace and source links.
* Comparison view: side-by-side issuers, alignment notes (fiscal-year-end differences), non-comparability flags, `not_computable` cells explained — never filled in by the model.
* Downloads: CSV of the table; JSON of traces.

## 8. Sources and lineage

Filing registry browser (read-only): filter by issuer, form, year; per filing: accession, form, dates, SEC links, stage statuses, artifacts (type, document name, SHA-256 prefix, size, revision, status), sections and chunk counts, index status, events. Storage URIs and full hashes are shown only to the admin role.

## 9. Admin (passcode-protected, D-22)

Jobs (queue, running, failures, dead letters, quarantined filings — read-only in MVP; retry, cancel and quarantine release are CLI operator commands), worker heartbeat and SEC circuit-breaker state, discovery runs and counts, review queue export (download CSV) and import status, preflight report, model usage by day and purpose against configured budgets, index manifests (serving/experiment), corpus counts.

## 10. States and behaviour

| State | Behaviour |
|---|---|
| No selection | catalogue shown; chat explains how to select; industry questions offered on all research-ready issuers |
| Issuer Tier B | selectable; banner with missing elements; calculations needing missing concepts disabled with reason |
| Issuer Tier C / inactive | visible only with filters; not selectable; reasons shown |
| Stale availability | selectable; warning attached to every answer |
| Model endpoint unavailable / quota exhausted | chat disabled with a clear message; catalogue and financial pages (deterministic) keep working |
| Qdrant unavailable | chat disabled; financial pages keep working |
| SEC unreachable | no user impact except "Request refresh" queued and delayed |

## 11. Performance and caching

* Catalogue queries cached (`st.cache_data`, TTL 5 minutes, keyed by filters); invalidated after an availability batch completes (job completion timestamp in the cache key).
* Issuer details cached per issuer for 5 minutes.
* Chat runs in a worker thread with the graph deadline (90 s); at most 2 concurrent LLM calls per app process (semaphore) to protect the shared endpoint.
* No large artifacts are loaded into the UI process; quotes come from the Qdrant payload already returned by retrieval.
