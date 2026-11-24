# Qdrant Schema Reconciliation Proposal (AMB-08)

**Status:** PROPOSAL for owner decision. **The conflict is not resolved.** Nothing in this document
amends the sealed `architecture-design/v0.9.3/` package or
`docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`, and nothing was created, written or
embedded in Qdrant to prepare it.
**Date:** 2026-11-23 · **Raised in:** PR #5 (integration foundation) · **Needed before:** any
collection creation and the M6 indexing work.

> **Status update, 2026-11-24 (PR #5 review round 4).** This document is the first, PR #5-internal
> analysis of AMB-08. It is **superseded as the decision vehicle** by the AMB-08 owner decision
> package in PR #7 (`docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/`), which numbers the
> decisions `AMB08-D01 … AMB08-D12` and classifies this document as a proposal without authority.
> The owner decision record `docs/decision-records/OWNER_DECISIONS_M6_M8_20261124.md` (PR #8, a
> documentation record that amends nothing) records owner-selected outcomes that change several
> recommendations below. They are marked inline as **[superseded 2026-11-24]**; the original text is
> kept for audit. In summary:
>
> | Topic in this document | Owner-selected outcome (2026-11-24) | Effect here |
> |---|---|---|
> | Embedding input (§2.5, §4 item 1) | `AMB08-D06`: **dense embedding units derived from canonical chunks**. Canonical chunks stay the citation and evaluation unit; dense-unit hits roll up to their canonical chunk before chunk-level fusion and deduplication | The "one `embed_text` per chunk" assumption below is superseded as a direction. Unit planning, identity, tokenizer and overflow contracts are not yet drafted or approved |
> | Qdrant physical layout | **Conditional; no layout selected**, no preference between carrier points and multivectors; select only after capability, retrieval-equivalence, completeness, capacity and determinism tests | Not addressed by this document; nothing here selects a layout |
> | Phrase matching (§2.4, §3) | `AMB08-D07` option B: **no phrase matching** (word, lowercase, Snowball English, English stopwords, BM25) as the **amendment direction** | The recommendation "+ S phrase matching if compatible" is superseded as a direction. **Spec v1.0.1, which requires phrase matching, still governs** until a separately approved, versioned replacement exists; the PR #4/#5 validator keeps enforcing it |
> | Embedding provider (§2.5, §3) | **No provider selected.** The owner record calls the IIT-embeddings references of the sealed baseline versus the Qdrant Cloud Inference direction of PR #4's ADR-0004 a material, unresolved cross-artifact conflict | Statements below that treat Cloud Inference as settled are corrected inline. PR #5 implements no embeddings and selects no provider |
> | Earlier "three owner decisions" (§4 item 3) | D01-A, D02-A and D03-A were subsequently selected in PR #7; D04-A, D05-A and D08-A were also selected. D06 and D07 now have high-level owner-selected directions; D09–D11 and remaining D12 choices remain open. D12-R was selected separately | Historical context only; current status is in PR #7's `OPEN_DECISIONS.md` and PR #8's owner record |
>
> **Current status clarification (2026-11-24).** E5/Cloud-Inference token-budget analysis below
> is conditional technical evidence only. The owner selected dense embedding units derived from
> canonical chunks; canonical chunks remain the citation/evaluation unit, with unit hits rolled up
> before chunk-level fusion/deduplication. Unit planning/identity, serialization/hash, tokenizer and
> provider fit/overflow, table/header treatment, completeness and capacity remain open. No embedding
> provider or physical layout is selected. D04-A remains `point_id = chunk_id`; if testing proves
> separate points per unit are required and conflicts with D04-A, return that incompatibility to the
> owner. D07's no-phrase direction is selected, but v1.0.1 still governs and requires phrase matching
> until a separately approved replacement is effective. This file remains superseded as decision
> vehicle by PR #7 and is retained for historical evidence.
>
> The owner's M8 selections of the same date (`QU-D-02` bounded context behind a flag, default OFF;
> `D-37` 12 research-ready issuers with per-issuer quotas; `QU-D-11` 220-case robustness suite) do
> not concern this document or any PR #5 code.

## 1. Sources compared

| Ref | Document | Status |
|---|---|---|
| **S** | `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` | Owner-approved *design*; live validation pending (its §9 gates are unticked except design approval) |
| **H** | `architecture-design/v0.9.3/H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` §3, §4.1–4.3, §8.2 | Controlling *proposed* baseline (D-01); Q §2.3 item for H not separately ticked |
| **C** | `architecture-design/v0.9.3/00_CONVENTIONS_AND_GLOSSARY.md` §2.2, §3, §4 | Normative; "if any other document disagrees … this document wins" |
| **A10** | `architecture-design/v0.9.3/B_ADRS/ADR-0010-rag-and-qdrant.md` | Proposed |
| **E** | `architecture-design/v0.9.3/E_DATA_MODEL.md` §3.9 (`index_manifest`, `chunk_index_entry`) | Accepted under D-29 |
| **F** | `architecture-design/v0.9.3/F_MODULES_AND_CONTRACTS.md` §4.6–4.7 (`Chunk`, `Locator`, `RetrievalFilters`, `RetrievedChunk`) | Proposed |
| **A4** | `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md` | Accepted for implementation on the feature branch |

## 2. Incompatibilities

### 2.1 Point identity

| Aspect | S | H / A10 / C / E | Consequence |
|---|---|---|---|
| `chunk_id` type | "string" | UUID (C §2.2: `uuid5(NS_CII, "chunk:" + normalized_artifact_id + ":" + chunker_id + ":" + char_start + ":" + char_end)`); `document_chunk.chunk_id uuid` | S's "string" is compatible only if it is the UUID's text form |
| Point ID | `UUIDv5(new fixed namespace, chunk_id)` (S §4) | `point_id = chunk_id` (C §2.2, H §4.1, A10 decision 3, E `chunk_index_entry.point_id -- = chunk_id`) | **Incompatible.** The two rules give different point IDs for the same chunk. S also requires a *new* namespace constant that no document defines |

Both rules are deterministic and retry-stable (S §4's stated goal, LIN-03's requirement). The
identity rule needs no new constant because `chunk_id` is already a deterministic UUIDv5.

### 2.2 Payload fields

| Concern | S field | H `payload.v1` field | F / E counterpart | Assessment |
|---|---|---|---|---|
| Issuer scope | `issuer_id` (one UUID; index optional) | `issuer_ids` (keyword **list**, indexed) | `RetrievalFilters.issuer_ids` (required, 1–12); `filing_issuer` (many) | **Incompatible.** H §4.3 makes issuer filters mandatory and matches a co-registrant filing from either issuer (RET-I-06, IDX-U-07). One `issuer_id` cannot represent a joint filing |
| CIK | `cik` (one) | `ciks` (list, same order as `issuer_ids`) | `filing_issuer.cik` (many) | Incompatible for co-registrants |
| Issuer display | — | `issuer_names` | `RetrievedChunk.issuer` / `co_issuers` | Missing in S |
| Filing identity | — | `filing_id` (indexed) | `Filing.filing_id`; `IndexService.refresh_payload_issuers(filing_ids)` | Missing in S; needed to update payloads by filing |
| Accession | `accession_number` | `accession` | `Filing.accession_number`, E `filing.accession_number`, `RetrievalFilters.accessions` | Name conflict. **F and E use `accession_number`**, so here S agrees with F/E and H's payload name is the outlier |
| Archive CIK and URLs | `source_url` (one) | `archive_cik`, `sec_document_url`, `sec_filing_index_url` | `FilingRef`, citation rule V4 (URLs built only from verified `archive_cik`) | S cannot satisfy V4 (needs the filing-index URL and the archive CIK) |
| Form | `form` | `form`, `form_family`, `is_amendment` | `RetrievalFilters.form_families`, `include_amendments` | S lacks the fields that `RetrievalFilters` filters on |
| Filing date | `filing_date` RFC 3339 datetime at UTC midnight | `filing_date_int` integer `YYYYMMDD` | C §4: SEC `filingDate` is a **date** (EDGAR business date, ET) | Representation conflict. Both are workable; the integer form carries no time-zone semantics |
| Report period | `report_period_end` datetime or null | `report_period_end_int` integer | `RetrievalFilters.report_period_from/to` | As above |
| Fiscal year | — | `fiscal_year` (indexed) | `RetrievalFilters.fiscal_years` | Missing in S |
| Section | `section` (e.g. `"Item 1A"`) | `section_code` (e.g. `10K.ITEM_1A`, H §1.2) | `Locator.section_code`, `RetrievalFilters.section_codes` | **Incompatible names and value vocabularies** |
| Section display | — | `section_title`, `heading_path` | `Locator`, `RetrievedChunk.section_title` | Missing in S |
| Content type | — | `content_type` (indexed) | `RetrievalFilters.content_types`, conventions `ChunkContentType` | Missing in S |
| Chunker | `chunker_version` | `chunker_id` (indexed) | `Chunk.chunker_id`, conventions §2.2 | Name/semantics conflict |
| Verbatim text | — (only `lexical_text`) | `text` (verbatim, no header, the only text ever quoted) | `ChunkText.text`, `Citation.quote_excerpt` | **Missing in S.** For chunkers C2/C3, H's `lexical_text` = contextual header + text, so it cannot be quoted verbatim |
| Text hash | `text_hash` = SHA-256 of `lexical_text` | `text_sha256` of verbatim `text` | `Chunk.text_sha256`, citation rule **V5** (`sha256(evidence text) == document_chunk.text_sha256`), T-16 / SEC-T-04 | **Incompatible.** With S, V5 fails for every C2/C3 chunk, i.e. the index-integrity alarm would fire on valid data |
| Source hash | `source_sha256` (original SEC bytes) | — | `source_artifact.sha256` | S-only; compatible addition |
| Artifact | `artifact_id` | — | `Chunk.source_artifact_id` | S-only; compatible addition (name differs from F) |
| Locator | `{locator_version, section, page (int), anchor, char_start, char_end}` | `locator` = F `Locator` | `Locator{section_code, section_title, heading_path, anchor_id, page_hint (str), table_index, char_start, char_end, crosses_section}` | **Incompatible shapes** (names, page type, missing fields) |
| Parser / model provenance | `parser_version`, `embedding_model` | — (held in `index_manifest`, `document_section.parser_version`) | E `index_manifest.embedding_model_id` | S-only; compatible additions |
| Status field | `document_status` ∈ {`staged`, `indexable`, `superseded`, `quarantined`}; filter `= indexable` | `doc_status` ∈ {`active`, `withdrawn`, `superseded`}; filter `= active` | Neither value set is a conventions §3 enumeration (C has `DerivedRowStatus` = `active`, `superseded` for `document_chunk.status`) | **Incompatible names and values**, and **both** are outside the canonical enum register, contrary to C §3 |
| Schema version | `payload_schema_version = "1.0.1"` | `payload_schema_version = "payload.v1"` | E `index_manifest.payload_schema_version -- 'payload.v1'` | Value conflict |

### 2.3 Collection and filter indexes

| Aspect | S | H / A10 / E | Assessment |
|---|---|---|---|
| Collection name | `cii_dev_v1` | `cii_{env}_{index_id}`, `index_id` = `{chunker_short}_{index_version}_{embedding_alias}` (e.g. `cii_dev_c2_v1_e1`); E `index_manifest.qdrant_collection` | **Incompatible.** A10 decision 3 requires one collection per index version; M6 needs one experiment collection per chunker (C1–C3). A single `cii_dev_v1` cannot host them without mixing chunkers, which A10 rejects |
| Required keyword indexes | `chunk_id`, `cik`, `accession_number`, `form`, `section`, `document_status` | `chunk_id`, `filing_id`, `issuer_ids`, `ciks`, `accession`, `form`, `form_family`, `section_code`, `content_type`, `chunker_id`, `doc_status` | Different sets and names |
| Other required indexes | `filing_date` (datetime) | `is_amendment` (bool); `filing_date_int`, `report_period_end_int`, `fiscal_year` (integer range) | Different types |
| Optional indexes | `report_period_end`, `issuer_id`, `artifact_id` | — (all filter fields indexed) | S marks the issuer field optional; H makes issuer filtering mandatory |
| Index-only-what-is-filtered principle | Yes (S §5) | A10: "payload indexes for every filter field" | Compatible in principle: both mean "index the `RetrievalFilters` fields" |

### 2.4 Lexical (BM25) configuration

| Aspect | S | H / A10 / E | Assessment |
|---|---|---|---|
| Mode | `qdrant_fulltext_bm25` | Same (preferred, D-17) | Compatible |
| Field | `lexical_text` | `lexical_text` (H §4.2; A10 decision 4) | Compatible. Note: S §2 says `lexical_text` "is not represented as a field already defined in the sealed architecture"; this is inaccurate, H §4.2 and A10 define it |
| Tokenizer | `word` | `word` | Compatible |
| Lowercase | `true` | lowercase | Compatible |
| Stemmer | not specified | **English Snowball stemmer** (H §4.1; A10 "configured identically for all indexes") | Gap: S omits a requirement H makes |
| Stopwords | not specified | **English stopwords** | Gap |
| Phrase matching | `true` | not specified | S-only; its compatibility with stemming and stopwords in Qdrant 1.20 must be confirmed on the live read-back, not assumed. **[superseded 2026-11-24]** owner-selected amendment direction `AMB08-D07` B: no phrase matching; S v1.0.1 governs until replaced |
| Scoring | `scoring: { type: bm25 }` | `scoring: true`; BM25 `k = 1.2`, `b = 0.75` per query | Serialization conflict; the actual Qdrant 1.20.2 REST read-back has not been captured (AMB-17) |
| Recorded configuration | — | E `index_manifest.lexical_config` (tokenizer, stemmer, stopwords, k, b, term hash) and `lexical_config_hash` frozen for evaluation | S provides no recorded configuration object |

### 2.5 Dense embeddings

| Aspect | S / A4 | H / A10 / E | Assessment |
|---|---|---|---|
| Provider | Qdrant Cloud Inference, `intfloat/multilingual-e5-small` (A4 decision 2) | IIT embeddings through `EmbeddingModel` (H §3, A10, ADR-0013) | **Conflict, unresolved.** A4 states that it supersedes the IIT-embeddings assumptions of `docs/PROJECT_SPECIFICATION.md`, `docs/architecture/TARGET_ARCHITECTURE.md` and `docs/REQUIREMENTS_TRACEABILITY.md`, and leaves the sealed package (H, A10, ADR-0013, F §3) unchanged. ~~A4 supersedes the IIT-embeddings assumption for the baseline docs~~ **[corrected 2026-11-24]**: the owner record treats this as a material conflict to be resolved from the controlling approved decision; no provider is selected (AMB-05) |
| Dimension | fixed 384 | "measured dimension"; E `embedding_dim` measured at preflight | Compatible if preflight measures 384 and records it |
| Embedded text | not stated; E5 `passage: ` prefix added by Cloud Inference (S §6) | `Chunk.embed_text`; queries embedded raw | Gap: S must state that `embed_text` is sent without a manual prefix. **[superseded 2026-11-24]** owner-selected direction `AMB08-D06`: dense embedding units derived from canonical chunks, rolled up to the chunk before fusion; the embedded-input contract is still to be drafted |
| Canary | "non-secret canary result" (S §6) | `index_manifest.embedding_canary_hash char(64) NOT NULL` (five canary texts) | Compatible in intent; S should say how a hash is produced from Cloud Inference vectors |

## 3. Proposed canonical sources

The smallest change is to align **S** with the architecture, not the other way round:

* The repository records no `cii_dev_v1` collection: S §9's creation gates are unticked, and the only
  collection recorded anywhere (A4) is the temporary smoke-test collection with a `text` field. If
  that is still true on the live cluster (the owner can confirm with a read-only `GET /collections`),
  changing S now costs no rebuild.
* The architecture's payload is consumed by contracts and tests that already depend on it: F
  `RetrievalFilters`/`RetrievedChunk`/`Locator`, E `chunk_index_entry.point_id` and
  `index_manifest`, H §4.3 co-registrant filtering, citation rules V3–V5, RET-I-06, IDX-U-07,
  LIN-03, SEC-T-04. S's payload has no implemented consumer except the read-only schema
  validator's index list.

| Area | Proposed canonical source | Notes |
|---|---|---|
| Identifiers and point ID | **C §2.2**: `chunk_id` UUIDv5; `point_id = chunk_id` | Satisfies S §4's determinism goal without a new namespace constant |
| Payload field set and names | **H §4.2 `payload.v1`**, except `accession` → **`accession_number`** to match F and E | The one place where S agrees with F/E rather than H |
| Locator | **F `Locator`** | H §4.2 already points to it |
| Verbatim text and hash | **H**: `text` + `text_sha256` (= `Chunk.text_sha256`) | Required by citation rule V5 |
| Issuer scope | **H**: `issuer_ids` + `ciks` lists, mandatory filter | Required by H §4.3 and RET-I-06 |
| Dates | **H** integer `YYYYMMDD` (no time zone), unless the owner prefers S's UTC-midnight datetime | Owner decision; either works if used consistently |
| Status | **Owner decision**: one payload status enumeration added to the conventions register (H's `active`/`withdrawn`/`superseded` or S's lifecycle) | Neither current value set is canonical |
| Collection name | **H / E**: `cii_{env}_{index_id}` | Needed for one collection per chunker at M6 |
| Dense model and dimension | ~~**A4 / S**: Cloud Inference `intfloat/multilingual-e5-small`, 384, Cosine~~ **[corrected 2026-11-24]** S v1.0.1 names Cloud Inference `intfloat/multilingual-e5-small`, 384, Cosine; the provider itself conflicts with H/A10/ADR-0013 and is **not selected** (owner record 2026-11-24) | Resolve the provider conflict from the controlling approved decision first (AMB-05); the embedding granularity follows `AMB08-D06` (units) |
| Lexical configuration | **H / A10** (word, lowercase, English Snowball stemmer, English stopwords, BM25) ~~+ **S** phrase matching **if** the live read-back shows it is compatible~~; scoring serialization from the captured 1.20.2 read-back. **[superseded 2026-11-24]** owner-selected amendment direction `AMB08-D07` B: no phrase matching. Spec v1.0.1 (phrase matching required) governs until a separately approved replacement | Recorded in `index_manifest.lexical_config` |
| Provenance additions | **S**: `source_sha256`, `artifact_id` (or F's `source_artifact_id`), `parser_version`, `embedding_model` | Additive and compatible |

## 4. Smallest versioned amendment before M6

1. **`docs/infrastructure/qdrant-dev-collection-spec.v2.0.0.md`** (major version: field renames,
   point-ID rule and collection naming are non-additive; F §7 applies the same rule to
   contracts). v1.0.1 stays unchanged for audit history, as v1.0.0 was. Contents:
   * collection naming `cii_{env}_{index_id}` and one collection per index version;
   * `point_id = chunk_id`;
   * payload = H §4.2 `payload.v1` with `accession_number`, plus the S provenance fields;
     `payload_schema_version` stays `payload.v1` if the owner treats the rename as a correction of
     H, or becomes `payload.v2` otherwise (owner decision);
   * required payload indexes = the fields `RetrievalFilters` filters on plus the operational
     keys: `issuer_ids`, `ciks`, `accession_number`, `form_family`, `is_amendment`,
     `filing_date_int`, `report_period_end_int`, `fiscal_year`, `section_code`, `content_type`,
     the status field, `chunk_id`, `filing_id`, and `lexical_text` (text, BM25). Optional: `form`,
     `chunker_id` (needed only if a collection ever mixes chunkers, which A10 forbids);
   * full lexical configuration, including stemmer and stopwords, and the exact scoring
     serialization taken from a captured live read-back (**[superseded 2026-11-24]** phrase
     matching off per the owner-selected direction `AMB08-D07` B);
   * explicit dense-embedding input (`embed_text`, no manual prefix) and canary-hash procedure
     (**[superseded 2026-11-24]** by the owner-selected units direction `AMB08-D06`; the unit
     contract is still to be drafted).
2. **An ADR-0004 amendment note** (short) recording that the architecture's identity and payload
   rules are canonical for the collection. ~~and that H §3 / A10's IIT-embedding text is superseded
   by Cloud Inference~~ **[corrected 2026-11-24]**: the embedding-provider conflict is unresolved and
   must be settled from the controlling approved decision before it is written into any amendment.
   The sealed package is not edited; the next architecture revision folds the amendment in. (The
   amendment vehicle itself is open decision `AMB08-D08`.)
3. **Three owner decisions** recorded with the amendment: status-field value set; date
   representation; whether `payload_schema_version` changes. These are `AMB08-D01`, `AMB08-D02` and
   `AMB08-D03` in PR #7 and remain open.
4. **Code follow-up in the M6 indexing PR (not PR #5):** replace the validator's required-index
   list and fixtures with v2.0.0's, add stemmer/stopword checks, and capture the live 1.20.2
   read-back as a fixture.

## 5. Backward compatibility and rebuild implications

* **Today:** no data migration, provided no `cii_dev_v1` collection or points have been created
  under v1.0.1 (none is recorded in the repository; PR #5 only reads collection metadata).
* **If a v1.0.1 collection were created before the amendment:** the point IDs differ
  (`UUIDv5(ns, chunk_id)` vs `chunk_id`), several indexed fields are renamed or retyped, and the
  payload lacks `text`, so it could not be migrated in place. It would need a new collection,
  a full re-upsert from PostgreSQL and Supabase Storage (Qdrant is rebuildable, A4 decision 5),
  Cloud Inference re-embedding (token cost), and retirement of the old collection. **Recommendation:
  do not create the collection until v2.0.0 is approved.**
* **PR #4 / PR #5 code:** the preflight and the read-only validator would get a new required-index
  list and messages; `CII_QDRANT_COLLECTION`'s default would change from `cii_dev_v1` to an
  `index_id`-based name. These are small, test-covered changes for the M6 PR.
* **Evaluation:** the lexical configuration hash is a frozen field of the retrieval freeze
  (`chunking_experiments` spec); settling stemmer/stopwords before the first dev run avoids
  invalidating a freeze later.

## 6. Is the PR #5 validator acceptable as a temporary read-only validator?

**Yes, with stated limits.** It is read-only, it checks every requirement that S v1.0.1 §2 and §5
make mandatory (named dense vector `dense`, 384, Cosine; `lexical_text` text index with word
tokenizer, lowercase, phrase matching and BM25 scoring; the six required keyword indexes including
`chunk_id`; `filing_date` datetime; server version ≥ 1.20.0), and missing optional
`report_period_end` produces a warning.

Limits:

* A passing result means "conforms to S v1.0.1", **not** "ready for M6" or "conforms to H/F". It must
  not be used as an M6 readiness gate.
* Not checked because S v1.0.1 does not require them: stemmer, stopwords, absence of optional
  `issuer_id`/`artifact_id` indexes (PR #4's owner-reviewed test treats a collection without them
  as passing, which matches S §5's "only if query plans use these fields"), and the types of
  optional indexes other than `report_period_end`. These are recorded for v2.0.0, not treated as
  defects of the v1.0.1 validator.
* It accepts three BM25 `scoring` serializations (`true`, `"bm25"`, `{"type": "bm25"}`) until the
  live read-back is captured (AMB-17).

The validator is left unchanged in PR #5: no demonstrable defect against v1.0.1 was found.
Re-checked in review round 4 (2026-11-24): still unchanged, and deliberately **not** changed to the
owner-selected no-phrase direction (`AMB08-D07`), which takes effect only through a separately
approved, versioned replacement of spec v1.0.1.
