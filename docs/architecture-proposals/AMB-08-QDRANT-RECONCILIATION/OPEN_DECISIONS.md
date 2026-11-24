# AMB-08 — Open Decisions Register (revision 10)

**Status:** Proposal package; AMB-08 is not fully resolved or approved as a whole. Owner-selected
outcomes: D01-A through D05-A, the high-level D06 dense-unit direction plus the D06 investigation
directions (Option B first, minimum splitting, explicit over-limit handling), the D07 no-phrase direction,
D08-A (drafting authority only), D09-A, D10-B with keyword/E1/D1 sub-choices, D11-A1, and D12-R.
D06's detailed unit contract, D07's formal specification amendment, and D12's integration verification,
canary procedure and M1 wording remain open; the IIT BGE provider direction is owner-selected. D08-A authorizes drafting of the proposed v2.0.0 specification and
ADR-0004 amendment note only; the resulting text still requires separate owner approval.
"Recommended" is the architect's recommendation, not a decision.
**These D09–D11 selections approve design directions in this proposal package only. They do not
approve the proposed v2.0.0 text or authorize implementation or live Qdrant operations.**
`docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` remains the only owner-approved Qdrant
collection contract, and the PR #4/#5 validators continue to enforce it until a complete replacement
is separately approved. Nothing here edits `architecture-design/v0.9.3/`, spec v1.0.1,
ADR-0004 (Qdrant) or ADR-0013.
**Date:** 2026-11-24 (revision 9) · **Base:** PR #4 head
`47e765825ac221908fbcca6b86c3d37f1fa25f18` · **Implementation reviewed:** PR #5 head
`660f08f91a007cb23ac5d695b2fe1fdca17030e3` (read only) · **Part of:** `OWNER_DECISION_BRIEF.md`
(start there) · companions: `CANONICAL_PAYLOAD_PROPOSAL.md`, `COMPATIBILITY_AND_REBUILD_ANALYSIS.md`,
`TRACEABILITY_MATRIX.md`, `EVIDENCE_LOG.md`.

**Identifiers.** Decisions are `AMB08-D01 … AMB08-D12` (short form `D01 … D12` inside this
package). They are deliberately *not* numbered `D-nn`: the sealed register already uses
`D-01 … D-41` (`architecture-design/v0.9.3/registers/UNRESOLVED_DECISIONS_REGISTER.md`); mapping them
into that register is the owner's step.

**Source abbreviations** are defined in `TRACEABILITY_MATRIX.md` §1 (`S` = spec v1.0.1, `H`, `E`,
`F`, `G`, `C` = conventions, `A10` = sealed ADR-0010, `A4` = `docs/decisions/ADR-0004…`, `CHK` =
`specs/chunking_experiments.v1.0.yaml`, `PF` = `specs/integration_preflight.v1.1.yaml`). Vendor
statements `CI-n`, `QD-n`, `LG-n` and tokenizer measurements are in `EVIDENCE_LOG.md`.
**Evidence levels:** **R** repo-recorded · **D** vendor-documented (read this session at a pinned
commit; not observed on the owner's cluster) · **M** measured locally · **V** vendor claim cited by a
repo document, not re-read · **L** needs live Qdrant 1.20.2 verification · **X** contractual or
legal: depends on the owner's Qdrant Cloud agreement, DPA, sub-processor terms, IIT policy or
applicable law; settled neither by documentation nor by the cluster · **I** inference.

## Authority of the sources — what "binding" means in this register

| Class | Documents | Effect here |
|---|---|---|
| **A1 owner-accepted** | E (D-29; Q §2.3 ticked 2026-11-23); S v1.0.1 ("Owner-approved design", S L3); A4 ("Accepted for implementation on the feature branch; merge remains subject to PR review", A4 L3); D-15 (Qdrant Free); D-01 (package adopted as the controlling proposed baseline) | Binding |
| **A2 controlling baseline, individually unticked** | C, F, G, H, I, K, L, N, O, A10, A13 and `specs/` (Q §2.2–§2.3 unticked; ADRs "Proposed") | Binding unless amended; D-01 requires changes "recorded as ADR amendments" |
| **A3 proposal** | this package (including any future spec v2.0.0 draft); PR #5's existing AMB-08 proposal | No authority |

A **binding requirement** below is an A1 or A2 statement that no option contradicts. Where an A1 or
A2 statement conflicts with another (chiefly S against C, E and H), the conflict *is* the decision:
no precedence is assumed and each side is cited. Any option that departs from S takes effect only
through an owner-approved amendment of S. Standing restrictions for this work: the sealed package
and spec v1.0.1 are never edited; no collection is created and nothing is upserted.

## 0. Decision matrix

Gate tags (from milestone plan `O` §2, `CHK` freeze fields and K §1):

| Tag | Meaning |
|---|---|
| **B-M3** | Before M3 chunk sets (`ChunkText.embed_text`, F §4.6) are used for M6. Soft gate: chunk sets regenerate deterministically from stored normalized artifacts without SEC re-fetch (G L500 counts documents, never chunks), so a late change costs re-chunking plus any index built from the old chunks |
| **B-CREATE** | Before the first collection or `index_manifest` row (first M6 experiment index) |
| **B-BUILD** | Before the first embedding/upsert |
| **B-FREEZE** | Before the retrieval freeze (`CHK` `experiment.freeze.frozen_fields`) |
| **B-M1** | Wording of the M1 exit criterion (N §7 L87) |
| **B-USERS** | Before first user-facing use: provide the visitor advisory not to submit sensitive, personal or confidential information. D12-R remains the owner decision for Qdrant storage/Cloud Inference handling; it does not establish IIT's physical processing region. The owner separately accepts IIT's project-service retention/logging and data-handling practices, including retention of submitted text |

No decision blocks M2 (catalogue), M4 (availability/XBRL) or M5 (corpus frozen with no index;
`O` §2 M5 row "no embedding or indexing"). Milestones: M2 catalogue, M3 registry, ingestion and
chunkers, M6 indexing and retrieval experiments, M8 LangGraph orchestration. The concise owner view
(defaults, unresolved evidence, consequences) is `OWNER_DECISION_BRIEF.md` §8 and must agree with
this matrix.

| ID | Decision | Recommended default (open) | Alternatives | Consequences of the default | M2 | M3 | M6 | M8 | Live / external dependency | Gate |
|---|---|---|---|---|---|---|---|---|---|---|
| AMB08-D01 | **OWNER-SELECTED A (2026-11-24)**: `doc_status` ∈ `{active, withdrawn, superseded}`, retrieval allow-list `== active` | A selected; B `DerivedRowStatus` + delete on withdrawal · C S's `staged/indexable/superseded/quarantined` · D A + `quarantined` | Cheap status flips; unknown/missing values fail closed; quarantine reason remains in PostgreSQL; needs C §3 enum registration and S v2.0.0 amendment | none | none | status field, keyword index, filter, G §9.2 withdrawal path | relies on the filter | L-10 | B-CREATE |
| AMB08-D02 | **OWNER-SELECTED A (2026-11-24):** integer `YYYYMMDD` (`filing_date_int`, `report_period_end_int`) with integer range indexes | A selected; B datetime · C both · D keyword (not viable) | Preserve calendar-date semantics; format as human-readable date only at display boundary; replaces S's datetime index through separately approved v2.0.0 amendment; validator/fixtures change only after approval | none | none | filter translator, index type, validator lists | `filing_date_range` translated | L-05, L-10 | B-CREATE |
| AMB08-D03 | **OWNER-SELECTED A (2026-11-24):** `payload.v1`; canonical payload table supersedes H §4.2 | A selected; B `payload.v2` · C semver | Keep the first materialized schema aligned with E/F/H; v1.0.1's `1.0.1` is the collection-spec version, not the payload version; incorporate useful canonical deltas into `payload.v1` through the approved amendment | none | none | manifest row, `PayloadV1`, JSON Schema snapshot | none | none | B-CREATE |
| AMB08-D04 | **OWNER-SELECTED A (2026-11-24):** `point_id = chunk_id` | A selected; B S's `UUIDv5(NS_POINT, chunk_id)` + E column · C mixed | One canonical ID across PostgreSQL, Qdrant, `chunk_index_entry` and `RetrievedChunk`; no extra namespace or `chunk_id` payload index; S §4 mapping replaced only through separately approved amendment | none | none (`chunk_id` identical) | upsert mapper, required-index list, `CT-03` vectors | none | L-07 (minor) | B-CREATE, B-BUILD |
| AMB08-D05 | **OWNER-SELECTED A (2026-11-24):** production-only `cii_prod_{index_id}`; reserved canary/smoke prefix `cii_prod_canary_{purpose}_{generation}` | A selected; B single collection · C special dev canary | One production environment; tests/experiments use isolated per-index collections, never the serving collection; `CII_ENVIRONMENT=production` maps to `prod` in collection names; replaces `cii_dev_v1` by amendment | none | none | names, manifest rows, config default and preflight | none | L-09 | B-CREATE |
| AMB08-D06 | Dense-unit architecture and detailed unit contract | **OWNER-SELECTED HIGH-LEVEL DIRECTION (2026-11-24):** derive dense embedding units from canonical chunks; canonical chunks remain citation/evaluation unit; unit hits roll up before chunk-level fusion/dedup. **OWNER-DIRECTED INVESTIGATION (2026-11-24):** investigate Option B multivector/MaxSim first; minimum splitting; explicit reason-coded over-limit handling | Investigation priority only—not final layout approval. Option A remains fallback; Option C conflicts with D04-A. Exact serialization, planner/identity, accepted token budget, unit size, table/header/fragmentation policy, lexical-only eligibility, completeness/readiness, score aggregation and capacity remain open | Preserves canonical chunk identity and citations. No final physical layout, tokenizer revision, accepted budget, unit size, table fragmentation, completeness policy or production schema is approved | none | deterministic minimum-split planner; B multivector API/MaxSim conformance; table and over-limit distributions | unit-to-chunk roll-up, completeness and capacity evidence | none | BGE-compatible serialization and M3 corpus measurement; offline B-first evidence | B-M3, B-BUILD |
| AMB08-D07 | BM25 text-index configuration | **OWNER-SELECTED DIRECTION (2026-11-24):** word, lowercase, Snowball English, English stopwords, BM25, **no phrase matching** | Formal replacement-spec text, exact serialized read-back and live compatibility evidence remain pending | No phrase-match filter is intended for the agent. This departs from v1.0.1; until a separately approved replacement is effective, v1.0.1 and PR #4/#5 validators continue to require phrase matching | none | none | replacement index request, validator and `TextQuery` contract after approval | no phrase filters for the agent | L-01, L-02, L-04, L-11 | B-CREATE, B-FREEZE |
| AMB08-D08 | Authority and amendment vehicle | **OWNER-SELECTED A (2026-11-24):** draft spec v2.0.0 + ADR-0004 amendment note; sealed package untouched | B align the architecture to S · C keep both | Drafting is authorised; v2.0.0 binds only after separate approval of its complete text. Until then S v1.0.1 governs every collection | none | none | root of every B-CREATE item | none | O-1 confirmation | B-CREATE |
| AMB08-D09 | Citation-text placement | **OWNER-SELECTED A (2026-11-24):** store verbatim `text` and `lexical_text` | B hydrate from object storage · C `header_len` | One round trip; about 2× payload text; adds a field S lacks (S amendment) | none | none | payload writer/reader, sizing, citation validator | critic reads `text` | L-11 | B-CREATE |
| AMB08-D10 | Index set and echoes | **OWNER-SELECTED B (2026-11-24):** 11 filter-driven indexes; `issuer_ids` keyword; `normalized_artifact_id` required; E1; D1 | A H-literal · C S-literal · sub-choices `uuid`, E2, D2 | Every index has a consumer; replaces S §5's list (S amendment) | none | none | index creation, validator, sizing | planner filters rely on them | L-05, L-08, L-11 | B-CREATE |
| AMB08-D11 | `fiscal_year` rule | **OWNER-SELECTED A1 (2026-11-24):** derive from the verified header's FYE, `report_date` and form; periodic reports only; null when ambiguous | A1-R · A2 · B XBRL `fy` · C, D (new stored source) · E · F | No new canonical source; no issuer-level assumption beyond the header value (see D11); recomputed if the header changes | none (A2 only) | header FYE input; function and tests | computed at upsert | planner uses `filing_date_range` for 8-K/EX-99 | M3 check of header FYE semantics; L-10 | B-BUILD |
| AMB08-D12 | Embedding provider/store boundary, canary, residency and M1 wording | **OWNER-SELECTED PROVIDER DIRECTION:** IIT BGE-small-en-v1.5 produces document/query vectors; application validates vectors and passes raw numeric vectors to Qdrant `VectorStore`. Keep IIT chat and embedding clients separate. CI uses deterministic fake embeddings; live canary/read-back procedure and M1 wording remain open | Previous dual-mode Document-aware Cloud Inference path is superseded for the new dense generation. D12-R continues to cover Qdrant Seoul storage/old US Cloud Inference acceptance only; owner separately accepts IIT retention/logging/data handling, but IIT processing region is not established | New dense generation/full re-embedding required; no E5/BGE mixing. Separate provider health, usage, retries and secret handling. No live call or canary is authorized | none | fake embedding contract and offline adapter tests | raw-vector write/query adapter; canary only after separate authorization | none | L-06 rewritten as IIT BGE integration verification; M1 wording | B-BUILD, B-M1 |

**Changes in revision 10 (documentation only):** Recorded the owner's D06 investigation directions exactly at their authorized scope: Option B multivector/MaxSim first; minimum splitting; explicit reason-coded over-limit handling. These are not final D06 approval. Option A remains fallback; D04-A continues to block Option C absent a separate owner decision. Detailed serialization, accepted budget, unit size, table policy, completeness/readiness and score aggregation remain open. Updated D12 to separate the IIT BGE `EmbeddingProvider` from the raw-vector Qdrant `VectorStore`, distinguish IIT data-handling acceptance from D12-R Qdrant residency, and preserve the no-live-operation boundary. Historical E5/XLM-R evidence and the former 500-token proposal remain historical only.

**Changes in revision 8 (documentation only):** D09 Option A, D10 Option B with `issuer_ids` keyword,
E1 provenance-echo omission and D1 locator-only display fields, and D11 Option A1 were owner-selected
on 2026-11-24. The decision blocks and matrix now record these selections. L-11 (D09 sizing),
L-05/L-08/L-11 (D10 read-back, index-build and capacity evidence), and the M3 header-FYE check plus
L-10 (D11 absent-key behaviour) remain open evidence gates. D08's proposed v2.0.0 text still requires
separate approval. Documentation only: no validator, implementation, collection, embedding or live
operation changed.

**Changes in revision 7 (documentation only):** AMB08-D05 Option A was owner-selected on 2026-11-24. The only environment is `prod`; `CII_ENVIRONMENT=production` maps to the collection-name segment `prod`. All tests and experiments run in that production environment but use isolated collections/indexes, not the serving collection. The existing L-09 evidence gate remains; no live collection was created and no validator or implementation changed.

**Changes in revision 6 (documentation only):** AMB08-D02 Option A was owner-selected on 2026-11-24 and recorded in the matrix and decision block. L-05/L-10 remain live evidence gates; no validator or implementation change was made.

**Changes in revision 6 (documentation only):** AMB08-D02 Option A was owner-selected on 2026-11-24. The integer is retained in storage/indexes and formatted only at the presentation boundary; L-05/L-10 remain live evidence gates.

**Changes in revision 5 (documentation only):** D01 Option A and the additional visitor-data retention direction were recorded as owner decisions on 2026-11-24. L-10 remains an evidence gate; no retention duration or M8 persistence decision is set here.

**Changes in revision 4 (documentation only):** the owner's data-handling scope decision is
recorded as D12-R (§AMB08-D12); B-USERS's residency precondition is met; the X items of
`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §13 are no longer owner actions or gates; R13 is satisfied.
D01–D11, D12's port, canary and M1-wording choices, the proposed payload, indexes, naming,
embedding, chunking and retrieval are unchanged. **Changes in revision 3:** reviewed against PR #5 at `660f08f` (`COMPATIBILITY_AND_REBUILD_ANALYSIS.md`
§12); every departure from S is marked as needing an S amendment; D07 and D08 state that nothing
proposed is approved; D11's header-value assumption corrected (inference, not documented) and a
recompute-on-change rule added; D12 gains a residency mode and the B-USERS gate
(`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §13); evidence level X added. **Revision 2:** binding
requirements separated from choices; D06 split; D07 changed from A to B; D11 rule; D12 raw-vector
path.

**Suggested order:** D08's separately approved amendment text first (it fixes which document
governs), then D06's detailed unit contract, D07's formal BM25 amendment, and D12's port, canary
and M1 wording. D09–D11 now have owner-selected directions; their evidence gates remain open.

Each block ends with an owner line. A decision is recorded only when the owner ticks it, or when
the owner's own decision is written into the block as an owner decision record (D01 and D12-R).

---

## AMB08-D01 — Payload status enumeration

**Question.** Which values may the payload status field take, what is the field called, and which
value(s) does retrieval admit?

**Binding requirements (not choices).**

* The retrieval filter is an **allow-list** (`must … == <eligible value>`), never a deny-list, so an
  unknown or missing value fails closed — stated by both sides: H §4.3 L128 (A2) and S §3.3 L107 (A1).
* SEC-deleted filings are excluded from retrieval while their artifacts are retained (G §9.2 L589, A2).
* Points are upserted only after validation (pipeline order fetch → parse → validate → index,
  C §3.3 L118, A2).
* The value strings of an enumeration are normative only when listed in C §3 (C L77, L5; A2); neither
  candidate set is listed today.

**Conflict to decide.** S §3.3 L99–107 (A1): `document_status` ∈ {`staged`, `indexable`,
`superseded`, `quarantined`}, filter `= indexable`. H §4.2 L119 and §4.3 L128 (A2): `doc_status` ∈
{`active`, `withdrawn`, `superseded`}, filter `= active`. C §3.6b L199 (A2): `DerivedRowStatus` =
{`active`, `superseded`} for `document_chunk.status`.

**Options requiring approval.**

| Option | Values · field · filter | Consequences |
|---|---|---|
| **A** (H) | `active`, `withdrawn`, `superseded` · `doc_status` · `== active` | + Matches H and G §9.2 (`doc_status = withdrawn`); superset of `DerivedRowStatus`, so `document_chunk.status` maps directly. + Withdrawal or a post-index integrity failure is a cheap payload update (`set_payload`, QD-13 family), no re-embedding. − Needs a C §3 enum registration. − No separate `quarantined` value; the reason stays in PostgreSQL |
| **B** | `active`, `superseded` (existing `DerivedRowStatus`) · `status` | + No new enum. − Withdrawal and quarantine become **deletion**, so reinstatement re-embeds and contradicts G §9.2's payload flag |
| **C** (S) | `staged`, `indexable`, `superseded`, `quarantined` · `document_status` · `== indexable` | + Richer lifecycle. − `staged` has no producer (points are written only after validation). − Neither G nor H uses these values; needs a new enum and rewrites of H and G |
| **D** | `active`, `superseded`, `withdrawn`, `quarantined` · `doc_status` · `== active` | + Quarantine distinguishable in the index. − A fourth state to keep consistent with `filing.quarantined_at`; no consumer needs it today |

**Recommendation: A.** It is the only option already written into two baseline documents (H, G),
costs one enum registration and keeps status flips cheap. Choose D only if quarantine must be
visible in the index.

**If delayed.** The `StrEnum`, `PayloadV1`, the always-on status filter and its index cannot be
written; retrieval safety (never return ineligible evidence) cannot be tested.

**Impact.** M2: none. M3: none (`document_chunk.status` is unchanged). M6: status field, keyword
index, filter translator, G §9.2 withdrawal path. M8: none beyond relying on the filter (the agent
never sees ineligible evidence).

**Live dependency.** L-10: documentation implies that a point without the key is not matched by an
equality condition (QD-10, QD-11, D); confirm live before relying on fail-closed behaviour.

**Gate:** B-CREATE. **Related:** AMB-08, C §3, D08.

**Owner decision recorded — Option A (2026-11-24).** The owner selected `doc_status` with the
allow-listed retrieval predicate `doc_status == active` and the values `active`, `withdrawn`, and
`superseded`. Missing or unknown values remain ineligible (fail closed); SEC-deleted filings remain
excluded from retrieval while their artifacts are retained; points are written only after validation.
Withdrawal is represented by a payload status update, without re-embedding; quarantine reasons remain
authoritative in PostgreSQL rather than introducing a separate Qdrant status.

**Additional owner direction — visitor-data retention (2026-11-24).** Because the MVP has no login,
registration, user accounts, or account-based workflows, it does not need long-term retention of
visitor-specific session, conversation, or query data for account continuity or cross-device recovery.
Keep such visitor data only for the minimum operational period justified by a concrete product or
technical need; do not introduce long-term user-history storage. This direction does not set exact
retention durations, does not change retention of public SEC filings or project-authored artifacts,
and does not itself resolve the separate M8 retention/persistence decisions (including D-24/D-28).
It also does not change the D12-R acceptance of normal provider-side retention/telemetry for public
and project information.

**Implementation boundary.** This is a documentation decision only. The C §3 enum registration and
payload/spec changes belong in the separately reviewed v2.0.0 amendment. Spec v1.0.1 remains the
governing contract until that complete amendment is separately approved. L-10 (missing-key equality
filter behaviour) remains a live evidence check; this decision does not claim that behaviour has
been observed on the owner's cluster.

---

## AMB08-D02 — Date representation (filing date, report-period end)

**Question.** How are SEC `filingDate` and `reportDate` stored and range-filtered in Qdrant?

**Binding requirements (not choices).**

* Both values are calendar **dates**: `filingDate` is an EDGAR business date in Eastern Time (A-18),
  `reportDate` empty → NULL (C §4 L245–246, A2; E `filing` L691–692, A1).
* `RetrievalFilters.filing_date_from/to` and `report_period_from/to` are `date` (F §4.7 L773–774, A2);
  both bounds are inclusive (C §4 trailing-period convention).
* A null `report_period_end` is an absent key and must not match a range filter (SQL `NULL`
  semantics).
* Indexes are created before bulk ingestion (S §5 L122, A1).

**Conflict to decide.** H §4.2 L113 (A2): `filing_date_int`, `report_period_end_int`, integer
`YYYYMMDD`, range index. S §3 L52–53 and §5 L132 (A1): `filing_date` RFC 3339 UTC datetime at
midnight, datetime index; PR #4/#5 validators and fixtures already require a `filing_date` datetime
index (R).

**Documented facts (D).** Integer indexes support lookup and range, both on by default (QD-8).
Datetime payloads accept date-only `YYYY-MM-DD` with midnight UTC assumed (QD-9). Range is not
available on keyword fields (QD-10).

**Options requiring approval.**

| Option | Fields · index | Consequences |
|---|---|---|
| **A** (H) | `filing_date_int`, `report_period_end_int` · integer range | + Stores a date as a date: no time zone, no UTC-midnight pseudo-instant, no ET/UTC off-by-one. + One deterministic expression from the stored `date`. − Encoding is non-obvious to a reader. − PR #4/#5 validator list and fixtures change (small; already needed for D04/D10) |
| **B** (S) | `filing_date`, `report_period_end` · datetime | + Native type; readable; date-only strings are documented (QD-9). − Still an instant at UTC midnight: any later time-zone "fix" breaks inclusive bounds silently |
| **C** | Both A and B | − Two indexes and an invariant on a 1 GiB cluster. Not recommended |
| **D** | ISO `YYYY-MM-DD` keyword | − **Not viable**: range does not apply to keyword fields (QD-10) |

**Recommendation: A.** The value is a calendar date everywhere else in the architecture.

**If delayed.** The date index type cannot be created before ingestion; the filter translator and
`PayloadV1` cannot be written; period dev cases (`RET-WRONG-PERIOD`, L §6) cannot run.

**Impact.** M2/M3: none. M6: filter translator, index type, validator and fixtures of PR #4/#5.
M8: the planner's `filing_date_range` scope (I §3) is translated into this encoding; no planner
change.

**Live dependency.** L-05 (read-back shape of the integer or datetime index), L-10 (absent key).

**Gate:** B-CREATE. **Related:** AMB-08, A-18, D06 (header dates are ISO text and unaffected).

**Owner decision recorded — Option A (2026-11-24).** The owner selected integer
`YYYYMMDD` encoding for both SEC filing date and report-period end: `filing_date_int` and
`report_period_end_int`, each with an integer range index. This keeps calendar dates as dates and
avoids encoding a date as a UTC-midnight instant. The application/UI converts the integer into a
human-readable date only when presenting it (for example, `20260331` → `31 Mar 2026`); the
stored/indexed value remains the integer. A null report-period end remains an absent key and must
not match a range filter. This decision concerns SEC `filingDate` and `reportDate`; it does not
define an ingestion `updated_at` timestamp or any separate “last updated” metadata field.

**Implementation boundary.** Documentation decision only. PR #4/#5 validator and fixtures will
require corresponding changes as part of the separately reviewed v2.0.0 amendment. Spec v1.0.1
remains governing until that complete amendment is separately approved. L-05 (index read-back
shape) and L-10 (absent-key range behaviour) remain evidence gates; neither is waived or claimed
verified by this decision.

---

## AMB08-D03 — Payload schema version identifier

**Question.** What string is written into every point and into `index_manifest.payload_schema_version`,
and what does it mean when the canonical payload differs from the H §4.2 table?

**Binding requirements (not choices).**

* `index_manifest.payload_schema_version text NOT NULL` (E L1137, A1): no manifest row, hence no
  collection, without a value.
* F §7 L958–962 (A2): additive optional fields → minor version; anything else → major version and
  an ADR amendment; persisted documents carry a `schema_version` such as `payload.v1`; a JSON Schema
  snapshot is committed.
* Readers reject an index whose version they do not support (`INDEX_NOT_READY`).

**Note (I).** The spec-document version is a separate axis (file-name pattern of C §6 L276;
precedent v1.0.0 → v1.0.1). Applying F §7's rule by analogy, a non-additive change of the collection
contract is a new major spec version (`v2.0.0`) under every option.

**Conflict to decide.** H §4.2 L104 (A2) and E's column comment L1137 (A1): `payload.v1`. S §3 L63
(A1): `1.0.1`. No point exists under either string and `PayloadV1` is not implemented (PR #5 AMB-08
row, R).

**Options requiring approval.**

| Option | Identifier | Consequences |
|---|---|---|
| **A** | `payload.v1` | + First schema actually materialised; keeps E's comment, F's `PayloadV1` and every sealed reference valid. − H §4.2's table then differs from `payload.v1` as built; **mitigation required:** the amendment states that the canonical table supersedes H §4.2 and lists every delta (`CANONICAL_PAYLOAD_PROPOSAL.md` §5) |
| **B** | `payload.v2` | + No ambiguity with H's table. − Implies a v1 existed; E's comment, F §7 and the `PayloadV1` name need amending |
| **C** | Semver (`1.0.1`, `2.0.0`) | − Different format from E/F/H; mixes the document version with the payload version |

**Recommendation: A**, with the supersession statement.

**Repository version audit (2026-11-24), requested by the owner.**

* `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` exists and is the owner-approved collection specification. The earlier `v1.0.0` specification also exists but is explicitly superseded by v1.0.1 and is retained for audit history.
* No `docs/infrastructure/qdrant-dev-collection-spec.v2.0.0.md` exists on the inspected PR #4 or PR #7 branches. D08-A authorises drafting that replacement, not treating it as existing or approved.
* `payload.v2` is only the unselected D03 alternative in this proposal; no implemented payload schema, model or points use it.
* `2.0.0` in PR #5's `schemas/contracts.json` and `cii/contracts/__init__.py` is the application contract-package version. It is a separate version axis and must not be confused with the Qdrant payload or collection-spec version.
* The existing v1.0.1 collection spec uses `payload_schema_version = 1.0.1`, but that value conflates the collection-spec label with the payload-schema identifier. The sealed architecture/data-model references use `payload.v1`, and F §7 describes persisted schema labels in that form. No payload model or materialized point currently forces a compatibility migration.

**Owner-selected outcome — Option A (2026-11-24).** The owner selected `payload.v1` as the identifier written to each point and `index_manifest.payload_schema_version`. The separately reviewed collection-spec amendment must state that the canonical payload table in `CANONICAL_PAYLOAD_PROPOSAL.md` supersedes H §4.2 and enumerate its deltas. Useful additive and non-additive improvements in the canonical table are to be incorporated into this first `payload.v1` contract; do not introduce `payload.v2` merely to distinguish it from the older table. The schema version remains independent of the collection-spec document version (`v2.0.0` under D08-A) and the application contract-package version (`2.0.0`).

**Implementation boundary.** This is a documentation decision only. The v1.0.1 specification remains governing until the complete v2.0.0 amendment is separately approved. No payload model, JSON Schema snapshot, manifest writer, validator or collection is changed by this decision.

**If delayed.** No manifest row and no collection; the contract model cannot be named.

**Impact.** M2/M3: none. M6: manifest writer, `PayloadV1`, JSON Schema snapshot. M8: none (the
reader check happens inside retrieval).

**Live dependency.** None.

**Gate:** B-CREATE. **Related:** D08, F §7.

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## AMB08-D04 — Point-ID rule

**Question.** What is the Qdrant point ID of a chunk?

**Binding requirements (not choices).**

* The ID is deterministic, retry-stable and rebuild-stable: a rebuild into a new collection yields
  "the same point IDs" (`LIN-03`, N L55, A2) and `CT-03` pins UUIDv5 vectors (N L32, A2).
* `chunk_id = uuid5(NS_CII, "chunk:" + normalized_artifact_id + ":" + chunker_id + ":" + char_start +
  ":" + char_end)` (C §2.2 L60, A2); it is the same under every option.
* Qdrant accepts UUID strings as point IDs in every request (QD-12, D).

**Conflict to decide.** `point_id = chunk_id`: C §2.2 L61 (A2), H §4.1 L98 (A2), A10 decision 3
L13 (A2) and E `chunk_index_entry.point_id … -- = chunk_id` L1156 (A1, a comment, not a `CHECK`).
`UUIDv5(fixed CII namespace, chunk_id)` with the namespace "recorded in the index manifest before
the first write": S §4 L109–118 (A1); E's `index_manifest` has no column for it (N-01).

**Options requiring approval.**

| Option | Rule | Consequences |
|---|---|---|
| **A** (C/H/A10/E) | `point_id = chunk_id` | + No new constant; one ID in PostgreSQL, Qdrant, `chunk_index_entry` and `RetrievedChunk`. + Lookup by ID is native, so a `chunk_id` payload index is unnecessary. + `CT-03` vectors suffice for `LIN-03`. − A future change of the `chunk_id` formula changes point IDs (equally true of B) |
| **B** (S) | `UUIDv5(NS_POINT, chunk_id)` | + Decouples store ID from domain ID. − New namespace constant and a manifest column (E amendment, N-01). − `chunk_id` index needed for lookup. − Contradicts four baseline documents; no consumer needs the decoupling |
| **C** | A for serving, B for experiments | − Two rules for one contract. Not recommended |

A worked comparison with synthetic inputs is in `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §2.

**Recommendation: A.** It is the rule of C, E, H and A10; S's rule is the outlier.

**Owner-selected outcome — Option A (2026-11-24).** The owner selected `point_id = chunk_id`.
The canonical UUIDv5 `chunk_id` remains unchanged and is used directly as the Qdrant point ID,
giving PostgreSQL, Qdrant, `chunk_index_entry` and `RetrievedChunk` one shared identity. No
additional `NS_POINT` namespace, manifest column or `chunk_id` payload index is introduced.
This decision follows C §2.2, H §4.1, A10 decision 3 and E's data-model intent; the conflicting
S §4 mapping is to be reconciled only in the separately reviewed collection-spec amendment.

**Implementation boundary.** Documentation-only. The v1.0.1 specification remains governing until
the complete v2.0.0 amendment is separately approved. No upsert mapper, index, schema or test vector
was changed. L-07 remains a minor live evidence check for the canonical UUID representation returned
by Qdrant.

**If delayed.** The required-index set (whether `chunk_id` is indexed), the upsert mapper, `CT-03`
vectors and `chunk_index_entry.point_id` semantics stay open.

**Impact.** M2/M3: none (`chunk_id` is produced at M3 identically under A and B). M6: upsert mapper,
required-index list, `CT-03` vectors. M8: none (`RetrievedChunk` carries both IDs).

**Live dependency.** L-07 (minor): the canonical form in which UUIDs are returned.

**Gate:** B-CREATE (index set) and B-BUILD (IDs). **Related:** D08, D10, AMB-08.

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## AMB08-D05 — Collection naming

**Question.** How is a Qdrant collection named, and what do the segments mean?

**Binding requirements (not choices).**

* One chunker per collection and per-index rollback; a single collection for all chunkers is
  rejected (A10 decision 3 L13 and alternatives L33, A2).
* `index_manifest.qdrant_collection text NOT NULL UNIQUE` (E L1127, A1).
* The environment is **not** part of `index_id` (C §2.2 L66, A2).
* M6 builds at least three experiment indexes plus a serving index (H §2.2, A2).

**Repository conflict and owner mapping.** The architecture's `cii_{env}_{index_id}` rule (C §6
L274, C §2.2 L66, H §4.1 L93 and §4.5 L134–136, `CHK`, E L1127) is selected. The owner has
confirmed that CII has **one environment only: production**; all development, validation, tests and
experiments are run in that production environment. The collection-name environment segment is
therefore fixed to `prod`. The existing application setting `CII_ENVIRONMENT=production` maps to
the shorter collection segment `prod`; no `dev`, `ci`, `local`, `test` or `staging` Qdrant
environment is part of this deployment model. Environment remains excluded from `index_id`.
The old `cii_dev_v1` spec/config default conflicts with this selected rule and requires the
separately approved S amendment and subsequent implementation change.

**Documented facts (D).** Collection aliases switch atomically; no rename operation is documented
(QD-14). Name constraints and collection-count limits of the free tier are not documented in the
pages read (L-09).

**Client-side rule (R).** PR #5 at `660f08f` refuses, before any request, a collection name that does
not match `cii_[a-z0-9]+(?:_[a-z0-9]+)*` with at most 64 characters
(`cii/config.py` `validate_collection_name`). The selected canonical form
(`cii_prod_c2_expv1_e1`) and reserved form
(`cii_prod_canary_{purpose}_{generation}`) satisfy that pattern when their suffixes are lower-case
and the complete name remains within 64 characters. The smoke collection must also use the reserved
production prefix; the old `cii_inference_smoke_20261123` name is not the selected naming convention.

**Owner-selected Option A (2026-11-24).** Use `cii_prod_{index_id}` for every
manifest-tracked index, including the serving index and each experiment index. Reserve
`cii_prod_canary_{purpose}_{generation}` for canary/smoke collections outside
`index_manifest`. Retain the definitions: `chunker_short` is the first segment of
`chunker_id` (`c1`, `c2`, `c3`); `index_version` is the rebuild generation, incremented for
a change requiring a new collection other than a chunker or embedding change
(`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §9); `embedding_alias` is a configuration entry naming
the model ID, dimension, distance, input contract (D06) and canary hash (`e1` = 
provider/model identity, dimension, distance, input contract and canary hash. No provider/model is
selected by this naming decision; the historical E5/Cloud Inference example is not a selected alias).
The collection name
is a routing key; exact provenance remains in `index_manifest`.

**Production testing and isolation.** Tests and M6 experiments run against the production
environment/cluster, but each manifest-tracked experiment index has its own collection and
manifest identity. Tests must not write into, mix with, or change the serving collection. Canary
and smoke collections use the reserved prefix and remain outside `index_manifest`. This naming
decision does not itself authorize live collection creation, embedding, upsert, destructive testing,
or production data mutation. Before any such operation, the separate authorization gate remains in
force. Use synthetic or otherwise explicitly approved test inputs, and confirm L-09 collection
limits, capacity, cost and cleanup/retirement controls before creating test collections.

**If delayed.** `index_manifest.qdrant_collection` cannot be written; experiment indexes cannot be
named; the config default stays inconsistent with the selected production-only rule.

**Impact.** M2/M3: none. M6: production-prefixed names, manifest rows, config default and preflight
messages. M8: none (the retriever resolves the collection from the manifest).

**Live dependency.** L-09 (name constraints; collection count and capacity/cost limits).

**Gate:** B-CREATE. **Related:** AMB-09, AMB-10, D08.

**Implementation boundary.** Documentation only. Spec v1.0.1 remains the governing contract until
the complete v2.0.0 amendment is separately approved. No config, validator, manifest writer,
collection or test implementation was changed.

---

## AMB08-D06 — Dense embedding units derived from canonical chunks

**Owner-selected high-level direction (2026-11-24).** Dense embedding units are derived from canonical
chunks. Canonical chunks remain the authoritative citation and evaluation unit. Dense-unit hits
must be rolled up to their canonical chunk before chunk-level fusion and deduplication.

**Owner-directed investigation scope (2026-11-24; not final D06 approval).** The owner directed:

1. **Physical-layout investigation: Option B** — investigate one Qdrant multivector per canonical point using client-generated IIT BGE vectors and MaxSim first. Option A named slots remains a fallback comparator. Option C remains in conflict with D04-A and is not pursued unless D04 is separately reopened.
2. **Dense-unit splitting: minimum** — retain one unit when the complete final serialized input fits the eventual accepted budget; split only when necessary. The accepted budget, tokenizer revision, serialization and exact split boundaries remain open.
3. **Over-limit handling: explicit** — preserve the canonical chunk and record a reason-coded dense exclusion/overflow state. Never silently truncate, drop content or mark a partial unit set dense-complete. Whether lexical retrieval remains eligible and what generation-level completeness policy applies remain open.

These are directions for investigation and evidence planning only. They do not select a final physical layout, accepted input budget, unit size, table fragmentation policy, score aggregation, readiness/completeness rule, or production schema. They do not authorize implementation or live operations.

This replaces the earlier proposal's assumption that one dense embedding input is necessarily
identical to one canonical chunk. It does not select an embedding provider, Qdrant physical layout,
tokenizer, serialization, token cap, or unit-size target. Earlier D06a/D06b/D06c options and E5-small
measurements remain historical technical evidence only, not binding selections.

**Detailed contract still open.** Before implementation, define and test:
1. Deterministic dense-unit planning from each canonical chunk, including stable unit identity and
   deterministic rebuild behaviour.
2. Exact serialized input and hash semantics, including contextual/header treatment.
3. Tokenizer provenance, provider fit, input-window limits, overflow detection and handling. No
   silent truncation may be assumed acceptable.
4. Table/header treatment, including repeated table headers and row-group boundaries.
5. Unit-to-chunk mapping and roll-up semantics before chunk-level fusion/deduplication.
6. Completeness/readiness: every expected unit must be present and valid; partial sets fail closed.
7. Capacity, point/vector/payload cost, and deterministic rebuild tests under candidate layouts.

**Physical-layout dependency.** D04-A remains selected (`point_id = chunk_id`). D06 does not determine
whether multiple units can be carried by one point or require another Qdrant representation. Preserve
D04-A while evaluating layout families against capability, retrieval-equivalence, completeness,
capacity and determinism. If evidence shows separate points per unit are required and conflict with
D04-A, return that concrete conflict to the owner; do not silently change D04-A.

**Provider authority dependency.** The provider remains unresolved between sealed IIT-embedding
references and PR #4 ADR-0004's Qdrant Cloud Inference direction. No provider-specific input contract
is normative until that authority conflict is resolved. E5/XLM-R measurements are conditional evidence
for that model only.

**Gate.** B-M3 remains a planning gate; no dense-unit implementation, collection creation, embedding
or upsert is authorized by this direction. Live-operation approvals remain separate.

## AMB08-D07 — BM25 text-index configuration

**Question.** Which text-index parameters are required on `lexical_text`, how is BM25 scoring
recorded, and what happens if the live server rejects a combination?

**Binding requirements (not choices).**

* Mode `qdrant_fulltext_bm25` on `lexical_text` (A4 decision 3, A1; D-17 preferred mode; A10 decision
  4, A2).
* "English stemmer + stopwords configured identically for all indexes" (A10 L15; H §4.1 L95; A2).
* The configuration is recorded in `index_manifest.lexical_config` (E L1136, A1) and
  `lexical_config_hash` is a frozen field of the retrieval freeze (`CHK`, A2).
* Single shard (H §4.1 L97, A2).

**Conflict to decide.** S §2 L29–32 (A1) requires `word`, lowercase, **phrase matching** and
`scoring: { type: bm25 }`, and has no stemmer or stopwords; H/A10 (A2) require stemmer and stopwords
and do not mention phrase matching.

**Documented facts (D, E2.3).** `scoring` may be sent as `true` or `{type: "bm25"}` (QD-1);
**phrase matching and BM25 scoring are independent, and phrase matching only serves the Phrase Match
filter** (QD-2); stemmer `{type: "snowball", language: "english"}` and stopwords `"english"` are
documented on BM25 indexes (QD-3); `k` and `b` are **query-time** parameters, defaults 1.2 and 0.75,
named `k` (QD-4); BM25 statistics are per shard and drift after deletes until optimisation (QD-5);
re-creating the index with other parameters rebuilds it from stored payload, without re-upload
(QD-7). No CII filter or query uses Phrase Match (`RetrievalFilters`, F L770–777; I L155) (R).

**Owner-selected direction (2026-11-24): Option B — no phrase matching.** The selected target
configuration is word tokenization, lowercase, Snowball English stemming, English stopwords and BM25,
with phrase matching disabled. This is an amendment direction only. The current owner-approved
specification v1.0.1 still requires phrase matching; therefore no phrase-disabled collection may be
created or indexed under v1.0.1, and the PR #4/#5 validator must continue enforcing the current
specification until a separately approved replacement is effective. The option comparison below is
retained as historical rationale; it is not an open owner ballot.

| Option | Configuration | Consequences |
|---|---|---|
| **A** | word, lowercase, Snowball English, English stopwords, BM25, **phrase matching** | + Satisfies H/A10 and every S §2 parameter. − Phrase matching adds an index structure with no consumer on a 1 GiB cluster (L-11); its interaction with stemming/stopwords is undocumented (L-02) |
| **B** | A **without** phrase matching | + Every parameter has a consumer; smaller index; consistent with S §5 L138's own principle. − **Departs from owner-approved S §2 L31.** Adding phrase matching later re-creates the index from stored payload (QD-7) and changes `lexical_config_hash`; after the freeze that is a new freeze (L §3.4) |
| **C** | S-literal: word, lowercase, phrase, BM25; no stemmer/stopwords | − Breaches A10 L15 and H §4.1 |
| **D** | word, lowercase, BM25 only | − Drops both H requirements and S's phrase matching |

**Recording.** Send the explicit form `scoring: {type: "bm25"}`; record the **verbatim read-back**
in `lexical_config`, plus the query-time `k = 1.2`, `b = 0.75` that the retriever uses (QD-4); the
read-back shape is L-01. Lexical query = `TextQuery` over `lexical_text` (QD-6).

**Fallbacks if live verification fails.** Stemmer or stopwords rejected on the BM25 index → owner
decision: re-open A10 decision 4 / D-17 (`qdrant_sparse_idf`, H §4.1) or accept no stemming. Never a
silent substitution.

**Recommendation: B** (changed from revision 1's A on the documented evidence above). Choose **A**
if the owner foresees Phrase Match filters (for example exact-phrase evidence searches); decide
before the retrieval freeze either way.

**Amendment required (B only).** Option B **departs from the owner-approved spec v1.0.1** (S §2
L31 "Phrase matching | `true`"; S §9 L194 makes it a preflight check). It can take effect only
through an **explicit, owner-approved amendment of S** (the spec v2.0.0 of D08-A, or a narrower
amendment if D08 is decided otherwise). Until such an amendment is approved, phrase matching remains
a requirement of the only approved contract, and the PR #4/#5 validators correctly fail any
collection without it (`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §12.3). Choosing A needs no S
amendment for this parameter; stemmer and stopwords (binding through A10/H) are additions to S under
either option.

**If delayed.** The text-index request cannot be written or validated; `lexical_config_hash` cannot
be frozen.

**Impact.** M2/M3: none (M3 only produces `lexical_text`). M6: index request, validator
(stemmer/stopwords/scoring), lexical query, freeze. M8: the planner's `query_text` (≤ 300 chars,
I L155) is the BM25 query; under B no phrase filter exists for the agent to use.

**Live dependency.** L-01 (read-back shape), L-02 (stemming and stopwords on SEC-style tokens; under
A also with phrase matching), L-04 (score drift after deletes, relevant to `LIN-03`), L-11 (memory).

**Gate:** B-CREATE and B-FREEZE. **Related:** AMB-17, D-17, A-06, R-05.

**Owner decision recorded — Option A (2026-11-24).** The owner selected integer calendar-date
encoding for both SEC filing date and report-period end:
- `filing_date_int`: required integer in `YYYYMMDD` form.
- `report_period_end_int`: optional integer in `YYYYMMDD` form; omit the payload key when the
  source report date is null.
- Both fields use integer range indexes. API date bounds remain inclusive and are translated
  deterministically from `date` values to `YYYYMMDD` integers.

This preserves calendar-date semantics without converting dates into UTC-midnight instants.
Option B's datetime representation, Option C's duplicate fields/indexes and Option D's keyword
encoding are not selected.

**Implementation boundary.** This decision is documentation only. The validator and fixtures in
PR #4/#5 are not to be changed now; the required contract and validator changes must follow the
separately reviewed v2.0.0 amendment. Spec v1.0.1 remains governing until that complete amendment
is separately approved. L-05 (index read-back shape) and L-10 (absent-key range behaviour) remain
live evidence checks; this decision does not claim either has been verified on the owner's cluster.

 Phrase Match filters needed? ☐ yes ☐ no

---

## AMB08-D08 — Authority and amendment vehicle

**Question.** Which document set is canonical where S and the architecture disagree, and by what
instrument is the change recorded without editing sealed artifacts?

**Binding requirements (not choices).**

* `architecture-design/v0.9.3/` is not edited (S §1 L14, A1; A4 L51, A1; standing restriction).
* D-01 (A1): the package is the controlling proposed baseline, with changes "recorded as ADR
  amendments" (register L9, L60).
* C wins on identifiers, enums, units and time (C L5, A2); it does not rule on payload field lists.
* Spec v1.0.1 is not changed (standing restriction); it stays for audit, as v1.0.0 did.

**Conflict to decide.** S (A1, owner-approved) against C, E, H and A10 on point ID, issuer scope,
names, hashes, dates, status, naming, indexes and lexical configuration (`CANONICAL_PAYLOAD_PROPOSAL.md`
§4).

**Options requiring approval.**

| Option | Direction | Consequences |
|---|---|---|
| **A** | Align S to the architecture: new `docs/infrastructure/qdrant-dev-collection-spec.v2.0.0.md` plus a short A4 amendment note; sealed package untouched and folded in at its next revision together with the IIT-text register (`TRACEABILITY_MATRIX.md` §6) | + Smallest change; no collection exists under S (O-1 confirms). + Contracts, tests and citation rules unchanged. − Departs from S, which the owner approved |
| **B** | Align the architecture to S (new package revision of H/E/F/C) | − Rewrites co-registrant handling, V5, point IDs and naming; S cannot represent co-registrants or V5 |
| **C** | Keep both: S for dev, architecture for M6 | − Two schemas for one contract; the PR #4/#5 validator would check a schema M6 will not use |

**What the owner ratifies by choosing A.** S fields retired or renamed (`CANONICAL_PAYLOAD_PROPOSAL.md`
§4): `issuer_id`→`issuer_ids`, `cik`→`ciks`, `section`→`section_code`, `document_status`→`doc_status`,
`text_hash`→`embed_text_sha256`, `artifact_id`→`normalized_artifact_id`,
`source_url`→`sec_document_url` + `sec_filing_index_url`, `chunker_version`→`chunker_id`; `text` and
`text_sha256` added; collection `cii_dev_v1` replaced (D05).

**Recommendation: A.**

**Owner decision recorded — Option A (2026-11-24).** The project owner selected Option A:
prepare a separately versioned `docs/infrastructure/qdrant-dev-collection-spec.v2.0.0.md`
and a corresponding ADR-0004 amendment note, leaving the sealed `architecture-design/v0.9.3/`
package and spec v1.0.1 untouched. This authorises documentation drafting only. It does **not**
approve the resulting v2.0.0 text, amend the governing collection contract, authorise implementation,
or permit collection creation or other live Qdrant operations. The complete draft must return for
separate owner review and approval. Until then, v1.0.1 remains the only owner-approved collection
contract and the PR #4/#5 validators remain correct.

**Status of the proposed spec v2.0.0 (not approved).** No v2.0.0 exists. Choosing A authorises
*drafting* it; the draft is an A3 proposal and becomes binding only when the owner approves it by
the same route that approved v1.0.1 (S §9's first gate, "Owner approves the collection design
direction"). Until then: spec v1.0.1 governs any Qdrant collection; the PR #4/#5 validators remain
correct; nothing in this package may be implemented as if v2.0.0 were in force. Choosing A is
therefore an authority change *in two steps*: the decision now, the approval of the drafted text
later. The owner can also approve the direction and reject the drafted wording.

**If delayed.** Every other decision lacks a home document; PR #5's AMB-08 row cannot close.

**Impact.** M2/M3: none. M6: root of every B-CREATE item. M8: none directly.

**Live dependency.** None (O-1 confirms that no collection exists under S).

**Gate:** B-CREATE (root). **Related:** AMB-05, AMB-08, AMB-09, AMB-12 (A4's "(D-39)" title collides
with the sealed D-39).

Owner: ☒ A ☐ B ☐ C ☐ other: ________  
**Recorded:** 2026-11-24 · Draft spec v2.0.0 and ADR-0004 amendment note only; separate approval required before either becomes authoritative.

---

## AMB08-D09 — Citation-text placement

**Question.** Is the verbatim evidence `text` stored in the payload (alongside `lexical_text`), or
hydrated from the chunk-set artifact at retrieval time?

**Binding requirements (not choices).**

* V5: `sha256(evidence text) == document_chunk.text_sha256` (H §8.2 L217, A2); the quote is verbatim
  chunk text (F `Citation.quote_excerpt`, A2); K T-16 compares payload text with PostgreSQL (A2).
* `lexical_text` is never an evidence source; for C2/C3 it contains the header (H §2.1 L61, A2).
* `lexical_text` must be written to the payload explicitly: Cloud Inference does not store the
  inference input (CI-6, D) and BM25 indexes payload text (QD-1, D).

**Conflict to decide.** H §4.2 L120–122 and A10 decision 4 L15 (A2) store `text`; S (A1) stores only
`lexical_text` (S does not forbid an added field; adding one is a D08 matter).

**Options requiring approval.**

| Option | Design | Consequences |
|---|---|---|
| **A** (H) | Store `text` **and** `lexical_text` | + One round trip; quote source and integrity check in the result. + No object-store read at query time. − About 2× text bytes per point; the H §4.6 sizing check must include both |
| **B** | No `text` in the payload; hydrate via `ChunkTextReader` | + Smaller payload. − An object-store read (random access into gzip JSONL) on every retrieval, with provider risk (D-34, AMB-16); contradicts H §4.2/A10 |
| **C** | Only `lexical_text` plus an integer `header_len`; `text = lexical_text[header_len:]` | + No duplication. − A tampered `lexical_text` changes both index and quote source |

**Owner-selected decision: Option A.** Revisit B or C only if the H §4.6 sizing check (D-15) fails.

**If delayed.** The payload cannot be fixed; sizing cannot run; V5's input stays undefined.

**Impact.** M2/M3: none. M6: payload writer and reader, sizing, citation builder and validator (M6
work per O §2). M8: the critic and citation validation of agent answers read `text`.

**Live dependency.** L-11 (payload size on the free tier).

**Gate:** B-CREATE. **Related:** D10, D-15, R-05.

Owner: ☒ A ☐ B ☐ C ☐ other: ________

**Owner decision recorded — Option A (2026-11-24).** The owner approved storing both the
verbatim canonical chunk text (`text`) and the separately prepared `lexical_text` in the Qdrant
payload. Citation evidence and quote excerpts must use verbatim `text`, never `lexical_text`;
the existing text-integrity requirements remain applicable. The expected payload-size increase
(approximately 2× text bytes) remains subject to L-11 capacity measurement.

**Implementation boundary.** Documentation decision only. The selection does not amend spec
v1.0.1 or authorize payload-writer/reader, validator or index changes. It becomes part of the
governing collection contract only through the separately reviewed and owner-approved v2.0.0
amendment. L-11 remains open.

---

## AMB08-D10 — Required payload-index set and provenance echoes

**Question.** Which fields are indexed, and which S-only provenance fields are carried?

**Binding requirements (not choices).**

* Indexes exist before bulk ingestion (S §5 L122, A1).
* Every `RetrievalFilters` field has an index: "payload indexes for every filter field" (A10 decision
  3 L13, A2); the filter fields are `issuer_ids`, `form_families`, `include_amendments`,
  `filing_date_*`, `report_period_*`, `fiscal_years`, `section_codes`, `content_types`, `accessions`
  plus the always-on status filter (F L770–777; H §4.3 L128; A2).
* `normalized_artifact_id` is the basis of `locator` offsets (F `Chunk` L756–761, A2) and of the
  `Recall@k` match "same normalized artifact" (L §5 L117, A2).

**Conflict to decide.** H §4.2 (A2) indexes 15 fields plus `lexical_text`; S §5 (A1) indexes six
keyword fields, one datetime field and the text field, and says "do not index until a documented
query/filter use case justifies the memory and disk cost" (S L138).

**Documented facts (D).** Index types `keyword`, `integer`, `bool`, `datetime`, `text`, `uuid`
(QD-8); Match Any is documented on `keyword` and `integer` (QD-10); a `uuid` index is functionally a
keyword index with less memory (QD-10); payload indexes can be added later and are built from the
stored payload (QD-7, QD-8).

**Options requiring approval.**

| Option | Index set | Consequences |
|---|---|---|
| **A** (H-literal) | 15 H indexes + `lexical_text` | + Matches H. − Five indexes (`chunk_id`, `filing_id`, `ciks`, `form`, `chunker_id`) have no consumer (N-07) |
| **B** | **Filter-driven (11):** `issuer_ids`, `form_family`, `is_amendment`, filing-date field, report-period field, `fiscal_year`, `section_code`, `content_type`, `accession_number`, status field, `lexical_text` (text, BM25) | + Every index has a consumer; matches S §5's principle and A10's wording. − Departs from H's list; adding an index later costs a build on populated data (L-08) |
| **C** (S-literal) | S's set | − Wrong fields for `RetrievalFilters` |

**Sub-choices.** Index type of `issuer_ids`: **keyword** (Match Any documented; recommended) or
`uuid` (less memory; Match Any on a `uuid` index needs L-05). Echoes of `source_artifact_id`,
`source_sha256`, `parser_version`, `embedding_model` (canonical in PostgreSQL; `embedding_model` is
constant per collection): **E1 omit** (recommended) or **E2 include** (≈ 64 + 100 bytes per point).
Display fields `section_title`, `heading_path`: **D1 only inside `locator`** (recommended; F
`Locator` carries both) or **D2 also top level** with invariant I-09.

**Owner-selected decision: Option B** with `issuer_ids` as keyword, `normalized_artifact_id`
required, E1 and D1.

**If delayed.** Indexes cannot be created before ingestion; validator lists and sizing cannot be
fixed.

**Impact.** M2/M3: none. M6: index creation, validator lists, fixtures, sizing. M8: the planner's
filter fields (`fiscal_years`, `section_codes`, `form_families`, I L155) rely on these indexes.

**Live dependency.** L-05 (read-back shapes; Match Any on `uuid`), L-08 (adding an index to a
populated collection), L-11 (memory).

**Gate:** B-CREATE. **Related:** D04, D09, D-15.

Owner: ☐ A ☒ B ☐ C ☐ other: ________ `issuer_ids`: ☒ keyword ☐ uuid · Echoes: ☒ E1 ☐ E2 · Display: ☒ D1 ☐ D2

**Owner decision recorded — Option B and sub-choices (2026-11-24).** The owner approved the
filter-driven 11-index set. The `issuer_ids` index uses `keyword`; provenance echoes
(`source_artifact_id`, `source_sha256`, `parser_version`, `embedding_model`) are omitted (E1);
`section_title` and `heading_path` remain inside `locator` only (D1). `normalized_artifact_id`
remains required for locator offsets and the Recall@k match key.

**Implementation boundary.** Documentation decision only. This does not change the PR #4/#5
validators, fixtures, index creation or any collection. The selected index set takes effect only
through the separately reviewed and owner-approved v2.0.0 amendment. L-05, L-08 and L-11 remain
open evidence gates.

---

## AMB08-D11 — `fiscal_year` derivation rule

**Question.** Where does the payload's `fiscal_year` come from, given `RetrievalFilters.fiscal_years`,
when no stored column holds a filing-level fiscal-year label (N-02)?

**Binding requirements (not choices).**

* Label rule: `FY{YYYY}` where `YYYY` is the calendar year of the fiscal period **end date** (C §4
  L252, A2; C wins on time conventions, C L5); calculation side identical (H §10.5 L288, A2).
* `RetrievedChunk.fiscal_year: int | None` (F L797, A2): null is a valid value.
* **No new canonical source without approval.** E is owner-accepted (D-29, A1); a stored fiscal-year
  column or a new ingested field is an E amendment. PostgreSQL stays canonical for every input; the
  payload value is a derived copy (S §1 L16, A1; A4 decision 5, A1).
* 52/53-week tolerance: `period_matching_tolerance_days: 10` (`specs/availability_rules.v1.1.yaml`
  L167, A2), already used with `fiscal_quarter_of`/`next_fiscal_year_end` in G §5.3 L274–281 (A2).

**Stored inputs available (R, `EVIDENCE_LOG.md` E3).** `filing.report_date` (SEC `reportDate`,
NULL when empty) and `form`/`form_family`; `filing_header_filer.fiscal_year_end_mmdd` from the
**verified header**, per FILER section (E L838, G §2.1 L71), as captured by CII (the header page is
cached as immutable, G L45, but SEC can change it, which the integrity check detects, G L587; that
its FYE is the value *at filing* is an inference from VAL L181 "SIC at filing", not documented);
`issuer.fiscal_year_end_mmdd` from SEC submissions `fiscalYearEnd` (the **current** value, E L559,
E-16); after M4,
`financial_fact.reported_fiscal_year` = companyfacts `fy` of the reporting filing (E L1024).
**Not stored:** filing-level `dei:DocumentFiscalYearFocus` (filing-level XBRL is deferred, O §1 L12).

**Recommended rule A1 (pure function; every input already stored).**

1. Only `form_family` ∈ {`10-K`, `10-Q`}; transition reports `10-KT`, `10-QT` (and their `/A`) → null.
   Every other form and its exhibits (8-K, EX-99, NT, …) → null, because an 8-K `reportDate` is an
   event date: a Q4 earnings release dated 29 January would otherwise carry the next year's label.
2. `report_date` null → null.
3. FYE = `filing_header_filer.fiscal_year_end_mmdd` of every catalogued filer of the filing (the
   `issuer_ids`, matched to header rows by CIK); an issuer without a header FILER row, or any value
   missing or invalid → null; values that differ → null.
4. 10-K family: `a` = the FYE anniversary nearest `report_date`; `|report_date − a|` > 10 days → null
   (likely a fiscal-year change); otherwise label = `report_date.year`.
5. 10-Q family: `E` = first FYE anniversary strictly after `report_date + 10 days`; if FYE is **not**
   a month-end and `E` falls between 22 December and 10 January → null (a 52/53-week year may end in
   either calendar year); otherwise label = `E.year`.
6. FYE `0229` is read as 28 February in non-leap years. The helper is defined once and shared with
   G §5.3's `next_fiscal_year_end`.

The payload key is absent when the value is null. `IndexService.verify` recomputes it (invariant
I-15). When the integrity check updates `filing_header_filer` rows (G L587), the value is
recomputed and refreshed with `set_payload`, on the same path that already refreshes `issuer_ids`.
After M4, where `financial_fact` rows of the accession carry `reported_fiscal_year`, a difference is
logged as a verification warning without changing the value.

**Issuer-assumption check.** A1 assumes nothing about an issuer beyond what its own filing states:

| Possible assumption | A1 | Basis |
|---|---|---|
| All issuers have a December year-end | **no**: uses each filing's header FYE | step 3 |
| An issuer's FYE never changes | **no**: per-filing value; a 10-K more than 10 days from the anniversary yields null | steps 3–4 |
| The header FYE is the value at filing | **inference, to verify at M3** on recorded headers (an issuer before and after a fiscal-year change); if false, 10-K labels stay protected by step 4, 10-Q labels of years before a change could be wrong | VAL L181; G L45, L587 |
| A 10-K's `reportDate` is its fiscal year end; a 10-Q's is its quarter end | baseline, not new: G L419 and H §10.5 use the same semantics | G L419; H L287–289 |
| Co-registrants share a year-end | **no**: differing values give null | step 3 |
| 8-K dates map to fiscal years | **no**: null | step 1 |
| The label equals the issuer's own name for its fiscal year | **no**: it is CII's C §4 label; displays show actual dates (C L252). For 52/53-week years ending in early January the two differ, which the M8 planner must expect | C L252 |

Options A2 (current submissions FYE assumed valid for past filings), A1-R (issuer history used to
infer a floating year-end) and B (XBRL availability) do add issuer-level assumptions; that is why
they are not the default.

**Synthetic test table (expected labels).**

| Form | `report_date` | Header FYE | Label | Reason |
|---|---|---|---|---|
| 10-K | 2025-12-31 | 1231 | 2025 | step 4 |
| 10-Q | 2025-09-30 | 1231 | 2025 | `E` = 2025-12-31 |
| 10-Q | 2025-12-31 | 0930 | 2026 | `E` = 2026-09-30 |
| 10-K | 2025-09-30 | 0930 | 2025 | step 4 |
| 10-Q | 2026-03-31 | 0630 | 2026 | `E` = 2026-06-30 |
| 10-K | 2026-09-26 | 0927 | 2026 | 52/53-week, 1 day from anniversary |
| 10-K | 2026-01-03 | 1230 | 2026 | C §4 literal: the issuer calls this fiscal 2025 (documented consequence) |
| 10-Q | 2025-09-27 | 1230 | null | step 5: non-month-end FYE near 1 January |
| 10-K | 2025-09-30 | 1231 | null | step 4: 92 days from anniversary |
| 10-KT | 2025-12-31 | 1231 | null | step 1 |
| 8-K | 2026-01-29 | 1231 | null | step 1 |
| 10-K joint filing | 2025-12-31 | 1231 and 0930 | null | step 3 |

**Residual risk (I).** An issuer whose header shows a month-end FYE (`1231`) but whose 52/53-week
year actually ends on 2 January gets 10-Q labels one year lower than its 10-K label. Mitigations: the
M4 cross-check warning, and refinement **A1-R** (treat the FYE as floating when any of the issuer's
registered 10-K `report_date`s differs from the anniversary), which reads more registry rows.

**Options requiring approval.**

| Option | Source | Consequences |
|---|---|---|
| **A1** (recommended) | Rule above; header FYE only | + Deterministic; inputs as captured from the verified header and recomputed if it changes; no new storage; testable at M3. − Nulls for 8-K, transition reports, co-registrants with different FYEs and the 52/53-week edge; residual risk above |
| **A2** | A1, falling back to `issuer.fiscal_year_end_mmdd` when the header lacks the value | + Fewer nulls. − The fallback is the *current* FYE, wrong for filings before a fiscal-year change; the value can change on a submissions refresh (payload refresh needed) |
| **B** | XBRL `fy` (`financial_fact.reported_fiscal_year`) of the accession | + Issuer-reported. − Only after M4 and only for XBRL filings with facts; for 52/53-week years ending in early January `fy` contradicts C §4 (C amendment or accepted mismatch) |
| **C** | Filing-level `dei:DocumentFiscalYearFocus` | − Requires the deferred filing-level XBRL ingestion and a new stored field: a **new canonical source** (E amendment, owner approval) |
| **D** | Store the A1 result in a PostgreSQL column | + Reusable in SQL and UI. − A **new canonical (derived) source**: E amendment; not needed for retrieval |
| **E** | Drop the payload field; translate `fiscal_years` into per-issuer `report_period_end` ranges at query time | + No derived field. − Breaks H §4.3's one-to-one filter mapping; per-issuer ranges; co-registrant handling |
| **F** | Defer: no `fiscal_year` until M4; planner uses filing-date ranges | − H §4.2 field unfilled; weaker period targeting in `RET-WRONG-PERIOD` cases |

**Owner-selected decision: Option A1**, with the test table above added to the spec. A1-R remains
an unselected alternative, not an additional owner decision.

**If delayed.** The value cannot be computed at upsert; the `fiscal_years` filter is
unimplementable.

**Impact.** M2: none (the issuer FYE refreshed at M2 is used only by A2). M3: the header parser
already stores `filing_header_filer.fiscal_year_end_mmdd` (G §2.1 L71); the function and its tests
can be written at M3. M4: optional `fy` cross-check. M6: computed at upsert; integer index (D10);
period dev cases. M8: the planner's `fiscal_years` matches only periodic reports; for 8-K/EX-99 and
transition periods the planner uses `filing_date_range` (I §3), and abstains rather than mislabel.

**Live dependency.** None for the rule; L-10 for absent-key filtering.

**Gate:** B-BUILD. The `fiscal_year` index belongs to D10's set and is therefore created at
B-CREATE. **Related:** C §4, AV-U-02, N-02, N-23 … N-25.

Owner: ☒ A1 ☐ A1-R ☐ A2 ☐ B ☐ C ☐ D ☐ E ☐ F ☐ other: ________

**Owner decision recorded — Option A1 (2026-11-24).** The owner approved deriving
`fiscal_year` from the filing's verified-header `fiscal_year_end_mmdd`, `report_date` and
form, using the A1 rule above. Only 10-K/10-Q families receive a value; transition reports,
non-periodic forms, missing or invalid inputs, inconsistent co-registrant year-ends and ambiguous
52/53-week cases produce null (the payload key is absent). The value is recomputed when the
verified header inputs change. No new canonical PostgreSQL source is introduced.

**Implementation boundary.** Documentation decision only. The derivation function, tests, payload
writer, validator and index are not changed here. The rule enters the governing collection contract
only through the separately reviewed and owner-approved v2.0.0 amendment. The M3 header-FYE
semantics check and L-10 absent-key behaviour remain evidence gates.

---

## AMB08-D12 — Dense-embedding provider/store boundary, canary procedure, residency and IIT-text amendment

**Current owner-selected provider direction (2026-11-24).** IIT BGE-small-en-v1.5 is the dense embedding provider. The application obtains and validates 384-dimensional document/query vectors from the IIT embedding service, then supplies raw numeric vectors to Qdrant for storage and vector search. IIT chat inference remains a separate client/dependency. Qdrant remains the retrieval/index store, not the dense embedding inference provider.

The prior Qdrant Cloud Inference / E5 dual-mode `Document` path below is retained as historical decision context only and is superseded for the new dense-index generation. It must not be used as the current D12 implementation recommendation.

**Question.** What is the precise `EmbeddingProvider` contract for IIT BGE, how is a future embedding canary/read-back performed, how do CI and local tests remain offline, and which IIT-embedding text is amended?

**Binding requirements (not choices).**

* The former A4 decision 2 Cloud Inference/E5 direction is historical for the superseded dense
  generation. The owner-selected current provider is IIT BGE-small-en-v1.5; keep embedding and IIT
  chat dependencies separate, including health checks, retries, metrics and capability flags.
* `index_manifest.embedding_canary_hash char(64) NOT NULL` (E L1133, A1); a changed canary blocks
  building into an existing index (H §3 L84, A2; R-20). The canary procedure must be adapted to
  client-generated BGE vectors and requires separate live-operation authorization.
* No live SEC or model calls in CI (N §1 L8, A2); use deterministic fake embeddings.
* The earlier S §6 canary's E5 prefix assumptions do not transfer. Validate the BGE model identity,
  preprocessing contract, dimension and vector read-back under an explicitly authorized canary.
* The owner accepts IIT service retention/logging and data handling, including retention of submitted
  text. This is an owner acceptance, not an independent legal/security audit and does not establish
  IIT's physical processing region. D12-R separately records the owner's Qdrant storage/Cloud
  Inference acceptance; it must not be used to infer IIT's region.

**Historical documented facts (D; Qdrant Cloud Inference/E5 path only).** No embed-only path exists in the reviewed v1.20.x API (CI-11); the open-source server does not implement `Document` inference (CI-12); stored vectors can be read back (QD-13); usage is reported as inference tokens per model (CI-10); the inference input is not stored (CI-6); free models run in the US region (CI-9). These facts do not describe the IIT BGE service. The owner separately confirms IIT operational/API equivalence to the Qdrant embedding-service contract and accepts IIT service retention/logging/data handling, including retention of submitted text. The physical processing region of IIT is not established here.

**Options requiring approval.**

| Option | Design | Consequences |
|---|---|---|
| **Current direction** | Separate `EmbeddingProvider` (IIT BGE) from raw-vector `VectorStore` (Qdrant). Keep chat and embedding clients separate. CI uses deterministic fake embeddings. | Matches the owner-selected provider boundary and preserves offline tests. Exact client contract and canary remain evidence/approval gates. |
| **Historical A** | Dual-mode Document-aware `VectorStore` with Qdrant Cloud Inference and raw-vector CI mode | Superseded for the new dense-index generation; retained only to explain prior ADR/spec references. |
| **Historical B** | Cloud embed-only call | Superseded; not the selected provider path. |
| **Historical C** | Local FastEmbed as primary provider | Not selected; do not introduce without a separate owner decision. |

**IIT text.** `TRACEABILITY_MATRIX.md` §6 lists every location (52) that assumes IIT embeddings, with
the vehicle for each. None is edited here; the sealed ones go into the next architecture revision
(D08). Two need the owner specifically:

* **M1 exit criterion** (N §7 L87): "IIT chat + embeddings reachable … embedding dimension
  measured". Proposed wording for approval: "IIT chat reachable; Qdrant Cloud Inference canary passes
  on the canary collection; dimension 384 read back".
* **Capstone rubric** (O §1 L10; master prompt L85, L419): "IIT chat + embeddings". Whether Cloud
  Inference satisfies the rubric's embedding item is outside AMB-08 and belongs to the owner and the
  rubric authority.

### D12-R — Owner decision recorded: CII data-handling scope (decided 2026-11-23)

**Status: DECIDED by the owner on 2026-11-23.** This is the owner's product-scope decision,
recorded here; it is not an architect recommendation. It decides D12-R (residency and data
handling) only. D12's port option, canary procedure and M1 wording remain open, as do D01–D11.

**Product scope.** CII is a publicly accessible, anonymous chatbot. It does not require or provide
login or authentication, registration, user accounts or profiles, or account-based workflows. It
primarily processes public SEC filings, public financial information and project-authored evaluation
or technical material.

**Accepted architectural conditions** (accepted by the owner; not unresolved blockers):

1. Qdrant Cloud storage in the selected Seoul region (A4 L12; LG-3).
2. US-based Qdrant Cloud Inference (CI-9).
3. Geographic separation between storage (Seoul) and inference (US).
4. Normal provider-side retention and telemetry associated with processing public and project
   information (CI-6, LG-4, LG-7).

**Visitor-data boundary.** The only relevant privacy consideration is avoiding unnecessary exposure
of visitor-provided personal or confidential information. Lightweight expectations:

* CII does not intentionally request or collect personal information.
* The interface briefly advises visitors not to submit sensitive, personal or confidential
  information.
* No user identity, account, profile or consent-management infrastructure is introduced for this
  MVP.
* Arbitrary visitor-submitted information is not represented as guaranteed confidential.

These expectations are not a new security architecture or a compliance workstream.

**Not independent approval gates or architecture blockers for this capstone:**

* data residency or geographic processing restrictions for public or project data;
* provider retention of public SEC or project-authored information;
* enterprise-grade privacy architecture;
* authentication, user identity or account-management infrastructure;
* a broad security review of the Qdrant deployment.

**Limit.** This does not override applicable legal, institutional or provider requirements if a
concrete requirement is subsequently identified. Speculative concerns do not reopen this settled
decision; only a concrete, identified requirement does.

**Effect on this register.**

* Residency is settled as A4 decision 2 already states (Cloud Inference, US; storage in Seoul); A4
  is not amended. Visitor queries use the same Cloud Inference path. R-b, R-c and R-d are not
  required; the table below is kept as the record of what was assessed.
* S §8 L182 and A4 L46/L60 ask that region, retention and terms be confirmed for a data class
  before it goes to provider-managed inference. This decision is that confirmation for CII's data
  classes: public SEC and financial information, project-authored material, and anonymous visitor
  queries under the boundary above. R13 is satisfied.
* B-USERS: the residency precondition is met. The visitor advisory is the only remaining
  expectation before first user-facing use.
* The X items of `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §13.2 (Cloud terms, DPA, sub-processors,
  inference-input retention and logging, transfer mechanism, IIT policy, required region) are no
  longer owner actions or gates. They are revisited only if a concrete requirement is identified.
* No additional query-redaction or local-embedding architecture is required for the intended
  public/project-data use case. CII does not promise confidentiality for arbitrary visitor input and
  advises visitors not to submit sensitive, personal or confidential information. No additional
  privacy infrastructure is introduced for this MVP. The existing masking in `query_text_redacted`,
  logs and traces (K L109) is unchanged.

**Facts the decision was made on** (`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §13): stored points stay
in the Seoul cluster (LG-3, D); free-model inference runs in the US (CI-9, D); telemetry and logs go
to Qdrant's US management plane (LG-4, D); whether short queries are embedded in the cluster's
network for a free model is unclear (CI-8 versus CI-9); retention and logging of inference inputs,
the transfer mechanism and the binding Cloud terms and DPA were not read (X; accepted above, not a
gate).

**Residency options as assessed before the owner decision** (kept for the record; none is required):

| Option | What goes where | Consequences |
|---|---|---|
| **R-a** | Cloud Inference (US) for SEC public text and project-authored evaluation queries now; real user queries only after the owner states the required region and confirms terms, retention and IIT policy (X items), and only as the **redacted** query text | + No change to A4 or D12-A. + M6 and M8 proceed. − Real user traffic waits for the owner and legal review; US processing must be acceptable for the data class |
| **R-b** | As R-a for SEC text, but user queries embedded **locally** (FastEmbed, same model) and sent as raw vectors | + User text never reaches the inference service. − Cloud and local vectors must be shown to share one space (cosine on canary texts, L-06); prefix added by the caller (S §6 L151); local CPU at query time |
| **R-c** | All embedding local (FastEmbed in the CII process, A4 L38 fallback); raw vectors upserted to the cluster | + No third-party inference for any text; region = CII host + cluster region. − Amends A4 decision 2 (owner); D12 becomes client-side vectors; prefixes by the caller; indexing CPU on the CII host |
| **R-d** | Move the cluster and inference to a region with documented in-region inference (EU clusters infer in the EU, CI-9) with a paid model | − Free models are US-only (CI-9), so a paid model of different dimensions: amends A4 decision 2 and D-15; helps only if the required region is the EU |

Telemetry and logs reach the US management plane under every option that keeps a Managed Cloud
cluster (LG-4). Hybrid Cloud keeps the data plane and database logs in your infrastructure but still
shares telemetry and configuration with Qdrant; only Private Cloud shares none (LG-5). Both are paid,
and Cloud Inference availability there is not documented.

**Recommendation: A** (open). Residency is decided by the owner (D12-R above); the earlier
residency recommendation (R-a with a later region statement) is superseded by that decision.

**If delayed.** `embedding_canary_hash` cannot be produced; the cap source stays tied to an IIT
endpoint that does not exist (D06); the M1 exit criterion contradicts the approved direction.

**Impact.** M1: exit-criterion wording (B-M1); preflight checks P-EMB-01…07 replaced by Qdrant
inference checks. M2/M3: none (M3 uses fakes). M6: port, canary, usage ledger, preflight. M8: the
executor's "query embedding only" model call (I L131) disappears, since the query text travels as a
`Document`; the `embeddings.*` capability flags (I L120) change source. M9: residency is decided
(D12-R); the interface carries the brief visitor advisory.

**Live dependency.** L-06: determinism of inference vectors (the canary hash compares rounded
vectors), vector read-back, usage reporting; under R-b also cloud/local vector equivalence; the
canary collection write needs separate authorisation. **External (X):** not gates under the D12-R
owner decision; revisited only if a concrete legal, institutional or provider requirement is
identified.

**Gate:** B-BUILD; B-M1 (wording). B-USERS residency precondition: met by the D12-R owner decision.
**Related:** AMB-05, AMB-06, A4, R-20,
D06, D-16.

Owner: ☐ A ☐ B ☐ C ☐ other: ________ M1 wording: ☐ approve ☐ amend: ________ Residency and data handling: **decided by the owner 2026-11-23** (D12-R owner decision record above)

---

## Findings that need ratification, not a choice

Logical consequences of binding requirements; listed so the owner can ratify them with D08. They
are not options.

| # | Finding | Why no alternative exists | Source |
|---|---|---|---|
| R1 | A single `issuer_id`/`cik` cannot satisfy co-registrant filings; the payload carries `issuer_ids` and `ciks` lists matched with Match Any, ≥ 1 element | `RetrievalFilters.issuer_ids` is mandatory and must find a joint filing from either issuer (H §4.3 L128; F L771; N `RET-I-06`, `IDX-U-07`; `filing_issuer` PK E L756–768). Alternatives rejected in `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §3 | R/I |
| R2 | The verbatim `text` and `text_sha256` are required (stored or hydrated, D09); `lexical_text` is never quoted | V5 hashes the evidence text against `document_chunk.text_sha256`; C2/C3 `lexical_text` carries a header (H §2.1 L61, §8.2 L217) | R |
| R3 | S's `text_hash` (hash of `lexical_text`) is value-equal to `embed_text_sha256`, not `text_sha256` | H §2.1 and §4.2 define `lexical_text` ≡ `embed_text`; E L992–993 | R/I |
| R4 | The field is `accession_number` | F/E/S/`Citation` use it; only H's table says `accession` | R |
| R5 | `section_code` (`10K.ITEM_1A`) replaces S's `section` (`Item 1A`) | `RetrievalFilters.section_codes`, `Locator.section_code` | R |
| R6 | `locator` is F's `Locator`; no separate `locator_version` | F L743–746; H §4.2 L123 | R |
| R7 | `lexical_text` is written to the payload explicitly | Cloud Inference does not store its input (CI-6); BM25 indexes payload text (QD-1) | D |
| R8 | Dense vector space is IIT BGE-small-en-v1.5, 384D, with Qdrant storing/searching application-supplied numeric vectors; do not mix with historical E5 vectors. `index_manifest.embedding_dim` records the validated dimension | Owner provider direction; IIT quickstart; PR #12 provider reassessment | Owner-selected provider direction; target Qdrant metric/read-back still requires the governing spec and authorized evidence |
| R9 | Use the owner-confirmed IIT BGE preprocessing/instruction and query/document parity contract; do not inherit E5 `passage:`/`query:` prefix arithmetic. Hashes cover the exact serialized bytes submitted to the embedding service | Owner confirmation of operational/API equivalence; BGE model/quickstart supporting references | D06 detailed serialization and tokenizer verification remain open/D |
| R10 | Historical E5/XLM-R two-special-token and `passage:` prefix arithmetic is not a BGE requirement. The quickstart states a 512-model-token input limit; the complete BGE serialized input must be measured with the exact pinned tokenizer before selecting the accepted D06 budget | IIT VM02 quickstart; historical E1.3 remains provenance for E5 only | D06 tokenizer provenance and accepted budget remain open |
| R11 | `fiscal_year` gets no new canonical stored source without an approved E amendment; only D11 options C and D would create one | E accepted (D-29); standing instruction | R |
| R12 | Qdrant is a rebuildable index; PostgreSQL and object storage are canonical | A4 decision 5; S §1 L16; G §9.4 | R |
| R13 | Qdrant D12-R residency/retention acceptance applies to the previously selected Qdrant Cloud storage/inference path. Separately, the owner accepts IIT BGE service retention/logging and data handling, including retention of submitted text. Do not infer IIT's physical processing region from D12-R or from that acceptance | D12-R owner record; 2026-11-24 owner confirmation; PR #12 | No project-level blocker under the owner's stated acceptance; regional processing remains unverified and is not claimed |
| R14 | Every departure from S (point ID, names, types, status, dates, indexes, phrase matching, collection name) takes effect only through an owner-approved amendment of S; until then the PR #4/#5 v1.0.1 validators are correct | S L3 (owner-approved); D-01 | R |

## What this register does not decide

* Whether to create any collection, run any live check or ratify the amendment instruments; those
  are owner steps after the decisions.
* The Qdrant behaviours L-01 … L-11 (`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §10): evidence to
  collect, not decisions.
* Contents of M6 experiments beyond the constraints stated here.
* Whether the IIT BGE service satisfies any separate capstone rubric requirement for "embeddings"; that is for the owner and rubric authority to confirm.
* Legal questions (applicable data-protection law, transfer mechanism, contract coverage of the free
  tier): under the D12-R owner decision they are not capstone gates and are revisited only if a
  concrete requirement is identified; the package gives no legal advice.
