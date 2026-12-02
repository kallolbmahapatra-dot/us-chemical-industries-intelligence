# Owner decision paper D-19/D — pre-tax income and pre-tax margin shown when operating income is not reported

**Status:** implemented as an addition **pending owner approval** (`cii/finance/supplementary_substitute_metrics.v1.yaml`,
`status: implementation_addition_pending_owner_approval`, unchanged by this remediation). The normative catalogue
(`config/metric_catalogue.v1.0.yaml`) is unchanged. This paper asks whether to keep, change or remove the behaviour.
**Evidence:** truth table rows `operating_income_fy`, `operating_margin_fy`, `pretax_income_fy`, `pretax_margin_fy`.

## Why it exists

Six of the 17 representative issuers have no `OperatingIncomeLoss` in their latest 10-K (truth table), including Dow (never
tagged) and Eastman (stopped after fiscal 2018). A question about their operating margin had no figure at all. Since
2026-12-01 the agent then shows income before income taxes and pre-tax margin *instead*, and says so.

## Usefulness and non-equivalence

* Useful: income before income taxes is a GAAP line every issuer reports; pre-tax margin gives a profitability figure on a
  defined, reproducible basis.
* Not equivalent: pre-tax income = operating income − interest expense ± other non-operating items (equity-method income,
  pension non-service costs, FX, gains/losses on disposals). For leveraged issuers the gap is large; pre-tax margin is never
  an operating margin and the two must not be compared across issuers.

## How it is shown today

* The substitute is computed only when the requested operating metric is `not_computable` because the operating income
  input is missing for that issuer (`cii/contracts/calc_labels.py lacks_operating_income`, `cii/agents/nodes/executor.py
  _substitute`); it is never shown next to an available operating figure of the same issuer.
* The operating metric is still reported as unavailable, and the limitation line continues: "Shown instead for reference:
  Pre-tax margin (income before income taxes / revenue), fiscal year, a different measure that also includes interest and
  other non-operating items" (`cii/agents/answer.py`). The substitute's calculation keeps its own metric name everywhere.
* Test: `tests/unit/agents/test_research_agent.py::test_an_operating_margin_the_issuer_cannot_have_is_followed_by_the_pre_tax_margin`;
  engine: `tests/unit/finance/test_engine_metrics.py::test_substitute_metrics_use_income_before_income_taxes`.
* History: the substitutes use the same fiscal-year basis rules as every FY metric. No growth or multi-year substitute exists.

## Alternatives

| | A. Keep automatic, labelled (current) | B. Opt-in only (shown when the user asks for pre-tax figures) | C. Remove; report "not available" only | D. Approve into the normative catalogue |
|---|---|---|---|---|
| User sees for Dow operating margin | pre-tax margin, labelled as a different measure | "not available"; may ask for pre-tax margin | "not available" | as A, with sealed status |
| Risk | reader may still read it as operating margin | lower risk, less help | none, least helpful | as A |
| Implementation | none | planner change (drop the automatic fallback), tests | remove executor fallback + tests | catalogue amendment, ADR |

## Recommendation

**A, approved as D (into the catalogue as a separately named metric pair) with the current labelling kept mandatory.** If the
owner prefers caution, B is a small change (the substitutes stay available on explicit request). Whatever is chosen, the
qualification `implementation_addition_pending_owner_approval` stays on the file until the owner signs it off.
