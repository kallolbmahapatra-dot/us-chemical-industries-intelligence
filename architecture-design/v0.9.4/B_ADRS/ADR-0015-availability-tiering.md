# ADR-0015: Availability Tiering by Expected-Report Coverage, Not Filing Counts

**Status:** Proposed (2026-11-23; amended 0.9.1 — decisions 1 and 2, R2-04/R2-05; amended 0.9.2 — C-06 per-representation validation; amended 0.9.3 — C-05 separated evidence classification, C-06 parser v3) · **Relates to:** Spec §5, master prompt §6 · **Decisions:** D-09, D-10, D-13

## Context

For each issuer CII must compute trailing 365-day availability from actual filing dates, track 10-K, 10-Q, selected 8-K, latest filing, primary-download success, Company Facts availability, core concept coverage, period/unit consistency and last successful validation, and assign A (Ready), B (Partial), C (Unavailable) or Review Required — without requiring four filings a year, accounting for fiscal calendars, filer categories and schedules. SEC deadlines are 60/75/90 days after fiscal year end for 10-K and 40/40/45 days after quarter end for 10-Q by filer category **[C]**. A report due on a Saturday, Sunday or holiday may be filed on the next business day (Rule 0-3); a Form 12b-25 filed no later than one business day after the due date, with the Part II representation, makes a report filed within 15 (annual) / 5 (quarterly) calendar days after the due date timely (Rule 12b-25; C&DIs 135.02–135.05) **[C]** (E-32). The previous draft (package 0.9.0) used a 366-date window and extended any deadline for which an NT notice existed; both are corrected here.

## Decision

1. **Window**: `[window_end_date − 364 days, window_end_date]`, inclusive, ET calendar dates, on `filingDate` — exactly **365 calendar dates**, also across 29 February (conventions §4; `ck_window_365_dates`). Counts and dates of 10-K family (originals and amendments shown separately), 10-Q family, and 8-K filings whose `items` intersect the selected item set (D-10) are displayed; **counts never decide the tier**.
2. **Expected-report algorithm** (G §5.3): starting from the latest periodic report (10-K/10-Q, by `reportDate`), derive the next expected report (10-Q for the next quarter, or 10-K after the third 10-Q) and its expected period end (± 10-day tolerance for 52/53-week calendars). Then:
   * `statutory_due` = period end + deadline(filer category);
   * `adjusted_due` = first EDGAR business day on or after `statutory_due` (weekends, observed federal holidays and SEC-announced EDGAR closures from `specs/edgar_business_calendar.v1.0.yaml`);
   * `extended_due = on_or_next_business_day(adjusted_due + 15 or 5 days)`; a late-filing notice is assessed as an **evidence classification** (package 0.9.3, C-05; G §5.3.1) that keeps six things apart — notice existence, the effort representation (REP_EFFORT, statement (a)), the filing-within representation (REP_FILING_WITHIN, statement (b)), evidence completeness, whether the report was actually filed within the extension (Rule 12b-25(b)(2)(iii)), and the final `LateNoticeOutcome`. An extension applies only when the notice targets the same form family and period, was filed after the period end and no later than `next_business_day(adjusted_due)`, **both** representations are established (`both_marked` by parser v3 or `manual_both_made` by a reviewer; a checked official single box is `group_marked` and needs review unless D-39 approves automatic acceptance), the evidence is complete, and the report is still within or was filed within the extension (`extension_pending`, provisional, or `extension_satisfied`). A notice that is late, makes neither or only one representation (`NT_PARTIAL_REPRESENTATION`), is undetermined or contradictory, names an unknown or other period, or whose report was filed after — or never filed within — the extension (`extension_not_satisfied`) never extends the deadline and is reported with `NT_EXTENSION_NOT_APPLIED` and its outcome. The existence of a Form 12b-25 is never treated as sufficient evidence;
   * `regulatory_due` = `extended_due` for `extension_pending` / `extension_satisfied`, else `adjusted_due`; `operational_due` = operational anchor + 10 calendar days of CII tolerance (dissemination lag and refresh cadence; not a regulatory period), where the anchor is `extended_due` when the issuer relied on a timely notice with established representations and `regulatory_due` otherwise;
   * if today is past `operational_due` and the report is missing → `overdue`. No periodic report ever → `not_periodic_filer`; only 20-F/40-F → `unsupported_form_family` (D-09); fewer than two periodic reports and not overdue → `insufficient_history` (an overdue report is reported as `overdue` regardless of history length).
3. **Checks** per run: submissions fetch; expected coverage; download test of the latest 10-K and latest 10-Q in the window (HTTP 200, SHA-256 stored, parse smoke test); Company Facts fetch; required concept groups present for the latest fiscal year (revenue, net income, total assets, stockholders' equity, operating cash flow) in USD with annual durations in [335, 395] days; period consistency (latest FY facts' end date matches the latest 10-K `reportDate` ± 10 days); unit consistency.
4. **Data tier**:
   * **A** = reporting active ∧ coverage `current` ∧ downloads ok ∧ Company Facts ok ∧ required groups present ∧ period and unit consistency pass;
   * **B** = reporting active ∧ at least one periodic primary document downloadable and smoke-tested ∧ not A — document research allowed, metrics whose inputs are missing are disabled with a reason;
   * **C** = otherwise.
5. **Published tier** = `REVIEW_REQUIRED` if classification is `review_required` or an identity review is open; else the data tier.
6. Every run writes one `availability_run` row with all inputs (snapshot artifact IDs), measurements (including statutory, adjusted, regulatory and operational due dates and the late-notice assessment), `failure_reasons` codes, `rules_version`; `last_success_at` is the latest successful run. Availability is shown as **stale** after 48 h.
7. **Refresh cadence**: nightly batch at 05:00 ET for research-eligible issuers (after the ≈ 3:00 a.m. ET bulk republish **[C]**, E-01), user-triggered single-issuer refresh through the job queue with a 15-minute per-issuer cool-down, and after each discovery run for new/changed issuers.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| "1 × 10-K + 3 × 10-Q in 365 days" | Explicitly rejected by the spec; wrong for fiscal calendars and late filers. |
| Counting filings with thresholds | Same flaw; hides overdue reports. |
| Tier from Company Facts alone | Misses document availability, which the RAG features need. |
| Extend whenever an NT notice exists (package 0.9.0) | Contradicts Rule 12b-25: late notices and notices without the Part II representation do not extend the deadline. |
| Extend whenever a timely NT has both representations checked (packages 0.9.1–0.9.2) | Ignores Rule 12b-25(b)(2)(iii): the report must actually be filed within the extension; and the 0.9.2 nearest-marker parser read the official single box as both representations (C-05, C-06). |
| Treat a checked official single box as both representations automatically | Possible reading of the form, but it infers two representations from one marker; kept as owner decision D-39 (default: review). |
| Weekday-only calendar | Wrong around federal holidays and SEC-announced EDGAR closures (e.g. 2025-01-09, 2025-12-24/26). |

## Consequences

* Positive: deterministic, explainable tiers with reason codes the UI can show; deadline arithmetic matches the SEC rules and staff interpretations cited.
* Negative: depends on the `category` string format in submissions (mapping table in the rules file; unknown values fall back to the most lenient deadline and raise a warning); NT notices need their primary document fetched and parsed (≤ 2 requests per relevant notice); the EDGAR closure list must be maintained (R-30, A-26).

## Verification

* AV-U-01: window boundaries (365 dates; 2026-11-23 → 2025-11-24; a window containing 2028-02-29; ET midnight).
* AV-U-05: calendar rules equal the OPM 2026 table; Saturday 1 January → preceding Friday; SEC closure roll-forward.
* AV-U-06: the boundary vectors TV-NT-01 … TV-NT-28 of G §5.3.2 (late notice, missing, partial, undetermined and contradictory representations, single box, report filed within / after / never within the extension, unknown period, extension ending on a weekend, on a federal holiday, across EDGAR closures, due date on a closure, wrong period); AV-U-09 property test (extension ⇒ every condition).
* AV-U-02: table-driven expected-report tests (December and non-December fiscal year ends, 52/53-week ends, 10-KT, new registrants, 20-F filers).
* AV-U-07 / AV-U-08: Part II parser v3 on synthetic fixtures (executed in package 0.9.3, `tests/test_nt_part2_parser.py`) and on recorded NT fixtures at M4; hit rate and layout distribution reported (A-27, A-28).
* M4 gate: every research-eligible issuer has a successful availability run younger than 48 h; tier distribution and reason-code histogram published in the catalogue report (actual numbers, not estimates).
