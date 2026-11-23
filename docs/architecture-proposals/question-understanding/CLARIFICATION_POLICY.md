# Clarification Policy

**Status:** PROPOSAL, **revision 2**. Not approved, not implemented.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

**Revision 2 — what changed.** The bound "one clarification per question, checked from the previous run" is withdrawn: it created a dead end for a question with two material ambiguities, suppressed a needed question after an unrelated one, and read an earlier turn on the default path. Clarification is now **stateless and convergent** (§4). The reply to a clarification travels as ordinary question text through the existing `ask(session_id, text)` call (§5); no API change and no client-supplied identifier is needed. The "scenario not supported" message is withdrawn (§7).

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
| The only entry points for a question and for the session scope: `ask(session_id, text)` and `update_selection(session_id, issuer_ids, filters)` | F §2.10 |

Missing today (QU-G-08, QU-G-09): criteria for choosing between answering, resolving, asking and explaining; a structure for the options offered; a guarantee that asking ends; and an early path for requests that cannot be served.

## 2. The five outcomes

| Outcome | Meaning | `PolicyDecision` | `RunStatus` | Node executions | Model calls |
|---|---|---|---|---|---|
| **Answer directly** | every slot resolved by exact match or explicit input | `allow` | per run | 7 (9 with repair) | as today |
| **Resolve deterministically** | a documented rule fills or disambiguates a slot; the rule's result is **disclosed** in an interpretation note | `allow` | per run | 7 (9) | as today |
| **Ask** | two or more interpretations survive, they would give materially different answers, and no documented default exists | `clarify` | `needs_clarification` | 3 | none when the rules decide |
| **Explain unavailability** | the request is in scope but CII cannot serve it (data, capability or coverage) | `allow` | `abstained` (whole request) or `completed` with a limitation (part of it) | 5 for a whole request | none when the rules decide |
| **Reject** | outside the product's scope or policy | `refuse_*` | `refused` | 3 | none, or the existing classifier when rules are inconclusive |

No enumeration value is added. "Resolve deterministically" and "Explain unavailability" are refinements of `allow`.

"None when the rules decide" is the same qualification the sealed refusal test carries (N §5 RES-13): the optional policy classifier runs first when the domain rules are inconclusive, on any path through `policy_gate`.

**Whole-request unavailability without a new decision value.** The planner's existing deterministic fast path (I §4.3) emits a plan with no steps when the understanding record marks the entire request unavailable; the executor then has "nothing usable" and the graph ends `abstained` (I §5) with the recorded reasons — five node executions. Using the fast path this way is an amendment (`QU-A-04`). A dedicated decision value (`unavailable`) would be clearer in traces but changes an enumeration and a CHECK constraint; it is offered as an alternative in `QU-D-07`, not assumed.

These outcomes exist only when the understanding mode is `active`. In `annotate_only` mode — the recommended mode for evaluation runs (architecture §11.3) — the layer raises neither a clarification nor an early-unavailable outcome; only the two `clarify` triggers of I §5 that exist today remain.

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
  A -->|"yes"| M{"material, and it blocks the whole request"}
  M -->|"not material"| DIS
  M -->|"material, blocks only a part"| PART["answer the rest, offer the part as a follow-up"]
  M -->|"material, blocks all"| B{"more than three material ambiguities"}
  B -->|"no"| ASK["ask one slot - needs_clarification"]
  B -->|"yes"| UN2["explain what could not be determined - abstained"]
```

Order matters: policy first, so a refusable request is never answered with a clarification question; unavailability before ambiguity, so the user is not asked to disambiguate something that cannot be served either way.

### 3.1 Materiality test

An ambiguity is **material** when its interpretations differ in at least one of: the issuer (CIK); whether a token is a company at all; the metric definition; the period basis or fiscal year; whether a number is computed or quoted. It is **not** material when the interpretations differ only in expected sections, retrieval wording, answer style, or the order of sub-questions.

### 3.2 Slot-by-slot table

| Slot | Situation | Outcome | Rule |
|---|---|---|---|
| Issuer | one exact identifier or full-name match | answer | IR-1, IR-2 |
| Issuer | one current-ticker or short-name match, no collision | resolve + disclose | IR-2a |
| Issuer | a ticker that is also a chemical, metric or abbreviation term, without a marker | **ask**: the company, or the term | IR-15 |
| Issuer | several candidates, one in the session selection | resolve + disclose | IR-3 |
| Issuer | co-registrant group with a single listed registrant | resolve + disclose (if `QU-D-05` approved; else ask) | IR-4 |
| Issuer | several unrelated candidates | **ask** | IR-5 |
| Issuer | one fuzzy candidate with a clear margin, inside the session selection | resolve + disclose | IR-6 |
| Issuer | one fuzzy candidate with a clear margin, outside the selection | **ask** to confirm | IR-6a |
| Issuer | several fuzzy candidates within the margin | **ask** | IR-7 |
| Issuer | only a former ticker | **ask** to confirm; never resolved | IR-16 |
| Issuer | named company not in the catalogue | explain unavailability | IR-8 |
| Issuer | issuer classified `excluded` | reject (out of domain) | IR-9 |
| Issuer | issuer not research-ready | explain unavailability, with catalogue reasons | IR-10 |
| Issuer | none named, issuer-specific facet, nothing selected | **ask** (existing trigger) | IR-12 |
| Period | none stated | resolve to latest + disclose | taxonomy §6.2 |
| Period | calendar-year or bare-quarter wording for a non-calendar fiscal year | resolve by the label rule + state the actual dates | conventions §4; taxonomy §6.2 |
| Period | "last year" or "this year" not yet reported; Q4, TTM, YTD calculation; a later period | explain unavailability, offer the nearest supported period | taxonomy §6.2 |
| Period | two explicit periods on one metric, no comparison word; contradictory quarter and year; unparseable but clearly intended period; "as of" with a duration metric | **ask** | taxonomy §6.3 |
| Period | question period contradicts the session filter | use the question's period + disclose | taxonomy §6.3 |
| Metric | one exact lexicon entry | answer | taxonomy §5.1 |
| Metric | a reported amount | fact lookup if plannable; otherwise explain; **never** a ratio in its place | taxonomy §3.1, §5.2 |
| Metric | family word | no metric computed; narrative answer + metric names offered | taxonomy §5.4 |
| Metric | `non_equivalent` term | explain the difference; offer the CII metric by name; **never** compute it as if requested | taxonomy §5.2 |
| Metric | `unsupported` term | explain unavailability | taxonomy §5.2 |
| Metric | misspelling with one nearest entry | resolve + disclose | taxonomy §5.3 |
| Metric | misspelling equally near two different targets | **ask** | taxonomy §5.3 |
| Reference | singular anaphor, several issuers in the context frame | **ask** | context §4.4 |
| Reference | frame issuers not in the current selection | **ask** | context §4.4 |
| Reference | any other anaphor case | resolve + disclose | context §4.4 |
| Facet | several facets | decompose; no question | architecture §8 |
| Compound | more sub-questions than the budget or the primary template can carry | answer the part that fits; offer the rest as follow-up questions | architecture §8.1–§8.2 |
| Spelling | general word in the curated spelling map | apply + disclose | architecture §5.3 |
| Spelling | chemical-looking token | never altered; no question | architecture §5.3 |
| Abbreviation | several live senses | leave unexpanded; no question | architecture §5.4 |

### 3.3 Partial requests

When only part of a question is ambiguous or unavailable, CII answers the rest. An unavailable part is stated as a limitation with its reason. An ambiguous part leads to a question only if it blocks the whole request (for example the issuer of the only sub-question). Otherwise the unambiguous sub-questions are answered and the ambiguous one is returned as **follow-up offers** (§5): one ready-made question per interpretation.

A response is therefore one of two things. An *answer* has status `completed` or `abstained`, may carry limitations and follow-up offers, and has no `clarification`. A *clarification* has status `needs_clarification`, carries one `clarification`, and has no answer text.

## 4. Convergence without state

| Property | Value | Why |
|---|---|---|
| Slots asked in one response | 1 — the most blocking, in the order issuer → reference → metric → period | several simultaneous questions read as a form |
| Options per clarification | ≤ 4, plus free re-entry | readable; forces precise candidate generation |
| Material ambiguities that are asked about at all | ≤ 3 per question; with more, CII explains what could not be determined and asks for a more specific question | bounds the dialogue |
| Rounds needed to resolve a question through options | ≤ 3 | follows from the two rows above and the convergence rule |
| Model calls for a clarification | 0 when the rules decide | texts are deterministic templates; options come from validated candidates |
| Earlier runs read | **none** | nothing depends on the status of a previous `query_run` |

**Convergence rule.** Each option carries a complete replacement question (`resubmit_text`, §5) in which the asked slot is written in a canonical form that resolves by an *exact* rule: `CIK` followed by the ten digits for an issuer (IR-1), the exact lexicon surface form for a metric, the label `FY2025` or `Q3 FY2025` for a period. A slot written that way cannot be ambiguous again. Every round therefore removes at least one material ambiguity and adds none, so a question with *k* material ambiguities (k ≤ 3) is fully resolved after at most *k* option replies. This is a property of the option builder and is verified by a property test (`CLR-P-02`): for every generated option, re-running the understanding step on `resubmit_text` yields strictly fewer material ambiguities and the chosen value in the asked slot.

Cases that revision 1 handled wrongly:

| Case | Revision 1 | Revision 2 |
|---|---|---|
| Two material ambiguities (an ambiguous short name and a contradictory period) | the option reply still had the second ambiguity; because the previous run was `needs_clarification`, the user got an abstention, and re-asking restarted at the first slot | round 1 asks the issuer; its reply contains the CIK form; round 2 asks the period; its reply contains the period label; round 3 is the answer |
| A clarification is ignored and an unrelated ambiguous question follows | the needed question was suppressed | each question is judged on its own text |
| The same ambiguous text is typed again | alternating clarification and abstention | the same clarification, deterministically. The repetition is driven by the user, not by the system; there is nothing to loop |
| A free-text reply ("the first one") | relied on the previous-run check | treated as a new question on its own text, as any input is |

Because nothing here reads an earlier turn, clarification is compatible with I §11 ("each question independently") and does not depend on the conversational-context decision `QU-D-02`.

Whether a `needs_clarification` run counts against the per-session limit of 20 questions per hour (I §4.2) is a small owner choice (`QU-D-10`): the limit exists to protect the shared model endpoint, and a clarification decided by rules consumes none of it.

## 5. Clarification payload and its carrier

Proposed additive, optional fields on `AnswerEnvelope` (F §4.8) — an amendment, listed as `QU-A-03`:

```python
class ClarificationOption(ContractModel):
    option_id: str = Field(pattern=r"^o[1-4]$")
    label: str = Field(max_length=160)              # built by code from catalogue or lexicon data
    resubmit_text: str = Field(max_length=2000)     # the complete question to send if this option is chosen
    add_to_selection: list[UUID] = []               # only under QU-D-04 option (a): issuers to add first

class ClarificationRequest(ContractModel):
    slot: Literal["issuer", "reference", "metric", "period"]
    question: str = Field(max_length=200)           # from a deterministic template
    options: list[ClarificationOption] = Field(min_length=1, max_length=4)
    rule_id: str                                    # the rule that raised it (e.g. IR-5)
    remaining: int = Field(ge=0, le=2)              # material ambiguities still open after this one

class FollowUpOffer(ContractModel):
    label: str = Field(max_length=160)
    resubmit_text: str = Field(max_length=2000)     # a self-contained question
```

`AnswerEnvelope.clarification: ClarificationRequest | None` and `AnswerEnvelope.follow_ups: list[FollowUpOffer]`.

**The carrier is the question text and the existing API.**

1. `resubmit_text` is the canonical text N1 of the question with the ambiguous span replaced by the canonical form of the option (§4). It is built by deterministic code from validated records, in the same spirit as citations (H §8.1): the model writes nothing.
2. Choosing an option makes the UI call the unchanged `ResearchAppService.ask(session_id, resubmit_text)` (F §2.10). The reply is an ordinary question. It passes through `InputGuard`, the policy gate and every validation again, so a clarification reply cannot carry an identifier past validation. Nothing is accepted from the client except that text.
3. Under `QU-D-04` option (a), an issuer outside the selection must be selected first. The option then lists it in `add_to_selection`; the UI calls the existing `update_selection(session_id, issuer_ids, filters)` (F §2.10), which validates the issuers as today, and then `ask`.
4. No server-side conversation state exists. The option holds everything needed. The original question does not have to be recovered from storage — which would not be possible anyway, because only the redacted text is stored (K §7).
5. `resubmit_text` contains the user's own words. It is returned to that user in the envelope, shown in full before it is sent, and **never persisted and never traced**; the stored run keeps `query_text_redacted` and the rule ID only.
6. If inserting the canonical form would exceed 2,000 characters, the option is not offered and the clarification explains how to rephrase.

A typed alternative — an optional `resolutions` argument on `ask` and on the unspecified `ResearchRequest` — would also work. It is **not proposed**: it changes a service interface, and it accepts identifiers from the client that would then need their own validation path (`QU-A-19`, optional, listed for completeness).

Option content:

* an issuer option shows name, CIK, current tickers and business category;
* the "not a company" option of a ticker collision (IR-15) shows the term's long form, and its `resubmit_text` uses that long form;
* a metric option shows the metric name and its one-line definition from the catalogue; an entry CII does not calculate is labelled so, and choosing it leads to the unavailability explanation;
* a period option shows the label **and** the actual dates.

Templates live with the refusal templates (`prompts/refusal/templates.v1.yaml`, I §12) under their own keys, so that wording changes are versioned and hashed like every other prompt file.

Example (illustrative mention, no claim about the catalogue):

> **Which company do you mean by "Dow"?**
> o1 — Dow Inc. · CIK 0001751788 · … → sends "Compare CIK 0001751788 and LyondellBasell's revenue …"
> o2 — The Dow Chemical Company · CIK 0000029915 · … → sends "Compare CIK 0000029915 and LyondellBasell's revenue …"
>
> You can also type the company name, ticker or CIK.

## 6. Avoiding unnecessary questions

The policy is deliberately biased towards answering:

1. **Resolutions with disclosure beat questions.** A missing period, a calendar-year label, a short company name with one match and a metric misspelling with one neighbour all have a documented resolution. The interpretation note makes it visible, and one follow-up corrects it.
2. **Session state is evidence.** A selection the user made resolves an otherwise ambiguous short name (IR-3).
3. **Never ask about something that does not change the answer** (§3.1).
4. **Never ask about something CII cannot serve** — explain instead.
5. **Never ask about a slot that is already written canonically** (§4).
6. **Role words are not ambiguous.** "The issuer", "the company" and "the selected issuers" refer to the session selection or, in an evaluation run, to the binding (IR-11). This rule comes from the sealed ingress behaviour (I §4.2) and is exercised on the 16 dev questions only.

The opposite error — answering when a question was needed — is the more serious one for a financial research tool. It is the subject of the robustness invariants: no silent wrong issuer, no silent metric substitution, no altered chemical name (evaluation plan §7.2).

## 7. Messages for unavailability

Deterministic, reason-coded, and always paired with what *is* available — the abstention style of H §6. `{term}` and `{issuer}` are filled with canonical vocabulary and catalogue names, not with the user's text.

| Reason code (proposed) | Example message |
|---|---|
| `ISSUER_NOT_IN_CATALOGUE` | "That company was not found in the CII catalogue of US chemical-industry issuers." |
| `ISSUER_NOT_RESEARCH_READY` | "{issuer} is in the catalogue but is not available for research: {catalogue reasons}." |
| `METRIC_UNSUPPORTED` | "CII does not calculate {term}. Supported related metrics: {names with one-line definitions}." |
| `METRIC_NOT_EQUIVALENT` | "CII does not define {term}. {CII metric name} is a different measure: {definition}." |
| `AMOUNT_NOT_PLANNABLE` | "A reported {concept} figure cannot be looked up as a calculation in this kind of question; the figure is quoted from the filing text where it is disclosed." (until `QU-A-18`) |
| `PERIOD_UNSUPPORTED` | "Stand-alone fourth-quarter figures are not available; the latest annual report covers {dates}." |
| `PERIOD_NOT_REPORTED` | "{issuer} has not yet reported fiscal year {year}; the latest reported year is {label}, {dates}." |
| `PERIOD_OUTSIDE_CORPUS` | "Filings before {date} are not in the indexed corpus." |
| `FILING_NOT_FOUND` | "Accession number {accession} is not in the CII filing registry." |
| `SOURCE_NOT_SUPPORTED` | "CII answers from SEC filings only." (D-12) |

There is **no** "scenario not supported" code. A scenario request is in scope under the approved boundary (taxonomy §3.5) and is handled by the normal pipeline; what CII may state about it is decided by the existing citation and number checks and by owner decision `QU-D-18`.

These are reason codes inside the understanding record, not `ErrorCode` or `WarningCode` values; whether any should become a `WarningCode` is part of amendment `QU-A-10`.

## 8. Scoring

Clarification behaviour is scored by the robustness suite (evaluation plan §7): precision and recall of asking, correctness of the slot asked, validity of the options, convergence, and the rate of unnecessary questions on clear cases. In the core protocols `needs_clarification` remains what L §5 already says: reported separately, counted neither as a refusal nor as an answer.
