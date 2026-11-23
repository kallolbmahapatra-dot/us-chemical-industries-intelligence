# AMB-08 — Traceability Matrix

**Status:** PROPOSAL / evidence record for owner decision. **AMB-08 is not resolved.** This matrix
traces every claim of the existing AMB-08 proposal and every requirement the recommended design
rests on to the exact source sections, so the owner can check the package without trusting it.
**Date:** 2026-11-23 · **Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18`.
Line numbers (`Lnnn`) refer to the files as they stand at that commit unless a PR #5 file is named.

## 1. Sources reviewed

| Abbr. | Source (path from repository root) | Ref / status as read |
|---|---|---|
| **PR4** | Pull request #4 "M1 foundation: provider configuration and Qdrant retrieval decision", branch `feat/d39-qdrant-cloud-retrieval-decision` | head `47e765825ac221908fbcca6b86c3d37f1fa25f18`, open, **draft**, base `implementation/m1-foundation` (`92f3dd1109d7877c9d1e23dc1e1f170bb37b6ad7`) |
| **PR5** | Pull request #5 "Integration and persistence foundation", branch `feat/pr5-integration-persistence-foundation` | head `84b9cc79d575370920902d2d01653b15a4332e4c`, open, **draft**, base = PR4's branch. Read-only; not modified |
| **P5** | `docs/implementation/qdrant-schema-reconciliation-proposal.md` | exists **only on the PR5 head** (`84b9cc7`), not on this branch; claims quoted in §3 |
| **P5R** | `docs/implementation/pr5-integration-persistence-foundation.md` §6 (AMB register), `pr5-live-verification-procedure.md` | PR5 head; evidence-level vocabulary and AMB-05…AMB-18 |
| **S** | `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` | "Owner-approved design; implementation and live schema validation pending" (L3); only the first §9 gate ticked (L186) |
| **S0** | `docs/infrastructure/qdrant-dev-collection-spec.v1.0.0.md` | superseded for implementation detail; unchanged |
| **A4** | `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md` | "Accepted for implementation on the feature branch; merge remains subject to PR review" (L3). Titled "(D-39)", colliding with the sealed D-39 (P5R AMB-12) |
| **C** | `architecture-design/v0.9.3/00_CONVENTIONS_AND_GLOSSARY.md` | normative on identifiers, enums, units, time (L5); package is the "controlling proposed baseline" (L3) |
| **E** | `…/E_DATA_MODEL.md` | PROPOSED, accepted under D-29 (register L65) |
| **F** | `…/F_MODULES_AND_CONTRACTS.md` | proposed |
| **G** | `…/G_INGESTION_AND_SOURCE_LIFECYCLE.md` | proposed |
| **H** | `…/H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` | **PROPOSED** (L3); Q item unticked (Q L47) |
| **I, K, L, N, O, M** | `…/I_LANGGRAPH_WORKFLOW.md`, `K_SECURITY_AND_THREAT_MODEL.md`, `L_EVALUATION_AND_OBSERVABILITY.md`, `N_TEST_STRATEGY_AND_ACCEPTANCE.md`, `O_MILESTONE_PLAN.md`, `M_REPOSITORY_STRUCTURE.md` | proposed |
| **A10** | `…/B_ADRS/ADR-0010-rag-and-qdrant.md` | Proposed (L3); Q item unticked (Q L34) |
| **A13** | `…/B_ADRS/ADR-0013-model-gateway-and-preflight.md` | Proposed |
| **A4s** | `…/B_ADRS/ADR-0004-modular-monolith.md` | sealed ADR with the same number as A4 (identifier collision) |
| **REG-D / REG-A / REG-R** | `…/registers/UNRESOLVED_DECISIONS_REGISTER.md`, `ASSUMPTIONS_REGISTER.md`, `RISK_REGISTER.md` | D-15 decided (Qdrant Free), D-17 open (BM25 mode) |
| **CHK** | `…/specs/chunking_experiments.v1.0.yaml` | freeze fields include `embedding_model_id`, `embedding_canary_hash`, `lexical_mode`, `lexical_config_hash` |
| **PF** | `…/specs/integration_preflight.v1.1.yaml` | P-EMB-01…07 and P-QD-01…06 |
| **VAL** | `…/00_SPECIFICATION_VALIDATION_REPORT.md` | evidence log E-24, E-25 |
| **BASE** | `docs/PROJECT_SPECIFICATION.md`, `docs/architecture/TARGET_ARCHITECTURE.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/data/DATA_MODEL.json` | baseline `docs/` |
| **EVAL** | `docs/evaluation/*`, `…/specs/evaluation_errata.v1.0.1.json` | searched for Qdrant/payload/point/chunk dependencies: **none found** (only `DATA_MODEL.json` and `integration_preflight.v1.1.yaml` mention them) |
| **CODE** | PR4 and PR5 `cii/config.py`, `cii/preflight.py`, `cii/platform/vectorstore/*`, `tests/**`, `.env.example` | read; no code is changed by this package |

Branches `main` (`b199ec4…`), `implementation/m1-foundation` (`92f3dd1…`), PR #4 and PR #5 heads were
fetched read-only; none is modified.

**Evidence levels:** **R** repo-recorded · **V** vendor claim cited by a repo document, not re-verified
(qdrant.tech did not resolve from this session) · **L** live Qdrant 1.20.2 verification needed ·
**I** inference.

## 2. Verdict vocabulary

| Code | Meaning |
|---|---|
| **C** | Confirmed against the sources |
| **CN** | Confirmed, with a nuance or refinement stated |
| **O** | Overstated or partly wrong |
| **LV** | Cannot be established from the repository; needs live verification |

## 3. Independent validation of each claim in the existing AMB-08 proposal (P5)

Each row restates one claim of P5 and gives the verdict from this session's own reading.

| ID | P5 section | Claim | Verdict | Evidence and notes |
|---|---|---|---|---|
| PC-01 | §2.1 | `point_id = chunk_id` (C, H, A10, E) differs from S's `UUIDv5(new namespace, chunk_id)` | **C** | C L61; H L98; A10 L13; E L1156; S L109–118 |
| PC-02 | §2.1 | S needs a new namespace constant that no document defines | **CN** | True (C L48 defines only `NS_CII`). **Refinement N-01:** S §4 also requires the namespace "recorded in the index manifest", and E `index_manifest` (L1125–1151) has no such column |
| PC-03 | §2.1 | `chunk_id` is a UUIDv5 by C's formula | **CN** | C L60 confirms. E's column comment (L981) abbreviates the formula (no `"chunk:"` prefix or namespace); C wins by its own rule (C L5) |
| PC-04 | §2.2 | One `issuer_id` cannot represent a co-registrant filing | **C** | F L771; H L128; N L41–42; E L756–768; recorded multi-filer case N L34(b) |
| PC-05 | §2.2 | `ciks` list vs S's single `cik` | **C** | H L107; S L49 |
| PC-06 | §2.2 | `issuer_names` missing in S | **CN** | Missing (S L44–64). **N-06:** H's `issuer_names` is header filers, not index-aligned with `issuer_ids` (E L842; H L106–108) |
| PC-07 | §2.2 | `filing_id` missing in S and needed | **CN** | Missing. But `filing_id = uuid5(NS_CII,"filing:"+accession)` (C L54), so it is derivable and 1:1 with `accession_number`; the *index* on it is redundant (D10) |
| PC-08 | §2.2 | Accession: F/E use `accession_number`, H's `accession` is the outlier | **CN** | F `Filing.accession_number`, E L685+; H L110. C §2.1 uses `accession` as a *form* label (C L34), not a field name |
| PC-09 | §2.2 | S "cannot satisfy V4" (needs filing-index URL and archive CIK) | **O** | V4 (H L215) compares URLs with `SecUrls` output computed from the registry's verified `archive_cik`; payload URLs are a convenience (H §8.1 step 4 L205). S forces PostgreSQL hydration, it does not make V4 unsatisfiable |
| PC-10 | §2.2 | S lacks `form_family`/`is_amendment`, which `RetrievalFilters` filters on | **CN** | Lacks them (S L51). A filter on `form` MatchAny could express families, but breaks H §4.3's one-to-one mapping (L128) and cannot express family `OTHER` (C L116) |
| PC-11 | §2.2 | Filing/report date representation conflicts (datetime vs integer) | **C** | S L52–53; H L113; C L245–246 (`date`, ET business date) |
| PC-12 | §2.2 | `fiscal_year` missing in S | **CN** | Missing. **N-02:** H's `fiscal_year` has no canonical stored source in E/F either |
| PC-13 | §2.2 | `section` vs `section_code`, incompatible vocabularies | **C** | S L54 (`"Item 1A"`); H §1.2 L31–34 (`10K.ITEM_1A`); F `Locator.section_code` |
| PC-14 | §2.2 | Verbatim `text` missing in S | **C** | S stores only `lexical_text` (S L46); H L120 |
| PC-15 | §2.2 | With S, V5 fails for every C2/C3 chunk | **CN** | Holds if `lexical_text` is used as evidence text (it carries the header, H L61). Under S, V5's input is undefined, there being no verbatim field. **N-03:** S's `text_hash` is value-equal to E's `embed_text_sha256` |
| PC-16 | §2.2 | Locator shapes incompatible | **CN** | S L75–97 vs F L743–746 (`page` int vs `page_hint` string; `locator_version`; names). E's JSONB comment (L995) omits offsets (they are columns) |
| PC-17 | §2.2 | Status field names and values conflict; neither set is in C §3 | **C** | S L99–107; H L119, L128; G L589; C L199 (`DerivedRowStatus` = `active`,`superseded`); C L77 requires registration |
| PC-18 | §2.2 | Schema-version value conflict (`1.0.1` vs `payload.v1`) | **C** | S L63; H L104; E L1137 |
| PC-19 | §2.3 | Collection name `cii_dev_v1` vs `cii_{env}_{index_id}`; one collection per index needed for M6 | **CN** | C L66, L274; H L93; A10 L13, L33; S L22. **N-08:** `chunker_short`/`index_version` undefined and `Environment` values differ from the implemented env var (P5R AMB-10) |
| PC-20 | §2.3 | Required index sets differ in names and types | **CN** | S L124–133 vs H L102–124. **N-07:** five H-indexed fields have no `RetrievalFilters` consumer |
| PC-21 | §2.4 | S's remark that `lexical_text` is not defined in the sealed architecture is inaccurate | **C** | S L38 vs H L121 and A10 L15 |
| PC-22 | §2.4 | Stemmer and stopwords required by H/A10, absent from S | **C** | H L95; A10 L15; S L29–32. Qdrant support/shape: **LV** (L-02) |
| PC-23 | §2.4 | Phrase matching appears only in S; compatibility with stemmer/stopwords must be confirmed live | **CN** | S L31; absent from H/A10. A4 L20 shows creation with word/lowercase/phrase/BM25 accepted on 1.20.2 (owner-reported) — **without** stemmer/stopwords; combination **LV** |
| PC-24 | §2.4 | Scoring serialization conflicts; live read-back not captured (AMB-17) | **CN** | S L32 vs H L95; P5R AMB-17. **N-10:** the A4 smoke collection, if it still exists, holds a live BM25 text index whose read-back would answer this read-only |
| PC-25 | §2.5 | A4 supersedes the IIT-embeddings assumption but does not mention H/A10 | **CN** | A4 L50 names only three baseline files. **N-11:** the sealed text affected is wider than H §3/A10 (§6 below) |
| PC-26 | §2.5 | Dense dimension fixed 384 in S/A4; "measured" in H/E | **C** | S L24; A4 L28; E L1132 |
| PC-27 | §2.5 | S does not state what text is embedded (`embed_text`, no manual prefix) | **C** | S L144–160 states prefixes and limits only; H L80 |
| PC-28 | §3, §5 | No `cii_dev_v1` collection is recorded; changing S now costs no rebuild | **CN** | R: S gates L186–197 unticked; A4 L49 lists only the smoke collection; PR4/PR5 read metadata only. **LV:** the owner's read-only list (O-1) confirms |
| PC-29 | §3 | S's payload has no implemented consumer except the validator's index list | **C** | `git grep` on both heads: only `cii/config.py`, `cii/preflight.py`, `cii/platform/vectorstore/qdrant_schema.py`, tests, fixtures, `.env.example` |
| PC-30 | §5 | A v1.0.1 collection "could not be migrated in place" | **O** | Only a point-ID change forces new points; renames/retypes/new indexes are payload-level (I; behaviour L-08). New-collection-plus-rebuild remains preferred for audit and `LIN-03`, not necessity |
| PC-31 | §6 | The PR5 validator is an acceptable temporary read-only validator, not an M6 gate | **CN** | `qdrant_schema.py` read: checks S §2/§5 only. Agree; additionally its required lists change under any outcome of D02/D04/D10 |
| PC-32 | §5 | The lexical configuration hash is a frozen field of the retrieval freeze | **C** | CHK `experiment.freeze.frozen_fields`; L §3.4 |
| PC-33 | header | The reconciliation is needed before any collection creation and M6 indexing | **CN** | Confirmed, and refined: `embed_text` format is fixed by **M3** chunkers (F L763–764), so D06 constrains M3 (N-04) |

**Tally (computed from the table above):** 33 claims — **14 C** (confirmed), **17 CN** (confirmed with nuance or refinement), **2 O** (overstated: PC-09, PC-30), **0 LV** as a sole verdict (live-only items are flagged inside CN rows PC-22, PC-23, PC-24, PC-28).

## 4. Findings new to this package (not in P5)

| ID | Finding | Evidence | Decision |
|---|---|---|---|
| N-01 | S §4 requires the point-ID namespace to be recorded in the index manifest; E `index_manifest` has no such column, so S's rule also needs an E amendment | S L109–118; E L1125–1151 | D04 |
| N-02 | `fiscal_year` has no canonical stored source: `filing` has no such column; `financial_fact.reported_fiscal_year` is the XBRL `fy` (after M4); `fiscal_year_end_mmdd` is per filer; a quarter's fiscal year is not the calendar year of its period end | H L114, L288; C L252; E L559, L685–750, L838, L1024 | D11 |
| N-03 | H defines `lexical_text` ≡ `embed_text`; S's `text_hash` (hash of `lexical_text`) is therefore value-equal to `embed_text_sha256`, not `text_sha256` | H L61, L121; E L992–993; S L57 | R3, D08 |
| N-04 | The exact `embed_text` serialization (separator, date format, `issuer_names` join) is unspecified, and `embed_text` is produced at M3 chunking | H L61; F L763–764; F §2.3 | D06 |
| N-05 | E5-small's 512-token limit puts the H §2.1 cap (0.8×) near 409 estimated tokens, below the nominal C1 512 / C2 800 targets; the cap's source (`embeddings.max_input_tokens`) came from the IIT preflight | S L146, L160; H L55–62; CHK L6 | D06 |
| N-06 | `issuer_names` (header filers) is not positionally aligned with `issuer_ids` (catalogued issuers) | E L842; H L106–108 | payload P07 |
| N-07 | `ciks`, `form`, `chunker_id` (no filter), `chunk_id` (redundant under `point_id = chunk_id`), `filing_id` (1:1 with `accession_number`) are indexed by H without a `RetrievalFilters` consumer | F L770–777; H L102–124 | D10 |
| N-08 | `chunker_short` and `index_version` are used by C/H/CHK but never defined; `Environment` values differ from the implemented env var | C L66, L216; H L136; P5R AMB-10 | D05 |
| N-09 | Payload-only differences need no re-embedding; only a point-ID change needs new points | §9.4 of the analysis | rebuild strategy |
| N-10 | The ADR-0004 smoke collection may already hold the BM25 read-back that AMB-17 asks for | A4 L20, L49 | O-2, D07 |
| N-11 | Sealed text assuming an IIT embeddings endpoint is wider than H §3/A10 (§6 below) | §6 | D12 |
| N-12 | H §5 `embed_query` and F §3 `VectorStore.query_dense(vector)` assume client-side vectors; Cloud Inference embeds server-side from text Documents, so the port and the H §3 query-embedding cache change | F L373; H L85, L156; S §6 | D12 |

## 5. Requirement → design traceability

| Requirement | Source | Demand on the Qdrant design | Design element | Decision |
|---|---|---|---|---|
| Citation V3 (registry equality) | H L214 | accession, form, date, section equal registry | P09–P16 verified against PostgreSQL | — |
| Citation V4 (URLs from verified `archive_cik`) | H L215; E `ck_archive_url_cik` | `archive_cik` + URLs | P08, P25, P26; I-05 | — |
| Citation V5 (`sha256(evidence text) == text_sha256`) | H L217 | verbatim evidence text and its hash | P21, P22; rule "never quote `lexical_text`" | D09 |
| Tampered payload text rejected | K L68 (T-16), L133 (SEC-T-04) | text hash checked against PostgreSQL | I-06 | D09 |
| Issuer scope, co-registrants | F L771; H L128; N L41–42 (`IDX-U-07`, `RET-I-06`) | list payload + MatchAny; refresh on link change | P05, P06 | R1 |
| Filters honoured | N L42 (`RET-I-02`); F L770–777 | one-to-one `must` mapping; status always filtered | §6 of the payload proposal | D01, D02, D10 |
| Deterministic rebuild, same point IDs | N L55 (`LIN-03`), L32 (`CT-03`) | deterministic IDs; stable top-10 | `point_id = chunk_id` | D04 |
| Index build/verify/activate/rollback; dimension mismatch; canary | N L41 (`IDX-I-01`, `IDX-I-03`, `IDX-U-04`); H §3, §4.4 | manifest with dimension and canary hash | `index_manifest` fields (E L1125–1151) | D12 |
| Retrieval readiness | N L41 (`IDX-I-06`); G §6.5 | `chunk_index_entry.status = upserted` counted | E L1153–1163 | — |
| One chunker per collection; per-index rollback | A10 L13, L33; H §4.4 | collection per index | `cii_{env}_{index_id}` | D05 |
| Hybrid via client RRF with identical filters | A10 L17; H §5 | dense and lexical queries use the same filter | §6 filter table | — |
| SEC deletion excluded but retained | G L589 | status flag in payload | `doc_status = withdrawn` | D01 |
| Corrections replace points | G L588 | delete old, upsert new | §9.4 matrix | — |
| Recall@k uses "same normalized artifact" | L L117 | artifact of a retrieved chunk | P19 | D10 |
| Frozen retrieval config | CHK `experiment.freeze.frozen_fields`; L §3.4 | `lexical_config_hash`, `embedding_canary_hash` available before freeze | `lexical_config` record; canary | D07, D12 |
| Free-tier capacity | REG-D D-15 L23; H §4.6; REG-R R-05 | sizing before every build | D09 (payload text), D10 (index count), L-11 | D09, D10 |
| Lexical mode by capability | REG-D D-17 L25; REG-A A-06 | full-text BM25 if ≥ 1.20 | `qdrant_fulltext_bm25` | D07 |
| Dense via Cloud Inference, hybrid, rebuildable index, failure behaviour | A4 L28–33 | model, 384, no cross-model mixing | §10 of the payload proposal | D06, D12 |
| E5 input contract | S L144–160 | 512-token limit, prefix behaviour, canary | D06; L-06 | D06 |
| Enums registered | C L77 | status enum must be in C §3 | D01 amendment | D01 |
| Date/time conventions | C L245–246, L252 | dates are dates; fiscal-year label rule | D02, D11 | D02, D11 |
| Contract versioning | F L958–962 | additive → minor; else major + ADR amendment | D03; schema axes | D03 |
| Sealed package untouched | S L14; A4 L51, L65 | no edit of `architecture-design/v0.9.3/` | D08-A (amendment instruments) | D08 |

## 6. Register of outdated IIT-embedding text (for D12)

All **R** unless noted. "Superseded" means A4 L50 already declares it so; everything else is *not yet*
amended and is not edited by this package.

| # | File : lines | What it still says | Status |
|---|---|---|---|
| 1 | `A_EXECUTIVE_SUMMARY.md` L43 | "dense IIT embeddings + BM25 …" | open |
| 2 | `B_ADRS/ADR-0010-rag-and-qdrant.md` L7 | context lists "IIT embeddings" | open |
| 3 | `B_ADRS/ADR-0013-model-gateway-and-preflight.md` L7 | embeddings from an IIT endpoint | open |
| 4 | same L11 | `EmbeddingModel` port; `IIT_EMBED_BASE_URL` | open |
| 5 | same L14 | `IIT_EMBED_MODEL` | open |
| 6 | same L16 | preflight embeddings dimension, batch, canaries | open |
| 7 | `F_MODULES_AND_CONTRACTS.md` L346 | `EmbeddingModel` protocol | open |
| 8 | same L363 | `EmbeddingRequest.purpose` values | open |
| 9 | same L373 | `VectorStore.query_dense(vector: list[float])` | open |
| 10 | `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` L62 | cap `0.8 × embeddings.max_input_tokens` from preflight | open |
| 11 | same L78–85 | §3 Embeddings (batching, retries, canary, LRU cache) | open |
| 12 | same L156 | `embed_query(req.query_text)` | open |
| 13 | `E_DATA_MODEL.md` L498, L1131–1133 | embedding purposes; model id "confirmed by preflight"; canary hash | open (fields compatible; procedure changes) |
| 14 | `00_CONVENTIONS_AND_GLOSSARY.md` L166–167 | `ModelEndpoint.embeddings`; `ModelCallPurpose.embedding_*` | open |
| 15 | same L309 | glossary example `embeddings.dimension` | open |
| 16 | `I_LANGGRAPH_WORKFLOW.md` L120 | `CapabilityFlags` `embeddings.*` | open |
| 17 | `K_SECURITY_AND_THREAT_MODEL.md` L76 | secret inventory `IIT_EMBED_API_KEY` | open |
| 18 | `N_TEST_STRATEGY_AND_ACCEPTANCE.md` L8, L18 | `FakeEmbeddingModel`; `EmbeddingModel` port conformance | open |
| 19 | same L87 | **M1 exit criterion** "IIT chat + embeddings reachable … embedding dimension measured" | open |
| 20 | `M_REPOSITORY_STRUCTURE.md` L29, L83 | `gateway.py (… EmbeddingModel)`; `FakeEmbeddingModel` | open |
| 21 | `specs/integration_preflight.v1.1.yaml` L19, L48–55, L83 | P-HOST-05, `iit_embeddings` P-EMB-01…07, `embeddings` capability flags | open |
| 22 | `specs/chunking_experiments.v1.0.yaml` L6 | `embedding_input_cap_factor` of `capabilities.embeddings.max_input_tokens` | open |
| 23 | `registers/ASSUMPTIONS_REGISTER.md` L8 | A-02 IIT embeddings endpoint | open |
| 24 | `registers/RISK_REGISTER.md` L8, L26 | R-02 (IIT quota for embeddings), R-20 (IIT silently changes model) | open (R-20 analogue applies to Cloud Inference) |
| 25 | `O_MILESTONE_PLAN.md` L10 | mandatory capstone "IIT chat + embeddings" | open (rubric wording; owner decision) |
| 26 | `00_SPECIFICATION_VALIDATION_REPORT.md` L191 | baseline decisions retained: "IIT chat and embeddings endpoints" | open |
| 27 | `docs/PROJECT_SPECIFICATION.md` L116, L190 | IIT embeddings endpoint; "Dense embeddings from IIT endpoint" | **superseded** (A4 L50) |
| 28 | `docs/architecture/TARGET_ARCHITECTURE.md` L25; `docs/REQUIREMENTS_TRACEABILITY.md` L6 | "IIT embeddings → Qdrant"; hosted-embeddings row | **superseded** (A4 L50) |

## 7. Field-level traceability (payload field → sources → decision)

| Field | S | H | F / E | C | Decision |
|---|---|---|---|---|---|
| `payload_schema_version` | L63 | L104 | F L960; E L1137 | — | D03 |
| `chunk_id` | L47 | L105 | F L757; E L981 | L60 | D04 |
| `filing_id` | — | L105 | F L515; E L686 | L54 | D10 |
| `doc_status` | `document_status` L64 | L119 | `DerivedRowStatus` (C L199) | L77 | D01 |
| `issuer_ids` / `ciks` | `issuer_id`/`cik` L48–49 | L106–107 | F L771; E L756–768 | — | R1 |
| `issuer_names` | — | L108 | E L835 (`conformed_name`) | — | — |
| `archive_cik` | — | L109 | E `filing.archive_cik` | L36 | — |
| `accession_number` | L50 | `accession` L110 | F `Filing`; E L685+ | L34 | R4 |
| `form`, `form_family`, `is_amendment` | `form` L51 | L111–112 | E `filing` | L38, L116 | D10 |
| filing / report dates | `filing_date`, `report_period_end` L52–53 | `…_int` L113 | F L773–774 | L245–246 | D02 |
| `fiscal_year` | — | L114 | F L775 | L252 | D11 |
| `section_code` | `section` L54 | L115 | F `Locator`; E `document_section` | — | R5 |
| `content_type` | — | L117 | E L991 | L133 | — |
| `chunker_id` | `chunker_version` L61 | L118 | E L987 | L67 | D10 |
| `normalized_artifact_id` | `artifact_id` L55 | — | F L756–761; E L985 | — | D10 |
| `locator` | L59, L75–97 | L123 | F L743–746 | — | R6 |
| `text`, `text_sha256` | — | L120, L122 | F L763–764; E L992 | — | D09, R2 |
| `lexical_text` | L46 | L121 | `ChunkText.embed_text` | — | D06, D07 |
| `embed_text_sha256` | `text_hash` L57 | (§2.1 L61) | E L993 | — | R3 |
| `sec_document_url`, `sec_filing_index_url` | `source_url` L58 | L124 | F L826; E `filing.sec_*` | — | — |
| `source_artifact_id`, `source_sha256`, `parser_version`, `embedding_model` | L55–56, L60, L62 | — | E `source_artifact`, `document_section`, `index_manifest` | — | D10 |

## 8. Mapping to existing registers

| Item | Where | Relation to this package |
|---|---|---|
| AMB-05 (EmbeddingModel vs Cloud Inference) | P5R §6 | D12 |
| AMB-06 (`VectorStore` write port deferred) | P5R §6 | D12; M6 |
| AMB-08 (Qdrant spec vs H/C) | P5R §6 | **this package; remains open until the owner decides** |
| AMB-09 (collection name) | P5R §6 | D05 |
| AMB-10 (env variable naming, `CII_ENVIRONMENT` values) | P5R §6 | D05 `{env}` mapping |
| AMB-12 (D-39 identifier collision) | P5R §6 | D08 note |
| AMB-17 (BM25 `scoring` serialization not captured) | P5R §6 | D07; L-01; O-2 |
| AMB-18 (P-QD-02 creates a temp collection) | P5R §6 | §10.3 of the analysis (canary prefix) |
| D-15 (Qdrant Free; sizing before M6) | REG-D L23; L62 | D09, D10, L-11 |
| D-17 / A-06 (BM25 mode by capability) | REG-D L25; REG-A | D07 |
| R-05, R-20 | REG-R L11, L26 | D09/D10 (capacity), D12 (canary) |

## 9. Decision → artifacts affected (future work; none is performed here)

| Decision | Document instrument (D08-A) | Code / tests / fixtures (future implementation PR) |
|---|---|---|
| D01 status | conventions enum registration; spec v2.0.0 | `cii/contracts/enums.py`; status index/filter; validator |
| D02 dates | spec v2.0.0 | filter translator; `REQUIRED_*_INDEXES`; fixtures |
| D03 schema version | spec v2.0.0; amendment states supersession of H §4.2 | `PayloadV1` + JSON Schema snapshot; manifest writer |
| D04 point ID | amendment note | UUIDv5 helpers, `CT-03` vectors; drop `chunk_id` index from required list |
| D05 naming | spec v2.0.0; conventions definitions | `cii/config.py` default and derivation; preflight messages |
| D06 embedding input | spec v2.0.0; chunking spec update | M3 chunkers (`embed_text`), canary texts |
| D07 BM25 | spec v2.0.0; `lexical_config` record | text-index request; validator stemmer/stopwords/scoring checks; fixtures |
| D08 authority | spec v2.0.0 + A4 amendment note | — |
| D09 text placement | spec v2.0.0 | payload writer/reader; sizing |
| D10 index set / echoes | spec v2.0.0 | `REQUIRED_KEYWORD_INDEXES` and friends |
| D11 fiscal year | spec v2.0.0 | `fiscal_year_label()` + test table |
| D12 embedding port/canary | A4/A13/F/PF amendment (next architecture revision) | `VectorStore` contract; fakes; canary procedure; preflight spec |

## 10. Attestation: sealed artifacts and branches

At the start of this workstream (`47e765825ac221908fbcca6b86c3d37f1fa25f18`) the following git object
IDs were recorded. They are unchanged on this branch (checked with the command below).

| Path | Git object ID at base |
|---|---|
| `architecture-design/v0.9.3` | `e489ded916913bb96a19a27b44c54bde57ca27a1` |
| `docs/evaluation` | `28fc0c7f95b3dad90c17b4cbb2dd5ee62208b8dc` |
| `docs/infrastructure` | `32ae78e4a118bf9bfc670fdc411796b9dfaa16a7` |
| `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` | `dc495d35b20db676c85eaa4f074c84db188291cd` |
| `docs/decisions` | `54b5312c3d4a868c7b6b7bc470ee88893e0d9ddc` |
| `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md` | `2a9f6b47a1d8d68c90530c7563a9c0b620dfb45c` |
| `architecture-design/v0.9.3/B_ADRS/ADR-0013-model-gateway-and-preflight.md` | `3f15466b13e107d35b9888088fb53c9487d3bb65` |
| `SHA256SUMS.json` | `3537ceb1ea8800a050e942d94f1d512d17a4a384` |
| `config` | `6b0344ad0e1f24d676089e74d9de5fd03be5841f` |

(`docs/infrastructure` and `docs/decisions` are directories; the trees are unchanged because this
package adds files only under `docs/architecture-proposals/`.)

```bash
git diff --stat 47e765825ac221908fbcca6b86c3d37f1fa25f18 HEAD -- architecture-design docs/infrastructure docs/decisions docs/evaluation config SHA256SUMS.json cii tests
```

Expected output: empty. Branch heads of PR #4 and PR #5 are read with `git ls-remote` and are not
written to.
