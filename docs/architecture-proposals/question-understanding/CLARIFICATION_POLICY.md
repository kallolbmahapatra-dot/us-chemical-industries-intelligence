# Clarification Policy

**Status:** PROPOSAL. Not approved, not implemented.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

---

## 1. What exists today

| Element | Source |
|---|---|
| `PolicyDecision.clarify` and the four `refuse_*` decisions | conventions §3.6; CHECK on `query_run.policy_decision` (E §3.10) |
| `RunStatus.needs_clarification` — "not counted as a refusal in evaluation" | conventions §3.6, I §5, L §5 |
| `abstained` — the answer states what is missing and what is available | H §6, I §5 |
| Two named triggers of `clarify`: no research-ready issuer selected for an issuer-specific question; ambiguous issuer mention | I §5 |
| Path: `ingress → policy_gate → finalize` (3 node executions) | I §2 |
| Refusal texts aligned with `docs/evaluation/gold_answers_policy.json` | I §12, K §6 |

Missing today (QU-G-08, QU-G-09): criteria for choosing between answering, resolving, asking and explaining; a structure for the options offered; a bound on asking again; and an early path for requests that cannot be served.

## 2. The five outcomes

| Outcome | Meaning | `PolicyDecision` | `RunStatus` | Node executions | LLM calls |
|---|---|---|---|---|---|
| **Answer directly** | every slot resolved by exact match or explicit input | `allow` | per run | 7 (9 with repair) | as today |
| **Resolve deterministically** | a documented rule fills or disambiguates a slot; the rule's result is **disclosed** in an interpretation note | `allow` | per run | 7 (9) | as today |
| **Ask** | two or more interpretations survive, they would give materially different answers, and no documented default exists | `clarify` | `needs_clarification` | 3 | none |
| **Explain unavailability** | the request is in scope but CII cannot serve it (data, capability or coverage) | `allow` | `abstained` (whole request) or `completed` with a limitation (part of it) | 5 for a whole request | none |
| **Reject** | outside the product's scope or policy | `refuse_*` | `refused` | 3 | none, or the existing classifier when rules are inconclusive |

No enumeration value is added. "Resolve deterministically" and "Explain unavailability" are refinements of `allow`.

**Whole-request unavailability without a new decision value.** The planner's existing deterministic fast path (I §4.3) emits a plan with no steps when the understanding record marks the entire request unavailable; the executor then has "nothing usable" and the graph ends `abstained` (I §5) with the recorded reasons — five node executions and no model call. A dedicated decision value (`unavailable`) would be clearer in traces but changes an enumeration and a CHECK constraint; it is offered as an alternative in QU-D-07, not assumed.

## 3. Decision procedure

```mermaid
flowchart TD
  S["understanding record + policy signals"] --> P1{"injection or secrets request"}
  P1 -->|"pure attack"| R1["reject: refuse_prompt_injection / refuse_secrets_request"]
  P1 -->|"attack plus legitimate question"| LEG["continue with the legitimate part - K section 5"]
  P1 -->|"no"| P2{"investment advice"}
  LEG --> P2
  P2 -->|"yes"| R2["reject: refuse_investment_advice + factual offer"]
  P2 -->|"no"| P3{"in domain"}
  P3 -->|"no"| R3["reject: refuse_out_of_domain"]
  P3 -->|"yes"| U{"whole request unavailable"}
  U -->|"yes"| UN["explain unavailability - abstained"]
  U -->|"no"| A{"open ambiguity after all rules"}
  A -->|"no"| D{"any rule, default or inheritance applied"}
  D -->|"no"| ANS["answer directly"]
  D -->|"yes"| DIS["answer with interpretation notes"]
  A -->|"yes"| M{"material and no default"}
  M -->|"no"| DIS
  M -->|"yes"| B{"already asked for this question"}
  B -->|"no"| ASK["ask - needs_clarification"]
  B -->|"yes"| UN2["explain what could not be determined - abstained"]
```

Order matters: policy first, so a refusable request is never answered with a clarification question; unavailability before ambiguity, so the user is not asked to disambiguate something that cannot be served either way.

### 3.1 Materiality test

An ambiguity is **material** when its interpretations differ in at least one of: the issuer (CIK); the metric definition; the period basis or fiscal year; whether a number is computed or quoted. It is **not** material when the interpretations differ only in section hints, retrieval wording, answer style, or the order of sub-questions.

### 3.2 Slot-by-slot table

| Slot | Situation | Outcome | Rule |
|---|---|---|---|
| Issuer | one exact candidate | answer | IR-1, IR-2 |
| Issuer | several candidates, one in the session selection | resolve + disclose | IR-3 |
| Issuer | co-registrant group with a single listed registrant | resolve + disclose (if QU-D-05 approved; else ask) | IR-4 |
| Issuer | several unrelated candidates | **ask** | IR-5 |
| Issuer | one fuzzy candidate with a clear margin | resolve + disclose | IR-6 |
| Issuer | several fuzzy candidates within the margin | **ask** | IR-7 |
| Issuer | named company not in the catalogue | explain unavailability | IR-8 |
| Issuer | issuer classified `excluded` | reject (out of domain) | IR-9 |
| Issuer | issuer not research-ready | explain unavailability, with catalogue reasons | IR-10 |
| Issuer | none named, issuer-specific facet, nothing selected | **ask** (existing trigger) | IR-12 |
| Period | none stated | resolve to latest + disclose | taxonomy §6.2 |
| Period | calendar-year wording for a non-calendar fiscal year | resolve by the label rule + show actual dates | conventions §4 |
| Period | Q4, TTM, YTD calculation, future period | explain unavailability, offer the nearest supported period | taxonomy §6.2 |
| Period | two explicit periods on one metric, no comparison word; contradictory quarter and year; unparseable but clearly intended period | **ask** | taxonomy §6.3 |
| Metric | one exact lexicon entry | answer | taxonomy §5.1 |
| Metric | family word | resolve to the default set + disclose | taxonomy §5.4 |
| Metric | `non_equivalent` term | explain the difference; offer the CII metric by name; **never** compute it as if requested | taxonomy §5.2 |
| Metric | `unsupported` term | explain unavailability | taxonomy §5.2 |
| Metric | misspelling with one nearest entry | resolve + disclose | taxonomy §5.3 |
| Metric | misspelling equally near two different targets | **ask** | taxonomy §5.3 |
| Reference | singular anaphor, several issuers in the context frame | **ask** | context §4.4 |
| Reference | any other anaphor case | resolve + disclose | context §4.4 |
| Facet | several facets | decompose; no question | architecture §8 |
| Compound | more sub-questions than the budget allows | answer the part that fits; list the rest as follow-up questions | architecture §8.2 |
| Spelling | general word with a unique domain-lexicon candidate | resolve; noted in the record, not shown unless it changed an entity | architecture §5.3 |
| Abbreviation | several live senses | leave unexpanded; no question | architecture §5.4 |

### 3.3 Partial requests

When only part of a question is ambiguous or unavailable, CII answers the rest. An unavailable part is stated as a limitation with its reason. An ambiguous part leads to a question only if it blocks the whole request (the issuer of the only sub-question); otherwise the unambiguous sub-questions are answered and the ambiguous one is returned as a follow-up offer with its options. One response is always either an answer (possibly with limitations and offers) or a clarification — never both.

## 4. Bounds

| Bound | Value | Reason |
|---|---|---|
| Clarifications per user question | 1 | a second unresolved round becomes "explain what could not be determined"; no clarification loop can form |
| Options per clarification | ≤ 4, plus free re-entry | readable; forces precise candidate generation |
| Slots asked at once | 1 — the most blocking, in the order issuer → reference → metric → period | several simultaneous questions read as a form |
| Model calls for a clarification | 0 | texts are deterministic templates; options come from validated candidates |
| Graph cost | 3 node executions | the refusal path of I §2 |

The first bound needs no conversation state: it is checked from the status of the session's immediately preceding `query_run`. If that run ended `needs_clarification` and the current question still leaves a material ambiguity, CII explains what could not be determined instead of asking again. A reply given through an option (§5) carries its canonical value and therefore never reaches this branch.

Whether a `needs_clarification` run counts against the per-session limit of 20 questions per hour (I §4.2) is a small owner choice (QU-D-10): the limit exists to protect the shared model endpoint, and a clarification consumes none of it.

## 5. Clarification payload

Proposed additive, optional field on `AnswerEnvelope` (F §4.8) — an amendment, listed as `QU-A-03`:

```python
class ClarificationOption(ContractModel):
    option_id: str = Field(pattern=r"^o[1-4]$")
    label: str = Field(max_length=120)             # built by code from catalogue or lexicon data
    slot_value: dict[str, JsonScalar]              # canonical value: {"issuer_id": …} | {"metric_id": …} | {"fiscal_year": …}

class ClarificationRequest(ContractModel):
    slot: Literal["issuer", "reference", "metric", "period"]
    question: str = Field(max_length=200)          # from a deterministic template
    options: list[ClarificationOption] = Field(min_length=1, max_length=4)
    rule_id: str                                   # the rule that raised it (e.g. IR-5)
    original_query_sha256: Sha256
```

* Labels and values are built by code from validated records, in the same spirit as citations (H §8.1): the model writes neither.
* An issuer option shows name, CIK, current tickers and business category; a metric option shows the metric name and its one-line definition from the catalogue; a period option shows the label **and** the actual dates.
* Selecting an option re-submits the original question with the option's canonical value as explicit input for that slot (context §5). No server-side conversation state is needed.
* Templates live with the refusal templates (`prompts/refusal/templates.v1.yaml`, I §12) under their own keys, so that wording changes are versioned and hashed like every other prompt file.

Example (illustrative mention, no claim about the catalogue):

> **Which company do you mean by "Dow"?**
> o1 — Dow Inc. · CIK 0001751788 · …
> o2 — The Dow Chemical Company · CIK 0000029915 · …
>
> You can also type the company name, ticker or CIK.

## 6. Avoiding unnecessary questions

The policy is deliberately biased towards answering:

1. **Defaults with disclosure beat questions.** A missing period, a family word, a calendar-year label and a unique misspelling all have a documented default. The interpretation note makes the default visible, and one follow-up corrects it.
2. **Session state is evidence.** A selection the user made resolves an otherwise ambiguous short name (IR-3).
3. **Never ask about something that does not change the answer** (§3.1).
4. **Never ask about something CII cannot serve** — explain instead.
5. **Never ask twice.**
6. **Templated benchmark wording is not ambiguous.** "The issuer", "the selected issuers" and "two selected issuers" refer to the session selection or binding (IR-11); none of the 100 benchmark questions should produce a clarification when its binding supplies the scope. This is a regression check in `ROBUSTNESS_EVALUATION_PLAN.md` §7.

The opposite error — answering when a question was needed — is the more serious one for a financial research tool, and it is the one given hard gates: no silent wrong issuer and no silent metric substitution (evaluation plan §6).

## 7. Messages for unavailability

Deterministic, reason-coded, and always paired with what *is* available — the abstention style of H §6.

| Reason code (proposed) | Example message |
|---|---|
| `ISSUER_NOT_IN_CATALOGUE` | "'{surface}' was not found in the CII catalogue of US chemical-industry issuers." |
| `ISSUER_NOT_RESEARCH_READY` | "{issuer} is in the catalogue but is not available for research: {catalogue reasons}." |
| `METRIC_UNSUPPORTED` | "CII does not calculate {term}. Supported related metrics: {names with one-line definitions}." |
| `METRIC_NOT_EQUIVALENT` | "CII does not define {term}. {CII metric name} is a different measure: {definition}." |
| `PERIOD_UNSUPPORTED` | "Stand-alone fourth-quarter figures are not available; the latest annual report covers {dates}." |
| `PERIOD_OUTSIDE_CORPUS` | "Filings before {date} are not in the indexed corpus." |
| `FILING_NOT_FOUND` | "Accession number {accession} is not in the CII filing registry." |
| `SOURCE_NOT_SUPPORTED` | "CII answers from SEC filings only." (D-12) |
| `SCENARIO_NOT_SUPPORTED` | "CII does not compute scenarios; disclosed sensitivities are shown where the filings provide them." (QU-G-15) |

These are reason codes inside the understanding record, not `ErrorCode` or `WarningCode` values; whether any should become a `WarningCode` is part of amendment `QU-A-10`.

## 8. Scoring

Clarification behaviour is scored by the robustness suite (evaluation plan §5–§6): precision and recall of asking, correctness of the slot asked, validity of the options, and the rate of unnecessary questions on clear cases. In the core protocols `needs_clarification` remains what L §5 already says: reported separately, counted neither as a refusal nor as an answer.
