# AMB-08 — Compatibility and Rebuild Analysis

**Status:** PROPOSAL / analysis for owner decision. **AMB-08 is not resolved.** Nothing here amends
`architecture-design/v0.9.3/`, `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`, ADR-0004
(Qdrant) or ADR-0013. No collection was created, no point written, no embedding generated, no live
Qdrant request made, and no credential requested.
**Date:** 2026-11-23 · **Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18`.
**Companions:** `OWNER_DECISION_BRIEF.md`, `OPEN_DECISIONS.md` (decisions `AMB08-Dnn`),
`CANONICAL_PAYLOAD_PROPOSAL.md` (fields `Pnn`, invariants `I-nn`), `TRACEABILITY_MATRIX.md`
(abbreviations in its §1).

**Evidence levels.** **R** repo-recorded (read in this session) · **V** vendor claim cited by a repo
document, **not re-verified** (the Qdrant documentation host did not resolve from this session:
`getaddrinfo ENOTFOUND qdrant.tech`) · **L** needs live Qdrant 1.20.2 verification · **I** inference
by the author of this package.

---

## 1. Compatibility by artifact

"Conflict" means the artifact says something different from the **recommended** canonical design.
No change is made here; the right-hand column names the instrument that would carry it (D08-A).

| Artifact | Conflicts with the recommended design? | Where | Carried by |
|---|---|---|---|
| `00_CONVENTIONS_AND_GLOSSARY.md` (C) | Agrees on point ID, naming, dates, `index_id`. **Gaps:** no enum for payload status (C §3 L77 requires one); `chunker_short`, `index_version` undefined; `Environment` ∈ {dev, ci, prod} vs implemented env values | §2.2 L60–66, §3.6b L199/L216 | Conventions amendment text in the spec v2.0.0 / next revision |
| `E_DATA_MODEL.md` | Agrees (`point_id = chunk_id`, `payload.v1`, `lexical_config`, `embed_text_sha256`). **Gaps:** no column for a point-ID namespace if S's rule were kept (N-01); no stored fiscal-year label (N-02); `chunk_id` comment L981 is shorthand for C's formula | §3.6 L981, §3.9 L1125–1163 | None needed under D04-A |
| `F_MODULES_AND_CONTRACTS.md` | Agrees on `RetrievalFilters`, `Locator`, `RetrievedChunk`. **Conflicts:** §3 `EmbeddingModel` and `VectorStore.query_dense(vector: list[float])` assume client-side vectors (L346, L373); `PayloadV1` unspecified (§7 L960) | §3, §7 | D12 amendment; `PayloadV1` in the implementation PR |
| `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` | Agrees in structure; **table deltas** (accession name, added fields, dropped indexes); §3 embeddings text outdated; §5 `embed_query` outdated; `lexical_text` composition under-specified | §3 L78–85, §4.2 L100–124, §5 L156 | Supersession statement in the amendment (D03-A) |
| `B_ADRS/ADR-0010` (sealed) | Agrees on one collection per index, `point_id = chunk_id`, lexical config; context line L7 and decision text mention IIT embeddings | L7, L13–16 | Next architecture revision |
| `B_ADRS/ADR-0013` (sealed) | **Outdated** for embeddings (IIT endpoint, `IIT_EMBED_*`, canaries) | L7, L11, L14, L16 | D12; next revision. Not edited here |
| `G_INGESTION_AND_SOURCE_LIFECYCLE.md` | Agrees (`doc_status = withdrawn`, rebuild from storage) | §9.2 L589, §9.4 | None |
| `L_EVALUATION_AND_OBSERVABILITY.md`, `specs/chunking_experiments.v1.0.yaml` | Agrees; freeze fields `lexical_mode`, `lexical_config_hash`, `embedding_canary_hash` must be producible (D07, D12); `embedding_input_cap_factor` depends on the (IIT) preflight value | L §3.1, CHK L6 | D06/D12 |
| `specs/integration_preflight.v1.1.yaml` | **Outdated** for embeddings (P-EMB-01…07, `embeddings` capability flags); P-QD-02…06 create/delete temp collections | L48–55 | D12; PR #5 AMB-18 |
| `N_TEST_STRATEGY_AND_ACCEPTANCE.md` | M1 exit text "IIT chat + embeddings reachable … embedding dimension measured" (L87) outdated; `CT-03`, `LIN-03`, `IDX-U-07`, `RET-I-06` consistent | L8, L18, L32, L41–42, L55, L87 | D12 |
| `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` (S) | **Conflicts** on every area in `CANONICAL_PAYLOAD_PROPOSAL.md` §4; retained unchanged | whole | New v2.0.0 (D08-A) |
| `docs/infrastructure/qdrant-dev-collection-spec.v1.0.0.md` | Superseded by v1.0.1 for implementation detail; unchanged | — | — |
| `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md` (A4) | Approved direction (dense model, hybrid, rebuildable index). **Silent** on H/A10/A13/F; title "(D-39)" collides with the sealed D-39 (AMB-12) | L25–33, L50 | Short amendment note (D08-A); not edited here |
| `docs/PROJECT_SPECIFICATION.md`, `docs/architecture/TARGET_ARCHITECTURE.md`, `docs/REQUIREMENTS_TRACEABILITY.md` | Embeddings text superseded by A4 L50 | L116/L190, L25, L6 | Already declared superseded by A4 |
| `docs/data/DATA_MODEL.json` (baseline) | Pre-dates E (V-11); superseded by D-29 | L93–102 | None |
| PR #4 code (`cii/config.py`, `cii/preflight.py`, `tests/test_preflight.py`, `.env.example`) | Encodes S names, S index set, `cii_dev_v1` default | §11 | Implementation PR after approval |
| PR #5 code (`cii/platform/vectorstore/qdrant_schema.py`, fixtures, tests) | Same; read-only, no write path | §11 | Implementation PR after approval |

---

## 2. Point identity

### 2.1 Consistency of the two rules with each document

| Source | `point_id = chunk_id` (A) | `UUIDv5(NS_POINT, chunk_id)` (B) |
|---|---|---|
| C §2.2 L61 | **states it** | contradicts |
| E §3.9 L1156 `chunk_index_entry.point_id -- = chunk_id` | **states it** | contradicts; no column for the namespace (N-01) |
| H §4.1 L98 | **states it** | contradicts |
| A10 decision 3 L13 | **states it** | contradicts |
| F §4.7 L792 (`chunk_id` and `point_id` both carried) | consistent (equal values) | consistent (different values) — F neither forces nor forbids |
| N `CT-03` (L32), `LIN-03` (L55) | satisfied by UUIDv5 vectors of `chunk_id` | needs additional vectors and a namespace constant |
| S §4 L109–118 | contradicts | **states it**; requires a namespace "recorded in the index manifest before the first write" |

Verdict (R/I): **A is the rule consistent with C, E, H and F; B is stated only by S.** A is also the
only rule that needs no constant absent from the sealed package.

### 2.2 Worked comparison (synthetic inputs, computed locally; no service contacted)

`NS_CII = 6f1c1a52-3c0e-5b7e-9a51-0c11c2e0a000` (C §2.2 L48). Synthetic inputs:
`normalized_artifact_id = uuid5(NS_CII, "artifact:derived:none:normalized_document:" + "0"*64)`,
`chunker_id = c2_section_recursive_v1`, `char_start = 1200`, `char_end = 2480`.
S defines **no** namespace value; a placeholder `NS_POINT = 00000000-0000-5000-8000-000000000001`
is used only to show divergence.

| Quantity | Value |
|---|---|
| `chunk_id = uuid5(NS_CII, "chunk:" + normalized_artifact_id + ":" + chunker_id + ":1200:2480")` | `a8fcd6d2-e5d0-536f-988b-437e4cefafc2` (UUID version 5) |
| Re-computation on retry | identical (deterministic) |
| Rule A `point_id` | `a8fcd6d2-e5d0-536f-988b-437e4cefafc2` |
| Rule B `point_id` (placeholder namespace) | `7ca649b5-b45b-5e48-8fe1-f104a5f1da65` |
| Rules agree? | **No** |
| Same chunk text under `c3_section_paragraph_table_v1` | different `chunk_id` (the chunker is an input) |

Properties: both rules are deterministic, retry-stable and rebuild-stable (S §4's goal; `LIN-03`).
`chunk_id` already contains the chunker, so one chunker per collection (A10 L33) means no ID
collision between collections even though a chunk may be re-indexed under another `index_version`
in a different collection.

### 2.3 Consequences of each rule

| Concern | A | B |
|---|---|---|
| New constants | none | namespace + mapping version, in the manifest (E amendment) |
| `chunk_id` payload index (PR #4 `aeebe6b`, `47e7658`) | not needed (lookup by ID is native) | needed (lookup by filter) |
| IDs across PostgreSQL/Qdrant/`chunk_index_entry`/`RetrievedChunk` | one value | two values to keep mapped |
| Changing the `chunk_id` formula later | changes point IDs | changes point IDs |
| Qdrant accepts the ID | UUID strings (V, S §4) — L-07 | UUID strings |

---

## 3. Issuer identity

**Question.** Can one issuer identifier satisfy co-registrant filings and `RetrievalFilters.issuer_ids`?

**Answer: No (R/I).** Requirement chain: a joint filing has one accession and several `FILER`
sections (`filing_header_filer`, E L831–845); every catalogued filer is a `filing_issuer` row
(PK `(filing_id, issuer_id)`, E L756–768); `RetrievalFilters.issuer_ids` is mandatory and must find
the filing from **either** issuer (`min_length=1, max_length=12`, F L771; H §4.3 L128; `RET-I-06`
N L42; `IDX-U-07` N L41; the recorded Dow Inc./The Dow Chemical Company filing `0001751788-26-000147`,
N L34(b)). A single `issuer_id` can name one of them only, so the other issuer's retrieval silently
misses the filing.

Alternatives considered:

| Alternative | Verdict |
|---|---|
| **`issuer_ids` list + `ciks` list, MatchAny** (H/A10) | **Recommended.** One point per chunk; attribution = first scope issuer in request order contained in `issuer_ids`; others returned as `co_issuers` (H L128). Cost: `refresh_payload_issuers` when `filing_issuer` changes (F L239; G §9.2) |
| Single `issuer_id` (S) | Cannot represent a joint filing; rejected |
| One point per (chunk, issuer) | Breaks `point_id = chunk_id` (needs a composite ID); duplicates storage and embeddings (or vector copies); duplicate results to collapse; deletion/refresh multiplied |
| Primary `issuer_id` + `co_issuer_ids` | Filter becomes an OR over two fields (`should`), two indexes, asymmetric attribution; no benefit over a list |
| No issuer field; resolve issuers → filings in PostgreSQL and filter `filing_id MatchAny` | Credible: removes `refresh_payload_issuers` entirely. Cost: filter value lists of the order of hundreds (12 issuers × all filings in the corpus window; **not measured**, L-05/L-11), every retrieval coupled to a PostgreSQL lookup, departs from H §4.3 and A10 decision 6. Keep as a fallback only if `refresh_payload_issuers` proves operationally costly |

Notes:

* `issuer_names` is **not** positionally aligned with `issuer_ids`: it lists header filers (including
  non-catalogued CIKs) in header order, while `issuer_ids` lists only catalogued issuers (E L842
  `issuer_id … NULL when the CIK is not catalogued`; H L106–108) (N-06).
* `ciks` mirrors `issuer_ids` (same order) and is not indexed: no `RetrievalFilters` CIK filter exists.
* The payload may hold at most the filing's catalogued filers; the filter side is capped at 12 issuers
  (F L771).

---

## 4. Citation integrity and hash semantics

**Question.** Does the indexed payload need both the verbatim evidence text and the lexical text, and
what does that do to hashing and rule V5?

**Answer (R/I): for C2/C3, yes; for C1 the two strings are equal but the schema keeps both.**

Facts: for C2/C3 the embedded and lexically indexed string is `header + text` and the header is
"**never quoted**"; `text_sha256` covers the text only, `embed_text_sha256` the header + text
(H §2.1 L61). `lexical_text` is "contextual header + text for C2/C3; text only for C1" (H §4.2 L121).
V5: `sha256(evidence text) == document_chunk.text_sha256` (H L217). The quote is "the sentence of the
cited chunk … verbatim" (H §8.1 step 3). S stores only `lexical_text` and hashes it (`text_hash`,
S L57, §3.1).

| Scenario | C1 | C2/C3 | Result |
|---|---|---|---|
| S payload, `lexical_text` used as evidence text, `text_hash` as the hash | `lexical_text == text`; V5 passes | `lexical_text` contains the header; `sha256(lexical_text) ≠ text_sha256`; **V5 fails on valid data** (the "index-integrity alarm", H L217) | Broken for the chunkers M6 compares |
| S payload, header stripped at read time | needs the header length, which S does not store; fragile | same | Not specified anywhere |
| S payload, text hydrated from the chunk-set artifact | works | works | Adds an object-store dependency to every retrieval (D09-B) and contradicts H §4.2 |
| Canonical: `text` + `text_sha256` (+ `lexical_text`, `embed_text_sha256`) | passes | passes | V5 checks the quoted text against PostgreSQL |

What S's `text_hash` is: SHA-256 of `lexical_text` = `embed_text` (H definitions), i.e. **value-equal
to E's `embed_text_sha256`**, not to `text_sha256`. The reconciliation is therefore a rename, not a
loss: S's hash survives as `embed_text_sha256` (P24) and V5 uses `text_sha256` (P22). `source_sha256`
(S) stays a statement about the *original SEC bytes* (`source_artifact.sha256`), distinct from any
derived-text hash (S §3.1 L73 distinction is retained).

Cost and alternatives for storing both: see D09 (≈ 2× text bytes per point; sizing per H §4.6).

---

## 5. Collection naming — environment, chunker, index version, embedding model

| Segment | Identifies | Defined by | Changes when | Recorded in |
|---|---|---|---|---|
| `cii` | project prefix | C §6 | never | — |
| `{env}` | deployment environment sharing a cluster | `Environment` ∈ {`dev`, `ci`, `prod`} (C §3.6b L216) | a new environment is added | `CII_ENV` (C §6 L280), `integration_preflight_run.environment` |
| `{chunker_short}` | chunk-boundary and text-composition family | first segment of `chunker_id` (`c1`, `c2`, `c3`) — **definition missing**, proposed in D05 | a new chunker family | `index_manifest.chunker_id` (exact) |
| `{index_version}` | rebuild generation: `v1`, `expv1` (experiment) | **definition missing**, proposed in D05 | any change needing a new collection other than chunker/embedding (non-additive payload version, point-ID rule, lexical text composition, lexical config if re-creation is chosen) | name; `index_manifest.index_id` |
| `{embedding_alias}` | vector space: model, dimension, distance, input contract, canary | configuration entry (H §4.5 L136) | model, dimension, distance or embedding input format changes (A4 L47) | `index_manifest.embedding_model_id`, `embedding_dim`, `embedding_canary_hash` |

Relationship rules (R/I): (1) `env` is *not* part of `index_id` (C L66); the collection name adds it.
(2) The name is a routing key; exact provenance is in `index_manifest`. (3) A model change is a new
`embedding_alias` and therefore a new collection (A4 L47: "Do not mix incompatible model vectors in
the same named vector space"). (4) A chunker change is a new `chunker_id` and a new collection
(G §9.1). (5) A payload/lexical change that cannot be applied in place is a new `index_version`.

Illustrative names (**not created**): experiment indexes `cii_dev_c1_expv1_e1`, `cii_dev_c2_expv1_e1`,
`cii_dev_c3_expv1_e1`; a serving index `cii_dev_c2_v1_e1` if C2 were selected. S's `cii_dev_v1` has
one segment where C requires three and no chunker or embedding alias, so it cannot host three
chunkers (A10 L33).

Environment vocabulary: C's `dev|ci|prod` vs implemented `CII_ENVIRONMENT` ∈ {`local`, `test`,
`staging`, `production`} (PR #5 AMB-10). The `{env}` token must be defined by one mapping chosen by
the owner (D05 owner line); until then default-collection logic cannot be written.

Canary/smoke collections (ADR-0004's `cii_inference_smoke_20261123`, S §9 canary gates, preflight
P-QD-02) are not manifest-tracked indexes; a reserved prefix that cannot be a `chunker_short`
(e.g. `cii_{env}_canary_…`) prevents collisions (D05-A).

---

## 6. BM25 lexical configuration — documented versus needs live verification

| Aspect | Documented in repo | Level | Needs live 1.20.2 verification |
|---|---|---|---|
| Mode and field | `qdrant_fulltext_bm25`, `lexical_text` (S §2; H §4.1; A10 L14–15; A4 decision 3) | R | — |
| Version floor | ≥ 1.20.0 for BM25 on a full-text index (S §2 L34; VAL E-24 L155: "introduced in Qdrant 1.20, blog dated 2026-10-22") | R / V | Server version read at setup |
| Tokenizer `word`, lowercase `true` | S, H; accepted at creation with BM25 + phrase matching in the owner's smoke test (A4 L20) | R (owner-reported) | Behaviour on SEC-style tokens (`10-K`, `$1.2`, `Item 1A`, chemical names): L-02 |
| English Snowball stemmer | **Requirement** H L95, A10 L15; absent from S and from the A4 smoke index | R requirement | Parameter shape; support on a BM25 full-text index; **L-02** |
| English stopwords | same | R requirement | **L-02** |
| Phrase matching | S §2 L31 `true`; not in H/A10; accepted with word/lowercase/BM25 (A4 L20) | R | Combination with stemmer + stopwords; memory cost; **L-02, L-11** |
| BM25 scoring | enabled; **serialization conflict**: S `scoring: { type: bm25 }`, H `scoring: true`; validator accepts `true`, `"bm25"`, `{"type":"bm25"}` (PR #5 AMB-17) | R "enabled" | Creation request and read-back shape: **L-01** |
| `k = 1.2`, `b = 0.75` | H L95 "per query"; E L1136 stores `k`, `b` | R assumption | Whether configurable, where, defaults: **L-03** |
| Statistics scope | H L97 "BM25 statistics then cover the whole collection" (single shard) | R assumption | Collection-wide IDF; score stability for `LIN-03` top-10 equality: **L-04** |
| Query construction | `lexical_query(req.query_text, idx)` undefined (H §5 L158) | R gap | Which text-query form yields BM25 scores; phrase-query syntax: L-02 |
| What the smoke test proves | One synthetic point: index created, BM25 score 2.1216555 returned (A4 L20–21) | R | It does **not** show ranking, stemming, stopwords, phrase queries or multi-document IDF (A4 L23) |
| Where recorded | `index_manifest.lexical_config`, frozen `lexical_config_hash` (E L1136; CHK freeze fields) | R | Capture the verbatim read-back |

**Evidence already available without creating anything (I):** ADR-0004 records that a text index with
word tokenization, lowercase, phrase matching and BM25 scoring was created on the smoke collection.
If `cii_inference_smoke_20261123` still exists, a read-only `GET /collections/cii_inference_smoke_20261123`
by the owner would return that index's accepted parameters and **read-back shape** — the answer to
AMB-17 — with no write (O-2, §10). The collection must not be deleted for this purpose (S §1 L14).

---

## 7. Dense embeddings — approved direction versus outdated architecture text

**Approved implementation direction (R).** A4 decision 2 (L28): Qdrant Cloud Inference with
`intfloat/multilingual-e5-small`, pinned model identity, 384-dimension named vector; the IIT host's
`/v1/embeddings` returned HTTP 404 (A4 L10); local FastEmbed is the retained fallback (A4 L38). S §2/§6
specify the collection and input contract (V for the prefix behaviour). Status: A4 is "Accepted for
implementation on the feature branch; merge remains subject to PR review" (A4 L3); PR #4 is open
and draft, so the direction is **owner-directed but not merged**.

**Outdated architecture text (R).** The sealed package and baseline still describe an IIT embeddings
endpoint wherever listed in `TRACEABILITY_MATRIX.md` §6 (H §3, A10, A13, F §3, preflight, `CHK`,
N §7 M1, K §4, C §3.5, and the three `docs/` baseline files). A4 L50 supersedes only the three
baseline files. The sealed files are not edited; supersession is recorded by D08/D12.

**What changes in practice (I):**

| Topic | IIT-endpoint design | Cloud Inference design | Action |
|---|---|---|---|
| Who embeds | client calls `EmbeddingModel.embed` and upserts vectors | Qdrant embeds server-side from a text Document at upsert and at query (S §6) | D12: Document-aware `VectorStore` contract |
| Query embedding cache | LRU 512 by SHA-256 of query text + model (H L85) | no client-side vector | drop; per-query inference cost/latency measured at M6 |
| Capability flags | `embeddings.dimension`, `max_batch`, `max_input_tokens`, `silent_truncation`, `canary_hash` from IIT preflight | from the model's documented limits and a canary collection | D06/D12; L-06 |
| Input cap | `0.8 × embeddings.max_input_tokens` (H L62; CHK L6) | model limit 512 tokens (S L146, L160) ⇒ ≈ 409 estimated tokens (`ceil(chars/4)`), below C1 512 / C2 800 targets | D06: state effective sizes |
| Prefixes | none (OpenAI-compatible) | `passage: `/`query: ` added by Cloud Inference for supported E5 models (V) | no caller prefix; canary L-06 |
| Canary | five texts → vectors → SHA-256 of rounded vectors (P-EMB-07) | vectors only via read-back of a canary collection | D12-A |
| Usage accounting | `model_usage_ledger` per embedding request (ADR-0013) | Qdrant-reported inference tokens (A4 L18–19, V) | D12 |
| Data handling | IIT terms | provider-managed inference region/retention to be confirmed before non-public data (A4 L46); SEC filings are public (R) | owner step, not an AMB-08 blocker |

---

## 8. Schema versioning — the axes

| Axis | Identifier | Recorded in | Changes when | Consequence |
|---|---|---|---|---|
| Spec document | `qdrant-dev-collection-spec.vX.Y.Z` (C §6 L276) | repo | any change to the collection contract; major if non-additive | v1.0.1 stays; v2.0.0 proposed (D08-A) |
| Payload schema | `payload.vN` (D03) | every point; `index_manifest.payload_schema_version` | non-additive payload change | new `index_version` (default) |
| Contract package | `CONTRACT_VERSION` (F L412 `2.0.0`) | `cii/contracts/__init__.py` | per F §7: additive optional → minor; else major + ADR amendment | `PayloadV1` JSON Schema snapshot committed (F §7) |
| Index | `index_version` (`v1`, `expv1`) | collection name; `index_manifest.index_id` | a rebuild is required for any reason other than chunker/embedding | new collection |
| Embedding | `embedding_alias` (`e1`) | collection name; manifest model id, dim, distance, canary hash | model/dimension/distance/input contract change | new collection and re-embedding |
| Lexical config | `lexical_config_hash` | `index_manifest.lexical_config`; retrieval freeze | any text-index parameter change | after a freeze: new freeze (L §3.4) |
| Chunker | `chunker_id`, `config_hash` | `chunker_config` | chunker change | new chunks, new collection |
| Point-ID mapping | identity under D04-A | — | formula change | all point IDs change |

Rules (recommended): additive *optional* payload fields do not change `payload.vN` but bump the
contract minor version; any rename, retype, removal, new required field, or semantic change bumps
`payload.vN` and creates a new `index_version`; readers accept only versions they know and the
retriever refuses an index whose manifest version is unsupported (`INDEX_NOT_READY`); a persisted
string is never reused for a different shape.

---

## 9. Rebuild and migration strategy

### 9.1 Principles (R)

Qdrant is a rebuildable retrieval index; PostgreSQL is canonical for metadata and state; Supabase
Storage keeps originals and derived artifacts (A4 decision 5, L31; S §1 L16; G §9.4). A collection is
rebuilt from `document_chunk` + chunk-set artifacts (`ChunkTextReader`) + the embedding service:
`create → build → verify → activate`, with the previous serving index kept for rollback and
`retire` dropping the collection but keeping its manifest (H §4.4 L132; G §9.4).

### 9.2 What exists today (R, owner can confirm — L)

The repository records **no** `cii_dev_v1` collection and no collection created under S: S §9's
creation gates are unticked except design approval (S L184–197), PR #4/#5 only read collection
metadata, and the only collection recorded anywhere is ADR-0004's temporary smoke collection with a
`text` index (A4 L17, L20, L49). If that remains true, **no migration is required**. Confirm with the
read-only actions in §10 (O-1).

### 9.3 Scenarios

| # | Situation | Action |
|---|---|---|
| S0 | No collection beyond the smoke collection (expected) | None. Do **not** create `cii_dev_v1` before the decisions are approved |
| S1 | Empty `cii_dev_v1` was created under S | Leave unused, or drop it **only** with separate explicit authorization (S §9 L196; A4 L49 treat deletion as separately authorized); no data migration |
| S2 | `cii_dev_v1` holds synthetic canary points only | As S1 |
| S3 | `cii_dev_v1` holds SEC chunks written under S (forbidden before S §9 gates, L197) | New collection under the canonical schema + full re-upsert from PostgreSQL/storage. S's embedded text is unspecified, so re-embed rather than copy vectors |
| S4 | A canonical collection exists and a later change is needed | Per §9.4 |

### 9.4 Change → required action (R/I)

| Change | Re-embed? | New collection? | Notes |
|---|---|---|---|
| Metadata value (issuer lists, status flip) | no | no | `set_payload` (`refresh_payload_issuers`, F L239; G §9.2); sample-verify |
| Payload rename/retype/add, vectors and point IDs unchanged | no | optional | In-place payload overwrite and index re-creation are possible in principle (I; **L-08** for cost and behaviour). Default stays *new `index_version`* (clean audit, `LIN-03`) |
| Payload index added/removed | no | no | Create before bulk ingestion where possible (S §5); on a populated collection the re-index cost is unmeasured (L-08) |
| Text-index parameter change (stemmer, stopwords, phrase, scoring) | no | no (re-create index) | Changes `lexical_config_hash`; after the retrieval freeze, a new freeze and both results reported (L §3.4). Re-creation behaviour L-08 |
| `embed_text`/`lexical_text` composition (header template, separator, date format) | **yes** | yes | `embed_text` and `embed_text_sha256` change; chunk sets regenerate (M3) |
| Chunker change | yes | yes | `chunk_id` changes (chunker is an input) |
| Embedding model, dimension, distance or input contract | yes | yes | A4 L47; G §9.1 |
| Point-ID rule change | no, if vectors copied | yes | IDs are immutable; copying vectors needs `with_vector` read-back and a verified canary (L-06) |
| Parser/sectioner change | yes (chunks change) | yes | G §9.1 |
| SEC correction of one filing | that filing only | no | new artifact revision; new points upserted, old points deleted (G §9.2 L588) |

**Disagreement with the PR #5 proposal.** Its §5 says a v1.0.1-shaped collection "could not be
migrated in place" because point IDs, indexed field names/types and the payload text differ. Only the
**point-ID** change forces new points; renames, retypes and new indexes are payload-level operations
that need no re-embedding (I; L-08 for behaviour). The recommendation to use a new collection stays,
but for auditability and `LIN-03`, not because in-place migration is impossible.

### 9.5 Conceptual runbook (not to be executed before approval)

1. **Preconditions:** owner approvals D01–D12; spec v2.0.0 and the validator update merged; live
   checks L-01 … L-11 done on a reserved-prefix canary collection with synthetic data; H §4.6 sizing
   check passed (build aborts otherwise).
2. **`create_index`:** create the collection (named vector `dense`), create the payload indexes
   **before** any upsert, write the `index_manifest` row (`status = building`) with
   `payload_schema_version`, `lexical_config` read-back, server version.
3. **Canary:** produce `embedding_canary_hash` (D12-A); a changed hash blocks building into an
   existing index (H §3 L84; R-20).
4. **`build`:** embed + upsert, resumable via `chunk_index_entry` statuses (E L1153–1163).
5. **`verify`:** point count equals chunk count; 50 random points satisfy invariants I-01…I-14
   (`CANONICAL_PAYLOAD_PROPOSAL.md` §11); readiness `corpus_documents_ready` (G §6.5).
6. **`activate`** (serving only) in one transaction; previous serving index kept.
7. **`retire`:** drop the collection after the M6 report is frozen (H §2.2 step 8); keep the manifest.

Rollback = switch `is_serving_active` back (H §4.4). `LIN-03`: a rebuild into a new collection
reproduces the same point IDs (identity rule, D04-A) and the same top-10 for the dev subset.

### 9.6 Capacity, cost and evaluation interplay

* **Capacity (L-11).** One-node free tier, 1 GiB RAM, 4 GB disk (A4 L12; D-15). Keeping the previous
  serving index for rollback means two indexes co-reside; M6 may also hold three experiment indexes
  (H §2.2 step 2). Neither fits-or-not is measured. If the sizing check fails: stop-the-line O §4 /
  D-15 (upgrade, on-disk/quantization, smaller corpus). `text` + `lexical_text` roughly double payload
  text bytes (D09).
* **Re-embedding cost.** Tokens ≈ Σ tokens(`embed_text`) over chunks (+ canary); provider usage
  reporting is V (A4 L18–19). No corpus-scale figure is stated or estimated here.
* **Evaluation.** Gold spans use document-level offsets that "survive re-chunking" (L §4.2), so no
  dataset or gold change follows from any decision here; evaluation datasets, errata and manifests
  are not touched. Frozen fields `embedding_model_id`, `embedding_canary_hash`, `lexical_mode`,
  `lexical_config_hash`, `chunker_config_hash` (CHK) must be final before the retrieval freeze; a
  later change is a new freeze with both results reported (L §3.4).
* **Never.** Do not create `cii_dev_v1` to make a PR #5 live check pass (PR #5 live-verification
  procedure §3); do not delete the smoke collection without separate authorization.

---

## 10. Live verification plan (nothing here was executed)

The Qdrant behaviours below are **not established** by this package. They split into read-only
owner actions and separately authorized write tests.

### 10.1 Items

| ID | What must be verified | Feeds |
|---|---|---|
| L-01 | BM25 `scoring` creation request and collection-info read-back serialization on 1.20.2 (AMB-17) | D07; validator |
| L-02 | Stemmer and stopword parameter shapes; support on a BM25 full-text index; interaction with phrase matching and the `word` tokenizer; token boundaries for SEC-style strings; phrase-query form | D07 |
| L-03 | Whether BM25 `k1`/`b` are configurable (index or query time) and their defaults | D07; `lexical_config` |
| L-04 | Scope of BM25 statistics (collection-wide) and score stability across segments/rebuilds (for `LIN-03`) | D07; LIN-03 |
| L-05 | Payload index types and parameters (integer range/lookup, datetime parsing of date-only vs RFC 3339, bool, keyword on list fields with MatchAny) and their read-back shape | D02; D10; validator |
| L-06 | Cloud Inference: no double prefix; behaviour beyond 512 tokens (error vs silent truncation); determinism; usage reporting; whether an embed-only path exists; vector read-back for the canary; processing region/retention | D06; D12 |
| L-07 | UUID string point IDs accepted and returned as given | D04 |
| L-08 | Payload index create/delete and `set_payload`/`overwrite_payload` on a populated collection; whether changing text-index parameters needs drop/recreate and its cost | §9.4 |
| L-09 | Collection-name constraints; collection count/size limits on the free tier | D05 |
| L-10 | Missing-key semantics under equality, range and MatchAny filters (fail-closed status filter) | D01; D02 |
| L-11 | RAM/disk of the text index with/without phrase matching and BM25 statistics; payload with `text` + `lexical_text`; two-index co-residency (H §4.6 pilot on 5 %) | D07; D09; D10; D-15 |

### 10.2 Owner read-only actions (no write; credentials stay on the owner's machine)

| ID | Action | Answers |
|---|---|---|
| O-1 | Read-only list of collections (`GET /collections`) | S0: confirm no `cii_dev_v1` exists |
| O-2 | Read-only `GET /collections/cii_inference_smoke_20261123` **if it still exists** | L-01 (and part of L-02): accepted text-index parameters and read-back shape; capture as a fixture (AMB-17) |
| O-3 | Read-only server root and cluster resource page | server version; RAM/disk for L-11 |

PR #5's read-only `python -m cii.live_checks qdrant` already performs a collection check for the
configured name; it reports `collection_missing` for `cii_dev_v1` — expected, and not a reason to
create it (PR #5 live-verification procedure §3).

### 10.3 Proposed canary test matrix (**writes; separately authorized; synthetic data only; not executed**)

Throwaway collection with the reserved canary prefix (D05-A), deleted afterwards under explicit
authorization (S §9 L196).

| T | Test | Items |
|---|---|---|
| T1 | word + lowercase + BM25 baseline; capture read-back | L-01 |
| T2 | T1 + English Snowball stemmer + English stopwords; query inflected terms | L-02 |
| T3 | T2 + phrase matching; phrase query | L-02 |
| T4 | Integer/datetime/bool/keyword indexes; range, MatchAny, absent-key filters | L-05, L-10 |
| T5 | UUID IDs round trip | L-07 |
| T6 | Five canary texts via Cloud Inference; vectors read back; rounded-vector hash twice | L-06, D12 |
| T7 | Input beyond 512 tokens | L-06 |
| T8 | Manual vs no prefix score comparison | L-06 |
| T9 | `set_payload`/`overwrite_payload`; index drop/recreate on populated data | L-08 |
| T10 | Same synthetic data with and without phrase matching: index size/RAM | L-11 |

---

## 11. Code and test impact of the recommended options (implementation PR — **not** this PR)

Rough surface from `git grep` of S-specific names (`cii_dev_v1`, `document_status`, `accession_number`,
`filing_date`, `lexical_text`, `phrase_matching`, `report_period_end`, `chunk_id`, `point_id`,
`payload_schema`) on each head; match counts indicate surface, not edit size.

| File | PR #4 | PR #5 | Likely change after approval |
|---|---|---|---|
| `cii/config.py` | 3 | 3 | `CII_QDRANT_COLLECTION` default `cii_dev_v1` → `cii_{env}_{index_id}` derivation (D05) |
| `cii/preflight.py` | 31 | 11 | `_REQUIRED_KEYWORD_INDEXES`/`_REQUIRED_DATETIME_INDEXES` → canonical set (D02/D04/D10); stemmer/stopwords checks (D07) |
| `cii/platform/vectorstore/qdrant_schema.py` | — | 14 | `REQUIRED_KEYWORD_INDEXES`, `REQUIRED_DATETIME_INDEXES`, `SPEC_VERSION`, expected schema |
| `tests/test_preflight.py` | 20 | 20 | required-index fixtures and messages |
| `tests/unit/platform/test_qdrant_schema.py` | — | 25 | schema cases |
| `tests/unit/platform/test_qdrant_client.py` | — | 8 | fixtures |
| `tests/fixtures/qdrant/*.json` (2 collection fixtures, README) | — | 9 + 9 + 2 | regenerate from the live read-back (AMB-17) |
| `tests/fakes/qdrant_http.py`, `tests/helpers.py`, `tests/contract/test_vector_store_inspector_conformance.py`, `tests/unit/test_live_checks.py` | — | 2 / 1 / 2 / 1 | follow the above |
| `.env.example`, `docs/PROJECT_SPECIFICATION.md` | 1 / 1 | 1 / 1 | `.env.example` default; spec text already superseded (A4 L50) |
| New (not present) | — | — | `PayloadV1` contract and JSON Schema snapshot (F §7); enum registration (D01); UUIDv5 helpers and `CT-03` vectors; fiscal-year function (D11) |

**Is the PR #5 read-only validator acceptable meanwhile?** Yes, with the limits PR #5 states (code
read): it validates S v1.0.1 §2/§5 only, does not check stemmer/stopwords, and a pass means
"conforms to S v1.0.1", not "ready for M6". Under every outcome of D02/D04/D10 its required-index list
changes, so it must **not** be used as an M6 readiness gate. No defect against v1.0.1 was found.
