# Conversation Context Design

**Status:** PROPOSAL, **revision 2**. Not approved, not implemented. **Conversational context is outside the current MVP statement** — I §11 says "MVP treats each question independently (no conversational memory is sent to the model)". This document is therefore conditional on owner decision `QU-D-02` and does not decide D-28.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

**Revision 2 — what changed.** The frame is now defined **only in terms of columns that exist** in `chat_session` and `query_run` (§3). The "selection fingerprint", the facet slot and the "default industry scope" flag of revision 1 could not be derived from stored data and are replaced by rules that can. The frame reader matches the origin that robustness runs actually have (§6). The statement that nothing from an earlier turn reaches a prompt is made precise (§2). The resolver is built before the agent freeze or not at all (§7).

---

## 1. What exists today

| Fact | Source |
|---|---|
| A session row holds `selected_issuer_ids` (≤ 5), `filters` and `last_active_at` — the **current** values only, with no history | `chat_session` (E §3.10) |
| Every question is one `query_run` with `session_id`, `origin`, `scope_issuer_ids`, `filters` (the session filters at that run), `policy_decision`, `intent`, the validated `plan` (`time_scope`, steps and their arguments), `status`, `created_at`, `completed_at` | `query_run` (E §3.10), I §11 |
| The session selection *at the time of an earlier run* is **not** stored; neither is the understanding record or a facet | E §3.10 |
| The UI history is rebuilt from the session's `query_run` rows | I §11 |
| No conversational memory is sent to the model | I §11 |
| The persistence mechanism is an open decision; the recommended default is CII tables, not a LangGraph checkpointer | D-28, ADR-0011 decision 7 |
| UI session data is deleted 30 days after last activity | E §7, D-24 |
| Rows of evaluation runs are hidden from `cii_app` and `cii_worker` by restrictive row-level security | E §3.14 |

## 2. Design in one paragraph

Context is a small **frame of validated slots** — issuers, period, intent, metrics — *derived* from the same session's most recent contributing `query_run`. It is applied in `ingress`, by deterministic rules, to fill slots the current question leaves open. Each turn remains one independent, bounded graph run. Because the frame is rebuilt from columns that already exist, the design needs **no new table, no new column and no checkpointer**.

What crosses from an earlier turn, exactly: **no text** — no earlier question, answer, evidence or plan wording. Only identifiers and enumeration values cross: issuer IDs, a `TimeScope`, an `Intent`, metric IDs. They are re-validated against the catalogue and the metric catalogue before use. Once inherited, they appear in the planner prompt in the same form a typed or selected scope appears today — issuer name, CIK, period — and the canonical name of an inherited issuer or period is added to the retrieval query (architecture §10.2). Revision 1 said that "nothing from an earlier turn is placed in any prompt"; that was too strong. The accurate statement is the one I §11 makes and this design keeps: **no conversational memory is sent to the model.** What changes is the first half of that sentence: a follow-up is no longer interpreted in isolation.

## 3. Context frame

```python
class ContextFrame(ContractModel):                  # proposed; derived, never stored
    session_id: UUID
    source_query_run_id: UUID                       # the contributing turn
    source_completed_at: datetime                   # query_run.completed_at
    issuer_ids: list[UUID] = Field(max_length=5)    # query_run.scope_issuer_ids; empty when not inheritable (§3.1)
    time_scope: TimeScope | None                    # query_run.plan -> time_scope
    step_fiscal_years: list[int] = []               # from the plan's step arguments, when time_scope.kind == "any"
    intent: Intent | None                           # query_run.intent
    metric_ids: list[str] = []                      # from the plan's calculate_metric / compare_metrics arguments
    filters_unchanged: bool                         # query_run.filters == chat_session.filters now
```

Every field is read from a column named in §1. There is no facet field: a facet is not stored. When a follow-up carries no facet signal, the **intent** is inherited and the facet is the default facet of that intent.

### 3.1 Which turn contributes

The frame comes from the latest `query_run` that satisfies all of:

* same `session_id`, `eval_run_id IS NULL`, and `origin` is `ui` or `cli`;
* `status` is `completed` or `abstained` (an abstention still fixed issuer and period);
* it is among the last **3** runs of the session by `created_at`;
* `completed_at` is at most **30 minutes** before the current question.

Refused, failed, timed-out and `needs_clarification` runs contribute nothing. If no run qualifies there is no frame, and the question is handled exactly as today. The values 3 and 30 are fixed defaults and part of the frozen understanding configuration (architecture §11.3).

Two derivable rules replace the checks revision 1 could not perform:

* **Industry runs contribute no issuer set.** If the source run's `intent` is `industry_research`, `issuer_ids` is empty: its scope was either the capped default scope (D-37), which the user never chose, or the session selection, which is still the session scope. Period and intent are still inherited.
* **Issuers are inherited only while they are still in the current selection.** Let *F* be the frame's issuers and *S* the session's current `selected_issuer_ids`. If *F ⊆ S*, or *S* is empty, *F* may be inherited. Otherwise the selection has moved away from the earlier scope — or the earlier scope was named outside the selection under `QU-D-04` option (b) — and the reference is an **ambiguity** between *F* and *S* (§4.4). The system does not guess which the user means.

`filters_unchanged` plays the same role for the period: if the session filters differ from those of the source run, the period is not inherited and the current filters apply.

### 3.2 Why derive instead of store

| Option | Assessment |
|---|---|
| Derive from `query_run` and `chat_session` — **recommended** | no schema change; the plan is already validated (`plan.v1`) and "never free-form reasoning" (E §3.10); retention and deletion follow the existing 30-day rule automatically |
| New column or table for conversation state | needs a migration after the sealed `0014`; would allow an exact selection snapshot and a stored facet, at the price of a package revision (`QU-A-11`, `QU-D-08` option B) |
| LangGraph PostgreSQL checkpointer | rejected for the MVP by ADR-0011 (alternatives table) and listed as deferred (O §1); it would persist whole graph states including text, which this design deliberately avoids |

The derived frame is deliberately conservative: where a stored snapshot would let the system decide, the derived frame asks.

## 4. Resolution rules

### 4.1 Precedence

For every slot, the first source that provides a value wins:

1. **explicit in the current question** (a resolved issuer, period or metric);
2. **inherited** from a valid frame, when the question is a follow-up (§4.2) and the slot is inheritable (§3.1, §4.3);
3. **session state** set by the user in the UI (`chat_session` selection and filters);
4. **deterministic resolution** (taxonomy §6.2: latest period).

Explicit new information always overrides inherited context. An inherited issuer set ranks above the plain session selection only because §3.1 guarantees it is a subset of that selection (or that no selection exists); a selection that has moved away is never overridden by the frame.

### 4.2 When a question is a follow-up

Inheritance is attempted only if the question is a follow-up. It is one when **either** holds:

* it carries a follow-up marker: an anaphor ("it", "its", "they", "their", "the company", "both", "that year", "the same period") or a continuation phrase at the start ("what about", "how about", "and", "also", "same for", "now do", "compare that with");
* it is elliptical: its facet needs a slot (an issuer for an issuer-specific facet) that neither the question nor the session state provides.

A self-contained question with no marker inherits nothing, even inside the time window. This is what keeps a topic change from dragging old context along.

### 4.3 Slot rules

| Slot | Inherited when | Not inherited when |
|---|---|---|
| Issuers | the follow-up names no issuer and §3.1 allows it | the question names any issuer (the named set replaces the inherited set; "compare that with X" is the one additive form: inherited set ∪ X, within the limit of 5) |
| Period | the follow-up names no period and `filters_unchanged` | the question names a period; the session filters changed; or the facet is not period-bound (`catalogue`, `help`) |
| Intent | the follow-up contains no facet signal ("and for 2024?") | the question has its own facet signal |
| Metrics | the follow-up names no metric and inherits the intent | the question names a metric or has its own facet signal |
| Filters (forms, sections) | never | — |

Every inherited slot produces an interpretation note built from canonical names ("Using Dow Inc., CIK …, and FY2025 from your previous question"), so a wrong inheritance is visible and correctable in one turn.

### 4.4 Reference ambiguity

| Situation | Outcome |
|---|---|
| singular anaphor ("its", "it", "the company") and the frame has exactly one inheritable issuer | inherit |
| singular anaphor and the frame has two or more issuers | **clarification**: each issuer, plus "all of them" |
| plural anaphor ("their", "both", "they") and the frame has two or more issuers | inherit all |
| no anaphor, elliptical question, frame with two or more issuers | inherit all — the previous question was about all of them |
| a follow-up, and the frame's issuers are not all in the current, non-empty selection (§3.1) | **clarification**: the issuers of the previous question, or the selected issuers |
| a follow-up and no frame, or a frame with no issuers | the existing behaviour: session selection, or the `clarify` of I §5 when nothing is selected |

Clarification replies follow `CLARIFICATION_POLICY.md` §5: each option is a complete question with the reference written as `CIK` forms. Such a reply names its issuers explicitly, so it needs no frame.

### 4.5 Worked examples

The issuer names are illustrative mentions only. In every example the session selection contains the issuers named in turn 1, unless stated.

**A. Unambiguous inheritance**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | issuer explicit; period explicit `fiscal_year` 2025; intent stored on the run |
| 2 | "What about its environmental liabilities?" | marker "what about", singular anaphor, frame has one issuer and it is still selected → issuer inherited; filters unchanged → period inherited; the question has its own facet signal → intent and metrics not inherited. Note: "Using Dow Inc. and FY2025 from your previous question." |

**B. Reference ambiguity**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Compare Dow and LyondellBasell on operating margin." | two issuers |
| 2 | "What about its liabilities?" | singular anaphor, two issuers in the frame → clarification: Dow, LyondellBasell, or both. Bare "liabilities" is not asked about: it resolves to total liabilities by taxonomy §5.5 and is disclosed |

**C. Explicit override, inherited intent**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Calculate Dow's gross margin for FY2025." | intent `financial_metric`, one metric |
| 2 | "Now do LyondellBasell for FY2024." | issuer and period explicit → both override; no facet signal → intent and metric inherited from the stored plan |

**D. Context change**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | — |
| 2 | "Which issuers in the catalogue make titanium dioxide?" | self-contained, no marker → nothing inherited; intent `industry_research` |
| 3 | "And its capex?" | the latest contributing run is turn 2, an industry run that contributes no issuer set (§3.1) → no issuer to inherit → the session selection is used, or, with nothing selected, a clarification is returned. Turn 1 is **not** reached back to past a completed turn |

**E. Refusal in between**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | — |
| 2 | "Should I buy the stock?" | `refuse_investment_advice`; contributes nothing |
| 3 | "What about its debt?" | frame from turn 1 (still within 3 runs and 30 minutes) → issuer and period inherited |

Example E also shows that inheritance cannot weaken a refusal: turn 2 is refused on its own text whatever the frame contains.

**F. Selection moved away**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | selection = {Dow} |
| — | the user changes the selection to {LyondellBasell} | `chat_session.selected_issuer_ids` now differs |
| 2 | "What about its capex?" | the frame's issuer is no longer in the selection → clarification: Dow (previous question) or LyondellBasell (selected) |

## 5. Clarification replies and deferred sub-questions without memory

* **Clarification replies** are stateless and do not involve this design at all: an option carries a complete question that is sent through the existing `ask` call (`CLARIFICATION_POLICY.md` §5). They work with the context flag off.
* **Deferred sub-questions** (architecture §8.2) are returned as ready-made, self-contained follow-up questions with issuers and period written out. Selecting one is an ordinary new turn.

Neither mechanism adds a table, and neither is "multi-turn planning": no plan spans turns. Each turn has its own plan, its own 6 steps and 8 dispatches, and its own `recursion_limit = 10`.

## 6. Isolation, privacy and safety

| Requirement | Mechanism |
|---|---|
| No leakage across sessions | the frame query is `WHERE session_id = :sid AND eval_run_id IS NULL AND origin IN ('ui', 'cli')`; `session_id` is a server-generated UUID; the frame is built per request and never cached across requests |
| No leakage between users sharing a browser token | out of scope here: session identity is the existing `user_ref` HMAC (K §7); D-22 governs access |
| No leakage into or out of the guarded evaluation | runs of an `evaluation_run` have `origin = 'eval'` and an `eval_run_id`; the resolver is not invoked for them whatever the flag (architecture §11.3), and their rows are invisible to the roles that serve the UI (E §3.14). They neither read nor contribute frames |
| Robustness multi-turn cases | run through `ResearchAppService` in a session created for that case, with `origin = 'cli'`; the session is closed afterwards and its rows expire under E §7. They touch no evaluation table |
| No instruction carry-over between turns | only identifiers and enum values are inherited (§2); they are re-validated at use; no earlier text reaches a prompt, so a "remember this for later" injection has no channel |
| Each turn re-checked | the policy gate runs on every turn's own text before inheritance has any effect on execution; inherited issuers pass the same readiness and scope checks as typed ones |
| Stale data | an inherited issuer that is no longer research-ready is reported unavailable, not silently dropped |
| Retention | the frame has no storage of its own; when `retention_gc` deletes the session's `query_run` rows (E §7) the context is gone with them |
| Time | the 30-minute window compares `completed_at` with the request time; the request time is injectable so that tests and robustness cases are reproducible |

## 7. Placement in the graph

```mermaid
sequenceDiagram
  autonumber
  participant UI as Research chat
  participant RS as ResearchAppService
  participant IN as ingress node
  participant CX as context resolver - new, in cii.agents
  participant DB as PostgreSQL
  participant PG as policy_gate node

  UI->>RS: ask(session_id, text)
  RS->>DB: load chat_session selection and filters - existing
  RS->>IN: invoke graph, recursion_limit 10 - existing
  IN->>IN: N1 to N3, mentions, periods, facets - this turn only
  IN->>CX: build frame for session_id - only if the flag is on and origin is not eval
  CX->>DB: last 3 query_run rows of this session, non-evaluation
  DB-->>CX: scope_issuer_ids, filters, intent, plan, status, completed_at
  CX-->>IN: frame or none
  IN->>IN: apply precedence and slot rules, write notes or ambiguity
  IN->>PG: understanding record
  PG->>PG: refuse, clarify or allow - on this turn's text
```

* Host node: `ingress`, which already "reads raw input, session" (I §4.1).
* Owning module: `cii.agents` — the sole writer and natural reader of `query_run` (F §1). No new module, no change to `ResearchAppService.ask(session_id, text)` (F §2.10).
* Cost: one indexed read (`ix_qr_session`, E §3.10) inside the 1-second `ingress` budget. If the read fails or is slow the turn proceeds without a frame.
* Feature flag: `context_resolution_enabled`, default **off**, part of the frozen understanding configuration.
* **Sequencing.** The resolver is part of the graph build that the agent freeze records, with the flag off. It is not added afterwards: adding it later would change the graph version, and showing that the core results are unaffected would mean running the held-out cases a second time under a superseding freeze (L §3.4). If the resolver is not ready when the agent freeze is taken, conversational context moves to the *Deferred* class (O §1) for the MVP. A later, separate freeze for it is possible only as an explicit owner decision (`QU-D-21`).
* **Why the core evaluation is unaffected.** Evaluation runs have `origin = 'eval'`; for them the resolver is not invoked and no frame can exist. That is a property of the code path, shown by a unit test (`CTX-I-02`), not by re-running cases.

## 8. Relation to D-28

D-28 asks whether session persistence uses CII tables or a LangGraph PostgreSQL checkpointer; its recommended default is CII tables. This design needs only what that default already provides and adds no requirement that would favour the checkpointer. It does **not** decide D-28. If the owner chose the checkpointer instead, the frame would still be derived from `query_run`, unchanged.

## 9. What this design deliberately does not do

* No summarisation of earlier turns, no rolling transcript, no "memory" prompt.
* No inheritance across sessions, browsers or days.
* No learning from a user's earlier corrections.
* No carry-over of evidence or calculations: every turn retrieves and calculates again, so freshness warnings and citations always describe the current run.
* No reach-back beyond the latest contributing turn.
* No guess when the selection has moved away from the earlier scope.
