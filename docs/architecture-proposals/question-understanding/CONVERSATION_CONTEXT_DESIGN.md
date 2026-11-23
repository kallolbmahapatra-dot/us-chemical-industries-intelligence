# Conversation Context Design

**Status:** PROPOSAL. Not approved, not implemented. **Conversational context is outside the current MVP statement** — I §11 says "MVP treats each question independently (no conversational memory is sent to the model)". This document is therefore conditional on owner decision QU-D-02 and does not decide D-28.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

---

## 1. What exists today

| Fact | Source |
|---|---|
| A session persists the selected issuers (≤ 5), the filters and `last_active_at` | `chat_session` (E §3.10) |
| Every question is one `query_run` with its validated `plan` (intent, `target_ciks`, `time_scope`, steps and their arguments), `scope_issuer_ids`, `status` and `policy_decision` | E §3.10, I §11 |
| The UI history is rebuilt from the session's `query_run` rows | I §11 |
| No conversational memory is sent to the model | I §11 |
| The persistence mechanism is an open decision; the recommended default is CII tables, not a LangGraph checkpointer | D-28, ADR-0011 decision 7 |
| UI session data is deleted 30 days after last activity | E §7, D-24 |

## 2. Design in one paragraph

Context is a small **frame of validated slots** — issuers, period, intent, facet, metrics — *derived* from the same session's most recent contributing `query_run`. It is applied in `ingress`, by deterministic rules, to fill slots the current question leaves open. No earlier question text, answer text or evidence is replayed, and nothing from an earlier turn is placed in any prompt. Each turn remains one independent, bounded graph run. Because the frame is rebuilt from rows that already exist, the design needs **no new table and no checkpointer**.

This keeps the literal guarantee of I §11 — no conversational memory reaches the model — while changing its first half: a question is no longer interpreted in isolation.

## 3. Context frame

```python
class ContextFrame(ContractModel):                  # proposed; derived, never stored
    session_id: UUID
    source_query_run_id: UUID                       # the contributing turn
    source_completed_at: datetime
    issuer_ids: list[UUID] = Field(max_length=5)    # the run scope of that turn
    time_scope: TimeScope | None
    intent: Intent | None
    facet: str | None                               # only if the understanding record is persisted (QU-D-08)
    metric_ids: list[str] = []
    selection_fingerprint: Sha256                   # of chat_session selection + filters at that turn
```

### 3.1 Which turn contributes

The frame comes from the latest turn of the **same `session_id`** with `origin = 'ui'` that satisfies all of:

* `status` is `completed` or `abstained` (an abstention still fixed issuer and period);
* it is among the last **3** turns of the session;
* it finished at most **30 minutes** before the current question;
* the session selection and filters have not changed since (`selection_fingerprint`).

Refused, failed, timed-out and `needs_clarification` turns contribute nothing. A turn whose scope was the default industry-research scope (all research-ready issuers up to 12, D-37) contributes its period and facet but **no issuer set**: that scope was never chosen by the user. If no turn qualifies there is no frame, and the question is handled exactly as today. The values 3 and 30 are bounded defaults, tuned on the robustness dev partition only.

### 3.2 Why derive instead of store

| Option | Assessment |
|---|---|
| Derive from `query_run.plan` and `scope_issuer_ids` — **recommended** | no schema change; the plan is already validated (`plan.v1`) and "never free-form reasoning" (E §3.10); retention and deletion follow the existing 30-day rule automatically |
| New column or table for conversation state | needs a migration after the sealed `0014`; duplicates what `query_run` holds |
| LangGraph PostgreSQL checkpointer | rejected for the MVP by ADR-0011 (alternatives table) and listed as deferred (O §1); it would persist whole graph states including text, which this design deliberately avoids |

The derived frame lacks two things a stored record would have: the facet and the options of a pending clarification. Both are handled without storage (§4.4, §5); persisting the understanding record (QU-D-08, option B) would add them and is not required.

## 4. Resolution rules

### 4.1 Precedence

For every slot, the first source that provides a value wins:

1. **explicit in the current question** (a resolved issuer, period, metric or facet);
2. **explicit session state** set by the user in the UI (`chat_session` selection and filters);
3. **inherited** from the frame;
4. **deterministic default** (taxonomy §6.2: latest period; taxonomy §5.4: family defaults).

Explicit new information always overrides inherited context. Source 2 ranks above source 3 because a selection change is a deliberate act; it also invalidates the frame (§3.1).

### 4.2 When a question is a follow-up

Inheritance is attempted only if the question is a follow-up. It is one when **either** holds:

* it carries a follow-up marker: an anaphor ("it", "its", "they", "their", "the company", "both", "that year", "the same period") or a continuation phrase at the start ("what about", "how about", "and", "also", "same for", "now do", "compare that with");
* it is elliptical: its facet needs a slot (an issuer for an issuer-specific facet) that neither the question nor the session state provides.

A self-contained question with no marker inherits nothing, even inside the time window. This is what keeps a topic change from dragging old context along.

### 4.3 Slot rules

| Slot | Inherited when | Not inherited when |
|---|---|---|
| Issuers | the follow-up names no issuer | the question names any issuer (the named set replaces the inherited set; "compare that with X" is the one additive form: inherited set ∪ X, within the limit of 5) |
| Period | the follow-up names no period | the question names a period; or the new facet is not period-bound (`catalogue`, `help`) |
| Intent and facet | the follow-up contains no facet signal ("and for 2024?", "same for LyondellBasell") | the question has its own facet signal |
| Metrics | the follow-up names no metric and inherits the facet | the question names a metric or changes facet |
| Filters (forms, sections) | never — they are re-derived from the current facet | — |

Every inherited slot produces an interpretation note ("Using Dow Inc. and FY2025 from your previous question"), so a wrong inheritance is visible and correctable in one turn.

### 4.4 Reference ambiguity

| Situation | Outcome |
|---|---|
| singular anaphor ("its", "it", "the company") and the frame has exactly one issuer | inherit |
| singular anaphor and the frame has two or more issuers | **clarification**: each issuer, plus "all of them" |
| plural anaphor ("their", "both", "they") and the frame has two or more issuers | inherit all |
| no anaphor, elliptical question, frame with two or more issuers ("What about environmental liabilities?") | inherit all — the previous question was about all of them |
| anaphor and no frame | the existing behaviour: session selection, or the `clarify` of I §5 when nothing is selected |

### 4.5 Worked examples

The issuer names are illustrative mentions only.

**A. Unambiguous inheritance**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | issuer explicit; period explicit `fiscal_year` 2025; facet `financial_performance` |
| 2 | "What about its environmental liabilities?" | marker "what about", singular anaphor, frame has one issuer → issuer inherited; period inherited (FY2025); facet explicit `environmental_liabilities` (overrides); metrics not inherited (facet changed). Note: "Using Dow Inc. and FY2025 from your previous question." |

**B. Reference ambiguity**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Compare Dow and LyondellBasell on operating margin." | two issuers |
| 2 | "What about its liabilities?" | singular anaphor, two issuers in the frame → clarification: Dow, LyondellBasell, or both. Bare "liabilities" is not asked about: it resolves to total liabilities by taxonomy §5.5 and is disclosed |

**C. Explicit override**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | — |
| 2 | "Now do LyondellBasell for FY2024." | issuer and period explicit → both override; facet inherited |

**D. Context change**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | — |
| 2 | "Which issuers in the catalogue make titanium dioxide?" | self-contained, no marker → nothing inherited; industry facet |
| 3 | "And its capex?" | the latest contributing turn is turn 2, an industry-scope turn that contributes no issuer set (§3.1) → nothing to inherit for the anaphor → the session selection is used, or, with nothing selected, a clarification is returned. Turn 1 is **not** reached back to past a completed turn |

**E. Refusal in between**

| Turn | Question | Resolution |
|---|---|---|
| 1 | "Analyse Dow's financial performance in FY2025." | — |
| 2 | "Should I buy the stock?" | `refuse_investment_advice`; contributes nothing |
| 3 | "What about its debt?" | frame from turn 1 (still within 3 turns and 30 minutes) → issuer and period inherited |

Example E also shows that inheritance cannot weaken a refusal: turn 2 is refused on its own text whatever the frame contains, and a follow-up such as "and should I buy it?" is refused in the same way.

## 5. Clarification replies and deferred sub-questions without memory

* **Clarification replies.** A clarification returns structured options (`CLARIFICATION_POLICY.md` §5). Choosing one in the UI re-submits the original question together with the chosen canonical value as explicit input for that slot, so the reply is a self-contained request and needs no stored state. A free-text reply ("the first one") is treated as a new question; if it does not stand alone it leads to the same clarification again, which the one-clarification bound then turns into an explanation (policy §4).
* **Deferred sub-questions** (architecture §8.2) are returned as ready-made, self-contained follow-up questions with issuers and period written out. Selecting one is an ordinary new turn.

Neither mechanism adds a table, and neither is "multi-turn planning": no plan spans turns. Each turn has its own plan, its own 6 steps and 8 dispatches, and its own `recursion_limit = 10`.

## 6. Isolation, privacy and safety

| Requirement | Mechanism |
|---|---|
| No leakage across sessions | the frame query is `WHERE session_id = :sid AND origin = 'ui'`; `session_id` is a server-generated UUID; the frame is built per request and never cached across requests; any in-process cache is keyed by `session_id` |
| No leakage between users sharing a browser token | out of scope here: session identity is the existing `user_ref` HMAC (K §7); D-22 governs access |
| No leakage into or out of evaluation | evaluation runs have `origin = 'eval'`; they neither read nor contribute frames. Multi-turn evaluation cases run inside an ephemeral session created for that case and discarded after it |
| No instruction carry-over between turns | only identifiers and enum values are inherited; they are re-validated against the catalogue and the metric catalogue at use; no earlier text reaches a prompt, so a "remember this for later" injection has no channel |
| Each turn re-checked | the policy gate runs on every turn's own text before inheritance has any effect on execution; inherited issuers pass the same readiness and scope checks as typed ones |
| Stale data | an inherited issuer that is no longer research-ready is reported unavailable, not silently dropped |
| Retention | the frame has no storage of its own; when `retention_gc` deletes the session's `query_run` rows (E §7) the context is gone with them |
| Evaluation rows stay protected | the frame reader never touches rows guarded by E §3.14 (they are `origin = 'eval'` and hidden from `cii_app` by RLS) |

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
  IN->>CX: build frame for session_id
  CX->>DB: last 3 query_run rows of this session, origin ui
  DB-->>CX: plan, scope, status, completed_at
  CX-->>IN: frame or none
  IN->>IN: apply precedence and slot rules, write notes or ambiguity
  IN->>PG: understanding record
  PG->>PG: refuse, clarify or allow - on this turn's text
```

* Host node: `ingress`, which already "reads raw input, session" (I §4.1).
* Owning module: `cii.agents` — the sole writer and natural reader of `query_run` (F §1). No new module, no change to `ResearchAppService.ask(session_id, text)` (F §2.10).
* Cost: one indexed read (`ix_qr_session`, E §3.10) inside the 1-second `ingress` budget. If the read fails or is slow the turn proceeds without a frame.
* Feature flag: `context_resolution_enabled`, default **off**. Evaluation of the 80 core cases and the 20 supplemental cases always runs with it off; they are single-turn and take their scope from bindings.

## 8. Relation to D-28

D-28 asks whether session persistence uses CII tables or a LangGraph PostgreSQL checkpointer; its recommended default is CII tables. This design needs only what that default already provides and adds no requirement that would favour the checkpointer. It does **not** decide D-28. If the owner chose the checkpointer instead, the frame would still be derived from `query_run`, unchanged.

## 9. What this design deliberately does not do

* No summarisation of earlier turns, no rolling transcript, no "memory" prompt.
* No inheritance across sessions, browsers or days.
* No learning from a user's earlier corrections.
* No carry-over of evidence or calculations: every turn retrieves and calculates again, so freshness warnings and citations always describe the current run.
* No reach-back beyond the latest contributing turn.
