# AMB-08 — Open Decisions Register

**Status:** PROPOSAL for owner decision. **AMB-08 is not resolved.** Every row below is an *open*
decision; the "Recommended" option is the architect's recommendation, not a decision. Nothing here
amends `architecture-design/v0.9.3/`, `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`,
ADR-0004 (Qdrant) or ADR-0013.
**Date:** 2026-11-23 · **Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18` ·
**Part of:** `OWNER_DECISION_BRIEF.md` (start there) · companions: `CANONICAL_PAYLOAD_PROPOSAL.md`,
`COMPATIBILITY_AND_REBUILD_ANALYSIS.md`, `TRACEABILITY_MATRIX.md`.

**Identifiers.** Decisions are `AMB08-D01 … AMB08-D12`. They are deliberately *not* numbered `D-nn`
because the sealed register already uses `D-01 … D-41`
(`architecture-design/v0.9.3/registers/UNRESOLVED_DECISIONS_REGISTER.md`); mapping them into that
register is the owner's step.

**Source abbreviations** are defined in `TRACEABILITY_MATRIX.md` §1 (`S` = spec v1.0.1, `H`, `E`,
`F`, `C` = conventions, `A10` = sealed ADR-0010, `A4` = `docs/decisions/ADR-0004…`, `CHK` =
`specs/chunking_experiments.v1.0.yaml`, `PF` = `specs/integration_preflight.v1.1.yaml`).
**Evidence levels:** **R** repo-recorded (read in this session) · **V** vendor claim cited by a repo
document, not re-verified (the Qdrant documentation host did not resolve from this session) ·
**L** needs live Qdrant 1.20.2 verification · **I** inference by the author of this package.

## 0. Summary

"Blocks" uses these gate points (from milestone plan `O` §2, §3.1):

| Tag | Meaning |
|---|---|
| **B-M3** | Must be closed before M3 chunker output (`ChunkText.embed_text`, F §4.6) is treated as final |
| **B-CREATE** | Must be closed before the first collection or `index_manifest` row is created (first M6 experiment index) |
| **B-BUILD** | Must be closed before the first embedding/upsert |
| **B-FREEZE** | Must be closed before the retrieval freeze (`CHK` `experiment.freeze.frozen_fields`) |
| **B-M1** | Touches the wording of the M1 exit criterion |

No decision here blocks M2, M4 or M5: M5 freezes the corpus with no index (`O` §3 critical-path note;
`N` §7 M5 row).

| ID | Decision | Recommended | Blocks M6? | Blocks |
|---|---|---|---|---|
| AMB08-D01 | Payload status enumeration | **A** `{active, withdrawn, superseded}`, field `doc_status`, allow-list filter `== active` | Yes | B-CREATE |
| AMB08-D02 | Date representation | **A** integer `YYYYMMDD` | Yes | B-CREATE |
| AMB08-D03 | Payload schema version identifier | **A** `payload.v1` (first materialised version, with explicit supersession of the H §4.2 table) | Yes | B-CREATE |
| AMB08-D04 | Point-ID rule | **A** `point_id = chunk_id` | Yes | B-CREATE |
| AMB08-D05 | Collection naming | **A** `cii_{env}_{index_id}` + reserved canary prefix | Yes | B-CREATE |
| AMB08-D06 | Embedding input format | **A** H-literal with a fixed serialization; no caller prefixes | Yes | **B-M3**, B-BUILD |
| AMB08-D07 | BM25 phrase matching and scoring configuration | **A** word + lowercase + English Snowball + English stopwords + BM25 + phrase matching, *conditional* on live verification | Yes | B-CREATE, B-FREEZE |
| AMB08-D08 | Authority and amendment vehicle | **A** align S to the architecture (spec v2.0.0 + ADR-0004 amendment note; sealed package untouched) | Yes (root) | B-CREATE |
| AMB08-D09 | Citation-text placement | **A** store verbatim `text` and `lexical_text` in the payload | Yes | B-CREATE |
| AMB08-D10 | Required payload-index set and provenance echoes | **B** filter-driven minimal set (11 indexes) | Yes | B-CREATE |
| AMB08-D11 | `fiscal_year` derivation rule | **A** derive at index time; null when not derivable | Yes | B-BUILD |
| AMB08-D12 | Dense-embedding port, canary procedure and amendment of IIT-embedding text | **A** text-Document `VectorStore` contract; canary from a canary collection | Yes | B-BUILD, B-M1 |

**If the owner accepts every recommendation**, the canonical design is the one tabulated in
`OWNER_DECISION_BRIEF.md` §3 and specified in `CANONICAL_PAYLOAD_PROPOSAL.md`; the remaining
blockers are then only the live-verification items L-01 … L-11
(`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §10).

**Suggested order:** D08 first (it fixes which sources are canonical), then D01–D05, D09–D11 (all
are fixed by D08's direction and mostly independent), then D06, D07, D12, which also need the live
checks.

Each block ends with an owner line to tick. A decision is recorded only when the owner ticks it.

---

## AMB08-D01 — Payload status enumeration

**Question.** Which values may the Qdrant payload status field take, what is the field called, and
which value(s) does retrieval admit?

**Evidence.**
S §3.3 (L99–107): field `document_status` ∈ {`staged`, `indexable`, `superseded`, `quarantined`},
filter `= indexable` (R). H §4.2 (L119) and §4.3 (L128): field `doc_status` ∈ {`active`,
`withdrawn`, `superseded`}, filter `= active` always added (R). G §9.2 (L589): SEC-deleted filings
are excluded "(`doc_status = withdrawn` in payload), artifacts retained for audit" (R). C §3.6b
(L199): `DerivedRowStatus` = {`active`, `superseded`} for `document_section.status` and
`document_chunk.status` (R). C §3 (L77) requires every enumeration to be registered in the
conventions; neither payload set is (R). Pipeline order: fetch → parse → validate → index
(C §3.3 `PipelineStage`, L118), so points are upserted only after validation (R/I).

**Options.**

| Option | Values · field · filter | Consequences |
|---|---|---|
| **A** (H) | `active`, `withdrawn`, `superseded` · `doc_status` · `== active` | + Matches H and G §9.2; superset-compatible with `DerivedRowStatus` (`active`, `superseded` keep their names) so `document_chunk.status` maps directly. + `withdrawn` covers SEC deletion and a post-index integrity failure; flipping status is a cheap payload update, no re-embedding. − Needs a new conventions enum (register amendment). − No separate `quarantined` value; the reason lives in PostgreSQL |
| **B** | Existing `DerivedRowStatus` `active`, `superseded` · `status` | + No new enum. + A point exists only while eligible. − Withdrawal and quarantine become **deletion**, so reinstating re-embeds (token cost) and contradicts G §9.2's payload flag. − Collapses "superseded by newer revision" and "removed at source" into delete vs flag with different mechanics |
| **C** (S) | `staged`, `indexable`, `superseded`, `quarantined` · `document_status` · `== indexable` | + Richer lifecycle. − `staged` has no producer: the pipeline upserts only after validation, so a staged point would be a state nothing sets. − Neither G §9.2 nor H uses these values; "indexable" reads as an index state, not an eligibility state. − Needs a new enum and rewrites H/G |
| **D** | `active`, `superseded`, `withdrawn`, `quarantined` · `doc_status` · `== active` | + Distinguishes integrity quarantine. − Four states to keep consistent with `filing.quarantined_at`, `ArtifactStatus`, `SecPresence`; no consumer needs the distinction today |

**Applies to every option.** The retrieval filter is an **allow-list** (`must … == <eligible value>`),
never a deny-list, so an unknown or missing value fails closed (H §4.3 L128, S §3.3 L107). Whether a
point lacking the key is excluded by an equality condition is L-10.

**Recommendation: A.** It is the only option already written into two sealed documents (H, G), costs
one enum registration, and keeps status flips cheap. Choose D only if the owner wants quarantine
distinguishable in the index.

**If delayed.** The `StrEnum` and `PayloadV1` cannot be written; the always-on status filter and its
index cannot be specified; G §9.2's withdrawal path stays undefined. Retrieval safety (never return
ineligible evidence) cannot be tested.

**Blocks M6:** Yes — **B-CREATE.** **Related:** AMB-08, C §3, D08.

Owner: ☐ A ☐ B ☐ C ☐ D ☐ other: ________ Field name: ☐ `doc_status` ☐ `status` ☐ other: ______

---

## AMB08-D02 — Date representation (filing date, report-period end)

**Question.** How are SEC `filingDate` and `reportDate` stored and range-filtered in Qdrant?

**Evidence.** C §4 (L245–246): `filingDate` is a `date`, "treated as an EDGAR business date (Eastern
Time)" (A-18); `reportDate` a `date`, empty → NULL (R). F §4.7 (L773–774):
`RetrievalFilters.filing_date_from/to`, `report_period_from/to` are `date` (R). H §4.2 (L113):
`filing_date_int`, `report_period_end_int`, integer `YYYYMMDD`, indexed for range (R). S §3 (L52–53)
and §5 (L132): `filing_date` RFC 3339 UTC datetime at midnight, datetime index; `report_period_end`
optional (R). PR #4/#5 validators and fixtures currently require a `filing_date` **datetime** index
(R, `cii/preflight.py`, `cii/platform/vectorstore/qdrant_schema.py`).

**Options.**

| Option | Fields · index | Consequences |
|---|---|---|
| **A** (H) | `filing_date_int`, `report_period_end_int` · integer range | + Stores a *date* as a date: no time zone, no UTC-midnight pseudo-instant, so no ET/UTC off-by-one. + Derived with one deterministic expression from the `date` already in `filing`. + Matches H and the `date` types of F/C. − Conversion at both boundaries; the encoding is non-obvious to a reader. − Integer-index parameters (range/lookup) must be captured live (L-05). − PR #4/#5 validator list and fixtures change (small) |
| **B** (S) | `filing_date`, `report_period_end` · datetime | + Native datetime type; readable; already implemented in the PR #4/#5 validator. − Encodes a date as an instant; EDGAR dates are ET business dates, so "UTC midnight" is a convention that any time-zone "fix" silently breaks. − Inclusive upper bound needs care (`lte` midnight). − Datetime parsing/serialization specifics on 1.20.2 unverified (L-05) |
| **C** | Both A and B | − Double index cost and a consistency invariant to maintain, on a 1 GiB RAM cluster. Not recommended |
| **D** | ISO `YYYY-MM-DD` keyword string | − Range semantics are not available on a keyword field (I; V to confirm). Not viable for `Range` filters |

**Common rules (any option).** Both bounds inclusive (C §4 trailing-period convention). A null
`report_period_end` is represented by an absent key; whether a range filter then excludes the point
is L-05 and must match SQL `NULL` semantics (excluded). Contextual-header dates are formatted
separately as ISO `YYYY-MM-DD` text (D06) and are unaffected.

**Recommendation: A.** The value is a calendar date everywhere else in the architecture; A keeps it
one. The cost is a one-time validator/fixture update that is already needed for D04/D10 anyway.

**If delayed.** The date index type cannot be created (indexes must exist before bulk ingestion, S §5
L122), the filter translator and `PayloadV1` cannot be written, and the dev cases that fix a period
(`RET-WRONG-PERIOD`, L §6) cannot be exercised.

**Blocks M6:** Yes — **B-CREATE.** **Related:** AMB-08, A-18, D06 (header date text).

Owner: ☐ A ☐ B ☐ C ☐ D ☐ other: ________

---

## AMB08-D03 — Payload schema version identifier

**Question.** What string is written into every point and into `index_manifest.payload_schema_version`,
and what does it mean when the canonical payload differs from the H §4.2 table?

**Evidence.** H §4.2 (L104): `payload.v1`. E §3.9 (L1137): `payload_schema_version text NOT NULL --
'payload.v1'` (a comment, no `CHECK`). S §3 (L63): `1.0.1`. F §7 (L958–962): "Qdrant payload model
`PayloadV1`"; additive optional fields → minor; anything else → major + ADR amendment; persisted
documents carry a `schema_version` such as `payload.v1` (R). No point exists under either string and
`PayloadV1` is not implemented (PR #5 AMB-08 row: "`PayloadV1` … not implemented") (R). H is
**PROPOSED** (H header L3), so its table is a proposal, not a released contract (R).

**Options.**

| Option | Identifier | Consequences |
|---|---|---|
| **A** | `payload.v1` | + First schema actually materialised; keeps E's comment, F's `PayloadV1` and every sealed reference valid. + No data exists to be incompatible. − H §4.2's *table* then differs from `payload.v1` as built (rename `accession`→`accession_number`, added fields, dropped indexes); a reader could compare the sealed table with the code. **Mitigation required:** the amendment states that the canonical table supersedes H §4.2 and records every delta |
| **B** | `payload.v2` | + Signals "differs from H's v1"; no ambiguity. − Implies a v1 existed; E's comment, F §7 and the `PayloadV1` name need amending; F §7's major-bump rule is formally triggered by a contract that was never released |
| **C** | S-style semver (`1.0.1`, `2.0.0`) | − Different format from E/F/H (`payload.vN`); mixes the spec-document version with the payload version; needs E/F amendments |

**Whatever is chosen.** The string is written to every point and to the manifest; a validator and the
retriever reject an index whose version they do not support (`INDEX_NOT_READY`); a JSON Schema
snapshot is committed (F §7); an additive optional field does not change it; any non-additive change
creates a new `index_version` (`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §8–§9). The version of the
*spec document* (`qdrant-dev-collection-spec.vX.Y.Z`) is a separate axis and gets a major bump to
`v2.0.0` under either option (config-file naming rule, C §6 L276).

**Recommendation: A**, with the supersession statement. It treats H's table as the proposal it is and
avoids renaming a contract nobody has built.

**If delayed.** `index_manifest.payload_schema_version` is `NOT NULL`, so no manifest row (hence no
collection) can be created; the contract model cannot be named.

**Blocks M6:** Yes — **B-CREATE.** **Related:** D08, F §7.

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## AMB08-D04 — Point-ID rule

**Question.** What is the Qdrant point ID of a chunk?

**Evidence.** C §2.2 (L60–61): `chunk_id = uuid5(NS_CII, "chunk:" + normalized_artifact_id + ":" +
chunker_id + ":" + char_start + ":" + char_end)`; `point_id = chunk_id` ("one collection per
index, see ADR-0010") (R). H §4.1 (L98) "Point ID `chunk_id`" (R). A10 decision 3 (L13)
"`point_id = chunk_id`" (R). E §3.9 (L1156) `chunk_index_entry.point_id uuid NOT NULL -- = chunk_id`
(R). F §4.7 (L792) `RetrievedChunk` carries both `chunk_id: UUID` and `point_id: UUID` (does not
itself force equality) (R). S §4 (L109–118): `UUIDv5(fixed CII namespace, chunk_id)`, namespace
"recorded in the index manifest before the first write" (R); S §3 (L47) types `chunk_id` as
"string". E's `index_manifest` (L1125–1151) has **no column** for such a namespace or mapping
version (R, finding N-01). `LIN-03` (N L55) requires a rebuilt index to yield "the same point IDs" (R).
Qdrant accepts UUID or unsigned-integer point IDs (S §4, V).

**Options.**

| Option | Rule | Consequences |
|---|---|---|
| **A** (C/H/A10/E) | `point_id = chunk_id` | + Already a deterministic UUIDv5; no new constant. + Identical ID in PostgreSQL, Qdrant, `chunk_index_entry`, `RetrievedChunk`. + A `chunk_id` payload index is unnecessary (lookup by ID is native) — removes the reason PR #4 made it required. + `LIN-03` is satisfied by `CT-03` UUIDv5 vectors alone. − Couples the Qdrant ID to the domain ID: a future change to the `chunk_id` formula changes point IDs (the same is true of B) |
| **B** (S) | `UUIDv5(NS_POINT, chunk_id)` | + Decouples the store ID from the domain ID. − Needs a new namespace constant and a mapping version recorded in the manifest (E amendment, N-01). − Extra indirection; `chunk_id` payload index becomes necessary for lookup. − Contradicts four sealed documents; no consumer needs the decoupling |
| **C** | A for serving, B for experiments | − Two rules for one contract. Not recommended |

A worked comparison with synthetic inputs is in `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §2: the two
rules yield different IDs for the same chunk; both are deterministic.

**Recommendation: A.** It is the rule consistent with C, E, H and F; S's rule is the outlier.

**If delayed.** The required-index set (whether `chunk_id` is indexed), the upsert mapper, the
`CT-03` vectors and `chunk_index_entry.point_id` semantics stay open; PR #4's owner-reviewed
`chunk_id` index requirement cannot be settled.

**Blocks M6:** Yes — **B-CREATE** (index set) and **B-BUILD** (IDs). **Related:** D08, D10, AMB-08.

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## AMB08-D05 — Collection naming

**Question.** How is a Qdrant collection named, and what do the segments mean?

**Evidence.** C §6 (L274): Qdrant collection `cii_{env}_{index_id}`, example `cii_prod_c2_v1_e1`.
C §2.2 (L66): `index_id = {chunker_short}_{index_version}_{embedding_alias}` — exactly three
segments, e.g. serving `c2_v1_e1`, experiment `c2_expv1_e1`; "the environment is **not** part of
`index_id`". H §4.1 (L93), §4.5 (L134–136): same; `embedding_alias` "maps to the model ID and
canary hash in configuration". `CHK` `experiment.index_id_pattern` `c{n}_expv1_{embedding_alias}`
and `serving_index_id_pattern` `{chunker_short}_v1_{embedding_alias}`. A10 decision 3 (L13) one
collection per index version; A10 alternatives (L33) reject "single collection with all chunkers".
E §3.9 (L1127) `qdrant_collection text NOT NULL UNIQUE -- 'cii_{env}_{index_id}'`. S §2 (L22):
`cii_dev_v1`. PR #4 `CII_QDRANT_COLLECTION` default `cii_dev_v1` (R, `cii/config.py`).
`Environment` = {`dev`, `ci`, `prod`} (C §3.6b L216), but PR #4 uses `CII_ENVIRONMENT` ∈
{`local`, `test`, `staging`, `production`} (PR #5 AMB-10) (R). `chunker_short` and what increments
`index_version` are used but never defined (R, finding N-08).

**Options.**

| Option | Rule | Consequences |
|---|---|---|
| **A** | `cii_{env}_{index_id}` for every manifest-tracked index; reserve a distinct prefix for canary/smoke collections (e.g. `cii_{env}_canary_…`), outside `index_manifest` | + Matches C, E, H, A10, CHK. + One collection per chunker/index lets M6 build C1–C3 experiment indexes and swap/roll back/retire each. + Environment isolation on the single shared dev cluster. − `cii_dev_v1` and the config default change. − `{env}` vocabulary must be mapped (AMB-10). − Needs the missing definitions below |
| **B** (S) | Single collection `cii_dev_v1` | − Mixes chunkers and vector spaces (A10 L33). − No per-index rollback/verify/retire. − M6 needs ≥ 3 experiment indexes plus a serving index |
| **C** | S's `cii_dev_v1` for the dev canary only; A for everything else | + Keeps S §9's synthetic-canary gates. − Two regimes; `cii_dev_v1` reads as "the" collection. Subsumed by A's reserved canary prefix |

**Definitions to add (any option that keeps A's pattern).**
`chunker_short` := the first segment of `chunker_id` (`c1`, `c2`, `c3`); `index_version` := a rebuild
generation, incremented for any change that requires a new collection other than chunker or embedding
(non-additive payload version, point-ID rule, lexical text composition, lexical configuration if
re-creation is chosen — `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §9); `embedding_alias` := an
entry in configuration naming model ID, dimension, distance, input contract and canary hash
(`e1` = `intfloat/multilingual-e5-small` via Cloud Inference, 384, Cosine). The collection name is
a **routing key only**; exact provenance lives in `index_manifest` (`chunker_id`,
`embedding_model_id`, `payload_schema_version`, `lexical_config`).

**Recommendation: A**, plus the definitions above and a reserved canary prefix.

**If delayed.** `index_manifest.qdrant_collection` (`UNIQUE NOT NULL`) cannot be written; the
experiment indexes cannot be named; the `CII_QDRANT_COLLECTION` default stays inconsistent with C §6.

**Blocks M6:** Yes — **B-CREATE.** **Related:** AMB-09, AMB-10 (env vocabulary), D08.

Owner: ☐ A ☐ B ☐ C ☐ other: ________ Env mapping (`dev`↔?): ________

---

## AMB08-D06 — Embedding input format

**Question.** What exact string is embedded for a chunk and for a query, and who adds model prefixes?

**Evidence.** H §2.1 (L55–61): embedded text is chunk text only for C1; contextual header + text
for C2/C3, with header template `"{issuer_names} | {form} | period {report_date} | filed
{filing_date} | {section_title}"`; the header is "embedded and lexically indexed but **never
quoted**"; `text_sha256` covers text only, `embed_text_sha256` covers header + text. H §4.2 (L121):
`lexical_text` = "contextual header + text for C2/C3; text only for C1" — i.e. **identical to
`embed_text` by definition** (finding N-03). The **separator** between header and text, the date
format and the `issuer_names` join are not specified beyond "joined by ' / '; for more than two
filers the first two + '+n'" (R, finding N-04). `embed_text` is produced at chunking
(`ChunkText{chunk_id, text, embed_text}`, F §4.6 L763–764; `ChunkingService`, F §2.3), i.e. in **M3**,
not M6. H §3 (L80): queries "embedded raw (no header)". S §6 (L146–160): model
`intfloat/multilingual-e5-small`, 384 dims, 512-token input limit; Cloud Inference adds `passage: `
on upsert and `query: ` on search for supported E5 models, so "do not manually add prefixes" on the
Document/text path (V — cited to qdrant.tech and `github.com/qdrant/qdrant/issues/9024`; not
re-verified); a canary must confirm it (L-06). H §2.1 (L62): chunks never exceed
`0.8 × embeddings.max_input_tokens`, with `embeddings.max_input_tokens` taken from the (IIT)
preflight (R). Chunker targets: C1 512, C2 800, C3 400 estimated tokens, `ceil(chars/4)` (R).
At a 512-token limit the cap is ≈ 409 estimated tokens, below the nominal C1/C2 targets (I, N-05).

**Options.**

| Option | Embedded string | Consequences |
|---|---|---|
| **A** | H-literal: C1 `text`; C2/C3 `header + SEP + text`, with `SEP`, date format (ISO `YYYY-MM-DD`) and `issuer_names` join **fixed in the spec**; no caller prefix; query raw; `lexical_text` ≡ `embed_text` byte-for-byte; chunk size capped by the model's input limit | + Keeps H's contextual-header design. + One string serves dense and lexical, so `embed_text_sha256` verifies both. + Deterministic hashes. − Effective C1/C2 sizes shrink under the cap, narrowing the chunker experiment's size contrast (M6 report must state effective sizes). − Header consumes input budget |
| **B** | Dense embeds `text` only; header only in `lexical_text` | + Dense vectors reflect verbatim text. − Contradicts H §2.1/§4.2; `lexical_text` ≠ `embed_text` so two hashes and two sources; loses the contextual-header effect H designed for dense retrieval |
| **C** | Caller adds `passage: ` / `query: ` | − Double-prefix risk on the Cloud Inference path (S §6); S warns "never assume the Cloud Inference behavior applies to a local or third-party model client" |

**Recommendation: A**, specifying `SEP`, header date format, `issuer_names` join and the
cap-derivation source (the approved model's documented limit, S §6, replacing the IIT preflight
value) before any chunker is finalised. Suggested serialization for the owner to confirm:
`SEP = "\n\n"` (H §1.1 already uses `\n\n` for paragraph boundaries), dates ISO 8601.

**If delayed.** M3 chunkers cannot freeze `embed_text`/`embed_text_sha256`; chunk sets built for the
M5 corpus would need regenerating; the first embedding cannot start; the canary text format is
undefined.

**Blocks M6:** Yes — **B-M3** (chunk output) and **B-BUILD**. **Related:** AMB-05, D07, D12, S §6.

Owner: ☐ A ☐ B ☐ C ☐ other: ________ `SEP`: ☐ `\n\n` ☐ other: ____

---

## AMB08-D07 — BM25 phrase matching and scoring configuration

**Question.** Which text-index parameters are required on `lexical_text`, how is BM25 scoring
recorded, and what happens if the live server rejects a combination?

**Documented requirements (R) versus behaviour needing live verification (L).**

| Aspect | Requirement as documented (source) | Level |
|---|---|---|
| Mode | `qdrant_fulltext_bm25` on `lexical_text`; preferred when Qdrant ≥ 1.20 (D-17; A10 decision 4 L14–15; S §2 L27–28; A4 decision 3) | R |
| Tokenizer | `word` (S §2 L29; H §4.1 L95; A4 smoke item 5 L20) | R; accepted at creation per A4 L20 |
| Lowercase | `true` (S §2 L30; H §4.1; A4 L20) | R; accepted at creation per A4 L20 |
| BM25 scoring | enabled (S §2 L32; H §4.1; A4 L20–21: creation accepted, BM25 score 2.1216555 observed on one synthetic point) | R for "enabled"; **serialization L-01** |
| Phrase matching | `true` in S §2 L31; **not mentioned** in H/A10; accepted at creation together with word/lowercase/BM25 per A4 L20 | R; interaction with stemmer/stopwords **L-02** |
| English Snowball stemmer | required by H §4.1 L95 and A10 L15 ("English stemmer + stopwords configured identically for all indexes"); **absent from S** and from the A4 smoke index | R as requirement; Qdrant parameter shape and 1.20.2 support **L-02** |
| English stopwords | same as stemmer | R / **L-02** |
| BM25 constants | H §4.1: "`k = 1.2`, `b = 0.75` per query"; E §3.9 L1136 records `k`, `b` | R as design assumption; whether configurable, where, and the defaults **L-03** |
| Statistics scope | H §4.1 L97: single shard so "BM25 statistics then cover the whole collection" | R as design assumption; **L-04** |
| Recorded configuration | E `index_manifest.lexical_config` (jsonb) and frozen `lexical_config_hash` (CHK freeze fields) | R |
| Query form | H §5 `lexical_query(req.query_text, idx)` — query construction **undefined**; no phrase query is specified anywhere | R (gap) |

S §5 (L138) and §8 (L182) state "do not index until a documented query/filter use case justifies the
memory and disk cost", yet S §2 requires phrase matching with no documented query that uses it. The
cluster has 1 GiB RAM (A4 L12).

**Options.**

| Option | Configuration | Consequences |
|---|---|---|
| **A** | word, lowercase, English Snowball stemmer, English stopwords, BM25 scoring, **phrase matching** | + Satisfies H/A10 (stemmer, stopwords) and the owner-approved S (phrase matching). − Combination unproven (L-02); phrase matching adds unmeasured memory/disk; no defined phrase query uses it |
| **B** | A **without** phrase matching | + Smallest index that meets H/A10; consistent with S §5's own principle. − Departs from owner-approved S §2; adding it later recreates the index and, if after the freeze, forces a new freeze (L §3.4) |
| **C** | S-literal (word, lowercase, phrase, BM25; **no** stemmer/stopwords) | − Breaches A10's "configured identically for all indexes" requirement and H §4.1 |
| **D** | word, lowercase, BM25 only | − Drops both H requirements and S's phrase matching; weakest lexical normalisation |

**Fallbacks if live verification fails.** (i) Phrase matching incompatible with stemmer/stopwords or
too costly → drop phrase matching (B). (ii) Stemmer or stopwords unsupported on a BM25 full-text
index → owner decision: re-open A10 decision 4 / D-17 and use `qdrant_sparse_idf` (H §4.1,
client-side tokenizer with Snowball English), or accept no stemming. Both are owner decisions, not
silent substitutions.

**Scoring serialization.** Do not hard-code. S says `scoring: { type: bm25 }`; H says `scoring:
true`; the PR #5 validator accepts `true`, `"bm25"` and `{"type": "bm25"}` (AMB-17). The
authoritative form is the live read-back, recorded verbatim in `index_manifest.lexical_config`.
Creation and read-back shapes may differ (L-01).

**Recommendation: A, conditional** on (1) the live compatibility check L-02 passing and (2) the H §4.6
pilot sizing (5 % build) showing the index fits with phrase matching; otherwise fall back to B. The
owner should state whether a phrase-query use case exists; if not, B is the more defensible default.

**If delayed.** The text-index request cannot be written or validated; `lexical_config_hash` cannot
be frozen; settling stemmer/stopwords after the first dev run risks invalidating a freeze (L §3.4).

**Blocks M6:** Yes — **B-CREATE** (index request) and **B-FREEZE** (`lexical_config_hash`).
**Related:** AMB-17, D-17, A-06, R-05.

Owner: ☐ A ☐ B ☐ C ☐ D ☐ other: ________ Phrase-query use case exists? ☐ yes ☐ no

---

## AMB08-D08 — Authority and amendment vehicle

**Question.** Which document set is canonical where S and the architecture disagree, and by what
instrument is the change recorded without editing sealed artifacts?

**Evidence.** C header (L5): on identifiers, enums, units and time conventions "this document wins";
C does **not** rule on payload field lists. Package 0.9.3 is the "controlling proposed baseline"
(D-01; C L3; register L4); E accepted under D-29 (register L65); H, F and A10 are *proposed*, and
their Q items are unticked (Q L34, L47). S is "Owner-approved design; implementation and live
validation pending" and states it does not authorize modification of the sealed package (S L3, L14).
A4 is "Accepted for implementation on the feature branch; merge remains subject to PR review" and
supersedes IIT-embedding text only in three baseline `docs/` files (A4 L3, L50). S §1 L14 forbids
altering `architecture-design/v0.9.3/`.

**Options.**

| Option | Direction | Consequences |
|---|---|---|
| **A** | Align S to the architecture: new `docs/infrastructure/qdrant-dev-collection-spec.v2.0.0.md` (major bump, non-additive); a short A4 amendment note; sealed package untouched and folded in at its next revision; v1.0.1 kept unchanged for audit as v1.0.0 was | + Smallest change; no collection exists under S so no rebuild. + Keeps contracts, tests and citation rules unchanged. − Departs from S, which the owner approved |
| **B** | Align the architecture to S (revise H/E/F/C in a new package revision) | − Rewrites co-registrant handling, V5, point-ID and naming across sealed documents; S cannot represent co-registrants or V5 |
| **C** | Keep both: S for dev, architecture for M6 | − Two schemas for one contract; PR #4/#5 validator would validate a schema M6 will not use |

**What the owner ratifies by choosing A.** S fields retired or renamed (mapping in
`CANONICAL_PAYLOAD_PROPOSAL.md` §5): `issuer_id`→`issuer_ids`, `cik`→`ciks`, `section`→`section_code`,
`document_status`→`doc_status`, `text_hash`→`embed_text_sha256`, `artifact_id`→`normalized_artifact_id`,
`source_url`→`sec_document_url`/`sec_filing_index_url`, `chunker_version`→`chunker_id`; `text` and
`text_sha256` added; collection `cii_dev_v1` replaced by D05.

**Recommendation: A.**

**If delayed.** Every other decision has no home document; PR #5's AMB-08 row cannot close; any
indexing code would be written against S by default.

**Blocks M6:** Yes (root) — **B-CREATE.** **Related:** AMB-08, AMB-05, AMB-09, AMB-12 (the sealed
`D-39` means the NT single-box decision; A4's title "(D-39)" is an identifier collision to renumber).

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## AMB08-D09 — Citation-text placement

**Question.** Is the verbatim evidence `text` stored in the Qdrant payload (alongside `lexical_text`),
or hydrated from the chunk-set artifact at retrieval time?

**Evidence.** H §4.2 (L120–122): `text` "verbatim chunk text (no header) — the only text ever quoted;
hash-checked"; `lexical_text` is separate. A10 decision 4 (L15): "The verbatim `text` field used for
quotes is stored separately and not indexed." V5 (H L217): `sha256(evidence text) ==
document_chunk.text_sha256`. K T-16 (L68): "Corrupted or swapped Qdrant payload text — citation validator
compares SHA-256 with PostgreSQL". `Citation.quote_excerpt` is "verbatim from chunk text" (F §4.7).
`ChunkTextReader.read(chunk_ids)` (F §2.3 L149) reads chunk-set artifacts (JSONL in object storage,
gzip codec). S stores only `lexical_text`. For C2/C3, `lexical_text` carries the header, so it cannot
be quoted verbatim (H §2.1 L61). Object-store provider is undecided (D-34, AMB-16). A4 decision 6:
retrieval-dependent answers abstain if Qdrant is unavailable.

**Options.**

| Option | Design | Consequences |
|---|---|---|
| **A** (H) | Store `text` **and** `lexical_text` | + One round trip; quote source and integrity check are in the result. + Retrieval does not depend on the object store at query time. + T-16 / SEC-T-04 meaningful. − About 2× text bytes per point in the payload (≈ equal for C1, header-sized extra for C2/C3); the H §4.6 sizing check must include both; payload copy can drift (guarded by `text_sha256` vs PostgreSQL) |
| **B** | Payload without `text`; hydrate via `ChunkTextReader` | + Smaller payload. + Quote text never comes from Qdrant. − Adds an object-store read (random access into gzip JSONL) to every retrieval, plus its provider risk (D-34/AMB-16); contradicts H §4.2/A10; T-16's premise changes |
| **C** | Store only `lexical_text` plus an integer `header_len`; derive `text = lexical_text[header_len:]` | + No duplication. − Derivation fragility; a tampered `lexical_text` changes both the index source and the quote source; non-H |

**Rule in every option:** `lexical_text` is never an evidence source; V5 always hashes the quoted
`text`.

**Recommendation: A.** Revisit B/C only if the H §4.6 sizing check (D-15) shows the payload does not
fit.

**If delayed.** The payload schema cannot be fixed; sizing cannot be run; V5's input is undefined (as
it is under S).

**Blocks M6:** Yes — **B-CREATE.** **Related:** D10, D-15, R-05.

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## AMB08-D10 — Required payload-index set and provenance echoes

**Question.** Which fields are indexed, and which S-only provenance fields (if any) are carried in
the payload?

**Evidence.** S §5 (L122–138): create indexes before bulk ingestion; index "only fields used by the
initial retrieval filters"; do not index others without a use case. A10 decision 3 (L13): "payload
indexes for every filter field". H §4.2 (L102–124) indexes 15 fields plus `lexical_text`. The only
filter consumer is `RetrievalFilters` (F §4.7 L770–777): `issuer_ids`, `form_families`,
`include_amendments`, `filing_date_*`, `report_period_*`, `fiscal_years`, `section_codes`,
`content_types`, `accessions` — plus the always-on status filter (H §4.3 L128). Fields H indexes with
**no** `RetrievalFilters` consumer: `chunk_id` (redundant under D04-A), `filing_id` (1:1 with
`accession_number`, deterministic `uuid5`, C §2.2 L54), `ciks`, `form`, `chunker_id` (A10 forbids
mixed-chunker collections) (I, N-07). Free-tier cluster: 1 GiB RAM, 4 GB disk (A4 L12; D-15). S-only
provenance fields: `artifact_id`, `source_sha256`, `parser_version`, `embedding_model`. The offset
basis of `locator.char_start/char_end` is the **normalized** artifact (S §3.2 L95; F `Chunk`
L756–761), while S's `artifact_id` is ambiguous between original and normalized (S L55). `Recall@k`
matches on "same normalized artifact" (L §5 L117).

**Options.**

| Option | Index set | Consequences |
|---|---|---|
| **A** (H-literal) | All 15 H indexes + `lexical_text` | + Matches H. − Five indexes with no consumer; unmeasured RAM on a 1 GiB cluster |
| **B** | **Filter-driven minimal (11):** `issuer_ids`, `form_family`, `is_amendment`, filing-date field, report-period field, `fiscal_year`, `section_code`, `content_type`, `accession_number`, status field, plus the `lexical_text` text index | + Every index has a named consumer; matches S §5's principle and A10 L13's wording ("every filter field"). − Departs from H's list; adding one later is a payload-index creation (cost unmeasured, L-08) |
| **C** (S-literal) | S's 6 keyword + 1 datetime + text | − Wrong field set for `RetrievalFilters` (no `form_family`, `is_amendment`, issuer list, `fiscal_year`, `content_type`) |

**Provenance echoes (independent sub-choice).** Required in every option:
`normalized_artifact_id` (offset basis; Recall@k). Optional echoes `source_artifact_id`,
`source_sha256`, `parser_version`, `embedding_model`: PostgreSQL is canonical for all four
(`source_artifact`, `document_section`, `index_manifest`), and `embedding_model` is constant per
collection; recommend **omit** unless a named forensic/export consumer exists (E1) or the owner wants
the payload self-describing (E2: include all four, cost ≈ 64 + ~100 bytes per point).

**Display duplicates (third sub-choice).** H §4.2 (L116) stores `section_title` and `heading_path`
at top level *and* inside `locator` (F `Locator`, L743–745, already carries both). Two copies of the
same fact can diverge (S §3.2 had to add a rule that `locator.section` agree with the top-level
`section`). Options: **D1** single-source them in `locator` only (recommended); **D2** keep H's
top-level copies and add invariant `locator.* == top-level` (I-09 in
`CANONICAL_PAYLOAD_PROPOSAL.md` §11).

**Recommendation: B, with `normalized_artifact_id` required, the four echoes omitted (E1), and display
fields single-sourced in `locator` (D1).**

**If delayed.** Indexes cannot be created before bulk ingestion (S §5); the validator's required list
cannot be rewritten; sizing cannot be computed.

**Blocks M6:** Yes — **B-CREATE.** **Related:** D04, D09, D-15.

Owner: ☐ A ☐ B ☐ C ☐ other: ________ Echoes: ☐ E1 omit ☐ E2 include all four ☐ other: ________ Display fields: ☐ D1 locator only ☐ D2 duplicate

---

## AMB08-D11 — `fiscal_year` derivation rule

**Question.** Where does the payload's `fiscal_year` come from, given `RetrievalFilters.fiscal_years`?

**Evidence.** H §4.2 (L114): `fiscal_year` integer, indexed, "CII fiscal-year label (conventions §4)".
C §4 (L252): label `FY{YYYY}` where YYYY is the calendar year of the fiscal period **end date**; H
L288: "the FY whose end date falls in calendar year N". `RetrievalFilters.fiscal_years` (F L775) and the
planner tool `hybrid_retrieve` accept `fiscal_years` (I L155). **No column or contract stores a
filing-level fiscal-year label:** `filing` has `report_date` but no `fiscal_year` (E L685–750);
`financial_fact.reported_fiscal_year` is the XBRL `fy` of the reporting filing (E L1024; available
only after facts load, M4); `fiscal_year_end_mmdd` is per filer (`filing_header_filer` E L838; `issuer`
E L559) (R, N-02). A quarter's fiscal year is not the calendar year of its own period end (a Sep-30
fiscal year-end makes the quarter ending 2025-12-31 part of FY2026). 52/53-week years end near the
calendar boundary (`AV-U-02`, N L36). Filing-level XBRL (cover-page `DocumentFiscalYearFocus`) is
deferred (O §1).

**Options.**

| Option | Source | Consequences |
|---|---|---|
| **A** | Derive at index time: pure function of `filing.report_date` and the fiscal-year-end (`fiscal_year_end_mmdd`) of the header filers, applying C §4's label rule; **null** when not derivable (8-K without period, exhibits without a period, filers disagree on year-end, unknown year-end) | + Follows C §4; no new storage; deterministic and testable. − 52/53-week edge cases approximate; co-registrants with different year-ends yield null; needs a documented function |
| **B** | XBRL `fy` from `financial_fact.reported_fiscal_year` | + Authoritative for XBRL filers. − Not available for non-XBRL filings; only after M4; SEC `fy` conventions may not equal C §4's end-date rule (I) |
| **C** | Drop `fiscal_year` from the payload; translate `fiscal_years` into `report_period_end` ranges per issuer | + No derived field. − Breaks H §4.3's one-to-one filter mapping; per-issuer `should` clauses because year-ends differ |

**Recommendation: A**, with null-when-ambiguous and an explicit unit-test table (including 52/53-week
and Sep/Jun/Dec year-ends).

**If delayed.** The value cannot be computed at upsert; fiscal-year dev cases
(`RET-WRONG-PERIOD`) cannot be exercised; the `fiscal_years` filter is unimplementable.

**Blocks M6:** Yes — **B-BUILD.** **Related:** C §4, AV-U-02.

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## AMB08-D12 — Dense-embedding port, canary procedure, and amendment of IIT-embedding text

**Question.** With dense embeddings provided by Qdrant Cloud Inference, what replaces the
`EmbeddingModel` port, how is the embedding canary produced, and which sealed IIT-embedding text is
amended and when?

**Approved direction (R).** A4 decision 2 (L28): Qdrant Cloud Inference, `intfloat/multilingual-e5-small`,
pinned model identity and 384-dimension schema; the IIT host's `/v1/embeddings` returned HTTP 404
(A4 L10). A4 L50 supersedes the IIT-embedding assumptions in `docs/PROJECT_SPECIFICATION.md` §6.1/§9,
`docs/architecture/TARGET_ARCHITECTURE.md` and `docs/REQUIREMENTS_TRACEABILITY.md` only; A4 is
"Accepted for implementation on the feature branch; merge remains subject to PR review" (A4 L3).

**Outdated text (R; full register in `TRACEABILITY_MATRIX.md` §6).** The sealed package and baseline
still assume an IIT embeddings endpoint in: H §3 (L78–85) and §5 (`embed_query`, L156); A10 context
(L7); A13 (L7, L11, L14, L16); F §3 `EmbeddingModel` (L346) and `VectorStore.query_dense(vector:
list[float])` (L373); `PF` `iit_embeddings` P-EMB-01…07 and `embeddings` capability flags; `CHK`
`embedding_input_cap_factor` (L6); E `embedding_canary_hash` semantics (L1133); A-02; K §4 secret
inventory; N §1/§4 fakes; M structure; C §3.5 `ModelEndpoint`/`ModelCallPurpose`; and the **M1 exit
criterion** "IIT chat + embeddings reachable … embedding dimension measured" (N §7 M1 row, L87).

**Consequences of Cloud Inference (I).** Vectors are produced server-side from text Documents at
upsert and query (S §6): the client never holds the vector, so H §3's query-embedding LRU cache
(L85) and the "client sends `list[float]`" port signature no longer apply; batching and quota
accounting move to Qdrant's inference usage (observed token counts in A4 L18–19, V). P-EMB-07's
"SHA-256 of rounded vectors" needs the vectors: obtainable only by reading back points from a canary
collection (L-06).

**Options.**

| Option | Design | Consequences |
|---|---|---|
| **A** | Replace `EmbeddingModel` with a Document-aware `VectorStore` contract (`upsert`/`query_dense` take text); canary = five fixed texts upserted to a **canary collection**, vectors read back, SHA-256 of rounded vectors | + Matches the approved direction; keeps the canary hash semantics (E L1133, R-20); needs no standalone embedding endpoint. − Contract change to F §3 and the fakes (`FakeEmbeddingModel` → fake store); canary needs a (separately authorised) collection |
| **B** | Keep `EmbeddingModel` with a Cloud Inference adapter (embed-only call returning vectors), if such an endpoint exists | + Smallest change to F/H/N; vectors visible; query cache stays. − Existence of an embed-only path is unverified (V/L-06); possibly an extra network hop/cost |
| **C** | Local FastEmbed fallback (A4 "Alternatives considered") | − Not selected by the owner (A4 L38); only if cloud cost/terms fail |

**Recommendation: A**, falling back to B if live verification shows an embed-only path is offered and
preferable. The amendment of the outdated text is recorded in the same spec/ADR amendment as D08;
the sealed package is not edited.

**If delayed.** `index_manifest.embedding_canary_hash` (`char(64) NOT NULL`, E L1133) cannot be
produced; the embedding-input cap source (`embeddings.max_input_tokens`) stays attached to a
non-existent IIT endpoint (D06); the M1 exit criterion text contradicts the approved direction.

**Blocks M6:** Yes — **B-BUILD**; also touches **B-M1** (exit-criterion wording).
**Related:** AMB-05, AMB-06, A4, R-20, D06.

Owner: ☐ A ☐ B ☐ C ☐ other: ________

---

## Findings that need ratification, not a choice

These are logical consequences of existing requirements; they are recorded so the owner can see
them and ratify them together with D08. They are not options.

| # | Finding | Why no alternative exists | Source |
|---|---|---|---|
| R1 | A single `issuer_id`/`cik` cannot satisfy co-registrant filings; payload carries `issuer_ids` and `ciks` lists matched with `MatchAny`, ≥ 1 element | `RetrievalFilters.issuer_ids` is mandatory and matches a joint filing from either issuer (H §4.3 L128; F L771; N `RET-I-06` L42, `IDX-U-07` L41; `filing_issuer` PK `(filing_id, issuer_id)` E L756–768). Alternatives (duplicate point per issuer; primary + co-issuer fields; filtering by a `filing_id` list) are analysed and rejected in `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §3 | R/I |
| R2 | The verbatim `text` and its hash `text_sha256` are required in the payload (or hydrated, D09); `lexical_text` is never quoted | V5 hashes the evidence text against `document_chunk.text_sha256`; C2/C3 `lexical_text` carries a header (H §2.1 L61, §8.2 L217) | R |
| R3 | S's `text_hash` (hash of `lexical_text`) is value-equal to `embed_text_sha256`, not to `text_sha256`; the canonical payload names it `embed_text_sha256` | H §2.1 and §4.2 define `lexical_text` ≡ `embed_text`; E L992–993 | R/I |
| R4 | The payload field is named `accession_number` | F/E/S/Citation use it; only H's table uses `accession` (C §2.1's `accession` is a *form* label, not a field name) | R |
| R5 | `section_code` (vocabulary `10K.ITEM_1A`, H §1.2 L31–34) replaces S's `section` ("Item 1A") | `RetrievalFilters.section_codes`, `Locator.section_code` | R |
| R6 | `locator` is F's `Locator` (not S's `{locator_version, section, page, anchor, …}`); no separate `locator_version` — `payload_schema_version` governs | F L743–746; H §4.2 L123 | R |

## What this register does not decide

* Whether to create any collection, run any live check, or ratify the amendment instruments — those
  are owner steps after the decisions above.
* The Qdrant behaviours in `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §10 (L-01 … L-11); they are
  evidence to collect, not decisions.
* Contents of M6 experiments beyond the constraints stated here.
