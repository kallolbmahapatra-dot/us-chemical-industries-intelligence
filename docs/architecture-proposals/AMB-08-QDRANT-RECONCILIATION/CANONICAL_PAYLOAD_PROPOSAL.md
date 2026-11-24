# AMB-08 — Canonical Payload and Collection Proposal (revision 3)

**Status:** Historical proposal retained as technical analysis, not an approved or current
implementation contract. D01–D05, the high-level D06 dense-unit direction, D07 no-phrase direction,
D08-A drafting authority and D12-R have owner-selected outcomes; the detailed D06 contract and formal
D07 amendment remain open. Earlier one-input-per-chunk and E5/Cloud-Inference assumptions below are
superseded as current design direction. Provider-specific measurements remain conditional evidence.
It does not amend
`architecture-design/v0.9.3/`, `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`, ADR-0004
or ADR-0013, and no collection was created, no point written, no embedding generated, and no Qdrant
service contacted.
**Date:** 2026-11-23 (revision 3) · **Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18`.

**Abbreviations.** `S` spec v1.0.1 · `H` retrieval architecture · `E` data model · `F` contracts ·
`C` conventions · `A10` sealed ADR-0010 · `A4` `docs/decisions/ADR-0004…` (full list:
`TRACEABILITY_MATRIX.md` §1); vendor statements `CI-n`, `QD-n` are in `EVIDENCE_LOG.md` E2.
**Evidence levels:** **R** repo-recorded · **D** vendor-documented, read this session at a pinned
commit, not observed on the owner's cluster · **M** measured locally · **V** vendor claim cited by a
repo document, not re-read · **L** needs live Qdrant 1.20.2 verification · **I** inference.

**Revision 3 changes.** Status vocabulary no longer says "Settled" (nothing is approved);
conformance with PR #5 at `660f08f` and the v1.0.1 validator outcome are in
`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §12.

**Revision 2 changes.** Lexical parameters follow D07's revised recommendation (no phrase matching);
`k`/`b` are query-time and named `k` (QD-4); the dense cap is a tokenizer-aware 500-token limit
(D06b); `fiscal_year` follows rule D11-A1; invariants I-15 and I-16 added.

**Decision-status column.** *Baseline-required* = required by the controlling baseline or an
owner-accepted document, with no alternative inside the architecture; where it differs from or adds
to spec v1.0.1 it still takes effect **only through an owner-approved amendment of S** (D08, R14);
*A4 direction* = follows ADR-0004 (accepted for implementation) and agrees with S; *Rec* =
recommended, owner confirms; **OPEN-Dnn** = owner chooses. "Canonical" in this document means the
**proposed** canonical design; nothing here is approved, and spec v1.0.1 remains the only approved
collection contract.

## 1. Collection-level configuration

| Setting | Canonical value | Source | Status |
|---|---|---|---|
| Collection name | **OWNER-SELECTED D05-A:** `cii_prod_{index_id}`; `index_id = {chunker_short}_{index_version}_{embedding_alias}` (three segments); one collection per index | C §2.2 L66, §6 L274; H §4.1 L93; A10 decision 3 | Owner decision 2026-11-24; implementation waits for approved spec amendment |
| Point ID | `chunk_id` (UUIDv5, C §2.2 L60) | C §2.2 L61; H §4.1 L98; A10 decision 3; E L1156 | **OPEN-D04** (Rec A) |
| Dense vector | named `dense`, size **384**, distance **Cosine** | A4 decision 2; S §2 L23–26; E `embedding_dim` is *measured*: recorded as 384 read back from the collection (R8) | A4 direction |
| Dense provider / model | **Unresolved.** Sealed baseline references IIT embeddings; PR #4 ADR-0004 records Qdrant Cloud Inference with E5-small as an accepted-for-implementation direction on its feature branch | ADR-0010, ADR-0013, F §3, H §3; PR #4 ADR-0004; owner record PR #8 | No provider selected; resolve authority before provider-specific unit contract or embedding operations |
| Lexical | `qdrant_fulltext_bm25` full-text payload index on `lexical_text` | A4 decision 3; D-17; A10 L14–15; S §2 | A4 direction; parameters **OPEN-D07** (Rec B) |
| Sparse vector | none in `qdrant_fulltext_bm25` mode (`qdrant_sparse_idf` fallback only, H §4.1 L95) | H §4.1 | Baseline-required |
| Shards / replicas | 1 / 1 | H §4.1 L97 | Baseline-required (single-node tier) |
| Storage / quantization | `on_disk` and int8 only if the H §4.6 sizing check requires; no HNSW tuning without measurement | H §4.1 L96, §4.6; S §8 L173 | Baseline-required |
| Server version | ≥ 1.20.0 required for BM25 on a full-text index; re-read at setup (observed 1.20.2) | S §2 L34; A4 L12 | Baseline-required (R); version captured at setup (L) |
| Distance enum | `cosine` | C §3.6b L218 | Baseline-required |

## 2. Point structure

Canonical chunks remain the citation/evaluation unit and D04-A selects `point_id = chunk_id`.
D06 derives one or more dense units from each canonical chunk; unit hits roll up to the canonical
chunk before chunk-level fusion/deduplication. The physical carrier for those units is unselected.
The earlier one-point/one-dense-input and Cloud-Inference Document assumptions are not current
requirements. `index_id` is *not* repeated in the payload (it is the collection).

## 3. Canonical payload table

Columns: **Req** (Required/Optional) · **Source** (canonical source of the value) · **Index**
(filter/index requirement under the recommended D10-B set) · **Purpose** · **Compat** (compatibility
concerns against S, H, F/E) · **Status**.

### 3.1 Identity, version, status

| # | Field | Type | Req | Source | Index | Purpose | Compat | Status |
|---|---|---|---|---|---|---|---|---|
| P01 | `payload_schema_version` | string | Required | `index_manifest.payload_schema_version` (E L1137) | none | Guard against reading an unsupported shape; fail closed | S: `1.0.1`; H/E: `payload.v1`. F §7 treats `payload.v1` as a persisted-schema label | **OPEN-D03** (Rec `payload.v1`) |
| P02 | `chunk_id` | UUID string | Required | `document_chunk.chunk_id` (E L981; C §2.2 L60) | none (equals the point ID under D04-A) | Self-describing payload; join key to PostgreSQL | S types it "string" and requires a keyword index (S §5, PR #4 `aeebe6b`) *because* S's point ID ≠ `chunk_id`; redundant under D04-A. H indexes it | Rec (D04/D10) |
| P03 | `filing_id` | UUID string | Required | `filing.filing_id` (E L686) = `uuid5(NS_CII,"filing:"+accession)` (C L54) | none (1:1 with `accession_number`) | Hydrate `FilingRef` by primary key; target of `refresh_payload_issuers(filing_ids)` (F L239) | S lacks it. H indexes it; the index is redundant with `accession_number` | Rec (D10) |
| P04 | `doc_status` | keyword | Required | derived from `document_chunk.status` (`DerivedRowStatus`), `filing.sec_presence`, quarantine (C L120, L199; G §9.2 L589) | **keyword, required** (always filtered, allow-list) | Retrieval eligibility; fail-closed | S: `document_status` ∈ {staged, indexable, superseded, quarantined}; H: `doc_status` ∈ {active, withdrawn, superseded}; neither enum is in C §3 | **OPEN-D01** (Rec A) |

### 3.2 Issuer scope (co-registrant support)

| # | Field | Type | Req | Source | Index | Purpose | Compat | Status |
|---|---|---|---|---|---|---|---|---|
| P05 | `issuer_ids` | list of UUID strings, ≥ 1, unique | Required | all `filing_issuer.issuer_id` rows of the filing (E L756–768) | **keyword (MatchAny), required** | Mandatory issuer scope; a joint filing is found from either issuer (H §4.3 L128; F L771; `RET-I-06`, `IDX-U-07`) | S's single `issuer_id` **cannot** represent a joint filing. Refreshed by `IndexService.refresh_payload_issuers` when `filing_issuer` changes (F L239; G §9.2) | Baseline-required (needs D08) |
| P06 | `ciks` | list of `cik10`, same length and order as `issuer_ids` | Required | `filing_issuer.cik` | none (no `RetrievalFilters` CIK filter) | Diagnostics, display, ops | S: single `cik` keyword-indexed (S §5). H indexes `ciks`; no consumer found (N-07) | Baseline-required field / Rec no index (D10) |
| P07 | `issuer_names` | list of strings | Optional | `filing_header_filer.conformed_name` ordered by `ordinal` (E L831–845) | none | Display; header text source | **Not positionally aligned with `issuer_ids`**: header filers include non-catalogued CIKs, `issuer_ids` only catalogued ones (N-06). S lacks it | Rec |
| P08 | `archive_cik` | `cik10` | Required | `filing.archive_cik` (verified only; E L685+) | none | Builds/validates SEC URLs (V4; G §2.1) | S lacks it (S has one `source_url`) | Baseline-required |

### 3.3 Filing identity and dates

| # | Field | Type | Req | Source | Index | Purpose | Compat | Status |
|---|---|---|---|---|---|---|---|---|
| P09 | `accession_number` | string, `NNNNNNNNNN-YY-NNNNNN` | Required | `filing.accession_number` | **keyword, required** | `accessions` filter; select a filing's points | H's table calls it `accession`; F, E, S and `Citation` use `accession_number` (C §2.1's `accession` is a *form* label) | Rec (rename vs H) |
| P10 | `form` | string, as reported | Required | `filing.form` | none (no consumer filters on `form`) | Display; `Citation.form` | S and H both index it | Rec (D10) |
| P11 | `form_family` | keyword | Required | `filing.form_family` (C L116) | **keyword, required** | `form_families` filter | S lacks it | Baseline-required |
| P12 | `is_amendment` | bool | Required | `filing.is_amendment` (suffix `/A`, C L38) | **bool, required** | `include_amendments` filter | S lacks it | Baseline-required |
| P13 | `filing_date_int` *(Option A)* / `filing_date` *(Option B)* | integer `YYYYMMDD` / RFC 3339 UTC datetime at 00:00:00Z | Required | `filing.filing_date` (`date`, C L245) | **integer range / datetime range, required** | `filing_date_from/to` | H: `filing_date_int`; S: `filing_date` datetime. PR #4/#5 validator and fixtures encode Option B | **OPEN-D02** (Rec A) |
| P14 | `report_period_end_int` *(A)* / `report_period_end` *(B)* | integer / datetime; **key absent** when null | Optional | `filing.report_date` (NULL when SEC value is empty, C L246) | **same type as P13, required** | `report_period_from/to` | S marks the index optional; F's contract field exists, so the index is required | **OPEN-D02** (Rec A) |
| P15 | `fiscal_year` | integer; **key absent** when not derivable | Optional | **derived** at index time by rule D11-A1 from `filing.form_family`, `filing.report_date` and the verified header's `filing_header_filer.fiscal_year_end_mmdd`; never written back to PostgreSQL (no new canonical source, R11) | **integer, required** | `fiscal_years` filter (periodic reports only; null for 8-K, exhibits of 8-Ks, transition reports, ambiguous cases) | H: indexed, "conventions §4 label" but no stored source (N-02); S lacks it | **OPEN-D11** (Rec A1) |

### 3.4 Section and chunk descriptors

| # | Field | Type | Req | Source | Index | Purpose | Compat | Status |
|---|---|---|---|---|---|---|---|---|
| P16 | `section_code` | keyword, e.g. `10K.ITEM_1A` | Required | `document_section.section_code` = `Locator.section_code` (H §1.2 L31–34) | **keyword, required** | `section_codes` filter | S: `section` = label like `"Item 1A"` — incompatible vocabulary | Baseline-required |
| P17 | `content_type` | keyword ∈ `narrative`/`table`/`mixed` | Required | `document_chunk.content_type` (C L133) | **keyword, required** | `content_types` filter | S lacks it | Baseline-required |
| P18 | `chunker_id` | keyword | Required | `document_chunk.chunker_id` | none (one chunker per collection, A10 L33) | Verify guard; provenance | S: `chunker_version` (different semantics: version of chunker vs identity incl. version) | Rec (D10) |
| P19 | `normalized_artifact_id` | UUID string | Required | `document_chunk.normalized_artifact_id` (F L756–761) | none | Basis of `locator` offsets (S §3.2 L95); `Recall@k` "same normalized artifact" (L §5 L117) | S's single `artifact_id` is ambiguous between original and normalized (S L55). **New vs H** | Rec (D10) |
| P20 | `locator` | object = F `Locator` | Required | `Locator` (F L743–746): `section_code`, `section_title`, `heading_path`, `anchor_id`, `page_hint` (string), `table_index`, `char_start`, `char_end`, `crosses_section` | none | Citation anchors, display, offsets | S shape `{locator_version, section, page(int), anchor, char_start, char_end}` is incompatible; no separate `locator_version` (P01 governs). `section_title`/`heading_path` live **only** here | Baseline-required (needs D08); duplicates dropped (D10) |

### 3.5 Text and integrity

| # | Field | Type | Req | Source | Index | Purpose | Compat | Status |
|---|---|---|---|---|---|---|---|---|
| P21 | `text` | string, verbatim chunk text, **no header** | Required | `ChunkText.text` (F L763–764) | none | The only text ever quoted (`quote_excerpt`, H §8.1); V5 input | **Missing in S.** For C2/C3 `lexical_text` carries a header and cannot be quoted | **OPEN-D09** (Rec A: store) |
| P22 | `text_sha256` | 64 lowercase hex | Required | `document_chunk.text_sha256` (E L992) | none | V5 `CITATION_TEXT_HASH_MISMATCH`; K T-16; `SEC-T-04` | S's `text_hash` hashes `lexical_text` (different value for C2/C3) | Baseline-required |
| P23 | `lexical_text` | string = `embed_text` byte-for-byte | Required | `ChunkText.embed_text` (F L763–764) | **full-text, BM25 (`qdrant_fulltext_bm25`), required** | Lexical retrieval; never quoted. Written explicitly: Cloud Inference does not store its input (CI-6, R7) | S: same name, different meaning (S: "normalized chunk text"); H §4.2 L121 = header + text for C2/C3, text for C1 | Baseline-required field; params **OPEN-D07**; composition **OPEN-D06** |
| P24 | `embed_text_sha256` | 64 lowercase hex | Required | `document_chunk.embed_text_sha256` (E L993) | none | Integrity of `lexical_text`/embedded text in `verify`; carries S's `text_hash` under a correct name | S `text_hash` ≙ this field (value-equal, R3). Not in H's payload table | Rec (ratify D08) |

### 3.6 SEC URLs

| # | Field | Type | Req | Source | Index | Purpose | Compat | Status |
|---|---|---|---|---|---|---|---|---|
| P25 | `sec_document_url` | `ArchiveUrl` | Required | the chunk's document (primary, EX-99, EX-13): `source_artifact.sec_source_url`; must equal `SecUrls` output for `archive_cik` (V4) | none | Citation link (H §8.1 step 4) | S: one `source_url`. V4 compares against registry-derived URLs, so payload URLs are a convenience, not a V4 prerequisite | Baseline-required (H) |
| P26 | `sec_filing_index_url` | `ArchiveUrl` | Required | `filing.sec_filing_index_url` (E L685+) | none | Citation link (always attached, H §8.1 step 4) | S lacks it | Baseline-required (H) |

### 3.7 Provenance echoes (S-only; recommended **omitted**, D10 E1)

| # | Field | Type | Req | Canonical source | Compat / reason |
|---|---|---|---|---|---|
| P27 | `source_artifact_id` | UUID string | Optional | `document_chunk.source_artifact_id` | S `artifact_id`; PostgreSQL canonical |
| P28 | `source_sha256` | 64 hex | Optional | `source_artifact.sha256` of the **original** SEC bytes | S requires; PostgreSQL canonical; lineage recomputed from storage (LIN-01) |
| P29 | `parser_version` | string | Optional | `document_section.parser_version` | S requires; PostgreSQL canonical |
| P30 | `embedding_model` | string | Optional | `index_manifest.embedding_model_id` | Constant per collection (A4 L47); S requires |

**Row count:** 26 recommended fields (P01–P26) + 4 optional echoes. Under the recommended
set, **11 payload indexes** exist (§6).

## 4. Fields of S not carried over, and how each maps

| S field (L) | Canonical | Note |
|---|---|---|
| `lexical_text` (L46) | P23 | Same name; **meaning pinned** to `embed_text` |
| `chunk_id` (L47) | P02 | Not indexed under D04-A |
| `issuer_id` (L48) | P05 `issuer_ids` | List; retired |
| `cik` (L49) | P06 `ciks` | List; retired |
| `accession_number` (L50) | P09 | Unchanged |
| `form` (L51) | P10 | Not indexed |
| `filing_date` (L52) | P13 | D02 |
| `report_period_end` (L53) | P14 | D02 |
| `section` (L54) | P16 `section_code` | Vocabulary change |
| `artifact_id` (L55) | P19 `normalized_artifact_id` (+ optional P27) | Disambiguated |
| `source_sha256` (L56) | P28 (optional) | D10 E1/E2 |
| `text_hash` (L57) | P24 `embed_text_sha256` | Hash of `lexical_text`; **not** V5's hash |
| `source_url` (L58) | P25 + P26 | Two URLs |
| `locator` (L59) | P20 | F `Locator` |
| `parser_version` (L60) | P29 (optional) | D10 |
| `chunker_version` (L61) | P18 `chunker_id` | Identity includes version |
| `embedding_model` (L62) | P30 (optional) | D10 |
| `payload_schema_version` (L63) | P01 | D03 |
| `document_status` (L64) | P04 `doc_status` | D01 |

## 5. Deltas of this proposal against H §4.2 `payload.v1`

| Delta | Reason |
|---|---|
| `accession` → `accession_number` (P09) | F/E/S/`Citation` name; no other doc uses `accession` as a field |
| Added `normalized_artifact_id` (P19) | Offset basis; `Recall@k` match key; S `artifact_id` ambiguity |
| Added `embed_text_sha256` (P24) | S's hash of `lexical_text`, correctly named; verifies `lexical_text` |
| Indexes dropped vs H: `chunk_id`, `filing_id`, `ciks`, `form`, `chunker_id` | No `RetrievalFilters` consumer, or redundant (D10-B) |
| Top-level `section_title`, `heading_path` not stored | Single-sourced in `locator` (F `Locator` carries both) (D10) |
| `doc_status` enum registered in C §3 | C §3 requires every enum in the register (D01) |
| `issuer_names` not positionally aligned with `issuer_ids` | Clarification of an H ambiguity (N-06) |
| `payload_schema_version` string | D03 |

If D03-A is chosen the amendment must state that this document's table **supersedes** H §4.2 and
list the deltas above.

## 6. Filters and required indexes

`RetrievalFilters` (F L770–777) map one-to-one onto Qdrant `must` conditions (H §4.3 L128: `MatchAny`
for lists, `Range` for dates and years):

| `RetrievalFilters` field | Payload field | Condition | Index type (D10-B) |
|---|---|---|---|
| `issuer_ids` (required, 1–12) | `issuer_ids` | MatchAny | keyword |
| `form_families` | `form_family` | MatchAny | keyword |
| `include_amendments = false` | `is_amendment` | `== false` | bool |
| `filing_date_from/to` | P13 | Range, both bounds inclusive | integer range (A) / datetime (B) |
| `report_period_from/to` | P14 | Range, inclusive | same as P13 |
| `fiscal_years` | `fiscal_year` | MatchAny | integer |
| `section_codes` | `section_code` | MatchAny | keyword |
| `content_types` | `content_type` | MatchAny | keyword |
| `accessions` | `accession_number` | MatchAny | keyword |
| *(always)* | `doc_status` | `== "active"` (allow-list; D01) | keyword |
| *(lexical query)* | `lexical_text` | BM25 text query | full-text, BM25 |

**Required payload indexes (D10-B): 11** — the ten filter rows above plus `lexical_text`. Created
**before** bulk upsert (S §5 L122). Not indexed: `chunk_id`, `filing_id`, `ciks`, `form`,
`chunker_id` (H lists them). Documented index types (QD-8): `keyword`, `integer` (lookup and range
both on by default), `bool`, `datetime`, `text`, `uuid`; Match Any is documented on `keyword` and
`integer` payloads (QD-10), hence `issuer_ids` as keyword (a `uuid` index would save memory, but Match
Any on it is **L-05**). How the collection-info endpoint reports each index is **L-05**; the read-only
validator must be updated from the live read-back (PR #5 AMB-17).

Missing-key semantics: a point without `report_period_end_*`/`fiscal_year` is not matched by a
range/equality filter on that field (consistent with SQL `NULL`); a point without `doc_status` is
excluded by `== "active"` (fail-closed). The documentation implies both (a condition needs at least
one stored value to match; `IsEmpty` matches a missing key; QD-10, QD-11), but they remain **L-10**
and must be asserted by a live test before M6 relies on them.

## 7. Text and hash semantics

Definitions (all hex lowercase SHA-256 of UTF-8 bytes):

| Name | Hashes | Equals | Used by |
|---|---|---|---|
| `text` | — | the verbatim, NFKC-normalized chunk text (H §1.1 L22), no header | quote source |
| `text_sha256` | `text` | `document_chunk.text_sha256` = `Chunk.text_sha256` | **V5**, K T-16, `SEC-T-04` |
| `embed_text` | — | C1: `text`; C2/C3: `header + SEP + text` (D06) | embedding input **and** `lexical_text` |
| `embed_text_sha256` | `embed_text` as supplied by the caller, **without** any provider-added `"passage: "` prefix | `document_chunk.embed_text_sha256` (E L993) | `IndexService.verify`; replaces S's `text_hash` |
| `source_sha256` | original SEC bytes | `source_artifact.sha256` of the original artifact | LIN-01 (recomputed from storage), not a payload requirement |

Rules:

1. **V5 hashes the quoted `text`** and compares with the **PostgreSQL** `document_chunk.text_sha256`,
   not with the payload copy; an attacker who edits both payload `text` and `text_sha256` is still
   caught (K T-16).
2. **`lexical_text` is never an evidence source.** For C2/C3 it contains the header (H §2.1 L61), so
   `sha256(lexical_text) ≠ text_sha256`; using it as evidence would make V5 fail on valid data (the
   "index-integrity alarm", H L217). Under S, which has no verbatim field, V5's input is undefined.
3. `lexical_text ≡ embed_text` by H's definitions (H §2.1, §4.2 L121); the canonical rule makes this
   byte equality so one hash (`embed_text_sha256`) covers both.
4. Hash computation uses the stored normalized strings exactly; no newline or Unicode re-normalization
   after storage.

## 8. Locator object

F's `Locator` (L743–746), stored as the `locator` object: `section_code`, `section_title`,
`heading_path`, `anchor_id`, `page_hint` (string, labelled approximate), `table_index`, `char_start`,
`char_end` (zero-based offsets into the **normalized** artifact `normalized_artifact_id`, start
inclusive, end exclusive, `0 ≤ char_start < char_end`), `crosses_section`. E's JSONB comment for
`document_chunk.locator` (L995) omits `section_title`, `char_start`, `char_end` because those live in
other columns there; the payload carries the full `Locator`. Do not invent a `page` integer (S §3.2
L97 "null is preferable to unsupported precision" is retained as `page_hint = null`).

## 9. Lexical configuration (canonical logical form)

Mode `qdrant_fulltext_bm25` on `lexical_text`. Parameters and their status:

| Parameter | Canonical | Evidence | Status |
|---|---|---|---|
| tokenizer | `word` | R (S, H, A4 L20); D default (`full-text-search.md` L66) | Baseline-required |
| lowercase | `true` | R (S, H, A4 L20); D default | Baseline-required |
| stemmer | `{type: "snowball", language: "english"}` | R requirement (H L95, A10 L15); D shape (QD-3); acceptance on 1.20.2 **L-02** | OPEN-D07 |
| stopwords | `"english"` | R requirement; D shape (QD-3); **L-02** | OPEN-D07 |
| phrase matching | **omitted** (Rec D07-B); `true` under D07-A | R (S L31, A4 L20); D: independent of BM25, serves only the Phrase Match filter (QD-2) | **OPEN-D07** |
| BM25 scoring | request `{type: "bm25"}` (`true` is equivalent, QD-1); record the **verbatim read-back** | R "enabled"; D request forms; read-back **L-01** | OPEN-D07 |
| `k`, `b` | query-time, `k = 1.2`, `b = 0.75` (H §4.1; documented defaults); the parameter is named `k`, not `k1` | D (QD-4) | Documented (D); values frozen with the lexical config |

Record in `index_manifest.lexical_config` (E L1136) a canonical-JSON object (C §2.2 `canonical_json`)
holding the settings, **the verbatim `payload_schema.lexical_text` read-back**, the query-time `k`
and `b` used by the retriever, and the server version; `lexical_config_hash =
sha256(canonical_json(that object))` is the frozen field of the retrieval freeze (`CHK`
`experiment.freeze.frozen_fields`). Illustrative shape (values are placeholders, **not** captured
from any server):

```json
{
  "mode": "qdrant_fulltext_bm25",
  "field": "lexical_text",
  "tokenizer": "word",
  "lowercase": true,
  "stemmer": "<as read back>",
  "stopwords": "<as read back>",
  "phrase_matching": "<as decided in D07>",
  "scoring": "<verbatim read-back>",
  "query_time": {"k": 1.2, "b": 0.75},
  "qdrant_server_version": "<as read at setup>"
}
```

## 10. Dense configuration

Named vector `dense`; size 384; Cosine; model `intfloat/multilingual-e5-small` through Qdrant Cloud
Inference. The caller supplies `embed_text` (documents) and the raw query text as `Document.text`
and adds **no** `"passage: "`/`"query: "` prefix: the proxy adds it for E5 models and leaves an existing
one unchanged (S §6 L148–151; CI-2, CI-3, D; canary **L-06**).

**Cap (D06b-T1, recommended).** Actual XLM-R tokens of `embed_text`, counted with the pinned
tokenizer (`EVIDENCE_LOG.md` E1.1), ≤ **500** = 512 − 2 special − 2 prefix − 8 margin; for C2/C3 the
header is capped at 64 tokens, leaving 436 for text. The provider truncates over-length input
silently (CI-4), so the cap is enforced by the chunker, not by the service. This replaces H §2.1
L62's `0.8 × embeddings.max_input_tokens` from the IIT preflight, which admits table chunks of about
675 actual tokens (N-14).

Vector dimension is recorded in `index_manifest.embedding_dim` as read back (384); a mismatch fails
the upsert (CI-5) and raises `EMBED_DIM_MISMATCH` (H §3 L83).

## 11. Verification invariants for `PayloadV1` and `IndexService.verify`

Pure checks a validator/`verify` sample can run against PostgreSQL (H §4.4 L132: 50 random points):

| # | Invariant |
|---|---|
| I-01 | `payload_schema_version` equals the manifest's, and is a supported value |
| I-02 | `chunk_id` equals the point ID (D04-A) |
| I-03 | `issuer_ids` non-empty and unique; each is a `filing_issuer` row of `filing_id`; `len(ciks) == len(issuer_ids)` and `ciks[i]` is `issuer_ids[i]`'s CIK |
| I-04 | `accession_number` matches `^[0-9]{10}-[0-9]{2}-[0-9]{6}$`; `filing_id == uuid5(NS_CII, "filing:" + accession_number)` |
| I-05 | `archive_cik` ∈ the filing's header-filer CIKs; both URLs start with `https://www.sec.gov/Archives/edgar/data/{int(archive_cik)}/{accession_nodash}/` (mirrors E `ck_archive_url_cik`) |
| I-06 | `sha256(text) == text_sha256 == document_chunk.text_sha256` |
| I-07 | `sha256(lexical_text) == embed_text_sha256 == document_chunk.embed_text_sha256` |
| I-08 | C1: `lexical_text == text`; C2/C3: `lexical_text == header + SEP + text` (D06) |
| I-09 | `locator.section_code == section_code`; `locator.char_start/char_end` equal the chunk's columns; `0 ≤ char_start < char_end` |
| I-10 | Date fields are valid calendar dates in the chosen encoding; `report_period_end*` absent or valid |
| I-11 | `doc_status` is a registered value; retrieval admits only the eligible value |
| I-12 | `normalized_artifact_id` equals `document_chunk.normalized_artifact_id` |
| I-13 | `chunker_id` equals the manifest's; `form_family` matches `form`; `is_amendment == form.endswith("/A")` |
| I-14 | `content_type` ∈ `ChunkContentType` |
| I-15 | `fiscal_year` equals rule D11-A1 recomputed from PostgreSQL (absent when the rule yields null) |
| I-16 | Actual tokens of `lexical_text` (= `embed_text`) under the pinned tokenizer ≤ 500 (D06b-T1); checked for every chunk at M3, sampled in `verify` |

## 12. Illustrative example (synthetic — not computed, not SEC data)

A C2 chunk of a joint filing, recommended options (D01-A, D02-A, D03-A, D04-A, D10-B/E1). IDs and
hashes are placeholders.

```json
{
  "id": "<point_id == chunk_id>",
  "vector": { "dense": "<Document: embed_text, model intfloat/multilingual-e5-small>" },
  "payload": {
    "payload_schema_version": "payload.v1",
    "chunk_id": "<uuid>",
    "filing_id": "<uuid>",
    "doc_status": "active",
    "issuer_ids": ["<uuid-1>", "<uuid-2>"],
    "ciks": ["0000000001", "0000000002"],
    "issuer_names": ["Example Chem Parent Inc.", "Example Chem Operating Co."],
    "archive_cik": "0000000001",
    "accession_number": "0000000001-26-000001",
    "form": "10-Q",
    "form_family": "10-Q",
    "is_amendment": false,
    "filing_date_int": 20261104,
    "report_period_end_int": 20260930,
    "fiscal_year": 2026,
    "section_code": "10Q.P2_ITEM_1A",
    "content_type": "narrative",
    "chunker_id": "c2_section_recursive_v1",
    "normalized_artifact_id": "<uuid>",
    "locator": { "section_code": "10Q.P2_ITEM_1A", "section_title": "Risk Factors",
                 "heading_path": [], "anchor_id": null, "page_hint": null,
                 "table_index": null, "char_start": 1200, "char_end": 2480,
                 "crosses_section": false },
    "text": "<verbatim chunk text, no header>",
    "text_sha256": "<sha256(text)>",
    "lexical_text": "<header>\n\n<verbatim chunk text>",
    "embed_text_sha256": "<sha256(lexical_text)>",
    "sec_document_url": "https://www.sec.gov/Archives/edgar/data/1/000000000126000001/<document>",
    "sec_filing_index_url": "https://www.sec.gov/Archives/edgar/data/1/000000000126000001/0000000001-26-000001-index.html"
  }
}
```

Under D02-B the two date fields would instead be `"filing_date": "2026-11-04T00:00:00Z"` and
`"report_period_end": "2026-09-30T00:00:00Z"`; under D01-C `doc_status` would be `document_status`
with value `indexable`.
