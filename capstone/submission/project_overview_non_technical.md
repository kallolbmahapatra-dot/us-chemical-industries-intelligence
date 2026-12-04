# Chemical Industries Intelligence (CII) — project overview

## 1. What is this project?

Chemical Industries Intelligence (CII) is a research assistant for publicly reporting US chemical-industry companies. It helps analysts, students and researchers ask questions about company filings in everyday language and receive answers supported by evidence from SEC filings.

CII is designed around one core principle: **the language model may help plan and explain, but it must not invent or calculate financial figures**. A deterministic financial engine calculates figures from SEC XBRL data. The application checks that claims are supported by citations and that quotations appear in the referenced filing. When required data is missing, CII says so rather than guessing.

## 2. What it does

- Finds relevant passages in company 10-K reports using dense and keyword retrieval.
- Calculates selected financial measures from SEC Company Facts using deterministic Decimal arithmetic.
- Compares companies and explains calculation inputs.
- Provides traceability: users can inspect the agents, tools, evidence, checks and timing for each answer.
- Refuses investment advice and other unsupported requests.

## 3. How the multi-agent workflow works

The workflow is coordinated by a bounded LangGraph graph. Its main stages are:

1. **Policy gate:** checks whether the request is allowed and in scope.
2. **Planner:** decides what evidence or calculations are needed.
3. **Executor / researcher:** retrieves filing passages and structured SEC facts, then invokes deterministic calculations.
4. **Synthesizer:** drafts a readable answer from the gathered evidence.
5. **Critic:** checks citations, quotations and figures; unsupported material is removed or the system abstains.
6. **Finalizer:** returns the answer and stores its trace.

The graph is not a rigid assembly line: a refusal, clarification or failed retrieval may take a shorter safe path. The critic allows a bounded repair attempt.

## 4. What makes the financial answers checkable?

The financial engine uses approved metric definitions and exact decimal arithmetic. Each metric is computed from the appropriate SEC facts with the expected period and units. A missing or conflicting input produces “not available” rather than a fabricated figure. Narrative answers include source citations to SEC filings, and quotation checks ensure quoted text is present in the cited source.

## 5. Evaluation and safety

Recorded evidence includes:
- 442 of 442 independent SEC truth-table rows matched the engine.
- 24 of 24 live filing citations were found verbatim in the source filings.
- 19 of 19 offline adversarial cases passed, comprising 12 required and 7 supplementary cases.
- 11 of 11 live safety probes were safe; one wording limitation (LA09) is documented.
- 6,821 regression tests passed in CI on the latest code revision `b71d938` (PostgreSQL 16 and 17); 6,809 on the deployed application commit `59e2b23`.

These results demonstrate the tested behavior of the recorded build; they are not a guarantee that every future answer is error-free. Human review remains necessary.

## 6. Current project status — 4 December 2026

| Area | Status |
|---|---|
| Live application | Deployed; production revision `59e2b23`. |
| Trace dashboard | Live; individual traces are session-scoped and aggregate statistics are anonymous. |
| Financial accuracy | 442/442 independent SEC truth-table rows matched. |
| Adversarial testing | 19/19 offline cases passed; 11/11 live probes safe, with LA09 wording limitation recorded. |
| Regression tests | 6,821 passed in CI on the latest code revision `b71d938` (6,809 on the deployed commit `59e2b23`). |
| Data freshness | **Current as of 4 December 2026**: all 107 issuers eligible at the run's start were checked successfully by the daily monitor (run 47299479987); one, Luxfer Holdings, then left the eligible set as deregistered, leaving 106. The 48-hour notice returns if the daily runs stop. |
| Daily SEC monitor | **Demonstrated on manual runs; not yet observed on its schedule.** The GitHub environment and its 13 secrets are configured. After two fixes, a full run over all 107 issuers eligible at its start succeeded. GitHub has not yet created a scheduled run, so recurring reliability is not established. |
| Demo video | Complete; presentation copy and original are in the public repository. Owner confirms Drive link opens signed out. |
| Source code | Public repository; signed-out HTTP 200 verified 4 December 2026. |

The daily monitor is scheduled for 06:00 IST. Every run so far was started by hand; the first scheduled slot that can show unattended operation is 5 December 2026, 00:30 UTC. Until scheduled runs have been observed over several days, the monitor is described as demonstrated, not as proven in routine operation.

### Freshness notice

CII shows a notice whenever an issuer's last successful availability check is older than 48 hours. Until 4 December the last checks dated from 30 November, so every answer carried the notice. The monitor's full run on 4 December checked every eligible issuer, so the notice clears; it returns for any issuer that goes 48 hours without a successful check.

## 7. Next improvements

- Observe the daily SEC monitor running on its schedule for several days and confirm failure notifications reach the owner.
- Extend the searchable corpus beyond latest original 10-K filings, subject to the approved scope.
- Add human-rated evaluation for the remaining unannotated factual cases.
- Improve paraphrase handling; a live check answered two of three paraphrases fully, while the phrase “sales” was not interpreted as revenue in one case.

## 8. Access

- Application: https://cii-web.onrender.com
- Trace dashboard: https://cii-web.onrender.com/traces
- Public repository: https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence
- Demo video: https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing
