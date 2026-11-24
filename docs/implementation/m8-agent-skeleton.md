# M8 Agent Skeleton (pre-gate) — PR #9

**Status:** draft PR for review. Not merged. No live service was contacted.
**Branch:** `feat/m8-agent-skeleton-json-extraction`, stacked on PR #5
(`feat/pr5-integration-persistence-foundation`, head `e07c529c6b99460f0675a0800379c1649118be6e`).
**Applies to:** the agent skeleton that the sealed milestone plan allows before the baseline
gate (O §2): "the agent **skeleton** (state model, graph wiring with stub nodes, JSON extraction
utilities, unit tests) from M1. Not allowed before M6/M7 exit: integrating real tools and prompts
into the graph or tuning agent prompts." It is not M8 and claims no M8 gate.

## 1. What is implemented, and from which source

| Module | Content | Controlling source | Verified by |
|---|---|---|---|
| `cii/agents/__init__.py` | Package boundary at the architecture's location | F §1 module 9 `cii.agents`; M §1 tree; I header "Implementation: `cii/agents/`" | `test_skeleton_boundary.py` |
| `cii/agents/json_extract.py` | Strict JSON-object extraction (§2) | O §2 "JSON extraction utilities"; M §1 `agents/json_extract.py`; I §4.3 order (extraction → Pydantic → semantics); I §8 (see §3, decision AMB-22) | `test_json_extract.py` (65 tests) |
| `cii/agents/state.py` | `TokenBudget`, `Deadlines`, `ErrorRecord`, `PlanStep`, `TimeScope`, `Plan` (`plan.v1`), `ToolCallRecord` | I §3, field for field; conventions §4 (aware datetimes); F §5 (planner-visible tools) | `test_state.py`: parses I §3 and requires the same field names and `Literal` sets |
| `cii/agents/graph.py` | Routing table: one transition per I §5 condition, finalize → END, the "any" outcomes, `RECURSION_LIMIT = 10`, `MAX_REPAIRS = 1`, `next_step()` | I §2 (graph), I §5 (transitions and terminal status), I §9 (loop), ADR-0011 decisions 1–2 | `test_graph.py`: parses I §2 and I §5 and requires the same edges, targets and statuses; path lengths 3/7/9; longest path 9 < 10 |
| `cii/contracts/enums.py` | `Intent`, `RunStatus`, `ToolName`, `GraphNode` | Conventions §3.6/§3.6b; sql/0010 CHECKs | `test_enums.py` (conventions and SQL) |

`schemas/contracts.json` gains exactly these four enums. `CONTRACT_VERSION` stays `2.0.0`: the
values are part of the normative 2.0.0 contract (F §4.1, conventions §3); implementing more of the
same contract is not a contract change under F §7.

## 2. JSON extraction: behaviour and review findings

Accepted: one JSON object, optionally surrounded by JSON whitespace (space, tab, CR, LF), or
exactly one complete Markdown fence labelled `json` (any case) or unlabelled whose body is one
object. Everything else is rejected with a fixed `reason`: prose, incomplete/mislabelled/repeated
fences, malformed JSON, multiple values, non-object roots, duplicate keys at any depth (also when
escaped), non-finite numbers, over-long integer literals, depth above `max_depth` (default 32),
length above `max_chars` (default 2 MiB, the IIT adapter's response cap) and unpaired UTF-16
surrogates. No repair, truncation or coercion: an accepted result equals `json.loads` of the
object text (tested). Messages never contain model output and no library exception is chained.

Defects found in the first version (each fixed with a test that fails against it):

| Finding | Effect | Fix |
|---|---|---|
| `{"v": 1e999}` returned `{"v": inf}` | Contradicted "non-finite numbers are rejected": `parse_constant` only sees `NaN`/`Infinity` tokens | `parse_float` hook rejects any non-finite conversion |
| 5000-digit integer → raw `ValueError`; `[` × 100000 → raw `RecursionError` | Exceptions other than `JsonExtractionError` escaped; deep objects were accepted | Both mapped to `JsonExtractionError`; explicit depth bound |
| No length or depth bound | Undocumented resource boundary | `max_chars`, `max_depth` (keyword-only, validated) |
| Lone surrogates (`"\ud800"`) accepted | Strings that no UTF-8 store or log can encode | Rejected (`unpaired_surrogate`) |
| Duplicate-key message echoed the model's key; decoder error chained | Unbounded model content in messages; the chained `JSONDecodeError.doc` holds the whole output | Fixed messages + `reason`; raised outside `except` (no `__cause__`/`__context__`) |
| `str.strip()` removed NBSP, U+2028, BOM | Accepted non-JSON whitespace | Only JSON whitespace is stripped |
| Package `cii/agent` | Differed from F §1, M §1, I | Renamed to `cii/agents` (history preserved) |

## 3. Open decisions and missing contracts (owner authority needed)

These continue the implementation-ambiguity register of PR #5 (`AMB-01 … AMB-21`). They are not
sealed-register decisions (`D-01 … D-41`) and create no `D-42 …` identifiers.

| ID | Issue | What PR #9 does | Decision needed |
|---|---|---|---|
| **AMB-22** | **I §8 vs the strict extractor.** I §8 says: strip reasoning and fences, "extract the first balanced top-level `{…}` object by bracket matching (string-aware)", then `json.loads` "(no custom hooks)". The extractor rejects surrounding prose and uses hooks that *reject* duplicates and non-finite numbers | Keeps the strict behaviour (the assignment forbids relaxing it or adding heuristic repair). Every input it accepts, I §8 accepts with the same value; I §8 accepts more (prose-wrapped objects, duplicate keys with last-wins, `NaN`) | Approve the strict subset as an amendment of I §8 (it can change planner repair/fallback rates, so it belongs in the agent freeze configuration), or keep I §8 as written and add its balanced-object step in front of this function after the gate |
| **AMB-23** | **`AgentState` and three I §3 models cannot be built without inventing schemas.** `CapabilityFlags`, `InputCheck`, `QueryFilters` and `DraftSentence` have no model in F or I; `IssuerRef`, `EvidenceItem`, `CalculationResult`, `DataWarning`, `CitationReport`, `AnswerEnvelope` are F §4.2/§4.5/§4.7/§4.8 contracts not implemented yet | Implements only the I §3 models whose types exist (§1). `AgentState`, `DraftAnswer`, `CriticReport` are pending. `PolicyResult` is fully defined but belongs in `cii.contracts` with the guardrails `ScopePolicy` port (F §2.9) | Field lists for `CapabilityFlags` (from `specs/integration_preflight.v1.1.yaml` capability output), `InputCheck`, `QueryFilters`, `DraftSentence` (additive F amendment); then the F §4 domain contracts by their owning streams (F §8) |
| **AMB-24** | **Graph runtime not pinned.** ADR-0011 and I specify LangGraph `StateGraph`; LangGraph is not a dependency, and D-30's "versions pinned at M1" pinned none for it | Graph wiring is a routing table (`next_step`) that LangGraph's conditional edges can call; no runner, no new dependency | Pin LangGraph (and whether `langchain-core` comes with it, cf. D-30's LangChain scope) when stub nodes are wired, with `uv.lock` hashes |

Stub node interfaces are therefore **not** added: a node's input and output boundary is a partial
`AgentState` update (ADR-0011 decision 4), and `AgentState` is blocked by AMB-23. Adding stubs over
a guessed state shape would fix a production schema by assumption.

## 4. Owner decisions of 2026-11-24 that concern M8

From `docs/decision-records/OWNER_DECISIONS_M6_M8_20261124.md` (PR #8, a documentation record):

| Selection | Effect on this skeleton |
|---|---|
| `QU-D-02`: bounded conversational context behind a feature flag, **default OFF** | Nothing implemented. With the flag off, behaviour is I §11 ("each question independently"); no context field, flag or persistence is added before the wider proposal and context design are approved |
| `D-37`: industry research capped at 12 research-ready issuers with per-issuer quotas | Already reflected by I §3's `Plan.target_ciks` (`max_length = 12`), unchanged; quotas belong to the executor (not implemented) |
| `QU-D-11`: 220-case robustness suite | Nothing implemented; the 80-case core M8 evaluation and exit criteria are unchanged |

Still open for M8 (sealed register): D-24, D-27, D-28 (session persistence; no checkpointer or
tables are added here), D-35; and the question-understanding decisions other than `QU-D-02`/`QU-D-11`.

## 5. Deliberately not implemented before the M6 and M7 exits

Real agent tools, prompts or prompt loading, retrieval integration, SEC orchestration, model calls
from the graph, the graph runner, persistence (`query_run`, `query_step`, `answer_evidence`),
planner templates and semantic plan validation (needs scope and the metric catalogue), the
deterministic fallback planner, evidence labelling, the critic, finalize, prompt tuning and any
baseline or agent evaluation. `test_skeleton_boundary.py` fails if node, tool, prompt or planner
template modules appear, or if the package imports a provider adapter, HTTP, TLS, SDK or database
library.

## 6. Verification

Every result in the PR description and the closure report comes from a command that was run.
Unit tests use no network (autouse socket/DNS/libpq block) and no provider; nothing here is live
evidence of IIT, Qdrant, Supabase or SEC behaviour.
