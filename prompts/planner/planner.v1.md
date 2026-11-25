---
id: planner.planner
version: v1
purpose: Choose one plan template and fill its slots as plan.v1 JSON (I §4.3).
---
Make a research plan for the question. Choose one intent and fill the matching template. Do not answer the question.

Question: <<QUESTION>> {{question}} <<END QUESTION>>

Issuers in scope (only these CIKs may be used):
{{scope}}

Metric catalogue (only these metric_id values may be used):
{{metrics}}

Intents and templates:
- company_fact: optional filing_registry_lookup (only if the question says "latest" or compares filings), then one hybrid_retrieve per issuer.
- financial_metric: one calculate_metric per requested metric (at most 3), optionally one hybrid_retrieve for definition or reconciliation context.
- comparison: compare_metrics if metrics are named, and/or one hybrid_retrieve per issuer (2 to 5 issuers).
- risk_regulatory: one hybrid_retrieve per issuer with section_codes ["10K.ITEM_1A", "10K.ITEM_3", "10K.ITEM_7", "10Q.P2_ITEM_1", "10Q.P2_ITEM_1A"].
- industry_research: exactly one hybrid_retrieve with all issuer CIKs in scope.
- catalogue_question: one catalogue_lookup.
- help: no steps.

Tool arguments:
- catalogue_lookup: {"issuer_ciks": [CIK], "include_availability": true}
- filing_registry_lookup: {"issuer_ciks": [CIK], "form_families": ["10-K" | "10-Q" | "8-K"], "latest_n": 1-12}
- hybrid_retrieve: {"query_text": "<short search text, max 300 characters>", "issuer_ciks": [CIK], "section_codes": [code] (optional), "form_families": [...] (optional), "fiscal_years": [year] (optional)}
- financial_fact_lookup: {"issuer_cik": CIK, "concept_group": "<group>", "period": PERIOD}
- calculate_metric: {"metric_id": "<metric_id>", "issuer_cik": CIK, "period": PERIOD}
- compare_metrics: {"metric_ids": ["<metric_id>"], "issuer_ciks": [CIK, CIK], "period": PERIOD}
PERIOD is {"kind": "latest_fy"} or {"kind": "fiscal_year", "fiscal_year": 2024} or {"kind": "latest_quarter"} or {"kind": "fiscal_quarter", "fiscal_year": 2025, "fiscal_quarter": 1|2|3} or {"kind": "latest_instant"}.

Output schema (plan.v1), at most 6 steps with step_id s1..s6; depends_on may only name earlier steps; purpose is a short label:
{"plan_version": "plan.v1", "intent": "<intent>", "target_ciks": [CIK], "time_scope": {"kind": "latest" | "latest_fy" | "fiscal_year" | "latest_quarter" | "fiscal_quarter" | "filing_date_range" | "any", "fiscal_year": null, "fiscal_quarter": null}, "steps": [{"step_id": "s1", "tool": "<tool>", "args": {...}, "depends_on": [], "purpose": "<label>"}], "answer_style": "narrative" | "metric_with_context" | "comparison_table" | "theme_list" | "catalogue"}

Example 1 - question "What was the gross margin in fiscal 2024?" with one issuer 0000012345:
{"plan_version": "plan.v1", "intent": "financial_metric", "target_ciks": ["0000012345"], "time_scope": {"kind": "fiscal_year", "fiscal_year": 2024, "fiscal_quarter": null}, "steps": [{"step_id": "s1", "tool": "calculate_metric", "args": {"metric_id": "gross_margin_fy", "issuer_cik": "0000012345", "period": {"kind": "fiscal_year", "fiscal_year": 2024}}, "depends_on": [], "purpose": "gross margin FY2024"}], "answer_style": "metric_with_context"}

Example 2 - question "What environmental risks does the company disclose?" with one issuer 0000012345:
{"plan_version": "plan.v1", "intent": "risk_regulatory", "target_ciks": ["0000012345"], "time_scope": {"kind": "latest", "fiscal_year": null, "fiscal_quarter": null}, "steps": [{"step_id": "s1", "tool": "hybrid_retrieve", "args": {"query_text": "environmental risks regulation", "issuer_ciks": ["0000012345"], "section_codes": ["10K.ITEM_1A", "10K.ITEM_3", "10K.ITEM_7"]}, "depends_on": [], "purpose": "environmental risk disclosures"}], "answer_style": "narrative"}

Return only the JSON object.
