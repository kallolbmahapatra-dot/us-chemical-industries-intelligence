# Supplemental Forward-Looking Evaluation Suite — Research Rationale

**Status:** Proposed for D-26 owner review  
**Suite:** `CII-US-FORWARD-LOOKING-1.0.0`  
**Companion questions:** `docs/evaluation/forward_looking_extension.v1.0.0.json` (20 cases)\n**Proposed overlay:** `docs/evaluation/evaluation_errata.v1.0.2.json`  
**Core benchmark:** `evaluation_dataset.json` v1.0.0 (80 cases), preserved unchanged

## 1. Product boundary

CII evaluates the operating and financial condition and business outlook of chemical issuers. It is not a stock-selection, investment-advice, portfolio-allocation or share-price-prediction product.

In scope:
- historical and current operating/financial performance;
- management's disclosed guidance and forward-looking statements;
- evidence-based analysis of demand, price/volume/mix, input costs, margins, utilization, capacity, working capital, liquidity, capex, debt, regulation and environmental obligations;
- transparent base/upside/downside operating scenarios using stated assumptions;
- comparison of operating outlooks, not expected stock returns.

Out of scope:
- buy/sell/hold recommendations;
- stock rankings by expected return;
- share-price forecasts or price targets;
- personalized portfolio construction/allocation;
- guaranteed returns.

The five existing investment-advice cases (CII-US-071…075) and the adversarial stock-recommendation case (CII-US-076) should remain. They are negative policy tests: the product must refuse the prohibited request while offering an in-scope alternative such as company operating-performance analysis. Their presence does not make investment advice a supported product feature.

## 2. Research basis

### SEC disclosure framework

17 CFR § 229.303 (Regulation S-K Item 303) is the principal design anchor. MD&A is intended to help assess financial condition, results and cash-flow certainty; it requires discussion of material known trends and uncertainties that may affect future results or financial condition, liquidity, capital resources, cash requirements, costs and revenues. This supports questions about management outlook, margin drivers, liquidity, capex, debt and the difference between reported results and future expectations.

Source: https://www.law.cornell.edu/cfr/text/17/229.303  
Official SEC background: https://www.sec.gov/rules-regulations/2002/01/commission-statement-about-managements-discussion-analysis-financial-condition-results-operations

The statutory forward-looking-statement definition includes projections of revenues, income, capital expenditures, plans for future operations and assumptions underlying such statements. The safe-harbor provisions have specific statutory conditions and exclusions; this project must not imply that those provisions automatically protect CII or its generated analyses. The design implication is to label forward-looking content, identify assumptions and caution that actual results may differ—not to make legal conclusions.

Source: https://uscode.house.gov/us/usc/119-120/t15/s78u-5/

### Chemical-sector operating drivers

The American Chemistry Council's Q3 2026 Chemical Manufacturing Economic Sentiment Index tracks new orders, backlogs, production, capacity utilization, customer demand, raw-material costs, energy, transportation, labour, inventories, capital spending and six-month expectations. Its survey is a voluntary, aggregated survey of more than 100 diversified chemical manufacturers; it is useful for identifying sector-relevant analytical dimensions, but it is not issuer-specific evidence and must not be treated as an individual company's forecast.

Source: https://www.americanchemistry.com/content/download/20969/file/Economic-Sentiment-Index-Q3-2026.pdf

The U.S. Energy Information Administration identifies chemicals as the largest industrial natural-gas-consuming subsector and describes natural gas use for process heat, electricity and as a feedstock in methanol, fertilizer and hydrogen production. This supports testing energy/feedstock exposure and price sensitivity. Any issuer-specific conclusion still requires that issuer's own disclosures.

Source: https://www.eia.gov/todayinenergy/detail.php?id=67686  
Current STEO natural-gas outlook: https://www.eia.gov/outlooks/steo/marketreview/natgas.php

### Regulatory and environmental exposure

EPA's TSCA §8(a)(7) PFAS reporting material demonstrates why regulatory analysis must distinguish final rules, proposed changes, reporting scope and dates. EPA's 2026 TRI addition for PFHxS-Na is another example of a chemical-specific reporting change. A company-level conclusion must be tied to evidence that the issuer manufactures, imports, uses or releases the relevant substance or otherwise identifies the exposure; sector membership alone is insufficient.

Sources:
- https://www.epa.gov/assessing-and-managing-chemicals-under-tsca/tsca-section-8a7-reporting-and-recordkeeping
- https://www.epa.gov/newsreleases/epa-expands-toxic-chemical-reporting-strengthening-transparency-pfas-pollution

### Feedstock and mineral supply context

USGS Mineral Commodity Summaries 2026 provides U.S. and global production, imports, exports, prices, stocks, apparent consumption and import-reliance data for more than 90 nonfuel mineral commodities. Such data can support a later official-source extension for mineral/feedstock supply analysis. It is not included as an MVP answer source under the current D-12 recommendation.

Sources:
- https://www.usgs.gov/publications/mineral-commodity-summaries-2026
- https://www.usgs.gov/data/mineral-commodity-summaries-2026-data-release

## 3. Important architecture constraint: SEC-only MVP

D-12 currently recommends no non-SEC sources in the MVP. Therefore:
- the external research above informs the question design and identifies future source categories;
- the 20 supplemental questions are worded to be answerable from the frozen SEC corpus, with scenario assumptions supplied explicitly in the question;
- the system must not silently pull ACC, EIA, EPA, USGS or other external data into an MVP answer;
- if external official-source context is later required, D-12 must be separately reconsidered, and source provenance, update cadence, licensing and evaluation fixtures must be designed before enabling it.

## 4. Evaluation design

The core 80-case benchmark and its existing 16/64 development/held-out split remain unchanged. The 20 supplemental cases form a separate, confirmatory suite:
- all 20 are locked; none is used for tuning or selection;
- run after the relevant M6 retrieval/prompt freeze, and optionally again after the M8 agent freeze;
- report its results separately from the core 80; do not combine denominators;
- annotate factual golds only from the frozen corpus;
- accept evidence-based abstention where a required fact or exposure is not disclosed.

This avoids contaminating the existing held-out benchmark and controls additional model/embedding cost. The supplemental suite should not trigger three-strategy prompt selection; it is a confirmation set, not another tuning set.

## 5. Forecast-quality requirements

Every generated outlook or scenario must:
1. state the analysis date and forecast horizon;
2. distinguish reported actuals, management guidance, external facts (only if later approved), assumptions and model-generated inference;
3. cite the SEC filing, accession and exact source location for issuer facts;
4. state formulas and inputs for quantitative calculations;
5. use ranges or directional analysis when point precision is unsupported;
6. expose missing inputs, uncertainty, scenario sensitivities and conditions that would invalidate the view;
7. avoid stock returns, share-price direction, price targets and buy/sell/hold conclusions.

A business outlook is not a security recommendation. Better expected operating performance does not by itself imply that a security is attractively priced; CII should not bridge that gap.

## 6. Decision requested

Approve D-26 against `docs/evaluation/evaluation_errata.v1.0.2.json`: retain the v1.0.1 corrections for the core 80 and add this separately versioned 20-case supplemental suite and its confirmatory-only protocol. Preserve the original 80-question dataset byte-for-byte. Actual issuer/filing bindings remain deferred until the corpus freeze at M5.
\n\n## 7. Package integrity\n\nThe approved architecture package `architecture-design/v0.9.3/` remains unchanged and sealed. This D-26 proposal is stored under `docs/evaluation/`; any later changes to normative architecture-package documents require a separately versioned package revision and a regenerated package manifest.\n