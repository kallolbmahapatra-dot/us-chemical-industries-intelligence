# AMB-08 — Qdrant Architecture Reconciliation: Owner Decision Brief (revision 2)

**Status:** PROPOSAL — an owner decision package, **not** an approved architecture change.
**AMB-08 is not resolved by this document.** No decision below is made on the owner's behalf; every
"Recommended" entry is a recommendation. Nothing here edits `architecture-design/v0.9.3/`, replaces
`docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`, or changes ADR-0004 (Qdrant) or ADR-0013.
**Date:** 2026-11-23 (revision 2 of the same day) · **Branch:** `feat/amb08-qdrant-reconciliation` ·
**Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18` (`feat/d39-qdrant-cloud-retrieval-decision`).
**Reference:** PR #5 head `84b9cc79d575370920902d2d01653b15a4332e4c` (read only). PR #5 advanced to
`660f08f91a007cb23ac5d695b2fe1fdca17030e3` during revision 2 (hardening, contract schema snapshot,
CI gates); its only AMB-08-relevant change is a client-side collection-name rule, noted under D05.
Citations of PR #5 files remain against `84b9cc7`.

| Document | Purpose |
|---|---|
| **`OWNER_DECISION_BRIEF.md`** (this file) | Findings, the decision matrix (§4), the recommended design, what blocks M6, evidence boundaries |
| `OPEN_DECISIONS.md` | The 12 decisions `AMB08-D01 … D12`, each with binding requirements, options requiring approval, recommendation, impact, live dependency and owner tick-boxes |
| `CANONICAL_PAYLOAD_PROPOSAL.md` | Payload table, filters, indexes, hash semantics, lexical and dense configuration, invariants, example |
| `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` | Compatibility with every artifact; point-ID, issuer, citation, naming, BM25 and embedding analyses; Cloud Inference semantics; token budget; rebuild and migration by change class; live-verification plan |
| `TRACEABILITY_MATRIX.md` | Sources, verdict on each claim of the existing AMB-08 proposal, findings N-01 … N-28, requirement tracing, register of the 52 IIT-embedding locations |
| `EVIDENCE_LOG.md` | Tokenizer measurement (method, data, script), vendor documentation read at pinned commits, fiscal-year evidence, network log |

## 1. Bottom line

1. **The conflict is real.** The owner-approved collection spec v1.0.1 ("S") and the controlling
   architecture (conventions, owner-accepted data model, contracts, retrieval design, ADR-0010)
   define incompatible point IDs, issuer scope, payload names and types, hash semantics, status and
   date representations, collection names, indexes and lexical configuration.
2. **Three differences are hard incompatibilities:** a single `issuer_id` cannot represent a
   co-registrant filing; S's text hash cannot serve citation rule V5 for C2/C3; one collection
   `cii_dev_v1` cannot host the three chunker experiments of M6.
3. **Recommended direction:** align S to the architecture through a new spec v2.0.0 plus a short
   ADR-0004 amendment note (D08-A), sealed package untouched. If the owner's read-only collection
   list (O-1) confirms that nothing was created under S, **no data moves at all**.
4. **The 512-token limit binds harder than assumed.** Measured with the model's own tokenizer, every
   nominal chunk target exceeds the budget for some content, C2's for all; pipe-rendered tables
   tokenise at about 2.4 characters per token, so the current `0.8 × limit` cap still lets table
   chunks reach about 675 tokens, and the provider truncates silently. A tokenizer-aware cap of 500
   tokens is recommended (D06).
5. **`fiscal_year` gets a deterministic rule without a new canonical source** (D11-A1): derived at
   index time from stored inputs (verified header fiscal-year end, `report_date`, form), null when
   ambiguous.
6. **Twelve decisions**, each separating binding requirements from options. None blocks M2, M4 or
   M5; D06 constrains M3 chunk output; D12's wording touches the M1 exit criterion; the rest close
   before the first M6 collection; D07 also before the retrieval freeze.
7. **Evidence boundary.** Vendor documentation was read at pinned commits (D); live behaviour of
   the owner's 1.20.2 cluster was **not** observed (L-01 … L-11, partly narrowed by documentation).

## 2. What changed in revision 2

| Area | Revision 1 | Revision 2 |
|---|---|---|
| Vendor documentation | not reachable; prefix and BM25 claims carried as V | read from the vendor's documentation source at commit `a774bf5…` and the v1.20.x OpenAPI at tag `v1.20.2` (`EVIDENCE_LOG.md` E2) |
| Token limit | "≈ 409 estimated tokens" | measured with the XLM-R tokenizer: actual-token budget, per-content ceilings, header cost, table rows (E1) |
| D06 | one choice | three sub-choices: serialization (a), cap rule (b), size targets (c) |
| D07 | A (with phrase matching), conditional | **B** (without): phrase matching is documented as filter-only and independent of BM25; no CII filter uses it |
| D11 | "derive at index time" | a stepwise rule, test table, residual risk and seven alternatives; explicitly no new canonical source |
| D12 | B = embed-only adapter | B marked "not documented"; raw-vector path added for CI, whose `qdrant/qdrant` container cannot run Cloud Inference |
| Binding vs choice | mixed | every decision lists binding requirements (with authority class) separately from options |
| Rebuild analysis | point-ID change "needs a new collection" | point-ID, payload, naming and embedded-text changes separated: forced versus recommended |
| IIT register | 28 locations, 20 files | 52 locations, 29 files, each with its amendment vehicle |
| Consistency | D04's gate differed between tables | gates aligned; one decision matrix (§4) |

## 3. What was verified, and how

**Sources read:** PR #4 and PR #5 heads (code, tests, fixtures); the existing AMB-08 proposal and
PR #5's ambiguity register; spec v1.0.1 and v1.0.0; ADR-0004; the sealed package (conventions, E, F,
G, H, I, K, L, M, N, O, registers, ADR-0010, ADR-0013, `chunking_experiments`, `integration_preflight`,
`availability_rules`); baseline `docs/`; the master prompt; evaluation datasets (no Qdrant dependency);
Qdrant documentation and OpenAPI at pinned commits; the model's tokenizer from two independent
redistributions. Inventory: `TRACEABILITY_MATRIX.md` §1.

**Authority classes** (`OPEN_DECISIONS.md`): **A1 owner-accepted** — E (D-29), S v1.0.1, ADR-0004,
D-15, D-01; **A2 controlling baseline, individually unticked** — C, F, G, H, I, L, N, O, ADR-0010,
ADR-0013, `specs/`; **A3** — proposals. Where A1/A2 statements conflict, the conflict is the
decision; no precedence is assumed.

**Evidence levels:** **R** repo-recorded · **D** vendor-documented (pinned commit; not observed on
the cluster) · **M** measured locally · **V** vendor claim cited by a repo document, not re-read ·
**L** needs live 1.20.2 verification · **I** inference.

**The existing AMB-08 proposal was not relied on.** Its 33 claims were re-checked
(`TRACEABILITY_MATRIX.md` §3): 14 confirmed, 17 confirmed with nuance, 2 overstated (PC-09 "S cannot
satisfy V4"; PC-30 "could not be migrated in place"), none rejected outright.

## 4. Decision matrix

Gates: **B-M3** before M3 chunk sets feed M6 (soft: chunk sets regenerate without SEC re-fetch) ·
**B-CREATE** before the first collection or manifest row · **B-BUILD** before the first upsert ·
**B-FREEZE** before the retrieval freeze · **B-M1** M1 exit wording. Milestones: M2 catalogue, M3
registry/ingestion/chunkers, M6 indexing and retrieval experiments, M8 LangGraph orchestration.

| ID | Decision | Recommended default | Alternatives | Consequences of the default | M2 | M3 | M6 | M8 | Live dependency | Gate |
|---|---|---|---|---|---|---|---|---|---|---|
| D01 | Payload status enum | **A** `{active, withdrawn, superseded}`, field `doc_status`, allow-list `== active` | B `DerivedRowStatus` + delete on withdrawal · C S's `staged/indexable/superseded/quarantined` · D A + `quarantined` | One C §3 enum registration; withdrawal and integrity flags are cheap payload updates; filter fails closed | none | none | status field, keyword index, filter, G §9.2 withdrawal path | relies on the filter; no change | L-10 (absent key excluded) | B-CREATE |
| D02 | Date encoding | **A** integer `YYYYMMDD` (`filing_date_int`, `report_period_end_int`) | B datetime (date-only strings documented) · C both · D keyword (not viable: no range on keyword) | Dates stay calendar dates; PR #4/#5 validator and fixtures change | none | none | filter translator, index type, validator lists | `filing_date_range` translated; no planner change | L-05 (read-back), L-10 | B-CREATE |
| D03 | Payload schema version | **A** `payload.v1` + statement that the canonical table supersedes H §4.2 | B `payload.v2` · C semver | Keeps E/F/`PayloadV1` names; amendment lists the deltas | none | none | manifest row (`NOT NULL`), `PayloadV1`, JSON Schema snapshot | none | none | B-CREATE |
| D04 | Point ID | **A** `point_id = chunk_id` | B S's `UUIDv5(NS_POINT, chunk_id)` + E column · C mixed | No new constant; no `chunk_id` index; `CT-03` vectors suffice | none | none (`chunk_id` identical) | upsert mapper, index list, `CT-03` vectors | none | L-07 (returned UUID form; minor) | B-CREATE, B-BUILD |
| D05 | Collection naming | **A** `cii_{env}_{index_id}`, reserved canary prefix, segment definitions | B single `cii_dev_v1` · C `cii_dev_v1` for canary + A | One collection per chunker and index; config default changes; owner maps `{env}` | none | none | names, manifest rows, config default, preflight messages | none | L-09 (name and count limits) | B-CREATE |
| D06 | Embedding input and chunk size | **a-A** fixed serialization (header ≤ 64 tokens, null period omitted, no caller prefix) · **b-T1** tokenizer-aware cap of 500 actual tokens · **c-Z1** keep targets, report effective sizes | a: B dense text only, C caller prefix · b: T2 `chars/4` with factor ≈ 0.58, T3 character caps by content type, T4 H literal (tables overflow) · c: Z2 re-baseline targets, Z3 longer-context model | No silent truncation; pinned tokenizer dependency at M3; effective C1 ≈ 420–500 and C2 ≈ 436–472 text tokens converge, C3 stays smaller; H §2.1 and `CHK` amended in the next revision | none | chunker output, cap check, table row groups of 13–15 rows, header rendering | effective sizes in the selection report; canary texts | none (queries ≤ 31 tokens) | L-06 (window value, prefix counting, tokenizer identity) | B-M3, B-BUILD |
| D07 | BM25 text index | **B** word, lowercase, Snowball English, English stopwords, BM25; **no phrase matching**; verbatim read-back recorded; `k`/`b` query-time | A = B + phrase matching (keeps S §2 L31) · C S-literal (no stemmer/stopwords) · D minimal | Every parameter has a consumer; departs from owner-approved S §2 L31; adding phrase matching later re-creates the index and, after the freeze, forces a new freeze | none | none | index request, validator, `TextQuery`, freeze | no phrase filters available to the agent; `query_text` is the BM25 query | L-01, L-02, L-04, L-11 | B-CREATE, B-FREEZE |
| D08 | Authority and vehicle | **A** spec v2.0.0 + ADR-0004 amendment note; sealed package untouched; next revision carries the IIT register | B align the architecture to S · C keep both | Smallest change; no data moves if O-1 confirms; departs from approved S | none | none | root of every B-CREATE item | none | none (O-1 confirmation) | B-CREATE |
| D09 | Citation-text placement | **A** store verbatim `text` and `lexical_text` | B hydrate from the chunk-set artifact · C `header_len` derivation | One round trip, V5 evidence in the result; about 2× payload text | none | none | payload writer/reader, sizing, citation builder and validator | critic and citation checks read `text` | L-11 (payload size) | B-CREATE |
| D10 | Index set and echoes | **B** 11 filter-driven indexes; `issuer_ids` keyword; `normalized_artifact_id` required; echoes omitted (E1); display fields in `locator` (D1) | A H-literal (16) · C S-literal · sub-choices: `uuid` index, E2, D2 | Each index has a consumer; validator lists change | none | none | index creation, validator, sizing | planner filters (`fiscal_years`, `section_codes`, `form_families`) rely on them | L-05, L-08, L-11 | B-CREATE |
| D11 | `fiscal_year` rule | **A1** derive at index time from the verified header's FYE, `report_date` and form; periodic reports only; null when ambiguous; no new canonical source | A1-R floating-FYE refinement · A2 + issuer current FYE fallback · B XBRL `fy` · C `dei:DocumentFiscalYearFocus` (new source) · D PostgreSQL column (new source) · E query-time period ranges · F defer | Deterministic and testable; nulls for 8-K, transition reports, mixed FYEs and the 52/53-week edge; C §4 literal label | issuer FYE used only by A2 | header parser already stores the FYE; function and tests written at M3 | computed at upsert; integer index; period dev cases | `fiscal_years` matches periodic reports only; planner uses `filing_date_range` for 8-K/EX-99; abstains rather than mislabel | none (L-10 for absent keys) | B-BUILD |
| D12 | Embedding port, canary, IIT text | **A** dual-mode Document-aware `VectorStore` (Cloud Documents; raw vectors in CI/local); canary-collection read-back; usage from inference tokens | B embed-only adapter (not documented for 1.20.x) · C local FastEmbed primary | Matches the documented API; CI stays offline; F §3, PF, fakes amended; canary needs a separately authorised collection; M1 exit wording changes | none | none (fakes) | port, canary, usage ledger, preflight | executor's query-embedding call disappears; capability flags change source | L-06 (determinism, read-back, usage, retention) | B-BUILD, B-M1 |

**Ratification without choice:** R1 … R12 in `OPEN_DECISIONS.md` (issuer lists, verbatim text and
hashes, field names, explicit `lexical_text`, 384/Cosine, no caller prefix, room for special and
prefix tokens, no new canonical source for `fiscal_year`, Qdrant rebuildable).

**Quick reply:** "accept all recommendations", or list overrides; supply the `{env}` mapping (D05),
the D06 sub-choices if different, whether Phrase Match filters are wanted (D07), the D10 sub-choices
and the M1 wording (D12). Suggested order: D08 → D01–D05, D09–D11 → D06, D07, D12.

## 5. Recommended canonical design (subject to the decisions)

| # | Area | Recommended canonical | Basis | Status |
|---|---|---|---|---|
| 1 | Point identity | `point_id = chunk_id` (UUIDv5) | C §2.2 L61; H §4.1 L98; A10 L13; E L1156 | OPEN D04 (Rec A) |
| 2 | Payload schema | H's `payload.v1` with corrections: `accession_number`; added `normalized_artifact_id`, `embed_text_sha256`; 26 fields | H §4.2; F; E | OPEN D03, D09, D10 |
| 3 | Multi-issuer support | `issuer_ids` + `ciks` lists, Match Any, ≥ 1 | F L771; H §4.3; `RET-I-06`, `IDX-U-07` | Ratify R1 |
| 4 | Citation evidence | verbatim `text` (no header) and `lexical_text` (= embedded text); never quote `lexical_text` | H §2.1 L61, §4.2; V5 | OPEN D09 (Rec A) |
| 5 | Hash semantics | `text_sha256` → V5; `embed_text_sha256` → embedded text (S's `text_hash`) | E L992–993; H L217 | Ratify R2, R3 |
| 6 | Dates | integer `YYYYMMDD` | H L113; C L245–246 | OPEN D02 (Rec A) |
| 7 | Status | `{active, withdrawn, superseded}`, `doc_status`, allow-list `== active`, registered in C §3 | H L119, L128; G L589 | OPEN D01 (Rec A) |
| 8 | Collection naming | `cii_{env}_{index_id}`; canary prefix; definitions of `chunker_short`, `index_version`, `embedding_alias` | C L66, L274; H §4.1, §4.5 | OPEN D05 (Rec A) |
| 9 | Payload indexes | 11, filter-driven | F L770–777; S §5 principle | OPEN D10 (Rec B) |
| 10 | Dense embedding | Cloud Inference, `intfloat/multilingual-e5-small`, `dense`, 384, Cosine; `Document.text` = `embed_text` / raw query; no caller prefix; cap 500 actual tokens (pinned tokenizer) | A4 L28; S §2, §6; CI-1 … CI-4; E1 | Direction settled; D06, D12 open |
| 11 | BM25 | `qdrant_fulltext_bm25` on `lexical_text`: word, lowercase, Snowball English, English stopwords, `scoring {type: bm25}`, no phrase matching; read-back and query-time `k = 1.2`, `b = 0.75` recorded | H L95; A10 L15; QD-1 … QD-4 | OPEN D07 (Rec B) |
| 12 | `fiscal_year` | rule D11-A1, derived, never stored in PostgreSQL | C §4 L252; G §5.3; AVR L167 | OPEN D11 (Rec A1) |
| 13 | Schema versioning | `payload_schema_version` on every point and in `index_manifest` | E L1137; F §7 | OPEN D03 |
| 14 | Rebuild and migration | no data moves today (S0); later changes by class (forced vs recommended) | A4 decision 5; G §9.4; H §4.4 | Analysis §9 |

## 6. What blocks M6

| Gate | Decisions |
|---|---|
| **B-M3** (soft) | D06 |
| **B-CREATE** | D01, D02, D03, D04, D05, D07, D08, D09, D10 |
| **B-BUILD** | D04, D06, D11, D12 |
| **B-FREEZE** | D07 (`lexical_config_hash`) |
| **B-M1** | D12 (N §7 L87 wording) |

* **Not blocked:** M2, M4, M5 (corpus frozen with no index; G L500 counts documents, not chunks).
* **After the owner decides:** the live items L-01 … L-11 need a separately authorised canary step
  (synthetic data, reserved prefix). M6 experiment indexes need both.
* **Capacity** is a separate M6 gate (D-15, H §4.6, O §4): the free tier (1 GiB RAM, 4 GB disk) must
  hold the text index, payload text and a rollback copy; unmeasured.

## 7. Evidence boundaries

**Documented, read this session (D)** — `EVIDENCE_LOG.md` E2: Cloud Inference takes
`Document{text, model}`, adds `"passage: "`/`"query: "` for E5 models without doubling, truncates
over-length input silently, does not store its input, runs free models in the US region and reports
inference tokens; no embed-only path in the v1.20.x API; the open-source server cannot run Document
inference. BM25: `scoring` accepts `true` or `{type: bm25}`; phrase matching is independent and
filter-only; Snowball stemmer and stopwords are configurable; `k`/`b` are query-time; statistics are
per shard and drift after deletes; changing text-index parameters rebuilds from stored payload.
Payload: integer/datetime/bool/keyword/uuid indexes; date-only datetime strings; Match Any on
keyword and integer; point IDs as UUIDs; aliases; no rename.

**Not established (L)** — `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §10: read-back shapes (L-01,
L-05); acceptance of stemmer/stopwords on 1.20.2 and their effect on SEC tokens (L-02); size of BM25
score drift (L-04); the model's context-window value, prefix counting, tokenizer identity,
determinism and retention (L-06); returned UUID form (L-07); cost of payload operations (L-08);
name and count limits (L-09); absent-key semantics (L-10); capacity (L-11).

**Three read-only actions you can run locally** (credentials stay on your machine):

| ID | Action | Resolves |
|---|---|---|
| O-1 | List collections | confirms no `cii_dev_v1` exists, so no data moves |
| O-2 | Read `cii_inference_smoke_20261123` **if it still exists** | BM25 read-back shape (L-01, AMB-17) |
| O-3 | Read server version, cluster limits and the console Inference tab | version; RAM/disk; context window of the model (L-06) |

Write tests (canary matrix T1 … T10) need a throwaway canary collection with synthetic data and
**separate authorisation**; they were not executed.

## 8. Where this package differs from the existing AMB-08 proposal

Agreed: point ID, `issuer_ids`/`ciks`, verbatim `text` + `text_sha256`, `accession_number`, spec
v2.0.0, new collection per incompatible change. Differences:

| Topic | Existing proposal | This package |
|---|---|---|
| Decisions | 3 | 12, each with binding requirements separated from options |
| Required indexes | H's list plus operational keys | 11 filter-driven |
| Hash naming | not discussed beyond V5 | S's hash survives as `embed_text_sha256` |
| `fiscal_year` | assumed available | no stored source; deterministic rule, no new canonical source |
| Chunk size | not analysed | tokenizer-measured budget; current cap unsafe for tables |
| Phrase matching | kept from S | recommended off (filter-only, no consumer) |
| Scope of `embed_text` decision | M6 | constrains **M3** chunkers |
| In-place migration | "could not be migrated" | only a point-ID change forces new points; only an unknown embedded string forces re-embedding |
| V4 claim | S cannot satisfy V4 | overstated |
| Canary under Cloud Inference | needs a procedure | canary-collection read-back; raw-vector mode for CI |
| IIT-embedding text | H §3 / A10 | 52 locations in 29 files |

## 9. Boundaries kept

No edit to `architecture-design/v0.9.3/`, spec v1.0.1 (or v1.0.0), ADR-0004 or ADR-0013; no change
to PR #4 or PR #5 branches (read-only); no change to evaluation datasets, errata or manifests; no
code; no collection created; no point upserted; no embedding generated; no Qdrant, IIT, SEC or
Supabase contact; no credential requested; no owner decision made. Only public documentation and
package registries were read (`EVIDENCE_LOG.md` E5). Verification command and start-state object
IDs: `TRACEABILITY_MATRIX.md` §10.

## 10. What happens after you decide

1. You tick the owner lines in `OPEN_DECISIONS.md` (or reply in one message).
2. A **separate** follow-up PR (not this one) adds spec v2.0.0, the ADR-0004 amendment note and the
   conventions/enum amendment text; then the implementation PR (`PayloadV1`, validator, fixtures,
   `CT-03` vectors, `fiscal_year` function, pinned tokenizer and cap check, dual-mode `VectorStore`)
   per `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §11.
3. A separately authorised live canary step closes L-01 … L-11.
4. The sealed package absorbs the amendments, including the IIT register, at its next revision.
5. AMB-08 is closed in PR #5's register only after your approval; this package does not close it.
