# ADR-0009: XBRL Financial Facts and the Deterministic Calculation Engine

**Status:** Proposed (2026-11-23) · **Relates to:** master prompt §7, Spec §8 · **Decisions:** D-19, D-20, D-21, D-36

## Context

Company Facts aggregates only facts that use a non-custom taxonomy (us-gaap, ifrs-full, dei, srt) and apply to the entire filing entity **[C]** — i.e. no company extension tags and no dimensional (segment) facts. A live Company Concept response shows that one period end is reported by many filings, values can differ after recasts, `fy`/`fp` describe the reporting filing, and `frame` is attached to only one fact per calendar period (possibly from an 8-K recast) **[C]**. Supabase Free has a 500 MB database **[C]** (E-26, R-06). The LLM must never be the authority for arithmetic.

## Decision

1. **Ingestion of Company Facts**: fetch `companyfacts/CIK##########.json` per issuer; store the full JSON as an original `companyfacts_json` artifact; **project** only the tags listed in `specs/concept_groups.v1.0.yaml` (plus `dei` cover facts used for coverage) into `financial_fact`. Re-projection from the stored JSON is possible at any time without SEC calls.
2. **Fact identity**: natural key `(issuer_id, taxonomy, tag, unit, period_start, period_end, accession_number, dims_hash)` with `NULLS NOT DISTINCT`; deterministic `fact_id`. `fy`/`fp` are stored as `reported_fiscal_year`/`reported_fiscal_period` and **never** used as the period of the fact. Duplicates with different values under the same key are marked `conflicted` and excluded from calculations.
3. **Restatements and amendments**: all versions are kept (one row per reporting accession). The calculation engine chooses among them with a declared **selection policy**:
   * `latest_annual_report_basis` (default for FY metrics): take all inputs, including prior-year comparatives, from the latest 10-K (or 10-K/A that supersedes it) that reports them → consistent basis, one citation filing;
   * `latest_quarterly_report_basis` (default for quarterly metrics): same rule with the latest 10-Q;
   * `latest_filed` and `as_originally_reported` available for explicit requests and restatement analysis.
   The chosen policy, the candidates considered and the reason for the choice are written to the calculation trace (D-20).
4. **Metric catalogue** `specs/metric_catalogue.v1.0.yaml`: each metric has an id, definition text, formula expression tree, `formula_version`, input roles bound to concept groups with tag precedence, period rules, unit rules, sign conventions, missing-data semantics, rounding and explicit `not_equivalent_to` notes (debt ≠ total liabilities; operating income ≠ EBIT; calculated EBITDA ≠ issuer-adjusted EBITDA; operating cash flow ≠ free cash flow). The definitions hash into `definition_hash` (D-19).
5. **Engine**: pure Python, `Decimal` arithmetic, no I/O inside formula evaluation; inputs resolved by a `FactSelector`; outputs `CalculationResult` with status (`ok`, `ok_with_warnings`, `not_computable`, `not_meaningful`, `conflict`), warnings and a complete trace (inputs with fact IDs, values, units, periods, accessions, SEC URLs; operations; output; rounding). Results are cached by `calc_key` in `calculation_result` (+ `calculation_input`).
6. **Units**: monetary inputs must be `USD`; ratios unitless; no currency conversion (D-36). Mixed units → `CALC_UNIT_MISMATCH`.
7. **Filing-level XBRL** (custom tags, segments, `decimals`, cover-page `dei:TradingSymbol`): parse the EDGAR-generated extracted instance (`*_htm.xml`, **[A-08]**) with a hardened XML parser into `financial_fact` with `source_kind = filing_xbrl` and populated `dimensions`. **Designed now, deferred** after the MVP (D-21). Until then metrics that need segment or custom facts return `not_computable` with warning `REQUIRES_FILING_LEVEL_XBRL`; narrative/table evidence remains retrievable and citable.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Project every Company Facts fact | Row count grows with every tag × unit × reporting filing (each period is repeated in later filings, E-17); on a constrained database plan most of those rows would never be used. Actual per-issuer counts are measured at M4. |
| Frames API values as "the" value | One fact per calendar period chosen by SEC heuristics, possibly from 8-K recasts; hides the selection logic. Frames can still be used for peer aggregates later. |
| LLM extracts numbers from text and computes | Violates the "LLM is never the authority" rule; not reproducible. |
| Financial Statement (and Notes) Data Sets | Quarterly bulk sets for all filers — heavy for the corpus size; considered for segment data in a later phase. |
| Arelle as XBRL processor | Powerful but heavy; the extracted instance can be parsed with `lxml` for the deferred phase. Re-evaluate if validation needs exceed simple context/unit/fact parsing. |

## Consequences

* Positive: every number is reproducible from stored facts; definitions are explicit and versioned; restatements are visible rather than silently mixed.
* Negative: segment-level and custom-tag metrics unavailable in MVP (explicitly reported).
* Negative: the concept precedence lists are proposals until validated against actual issuer coverage at M4 (coverage report).

## Verification

* Property tests: same inputs → same `calc_key` and value; unit mismatch → error; zero denominator → `not_meaningful`.
* Golden tests per metric with hand-computed values from fixture facts.
* M7 gate: calculation accuracy on financial evaluation cases against independently annotated golds (L §4).
