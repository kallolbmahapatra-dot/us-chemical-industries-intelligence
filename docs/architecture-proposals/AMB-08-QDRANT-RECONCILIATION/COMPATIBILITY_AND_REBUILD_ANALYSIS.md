# AMB-08 — Compatibility and Rebuild Analysis (revision 4)

**Status:** Historical compatibility analysis retained as evidence, not an approved/current
implementation contract. D01–D05, high-level D06 dense-unit direction, D07 no-phrase direction,
D08-A drafting authority and D12-R have owner-selected outcomes. D06's detailed contract and D07's
formal amendment remain open. E5/Cloud-Inference measurements are conditional evidence only; the
provider remains unresolved. Nothing here amends
`architecture-design/v0.9.3/`, `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`, ADR-0004
(Qdrant) or ADR-0013. No collection was created, no point written, no embedding generated, no live
Qdrant request made, and no credential requested.
**Date:** 2026-11-23 (revision 4) · **Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18` ·
**Implementation reviewed:** PR #5 head `660f08f91a007cb23ac5d695b2fe1fdca17030e3` (read only).
**Companions:** `OWNER_DECISION_BRIEF.md`, `OPEN_DECISIONS.md` (decisions `AMB08-Dnn`),
`CANONICAL_PAYLOAD_PROPOSAL.md` (fields `Pnn`, invariants `I-nn`), `TRACEABILITY_MATRIX.md`
(abbreviations in its §1), `EVIDENCE_LOG.md` (vendor statements `CI-n`, `QD-n`; tokenizer data).

**Evidence levels.** **R** repo-recorded · **D** vendor-documented, read this session at a pinned
commit (`EVIDENCE_LOG.md` E2), not observed on the owner's cluster · **M** measured locally ·
**V** vendor claim cited by a repo document, not re-read · **L** needs live Qdrant 1.20.2
verification · **X** contractual or legal (owner's agreement, DPA, IIT policy, applicable law) ·
**I** inference. Nothing proposed here is approved: spec v1.0.1 is the only owner-approved collection
contract.

**Revision 4 changes (documentation only).** §13 records the owner's data-handling scope decision
(`OPEN_DECISIONS.md` D12-R, 2026-11-23): Seoul storage, US Cloud Inference and normal provider
retention and telemetry are accepted conditions, and the X items are no longer owner actions or
gates; §7.2, §7.4 and §10.1 L-06 cross-reference it. No other section changes.

**Revision 3 changes.** §12 reviews the proposal against PR #5 at `660f08f` field by field and states
the outcome of the v1.0.1 validator; §13 assesses data residency; §7.3.1 separates what the
tokenizer evidence settles now from what needs M3 corpus measurement; §9.2 and §9.5 no longer
present recommendations or an unapproved v2.0.0 as binding.

**Revision 2 changes.** §6, §7, §9 and §10 rewritten from vendor documentation and tokenizer
measurement; §9 now separates point-ID, payload, naming and embedded-text changes and states for
each what is forced and what is only recommended; §1 extended with the newly found IIT locations.

---

## 1. Compatibility by artifact

"Conflict" means the artifact says something different from the **recommended** canonical design.
Nothing is changed here; the right-hand column names the instrument that would carry it (D08-A).
IIT-embedding locations carry their register IDs (`TRACEABILITY_MATRIX.md` §6).

| Artifact | Conflicts with the recommended design? | Where | Carried by |
|---|---|---|---|
| `00_CONVENTIONS_AND_GLOSSARY.md` (C) | Agrees on point ID, naming, dates, `index_id`, FY label. **Gaps:** no payload status enum (C §3 L77); `chunker_short`, `index_version` undefined; `Environment` ∈ {dev, ci, prod} vs implemented env values; `ModelEndpoint`/`ModelCallPurpose` embedding values (IIT-17) | §2.2 L60–66, §3 L77, §3.6b L199/L216, L166–167 | Conventions amendment text in spec v2.0.0 / next revision |
| `E_DATA_MODEL.md` | Agrees (`point_id = chunk_id`, `payload.v1`, `lexical_config`, `embed_text_sha256`). **Gaps:** no column for an S-style point namespace (N-01); no stored fiscal-year label (N-02, deliberately not added: D11); preflight-based wording of `embedding_model_id`/`embedding_dim` and IIT-shaped usage ledger (IIT-20 … IIT-22) | §3.9 L1125–1163; L495–501 | None for D04-A; procedure wording in the next revision |
| `F_MODULES_AND_CONTRACTS.md` | Agrees on `RetrievalFilters`, `Locator`, `RetrievedChunk`. **Conflicts:** `EmbeddingModel`, `EmbeddingRequest/Response`, `VectorStore.query_dense(vector)` assume client-side vectors (IIT-23, IIT-24); `PayloadV1` unspecified (§7 L960) | §3 L346–373, §7 | D12 amendment; `PayloadV1` in the implementation PR |
| `G_INGESTION_AND_SOURCE_LIFECYCLE.md` | Agrees (`doc_status = withdrawn`, rebuild from storage). **Outdated:** chunk sanity against the IIT capability flag, "the embedding endpoint" (IIT-25 … IIT-27) | §9.2 L589, §9.4; L547, L599, L624 | D06/D12; next revision |
| `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` | Agrees in structure; **table deltas** (accession name, added fields, dropped indexes); cap rule, §3 embeddings and `embed_query` outdated (IIT-28 … IIT-30); `lexical_text` serialization under-specified | §2.1 L62, §3 L78–85, §4.2 L100–124, §5 L156 | Supersession statement (D03-A); D06; D12 |
| `B_ADRS/ADR-0010` (sealed) | Agrees on one collection per index, `point_id = chunk_id`, lexical config. **Outdated:** "IIT embeddings" and "tokenizer unknown … embedding input limit measured at preflight" (IIT-04, IIT-05) | L7, L12 | Next revision |
| `B_ADRS/ADR-0013` (sealed) | **Outdated** for embeddings (IIT-06 … IIT-11) | L7–L33 | D12; next revision |
| `C_C4_DIAGRAMS.md` | **Outdated:** IIT node "OpenAI-compatible embeddings", query/indexing embedding arrows; dev/CI rows use a `qdrant/qdrant` container, which cannot run Document inference (CI-12) (IIT-12 … IIT-16) | L22, L65, L74, L82, L257–258 | D12; next revision |
| `L_EVALUATION_AND_OBSERVABILITY.md`, `specs/chunking_experiments.v1.0.yaml` | Agrees; freeze fields must be producible (D07, D12). **Outdated:** `token_estimate` rationale "tokenizer of the IIT model is unknown" and the IIT-based cap factor (IIT-41); 40-row table groups exceed the budget (N-18) | `CHK` L5–L6, L23 | D06 |
| `specs/integration_preflight.v1.1.yaml` | **Outdated** for embeddings (IIT-40); P-QD-02…06 create/delete temporary collections | L10, L19, L48–55, L83 | D12; PR #5 AMB-18 |
| `N_TEST_STRATEGY_AND_ACCEPTANCE.md` | M1 exit text outdated (IIT-37); fakes/port conformance (IIT-35); `CT-03`, `LIN-03`, `IDX-U-07`, `RET-I-06` consistent; `LIN-03` top-10 equality must allow for documented BM25 score drift after deletes (QD-5) | L8, L18, L41, L55, L87 | D12; next revision |
| `O_MILESTONE_PLAN.md` | Capstone row "IIT chat + embeddings" (IIT-38); stop-the-line on "embeddings quota" before M3 (IIT-39) | L10, L78 | Owner (rubric); next revision |
| `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` (S) | **Conflicts** on every area in `CANONICAL_PAYLOAD_PROPOSAL.md` §4; retained unchanged | whole | New v2.0.0 (D08-A) |
| `docs/infrastructure/qdrant-dev-collection-spec.v1.0.0.md` | Superseded by v1.0.1; unchanged | — | — |
| `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md` (A4) | Accepted-for-implementation direction on PR #4's feature branch; conflicts with sealed-baseline IIT embedding references and is not the final provider-authority decision. Title "(D-39)" collides with sealed D-39 (AMB-12) | L25–33, L46, L50 | Resolve provider authority before provider-specific implementation; D08-A permits a draft amendment note, not approval |
| `docs/PROJECT_SPECIFICATION.md`, `docs/architecture/TARGET_ARCHITECTURE.md`, `docs/REQUIREMENTS_TRACEABILITY.md` | Embedding text superseded by A4 L50 (IIT-49 … IIT-51) | L116/L190, L25, L6 | Already declared superseded |
| `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md` | Requirement source naming the IIT embeddings endpoint (IIT-52); not covered by A4 L50 | L85, L419 | Owner (rubric authority) |
| `docs/data/DATA_MODEL.json` (baseline) | Pre-dates E (V-11); superseded by D-29 | L93–102 | None |
| PR #4 code (`cii/config.py`, `cii/preflight.py`, `tests/test_preflight.py`, `.env.example`) | Encodes S names, S index set, `cii_dev_v1` default | §11 | Implementation PR after approval |
| PR #5 code (`cii/platform/vectorstore/qdrant_schema.py`, fixtures, tests) | Same; read-only; no embedding port (AMB-05 defers it) | §11 | Implementation PR after approval |

---

## 2. Point identity

### 2.1 Consistency of the two rules with each document

| Source | `point_id = chunk_id` (A) | `UUIDv5(NS_POINT, chunk_id)` (B) |
|---|---|---|
| C §2.2 L61 | **states it** | contradicts |
| E §3.9 L1156 `chunk_index_entry.point_id -- = chunk_id` (owner-accepted, D-29) | **states it** | contradicts; no column for the namespace (N-01) |
| H §4.1 L98 | **states it** | contradicts |
| A10 decision 3 L13 | **states it** | contradicts |
| F §4.7 L792 (`chunk_id` and `point_id` both carried) | consistent (equal values) | consistent (different values) |
| N `CT-03` (L32), `LIN-03` (L55) | satisfied by UUIDv5 vectors of `chunk_id` | needs additional vectors and a namespace constant |
| S §4 L109–118 (owner-approved) | contradicts | **states it**; namespace "recorded in the index manifest before the first write" |

Verdict (R/I): **A is the rule of C, E, H and A10; B is stated only by S.** A needs no constant
absent from the sealed package. Qdrant accepts UUID strings as point IDs (QD-12, D).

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

Both rules are deterministic, retry-stable and rebuild-stable. `chunk_id` already contains the
chunker, and one chunker per collection (A10 L33) means no ID collision between collections.

### 2.3 Consequences of each rule

| Concern | A | B |
|---|---|---|
| New constants | none | namespace + mapping version in the manifest (E amendment) |
| `chunk_id` payload index (PR #4 `aeebe6b`, `47e7658`) | not needed (lookup by ID is native) | needed (lookup by filter) |
| IDs across PostgreSQL/Qdrant/`chunk_index_entry`/`RetrievedChunk` | one value | two values to keep mapped |
| Changing the `chunk_id` formula later | changes point IDs | changes point IDs |
| UUID accepted by Qdrant | documented (QD-12); returned form L-07 | same |

---

## 3. Issuer identity

**Question.** Can one issuer identifier satisfy co-registrant filings and `RetrievalFilters.issuer_ids`?

**Answer: No (R/I).** A joint filing has one accession and several `FILER` sections
(`filing_header_filer`, E L831–845); every catalogued filer is a `filing_issuer` row (PK
`(filing_id, issuer_id)`, E L756–768); `RetrievalFilters.issuer_ids` is mandatory and must find the
filing from **either** issuer (`min_length=1, max_length=12`, F L771; H §4.3 L128; `RET-I-06`;
`IDX-U-07`; the recorded Dow Inc./The Dow Chemical Company filing `0001751788-26-000147`, N L34(b)).
A single `issuer_id` names one of them; the other issuer's retrieval silently misses the filing.

| Alternative | Verdict |
|---|---|
| **`issuer_ids` list + `ciks` list, Match Any** (H/A10) | **Recommended.** Match Any on an array matches when at least one stored value matches (QD-10, D). One point per chunk; attribution = first scope issuer in request order contained in `issuer_ids`; others returned as `co_issuers` (H L128). Cost: `refresh_payload_issuers` when `filing_issuer` changes (F L239; G §9.2), a `set_payload` operation |
| Single `issuer_id` (S) | Cannot represent a joint filing; rejected |
| One point per (chunk, issuer) | Breaks `point_id = chunk_id`; duplicates storage and inference; duplicate results to collapse |
| Primary `issuer_id` + `co_issuer_ids` | OR over two fields, two indexes, asymmetric attribution; no benefit over a list |
| No issuer field; resolve issuers → filings in PostgreSQL and filter `filing_id` Match Any | Credible fallback: no `refresh_payload_issuers`. Cost: long filter lists (not measured), a PostgreSQL lookup per retrieval, departs from H §4.3 and A10 decision 6 |

Notes: `issuer_names` lists header filers (including non-catalogued CIKs) and is **not** positionally
aligned with `issuer_ids` (N-06); `ciks` mirrors `issuer_ids` and is not indexed (no CIK filter).

---

## 4. Citation integrity and hash semantics

**Question.** Does the payload need both the verbatim evidence text and the lexical text, and what
does that do to hashing and rule V5?

**Answer (R/I/D): for C2/C3, yes; for C1 the two strings are equal but the schema keeps both.**

Facts: for C2/C3 the embedded and lexically indexed string is `header + SEP + text` and the header is
"never quoted"; `text_sha256` covers the text only, `embed_text_sha256` header + text (H §2.1 L61).
`lexical_text` is "contextual header + text for C2/C3; text only for C1" (H §4.2 L121). V5:
`sha256(evidence text) == document_chunk.text_sha256` (H L217). S stores only `lexical_text` and
hashes it (`text_hash`, S L57). Cloud Inference does not store its input, so `lexical_text` must be
written to the payload explicitly in any design (CI-6, D).

| Scenario | C1 | C2/C3 | Result |
|---|---|---|---|
| S payload, `lexical_text` as evidence, `text_hash` as hash | passes | `sha256(lexical_text) ≠ text_sha256`: **V5 fails on valid data** | Broken for the chunkers M6 compares |
| S payload, header stripped at read time | needs a header length S does not store | same | Unspecified |
| S payload, text hydrated from the chunk-set artifact | works | works | Object-store dependency per retrieval (D09-B) |
| Canonical: `text` + `text_sha256` (+ `lexical_text`, `embed_text_sha256`) | passes | passes | V5 checks the quoted text against PostgreSQL |

S's `text_hash` is value-equal to `embed_text_sha256` (P24), not to `text_sha256` (P22): the
reconciliation is a rename. `source_sha256` stays a statement about the original SEC bytes.

---

## 5. Collection naming — environment, chunker, index version, embedding model

| Segment | Identifies | Defined by | Changes when | Recorded in |
|---|---|---|---|---|
| `cii` | project prefix | C §6 | never | — |
| `{env}` | deployment environment sharing a cluster | **Owner-selected D05-A: fixed `prod`**; `CII_ENVIRONMENT=production` maps to this collection-name segment | no additional environment in this deployment | application setting `CII_ENVIRONMENT`; collection name |
| `{chunker_short}` | chunk-boundary and text-composition family | first segment of `chunker_id` — **definition proposed** in D05 | a new chunker family | `index_manifest.chunker_id` |
| `{index_version}` | rebuild generation: `v1`, `expv1` | **definition proposed** in D05 | a change needing a new collection other than chunker or embedding (§9) | name; `index_manifest.index_id` |
| `{embedding_alias}` | vector space: model, dimension, distance, input contract, canary | configuration (H §4.5 L136) | model, dimension, distance or `embed_text` contract changes (A4 L47) | `index_manifest.embedding_model_id`, `embedding_dim`, `embedding_canary_hash` |

Rules (R/I): `env` is not part of `index_id` (C L66); the name is a routing key and exact provenance
is in `index_manifest`; a model change is a new `embedding_alias` and a new collection (A4 L47); a
chunker change is a new collection (G §9.1).

Illustrative names (**not created**): `cii_prod_c1_expv1_e1`, `cii_prod_c2_expv1_e1`,
`cii_prod_c3_expv1_e1`; serving `cii_prod_c2_v1_e1` if C2 won. S's `cii_dev_v1` cannot host three
chunkers (A10 L33). PR #5's environment vocabulary remains broader than this deployment requires;
D05-A fixes the only runtime value at `production`, mapped to `prod` in collection names. Canary and
smoke collections use the reserved prefix (`cii_prod_canary_…`) and stay outside `index_manifest`. Aliases (QD-14, D) are available but not
needed: H §4.4 switches the serving index in PostgreSQL (`is_serving_active`).

---

## 6. BM25 lexical configuration — documented versus needs live verification

| Aspect | Repository requirement | Vendor documentation (D) | Still live (L) |
|---|---|---|---|
| Mode and field | `qdrant_fulltext_bm25` on `lexical_text` (S §2; H §4.1; A10 L14–15; A4 decision 3) | full-text index with `scoring` ranks by BM25 (QD-1) | — |
| Version floor | ≥ 1.20.0 (S §2 L34; VAL E-24) | BM25 scoring tagged `{version="1.20.0"}` in `indexing.md` L226 | server version read at setup |
| Tokenizer `word`, lowercase | S, H; created on the smoke index (A4 L20) | defaults of a full-text index (`full-text-search.md` L66) | behaviour on `10-K`, `$1.2`, `Item 1A`, chemical names (L-02) |
| English Snowball stemmer, English stopwords | **required** by H L95, A10 L15; absent from S and the smoke index | off by default; documented shapes `stemmer: {type: snowball, language: english}`, `stopwords: english` (QD-3) | acceptance and effect on SEC tokens (L-02) |
| Phrase matching | S §2 L31 `true`; not in H/A10 | **independent of BM25; serves only the Phrase Match filter**; must be set at creation (QD-2) | memory (L-11); interaction with stemmer/stopwords if D07-A (L-02) |
| Scoring serialization | S `scoring: { type: bm25 }`; H `scoring: true`; PR #5 validator accepts both and `"bm25"` (AMB-17) | both request forms valid (QD-1) | **read-back shape** (L-01) |
| `k`, `b` | H L95 "per query"; E L1136 records `k`, `b` | query-time, defaults 1.2 / 0.75, named `k` not `k1` (QD-4) | — (documented; T1 confirms) |
| Statistics scope | H L97 single shard, collection-wide statistics | per shard; outdated after deletes/updates until optimisation; scores shift slightly (QD-5) | size of the shift for `LIN-03` (L-04) |
| Query construction | `lexical_query(req.query_text, idx)` undefined (H §5 L158) | `TextQuery` over the field named by `using`; matches any query term (QD-6) | — |
| What the smoke test proves | one synthetic point, BM25 score 2.1216555 (A4 L20–21) | — | ranking, stemming, stopwords, multi-document IDF not shown (A4 L23) |
| Changing parameters later | — | re-creating the index rebuilds it from stored payload, no re-upload (QD-7) | time and RAM on the free tier (L-08, L-11) |

**Read-only evidence already available (I):** if `cii_inference_smoke_20261123` still exists, a
read-only `GET /collections/cii_inference_smoke_20261123` by the owner returns the accepted text-index
parameters and the read-back shape (O-2), answering L-01 without a write. The collection must not be
deleted for this purpose (S §1 L14).

---

## 7. Dense embeddings — Cloud Inference semantics, token budget, outdated IIT text

### 7.1 Approved direction (R)

A4 decision 2 (L28): Qdrant Cloud Inference with `intfloat/multilingual-e5-small`, pinned identity,
384-dimensional named vector; the IIT host's `/v1/embeddings` returned HTTP 404 (A4 L10); local
FastEmbed is the retained fallback (A4 L38). A4 is accepted for implementation on the feature
branch; PR #4 is a draft, so the direction is owner-directed but not merged.

### 7.2 Cloud Inference input semantics: documented facts versus live behaviour

| Topic | Documented (D; `EVIDENCE_LOG.md` E2.2) | Not established — live (L-06 unless stated) |
|---|---|---|
| Request shape | `Document{text, model, options}` replaces the vector at upsert and query; raw vectors still accepted (CI-1) | — |
| Prefixes | E5 family: `"passage: "` on upsert, `"query: "` on query, added by the proxy; an input already starting with the correct prefix is unchanged (CI-2, CI-3) | that `intfloat/multilingual-e5-small` on this cluster takes this path; which request types count as "query" (prefetch, hybrid) |
| Over-length input | truncated to the model's context window; window shown in the console (CI-4) | the window value for this model; whether the prefix counts inside it; whether usage tokens report the truncated count |
| Persistence | inference input is not stored; put it in the payload (CI-6) | — |
| Dimension mismatch | upsert fails with an error (CI-5) | — |
| Where inference runs | free models in the US region only; upserts and long inputs use a dedicated remote service (CI-8, CI-9) | retention and processing terms not documented; accepted by the owner, not a gate (D12-R; §13) |
| Usage | `usage.inference.models.<model>.tokens` (CI-10) | values for real chunks |
| Embed-only call | none in the v1.20.x API (CI-11) | whether Qdrant Cloud offers one outside this API |
| Open-source server | `Document` inference unimplemented (CI-12) | — |
| Determinism | not documented | same text → same vector across calls (canary hash) |
| Tokenizer | not documented | identity with the published XLM-R tokenizer (E1.1) |

### 7.3 Token budget and practical chunk ceilings (M; full data `EVIDENCE_LOG.md` E1.3)

Model input = `<s>` + `"passage: "` + `embed_text` + `</s>` ≤ 512 ⇒ `embed_text` ≤ **508** actual
tokens; working budget **500** with an 8-token margin (D06b-T1); C2/C3 text ≤ **436** with the header
capped at 64 tokens. Three quantities must not be confused:

| Quantity | Definition | Where it is used |
|---|---|---|
| Target characters | characters the chunker packs (`4 ×` target estimated tokens) | chunk boundaries |
| Estimated tokens | `ceil(chars / 4)` (`CHK` L5) | packing targets, `token_estimate` column |
| Actual model tokens | XLM-R tokens incl. 2 special + 2 prefix tokens | the only quantity the 512 limit applies to |

| Chunker | Nominal target (est. / chars) | Worst actual at target, text only (prose · MD&A · tables) | Ceiling at budget, chars (est.): prose · MD&A · tables |
|---|---|---|---|
| C1 | 512 / 2,048 | 556 · 525 · 844 | 1,816 (454) · 1,952 (488) · 1,188 (297) at 500 |
| C2 | 800 / 3,200 | 828 · 815 · 1,306 | 1,560 (390) · 1,691 (423) · 1,034 (259) at 436 |
| C3 | 400 / 1,600 | 449 · 412 · 660 | 1,560 (390) · 1,691 (423) · 1,034 (259) at 436; ≈ 13–15 table rows |
| H cap `0.8 × 512` | 409 / 1,636 | 457 · 421 · 675 | — (tables overflow; silent truncation, CI-4) |

Consequences (I): every nominal target exceeds the budget for at least one profile; C2 exceeds it
for all; the current cap protects prose but not tables; the effective sizes of C1 and C2 converge
(D06c). The samples are single texts (one official form text, the rest synthetic): the corpus
distribution is measured at M3 with the pinned tokenizer.

#### 7.3.1 What is settled now and what needs M3 corpus measurement

| Finding | Status | Why |
|---|---|---|
| Tokenizer = XLM-R `Unigram`, 250,002 entries; 2 special tokens; `"passage: "` 2 tokens, `"query: "` 3 tokens; `\n\n` costs 0 | **Settled now** (M) for the published model files; the copies are redistributions, byte identity with the upstream repository is unverified (E1.1) | Properties of the tokenizer, not of the corpus |
| Budget 508 (no margin) / 500 (8-token margin) | **Settled now** given a 512-token window; the provider's window value and prefix counting are **L-06** (T7) | Arithmetic on fixed overheads |
| `ceil(chars/4)` under-counts dense content; pipe tables at about 2.4 characters per token exceed the current `0.8 × 512` cap | **Direction settled** (M on samples): table rendering is defined by H §1.1 and numerals split into many tokens | Mechanism, independent of which filings are in the corpus |
| Decision D06b-T1 (count actual tokens with the pinned tokenizer, cap 500) | **Decidable now**: the rule adapts to whatever the corpus contains | Mechanism, not a statistic |
| Evaluation queries ≤ 31 tokens; planner `query_text` ≤ 300 characters (I L155), so queries stay far below the budget | **Settled now** (M on the 80 project queries) | Real project data |
| Distribution of actual tokens per chunk and chunker (p50, p95, p99, max) and the share of chunks stopped by the cap | **M3** | Depends on real filings, layouts and sectioning |
| Characters per token by `content_type` and section (risk factors, MD&A, financial statements, notes, EX-99 releases) | **M3** | Samples here are one official form text plus synthetic text |
| Header token distribution (real conformed names, co-registrant counts, section titles) | **M3** | Synthetic headers measured 28–65 tokens |
| Table row groups: rows per chunk, share of tables split, the largest single row (a row above the C2/C3 budget of 436 conflicts with H §2.1's "never split mid-row" and needs a rule) | **M3** | Real table widths unknown |
| Whether effective C1/C2/C3 sizes justify D06c-Z1 or call for Z2 | **M3**, reported before chunk sets feed M6 | Follows from the distributions above |
| Whether the 8-token margin absorbs provider differences | **L-06** (T7), not M3 | Needs the provider |

All M3 measurements use the pinned tokenizer locally on stored chunk sets; none needs a live
service, SEC re-fetch or credentials.

### 7.4 What changes in practice (I)

| Topic | IIT-endpoint design | Cloud Inference design | Action |
|---|---|---|---|
| Who embeds | client calls `EmbeddingModel.embed`, upserts vectors | Qdrant embeds `Document.text` at upsert and query (CI-1) | D12-A dual-mode `VectorStore` |
| CI and local dev | fake embedding model | the `qdrant/qdrant` container cannot embed (CI-12) | raw-vector mode with deterministic fake vectors (D12-A) |
| Query embedding cache | LRU 512 (H L85) | no client-side vector | drop; measure per-query inference latency at M6 |
| Capability flags | `embeddings.*` from IIT preflight | model's documented limit, tokenizer measurement, canary collection | D06, D12 |
| Input cap | `0.8 × embeddings.max_input_tokens` (H L62; `CHK` L6) | 500 actual tokens of `embed_text` (pinned tokenizer) | D06b |
| Prefixes | none (OpenAI-compatible) | added by the proxy (CI-2) | no caller prefix (R9) |
| Canary | five texts → vectors → SHA-256 of rounded vectors (P-EMB-07) | vectors only via read-back from a canary collection (QD-13) | D12-A |
| Usage accounting | `model_usage_ledger` per IIT request | `usage.inference` tokens (CI-10) | D12 (ledger semantics in the next revision) |
| Data handling | IIT terms | inference in the US region (CI-9); retention undocumented; SEC filings are public | accepted by the owner (D12-R, §13); not a blocker |

### 7.5 Outdated architecture text

The register of all 52 locations, with the amendment vehicle for each, is `TRACEABILITY_MATRIX.md`
§6. A4 L50 supersedes only the three baseline `docs/` files (IIT-49 … IIT-51).

---

## 8. Schema versioning — the axes

| Axis | Identifier | Recorded in | Changes when | Consequence |
|---|---|---|---|---|
| Spec document | `qdrant-dev-collection-spec.vX.Y.Z` | repo | any change to the collection contract; major if non-additive | v1.0.1 stays; v2.0.0 proposed (D08-A) |
| Payload schema | `payload.vN` (D03) | every point; `index_manifest.payload_schema_version` | non-additive payload change | new `payload.vN`; new `index_version` by default (§9) |
| Contract package | `CONTRACT_VERSION` (F L412 `2.0.0`) | `cii/contracts/__init__.py` | F §7: additive optional → minor; else major + ADR amendment | `PayloadV1` JSON Schema snapshot committed |
| Index | `index_version` (`v1`, `expv1`) | collection name; `index_manifest.index_id` | rebuild for any reason other than chunker/embedding | new collection |
| Embedding | `embedding_alias` (`e1`) | collection name; manifest model, dimension, canary | model, dimension, distance or `embed_text` contract | new collection and re-embedding |
| Lexical config | `lexical_config_hash` | `index_manifest.lexical_config`; retrieval freeze | any text-index parameter or the query-time `k`/`b` | after a freeze: new freeze (L §3.4) |
| Chunker | `chunker_id`, `config_hash` (incl. tokenizer SHA-256 under D06b-T1) | `chunker_config` | chunker or cap rule change | new chunks, new collection |
| Point-ID mapping | identity under D04-A | — | formula change | all point IDs change |

---

## 9. Rebuild and migration strategy

### 9.1 Principles (R)

Qdrant is a rebuildable retrieval index; PostgreSQL is canonical for metadata and state; object
storage keeps originals and derived artifacts (A4 decision 5; S §1 L16; G §9.4). A collection is
rebuilt from `document_chunk` + chunk-set artifacts (`ChunkTextReader`) + inference:
`create → build → verify → activate`, the previous serving index kept for rollback, `retire` dropping
the collection but keeping its manifest (H §4.4 L132; G §9.4).

### 9.2 What exists today (R; the owner confirms with O-1)

The repository records **no** `cii_dev_v1` and no collection created under S: S §9's gates are
unticked except design approval (S L186–197); PR #4/#5 only read collection metadata; the only
collection recorded is ADR-0004's temporary smoke collection with a `text` index (A4 L17, L20, L49).
If O-1 confirms this, **reconciling S to the canonical design moves no data at all**: every
consequence below is a code, configuration and document change.

| # | Situation | Action |
|---|---|---|
| S0 | No collection beyond the smoke collection (expected) | None. **Recommended** (not binding): create no `cii_dev_v1` until the decisions are taken. Spec v1.0.1 itself permits creating it once its §9 gates pass, which would move the situation to S1–S3 |
| S1 | Empty `cii_dev_v1` was created under S | Leave unused, or drop **only** with separate explicit authorisation (S §9 L196; A4 L49); no data migration |
| S2 | `cii_dev_v1` holds synthetic canary points only | As S1 |
| S3 | `cii_dev_v1` holds SEC chunks written under S (forbidden before S §9 gates, L197) | Per-difference table in §9.4 |
| S4 | A canonical collection exists and a later change is needed | Change classes in §9.3 |

### 9.3 Change classes — what each one forces (R/D/I)

"Forced" means no documented alternative avoids it; "recommended" is a choice for auditability.

| Change | Re-embedding (inference tokens) | New points (new IDs) | New collection | Qdrant operations (documented) | PostgreSQL | Notes |
|---|---|---|---|---|---|---|
| **Collection name only** (same schema, IDs, vectors) | no | no | **not forced**: an alias gives the new name with no data movement (QD-14); a physical rename is not documented | create/switch alias; or copy with the vendor Migration Tool (QD-14); or rebuild | `index_manifest.qdrant_collection` keeps the physical name (E has no alias column; an alias is routing configuration) | Before any collection exists: configuration and code only (PR #4 default `cii_dev_v1`) |
| **Payload value refresh** (status flip, issuer lists, recomputed `fiscal_year`) | no | no | no | `set_payload` by ID or filter | source rows change first | `refresh_payload_issuers` (F L239); BM25 statistics unaffected unless `lexical_text` changes |
| **Payload additive optional field** | no | no | no | `set_payload`; create its payload index if filtered (built from stored payload, QD-7/QD-8) | none | `payload.vN` unchanged; contract minor bump (F §7) |
| **Payload rename, retype, removal, new required field** | no | no | **not forced**; recommended (new `index_version`) | in place: `set_payload` / `overwrite_payload` / delete payload keys and re-create the affected indexes (`points.md` L422–435; QD-7) | manifest `payload_schema_version` bump | In place, the collection holds two shapes until every point is rewritten while the manifest records one version, so readers must stop or accept both; a new collection switched by `is_serving_active` avoids that window |
| **Text-index parameters** (stemmer, stopwords, phrase matching, scoring) | no | no | no | re-create the payload index; Qdrant rebuilds it from stored payload, no re-upload (QD-7) | `lexical_config`, `lexical_config_hash` | After the retrieval freeze: new freeze, both results reported (L §3.4). Rebuild time/RAM L-08, L-11 |
| **BM25 `k`/`b`** | no | no | no | none: query-time parameters (QD-4) | `lexical_config` | Still a frozen-config change |
| **Point-ID rule** (e.g. D04-A ↔ B) | **no**: vectors can be read back `with_vectors` and re-upserted as raw vectors (QD-13, CI-1) | **yes, all** (IDs are immutable; an upsert with a new ID is a new point, QD-12) | **not forced**: new IDs can be inserted and old IDs deleted in the same collection; recommended (new `index_version`) | read with vectors → upsert under new IDs → delete old; or rebuild | rewrite `chunk_index_entry.point_id`; E amendment if not `= chunk_id` | In place, BM25 statistics include deleted points until optimisation, so scores shift (QD-5), which disturbs the `LIN-03` top-10 comparison |
| **Embedded text** (header template, separator, date format) | **yes** (affected points) | no, if chunk boundaries are unchanged (`chunk_id` does not depend on the header) | **yes by rule**: the input contract is part of `embedding_alias` (D05) and vectors from two contracts must not share a vector space (A4 L47) | rebuild | `document_chunk.embed_text_sha256` changes; chunk sets regenerate (M3) | Under D06a-A `lexical_text` changes too; BM25 re-indexes from the new payload |
| **Cap rule or chunk size** (D06b/c) | yes | **yes** (offsets change ⇒ `chunk_id` changes) | yes (new `chunker_id` version) | rebuild | new chunks | Chunk sets regenerate from stored normalized artifacts; no SEC re-fetch (G L500) |
| **Chunker or parser/sectioner** | yes | yes | yes | rebuild | new chunks | G §9.1 |
| **Embedding model, dimension, distance** | yes, all | no | yes | rebuild | new manifest row | A4 L47; G §9.1 |
| **SEC correction of one filing** | that filing only | that filing only | no | upsert new points, delete old (G §9.2 L588) | new artifact revision | — |

### 9.4 If S3 had happened: the S → canonical differences one by one

| Difference (S → canonical) | Class in §9.3 | Forced consequence | Not forced |
|---|---|---|---|
| Point ID `UUIDv5(NS, chunk_id)` → `chunk_id` (D04) | point-ID rule | new points for every chunk | re-embedding; a new collection |
| Field renames and retypes (`issuer_id` → `issuer_ids`, `filing_date` → `filing_date_int`, `section` → `section_code`, `document_status` → `doc_status`, …) | payload rename/retype | payload rewrite and index re-creation; `payload.vN` | re-embedding; new points |
| Added `text`, `text_sha256`, `normalized_artifact_id` | payload additive (required ⇒ rename class) | payload write of every point | re-embedding |
| Collection `cii_dev_v1` → `cii_prod_{index_id}` (D05-A) | name only | none (alias) | data movement |
| Text-index parameters (add stemmer/stopwords; drop phrase matching under D07-B) | text-index parameters | index re-creation from stored payload | re-upload; re-embedding |
| Embedded string (S never specified what was embedded) | embedded text | **re-embedding**, because the vectors' input cannot be shown to equal the canonical `embed_text` | — |

The PR #5 proposal's statement that a v1.0.1-shaped collection "could not be migrated in place" is
overstated (PC-30): only the point-ID change forces new points, and only an unknown embedded string
forces re-embedding. The recommendation for S3 stays a new collection plus full re-upsert, because
both of those apply together and a fresh collection keeps the audit trail and `LIN-03` clean.

### 9.5 Conceptual runbook (not to be executed before approval)

1. **Preconditions:** owner decisions D01–D12; the drafted spec amendment (v2.0.0 under D08-A)
   **approved by the owner** and the v1.0.1 validator replaced accordingly (§12.4); live
   checks L-01 … L-11 done on a reserved-prefix canary collection with synthetic data (separately
   authorised); H §4.6 sizing check passed.
2. **`create_index`:** create the collection (named vector `dense`, 384, Cosine), create the payload
   indexes **before** any upsert, write the `index_manifest` row (`status = building`) with
   `payload_schema_version`, the verbatim `lexical_config` read-back and the server version.
3. **Canary:** produce `embedding_canary_hash` (D12-A); a changed hash blocks building into an
   existing index (H §3 L84; R-20).
4. **`build`:** upsert Documents (`embed_text`) with payload, resumable via `chunk_index_entry`
   statuses (E L1153–1163). The `embedded` status is not observable separately under server-side
   inference (IIT-22).
5. **`verify`:** point count equals chunk count; 50 random points satisfy I-01 … I-16
   (`CANONICAL_PAYLOAD_PROPOSAL.md` §11); readiness `corpus_documents_ready` (G §6.5).
6. **`activate`** (serving only) in one transaction; previous serving index kept.
7. **`retire`:** drop the collection after the M6 report is frozen (H §2.2 step 8); keep the manifest.

Rollback = switch `is_serving_active` back (H §4.4). `LIN-03`: a rebuild into a fresh collection
(no deletes, so no stale BM25 statistics, QD-5) reproduces the same point IDs and, subject to L-04,
the same top-10 for the dev subset.

### 9.6 Capacity, cost and evaluation interplay

* **Capacity (L-11).** One-node free tier, 1 GiB RAM, 4 GB disk (A4 L12; D-15). BM25 scoring and
  phrase matching each add index structures (QD-1, QD-2). Keeping the previous serving index for
  rollback means two indexes co-reside; M6 may also hold three experiment indexes. If the sizing
  check fails: stop-the-line O §4 / D-15.
* **Inference cost.** The model is free on the free tier (CI-9); tokens ≈ Σ tokens(`embed_text`) +
  canary, reported per request (CI-10). No corpus-scale figure is estimated here.
* **Evaluation.** Gold spans use document-level offsets that survive re-chunking (L §4.2), so no
  dataset or gold change follows from any decision here. Frozen fields `embedding_model_id`,
  `embedding_canary_hash`, `lexical_mode`, `lexical_config_hash`, `chunker_config_hash` must be final
  before the retrieval freeze.
* **Never.** Do not create `cii_dev_v1` to make a PR #5 live check pass; do not delete the smoke
  collection without separate authorisation.

---

## 10. Live verification plan (nothing here was executed)

### 10.1 Items

"Documented" lists what the vendor documentation already settles (D); only the right-hand column
still needs the owner's cluster.

| ID | Topic | Documented (D) | Still needs live 1.20.2 verification | Feeds |
|---|---|---|---|---|
| L-01 | BM25 scoring serialization | request forms `true` and `{type: "bm25"}` (QD-1) | collection-info **read-back** shape (AMB-17) | D07; validator |
| L-02 | Stemmer, stopwords, phrase matching | parameter shapes and support on BM25 indexes; phrase matching independent (QD-2, QD-3) | acceptance on 1.20.2; token behaviour on SEC-style strings; phrase + stemmer interaction (D07-A only) | D07 |
| L-03 | BM25 `k`/`b` | query-time, defaults 1.2/0.75, named `k` (QD-4) | none beyond confirming in T1 | D07 |
| L-04 | BM25 statistics | per shard; stale after deletes until optimisation (QD-5) | size of score drift; stability of top-10 across rebuilds (`LIN-03`) | D07; LIN-03 |
| L-05 | Payload index types | integer lookup/range defaults; datetime formats incl. date-only; keyword, bool, uuid (QD-8 … QD-10) | read-back shapes; Match Any on a `uuid` index | D02; D10; validator |
| L-06 | Cloud Inference | §7.2 left column | context-window value; prefix counted in it; truncation and usage on over-length input; determinism; vector read-back; server tokenizer identity; latency (retention terms: accepted by the owner, D12-R; not a live check) | D06; D12 |
| L-07 | UUID point IDs | accepted in every request (QD-12) | returned form | D04 |
| L-08 | Payload operations on populated data | `set_payload`/`overwrite_payload`; index re-creation from stored payload (QD-7) | time and resource cost on the free tier | §9.3 |
| L-09 | Collection names and limits | aliases (QD-14) | name constraints; collection-count limits | D05 |
| L-10 | Missing-key semantics | match/range need ≥ 1 stored value; `IsEmpty` matches missing (QD-10, QD-11) | fail-closed status filter and range on absent keys, asserted by a test | D01; D02; D11 |
| L-11 | Capacity | scoring and phrase matching add structures (QD-1, QD-2) | RAM/disk with and without phrase matching; payload with `text` + `lexical_text`; two-index co-residency (H §4.6 pilot on 5 %) | D07; D09; D10; D-15 |

### 10.2 Owner read-only actions (no write; credentials stay on the owner's machine)

| ID | Action | Answers |
|---|---|---|
| O-1 | Read-only list of collections (`GET /collections`) | S0: no `cii_dev_v1` exists |
| O-2 | Read-only `GET /collections/cii_inference_smoke_20261123` **if it still exists** | L-01 (and part of L-02): accepted text-index parameters and read-back shape |
| O-3 | Read-only server root, cluster resource page and the console Inference tab | server version; RAM/disk for L-11; the context window shown for `intfloat/multilingual-e5-small` (L-06) |

PR #5's read-only `python -m cii.live_checks qdrant` reports `collection_missing` for `cii_dev_v1`:
expected, and not a reason to create it.

### 10.3 Proposed canary test matrix (**writes; separately authorised; synthetic data only; not executed**)

Throwaway production-environment collection with the reserved prefix `cii_prod_canary_{purpose}_{generation}` (D05-A), deleted afterwards only under explicit authorisation (S §9 L196).

| T | Test | Items |
|---|---|---|
| T1 | word + lowercase + BM25 with explicit `{type: "bm25"}`; capture read-back; query with `k`/`b` | L-01, L-03 |
| T2 | T1 + Snowball English + English stopwords; inflected and SEC-style query terms | L-02 |
| T3 | T2 + phrase matching; Phrase Match filter (only if D07-A) | L-02 |
| T4 | integer/datetime/bool/keyword/uuid indexes; range, Match Any, absent-key filters | L-05, L-10 |
| T5 | UUID IDs round trip | L-07 |
| T6 | five canary texts via Cloud Inference; vectors read back; rounded-vector hash twice | L-06, D12 |
| T7 | inputs of 400, 508, 520 and 700 actual tokens (pinned tokenizer): truncation, usage tokens, vector equality of 508 vs 520 | L-06, D06 |
| T8 | text with and without a caller `"passage: "` prefix: identical vectors expected (CI-3) | L-06 |
| T9 | `set_payload`/`overwrite_payload`; index drop/re-create on populated data | L-08 |
| T10 | same data with and without phrase matching: index size/RAM | L-11 |

---

## 11. Code and test impact of the recommended options (implementation PR — **not** this PR)

Surface from `git grep` of S-specific names (`cii_dev_v1`, `document_status`, `accession_number`,
`filing_date`, `lexical_text`, `phrase_matching`, `report_period_end`, `chunk_id`, `point_id`,
`payload_schema`) on each head; counts indicate surface, not edit size.

| File | PR #4 | PR #5 | Likely change after approval |
|---|---|---|---|
| `cii/config.py` | 3 | 3 | `CII_QDRANT_COLLECTION` default → `cii_{env}_{index_id}` derivation (D05) |
| `cii/preflight.py` | 31 | 11 | required-index lists → canonical set (D02/D04/D10); stemmer/stopwords checks; phrase matching no longer required under D07-B |
| `cii/platform/vectorstore/qdrant_schema.py` | — | 14 | required lists, `SPEC_VERSION`, expected schema |
| `tests/test_preflight.py` | 20 | 20 | required-index fixtures and messages |
| `tests/unit/platform/test_qdrant_schema.py` | — | 25 | schema cases |
| `tests/unit/platform/test_qdrant_client.py` | — | 8 | fixtures |
| `tests/fixtures/qdrant/*.json` (2 fixtures, README) | — | 9 + 9 + 2 | regenerate from the live read-back (AMB-17) |
| `tests/fakes/qdrant_http.py`, `tests/helpers.py`, `tests/contract/test_vector_store_inspector_conformance.py`, `tests/unit/test_live_checks.py` | — | 2 / 1 / 2 / 1 | follow the above |
| `.env.example`, `docs/PROJECT_SPECIFICATION.md` | 1 / 1 | 1 / 1 | `.env.example` default; spec text already superseded (A4 L50) |
| New (not present) | — | — | `PayloadV1` + JSON Schema snapshot (F §7); enum registration (D01); UUIDv5 helpers and `CT-03` vectors; `fiscal_year` function and test table (D11); pinned tokenizer and cap check in the chunkers (D06b-T1); dual-mode `VectorStore` and fakes (D12) |

**Is the PR #5 read-only validator acceptable meanwhile?** Yes, within the limits PR #5 states: it
validates S v1.0.1 §2/§5 only, does not check stemmer or stopwords, and a pass means "conforms to S
v1.0.1", not "ready for M6". Its required lists change under every outcome of D02/D04/D07/D10, so it
must not be used as an M6 readiness gate. No defect against v1.0.1 was found.

---

## 12. Conformance with PR #5 at `660f08f` (read-only review)

### 12.1 What PR #5 implements (R, `EVIDENCE_LOG.md` E6)

* **Qdrant:** a read-only client (`GET /` and `GET /collections/{name}` only), a settings guard, and
  the v1.0.1 validator `qdrant_schema.py`, described in its own docstring as "a temporary
  conformance check against spec v1.0.1 only" that "must not be used as the M6 gate". PR #4's
  `cii/preflight.py` holds an identical copy of the same rules.
* **Not implemented:** any payload model or writer, `PayloadV1`, a status enum, an `Environment`
  enum, UUIDv5 helpers or `NS_CII`, `RetrievalFilters`, `Locator`, `RetrievedChunk`, any write path.
  The contract snapshot (2.0.0) holds chat, storage and error models only.
* **Relevant enums and identifier types:** `LexicalMode.qdrant_fulltext_bm25`, `VectorDistance.cosine`,
  `ErrorCode.EMBED_FAILED`/`EMBED_DIM_MISMATCH`/`INDEX_NOT_READY`, `ModelCallPurpose.embedding_index`
  and `embedding_query` (a code mirror of IIT-17, kept or renamed with D12); `CIK`, `Accession`,
  `Sha256`, `ArchiveUrl` and `IndexId` (`^[a-z0-9_]+$`).
* **Collection names:** `validate_collection_name` accepts `cii_[a-z0-9]+(?:_[a-z0-9]+)*` with at
  most 64 characters, before any request; the default is `cii_dev_v1`.
* **Environment:** `CII_ENVIRONMENT` ∈ {`local`, `test`, `staging`, `production`}, default `local`.

### 12.2 Field by field

"Not checked" means the v1.0.1 validator neither requires nor rejects the field: it reads only the
vector configuration and the payload-index read-back, never point payloads.

| Proposed element | Recommended design | v1.0.1 validator (PR #4 = PR #5) | Other PR #5 code | Result |
|---|---|---|---|---|
| Collection name | **OWNER-SELECTED D05-A:** `cii_prod_{index_id}`, canary/smoke `cii_prod_canary_{purpose}_{generation}` | not checked | allowlist accepts the selected names and also `cii_dev_v1`; three index segments are not enforced; `IndexId` admits names the allowlist rejects (leading, trailing or double underscores) | Pattern-compatible; `CII_ENVIRONMENT=production` maps to `prod`; config/default change waits for approved amendment |
| Dense vector | `dense`, 384, Cosine | checked | settings guard pins name, 384, `intfloat/multilingual-e5-small`, `qdrant_fulltext_bm25` | **Match** |
| Server version | ≥ 1.20.0 | checked | — | **Match** |
| P01 `payload_schema_version` | `payload.v1` | not checked | no payload model | Not implemented (M6) |
| P02 `chunk_id` | not indexed (D04-A) | **required keyword index** | no UUIDv5 helper | Mismatch under D10-B; match under D10-A |
| P03 `filing_id` | not indexed | not checked | — | — |
| P04 `doc_status` | keyword, allow-list | **requires `document_status`** | no status enum | Mismatch under D01-A/B/D; match only if S's name is kept (D01-C) |
| P05 `issuer_ids` | keyword, Match Any | not checked | — | Not implemented |
| P06 `ciks` | not indexed | **requires `cik`** | `CIK` type matches the format | **Mismatch under every option** (R1) |
| P07 `issuer_names`, P08 `archive_cik` | not indexed | not checked | `CIK` type for P08 | — |
| P09 `accession_number` | keyword | required keyword | `Accession` type | **Match** |
| P10 `form` | not indexed | **required keyword** | — | Mismatch under D10-B; match under D10-A |
| P11 `form_family`, P12 `is_amendment` | keyword, bool | not checked | — | Invisible to the validator |
| P13 `filing_date_int` | integer range | **requires `filing_date` datetime** | — | Mismatch under D02-A; match under D02-B |
| P14 `report_period_end_int` | integer range | optional `report_period_end` datetime | — | Warning under D02-A |
| P15 `fiscal_year` | integer | not checked | — | Invisible |
| P16 `section_code` | keyword | **requires `section`** | — | **Mismatch under every option** (R5) |
| P17 `content_type`, P18 `chunker_id`, P19 `normalized_artifact_id`, P20 `locator` | as proposed | not checked | no `Locator` contract | Invisible |
| P21 `text`, P22 `text_sha256`, P24 `embed_text_sha256` | stored | not checked | `Sha256` type matches | Invisible |
| P23 `lexical_text` | text index: word, lowercase, Snowball English, English stopwords, BM25, no phrase matching (D07-B) | data type `text`, `tokenizer == word`, `lowercase is True`, **`phrase_matching is True`**, BM25 as `true`, `"bm25"` or `{type: bm25}`; stemmer and stopwords **not checked** | `LexicalMode` matches | Phrase matching fails under D07-B (passes under D07-A); stemmer and stopwords unverified under every option |
| P25 `sec_document_url`, P26 `sec_filing_index_url` | stored | not checked | `ArchiveUrl` type matches | Invisible |
| P27–P30 echoes | omitted (E1) | not checked | — | — |

Seventeen of the 26 recommended fields (P01, P03, P05, P07, P08, P11, P12, P15, P17–P22, P24–P26)
are invisible to the validator; a collection missing `text`, for example, would still pass it.

### 12.3 Outcome of the v1.0.1 validator on a collection built to the recommended design

| Validator check | Recommended options | Options that change the outcome |
|---|---|---|
| Named dense vector, 384, Cosine | pass | — |
| `lexical_text` text index, `word`, `lowercase`, BM25 | pass, if the read-back carries `lowercase: true` explicitly (L-01, N-33) | — |
| `phrase_matching` is `true` | **fail** | passes under D07-A |
| keyword `chunk_id` | **fail** | passes under D10-A |
| keyword `cik` | **fail** | fails under every option (R1) |
| keyword `accession_number` | pass | — |
| keyword `form` | **fail** | passes under D10-A |
| keyword `section` | **fail** | fails under every option (R5) |
| keyword `document_status` | **fail** | passes only under D01-C naming |
| datetime `filing_date` | **fail** | passes under D02-B |
| optional datetime `report_period_end` | warning | none under D02-B |

**Seven failures and one warning** with the recommended options; **at least two failures** (`cik`,
`section`) under any combination, because R1 and R5 follow from binding requirements. PR #5's
`require_ready` would raise `INDEX_NOT_READY` on such a collection, which is the correct v1.0.1
behaviour.

### 12.4 Consequence

* The v1.0.1 validator cannot certify any collection built to the recommended design; it must be
  replaced by a validator for the amended contract, and only after the owner approves that amendment
  (D08). Until then it is correct and should stay as it is.
* The replacement must also check stemmer and stopwords (binding through A10/H), the integer, bool
  and keyword indexes of D10, and read-back defaults (N-33).
* Nothing in PR #5 contradicts a field of the proposal outside the validator: the payload model,
  enums and contracts that would carry the proposal do not exist yet, and the identifier types that
  do exist match the proposed formats.

---

## 13. Data residency assessment

**Owner decision recorded (D12-R, 2026-11-23; full text in `OPEN_DECISIONS.md` §AMB08-D12).** CII is
a publicly accessible, anonymous chatbot with no login, registration, accounts or account-based
workflows; it primarily processes public SEC filings, public financial information and
project-authored material. The owner accepts Qdrant Cloud storage in Seoul, US-based Cloud
Inference, the geographic separation between them, and normal provider-side retention and telemetry
for public and project information. These are accepted architectural conditions, not blockers. The
visitor-data boundary is lightweight: CII does not intentionally collect personal information, the
interface advises visitors not to submit sensitive, personal or confidential information, no
identity, account or consent infrastructure is added, and visitor input is not represented as
guaranteed confidential. Data residency, provider retention of public or project data,
enterprise-grade privacy architecture, authentication or account infrastructure and a broad
security review of the Qdrant deployment are not approval gates for the capstone. Applicable legal,
institutional or provider requirements still apply if a concrete one is identified.

§13.1–§13.4 are the factual assessment the decision was made on. §13.5 states the outcome.

### 13.1 Data flows

| Flow | Content | Where it is stored or processed | Class |
|---|---|---|---|
| Upsert payload | SEC public filing text (`text`, `lexical_text`), metadata | stored in the cluster region, Seoul (LG-3; A4 L12) | D; region owner-reported (R) |
| Upsert inference | `Document.text` = `embed_text` (public SEC text + header with issuer names) | "dedicated remote inference service" (CI-8); free models in the US only (CI-9); vector returned and stored in Seoul | D |
| Query inference | planner `query_text`, derived from the user's question (≤ 300 characters, I L155); may contain personal data (K L18); masked only in logs and traces (K L109) | "short payloads … in the same network as the cluster" (CI-8) **or** the US (free models, CI-9): the documentation does not settle which applies to a free model | D (conflict) → L/X |
| Telemetry and logs | cluster telemetry and logs; whether they include request content is not stated | Qdrant's US management plane (LG-4) | D; content X/L |
| Usage metering | token counts per model per request (CI-10) | returned in responses; vendor-side metering location not documented | D/X |
| Account and access logs | owner account, console access logs, IP addresses ≤ 90 days | per the privacy policy (LG-7) | D |

### 13.2 Facts by class

| Class | Facts |
|---|---|
| **Vendor-documented (D)** | Stored cluster data stays in the deployment region (LG-3); inference runs in the EU for EU clusters and in the US otherwise, free models in the US only (CI-9); inference input not stored in the collection (CI-6); upserts and long inputs use a remote inference service (CI-8); telemetry and logs go to the US management plane (LG-4); audit logs only on paid clusters (LG-6); transfers of account data to US providers rest on an adequacy decision or SCCs (LG-7) |
| **Live cluster (L)** | Cluster region `ap-northeast-2` (owner-reported, A4 L12; confirm in the console, O-3); whether `intfloat/multilingual-e5-small` is offered as Free on this cluster and with which context window (O-3, L-06); where a short query is actually embedded (not observable from the client; vendor confirmation needed) |
| **Contractual or legal (X)** — accepted or not gating under D12-R; revisited only on a concrete requirement | Content of the Cloud terms, Cloud privacy policy and DPA (LG-1) and whether they cover the free tier and inference; retention and logging of inference inputs by Qdrant and its hosting sub-processors; the sub-processor list; the transfer mechanism for inference payloads; IIT policy on sending queries to a third party (D-16 recorded that IIT permission for Langfuse traces had not been obtained — the same question applies here); the owner's and users' jurisdictions and the law that applies; the required region, which the repository did not define (settled by D12-R: Seoul storage, US inference) |

### 13.3 Cross-region transfer

* **SEC filing text** (public records published by the SEC) is processed in the US for embedding.
  A4 decision 7 allows "approved SEC public-source material"; S §8 L182 restricts only non-public
  or sensitive data. Low sensitivity (I).
* **User query text** may contain personal data (K L18). If Cloud Inference embeds it, it may be
  processed in the US (CI-8/CI-9 unclear). S §8 L182 and A4 L46/L60 require region, retention and
  terms to be confirmed **before** such data is sent (R13). **The D12-R owner decision gives that
  confirmation** for anonymous visitor queries under the visitor-data boundary; R13 is satisfied.
* **Telemetry and logs** go to the US under every Managed Cloud option (LG-4).
* The rest of the system has its own locations, outside AMB-08: the IIT chat endpoint (receives the
  full question), the CII host (D-23), Supabase. The owner's scope decision is stated for the
  capstone; this package records it for Qdrant only and does not reassess those components.

### 13.4 Alternatives that keep inference in a required region

Assessed before the owner decision. With Seoul storage and US inference accepted (D12-R), none is
required; the table is kept for the record and for use only if a concrete requirement is later
identified. The options hold for any region R.

| Option | Inference location | Changes | Consequences |
|---|---|---|---|
| **R-a** Cloud Inference for public SEC text and project-authored queries; real user queries only after the X items are cleared and only as redacted text | US | none now | M6/M8 unaffected; user traffic waits for the owner and legal review |
| **R-b** Cloud Inference for SEC text; user queries embedded locally (FastEmbed, same model) and sent as raw vectors (CI-1) | SEC text US; user text on the CII host | query path only | Needs a cloud/local vector-equivalence test (L-06) and caller-side `"query: "` prefix (S §6 L151) |
| **R-c** All embedding local (FastEmbed in-process, A4 L38); raw vectors upserted | CII host (region of the owner's choosing) + cluster region | A4 decision 2 amendment; D12 becomes client-side vectors | No third-party inference; modular-monolith compatible (no extra service, ADR-0016); indexing CPU on the host |
| **R-d** EU cluster with a paid Qdrant-hosted model | EU | A4 decision 2 and D-15 | Only if R is the EU; free models are US-only (CI-9); new model, dimensions and re-index |
| Hybrid or Private Cloud + local inference (LG-5) | customer infrastructure | paid tier; A4/D-15 | Hybrid still shares telemetry and configuration with Qdrant; only Private Cloud shares none; Cloud Inference availability undocumented there |
| External provider via the Qdrant proxy (OpenAI, Cohere, Jina, OpenRouter) | provider's regions (not documented here) | new model, API keys | Not an in-region guarantee |

### 13.5 Outcome: owner decision D12-R

The earlier recommended default (R-a, with user queries held until the owner stated a region and
reviewed the Cloud terms) is superseded by the owner's decision of 2026-11-23:

* Public SEC text, project-authored queries and anonymous visitor queries all use Cloud Inference
  (US), with storage in the Seoul cluster, as A4 decision 2 already states. A4 is not amended. D12's
  port option (A recommended) remains open.
* B-USERS's residency precondition is met; the brief visitor advisory in the interface is the only
  remaining expectation before first user-facing use.
* The X items in §13.2 are not owner actions or gates. No additional query-redaction or
  local-embedding architecture is required for the intended public/project-data use case. CII does
  not promise confidentiality for arbitrary visitor input and advises visitors not to submit
  sensitive, personal or confidential information. No additional privacy infrastructure is
  introduced for this MVP. The existing masking in `query_text_redacted`, logs and traces (K L109)
  is unchanged.
* Residency, retention and terms are reopened only if a concrete legal, institutional or provider
  requirement is identified, not on speculative grounds.

This package gives no legal advice.
