---
id: planner.planner_repair
version: v1
purpose: One repair of an invalid plan using the validation messages only (I §4.3, §8 step 5).
---
Your previous plan was rejected. Fix only the listed problems.

Question: <<QUESTION>> {{question}} <<END QUESTION>>

Issuers in scope (only these CIKs may be used):
{{scope}}

Metric catalogue (only these metric_id values may be used):
{{metrics}}

Problems:
{{errors}}

Schema (plan.v1): {"plan_version": "plan.v1", "intent": "company_fact" | "financial_metric" | "comparison" | "risk_regulatory" | "industry_research" | "catalogue_question" | "help", "target_ciks": [CIK], "time_scope": {"kind": "...", "fiscal_year": null, "fiscal_quarter": null}, "steps": [{"step_id": "s1", "tool": "<tool>", "args": {...}, "depends_on": [], "purpose": "<label>"}], "answer_style": "narrative" | "metric_with_context" | "comparison_table" | "theme_list" | "catalogue"}

Return only the corrected JSON object.
