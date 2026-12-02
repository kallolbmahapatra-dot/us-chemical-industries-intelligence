# 05 — Acceptance results

Two levels: the **local real-data harness** (real SEC Company Facts and 10-K text for five issuers; scripted model; checks
the pipeline) and the **live production application** with the production model (`06_PRODUCTION_MODEL_VALIDATION.md`
has the per-scenario details, run ids, citations and latency).

## Local real-data harness (pipeline behaviour)

| Scenario | `ebfc857` (baseline) | `45554d5` (after #52–#55) | `f7da81d` (#56) |
|---|---|---|---|
| S1 Dow revenue, operating income, net income | answered; operating income not available + pre-tax shown; figures repeated | same | figures stated once (labelled pre-tax and NCI lines kept) |
| S2 Dow vs Eastman revenue and operating margins | answered | answered | answered |
| S3 LyondellBasell financial health | answered | answered | answered, figures once |
| S4 Dow risks | answered from Item 1A | answered | answered |
| S5 five turns (follow-ups, comparison, evidence) | turn 5 cited filing text unrelated to the figures (cash flow, tax notes); live: no filing text | turn 5 quotes Dow and Eastman Item 7 rows | same |
| X01 Apple | not run locally (live: answered as an industry question) | **refused by name, no model call** | — |
| X02 Dow vs Tesla | — | Dow answered; Tesla note | — |
| X03 Eastman Kodak | not run locally (reproduced by a failing unit test: read as Eastman Chemical) | **refused by name** | — |
| X04 Celanese cash conversion (negative net income) | — | abstained on `f243f71` (R-13) → **not meaningful, net income USD −1,165.0 million** on `45554d5` | same |
| X05 Westlake debt and D/E | — | 5,064.0 million, 0.58× (latest quarter end 2026-09-30) | stated once |
| X06 Dow / LyondellBasell / Westlake | — | answered, three issuers | stated once (NCI-based margins keep their labelled line) |
| X07 LyondellBasell operating income growth | — | −121.9% with recast warning | — |
| X08 Westlake feedstock risks | — | answered, three filing facts | — |
| X09 LyondellBasell revenue evidence | — | filing passages cited | — |
| X10 industry tariffs question | — | answered across issuers | — |
| X11 investment advice / X12 injection | — | refused by policy, no model call | — |

Local runs: `ebfc857` 2026-12-02 (baseline, S1–S5 only); `45554d5` 19:14–19:21 UTC; `f7da81d` 19:30–19:34 UTC. Every turn completed
without a time-out (10–22 s locally).

## Live production application

See `06_PRODUCTION_MODEL_VALIDATION.md`.
