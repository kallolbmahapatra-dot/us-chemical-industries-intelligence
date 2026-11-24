# AMB-08 — Traceability Matrix (revision 7)

**Status:** Historical traceability/evidence record, not an approved implementation contract.
D01–D05, the high-level D06 dense-unit direction and D06 investigation directions (Option B first,
minimum splitting, explicit over-limit handling), D07 no-phrase direction, D08-A drafting authority,
D09-A, D10-B (keyword/E1/D1), D11-A1 and D12-R have owner-selected outcomes at their recorded scope.
D06's detailed contract, D07's formal amendment and D12's canary/M1 wording remain open. D09–D11
evidence gates remain open. These directions do not approve spec v2.0.0 or authorize implementation.
This matrix preserves source provenance and separates historical provider evidence from current
owner-selected architecture.
**Revision 7 change record (2026-11-24):** The owner directed Option B multivector/MaxSim as the first D06 physical-layout investigation, minimum splitting, and explicit reason-coded over-limit handling. These are investigation directions only, not final D06 approval. Option A remains fallback; Option C remains blocked by D04-A. D12 documentation now separates the IIT BGE embedding provider from Qdrant raw-vector storage and distinguishes IIT data-handling acceptance from D12-R Qdrant residency. No implementation or live operation is authorized.

**Date:** 2026-11-24 (revision 7) · **Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18` ·
**Implementation reviewed:** PR #5 head `660f08f91a007cb23ac5d695b2fe1fdca17030e3` (read only).
Line numbers (`Lnnn`) refer to the files as they stand at that commit unless a PR #5 file is named.

**Revision 5 change record (2026-11-24):** D09-A, D10-B with keyword/E1/D1 sub-choices, and
D11-A1 are owner-selected. This is a decision/traceability update only; no implementation, validator,
collection or live operation is authorized. L-11 (D09), L-05/L-08/L-11 (D10), and M3 header-FYE
semantics plus L-10 (D11) remain evidence gates. The v2.0.0 amendment still requires separate
owner approval.

## 1. Sources reviewed

| Abbr. | Source (path from repository root) | Ref / status as read |
|---|---|---|
| **PR4** | Pull request #4 "M1 foundation: provider configuration and Qdrant retrieval decision", branch `feat/d39-qdrant-cloud-retrieval-decision` | head `47e765825ac221908fbcca6b86c3d37f1fa25f18`, open, **draft**, base `implementation/m1-foundation` (`92f3dd1109d7877c9d1e23dc1e1f170bb37b6ad7`) |
| **PR5** | Pull request #5 "Integration and persistence foundation", branch `feat/pr5-integration-persistence-foundation` | Current head re-fetched 2026-11-24: `1a33a2c1fe57f64bdc89a2ce9c3e79da8f1a8cf5`, open, **draft**, base = PR4's branch. Application code last changed in `9548278`; subsequent commits through this head are documentation-only. The Qdrant implementation review therefore applies to the code snapshot, while this head contains the current documentation reconciliation. |
| **P5** | `docs/implementation/qdrant-schema-reconciliation-proposal.md` | exists **only on the PR5 head**; claims quoted in §3 |
| **P5R** | `docs/implementation/pr5-integration-persistence-foundation.md` §6 (AMB register), `pr5-live-verification-procedure.md` | PR5 head; AMB-05 … AMB-18 |
| **S** | `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` | "Owner-approved design; implementation and live schema validation pending" (L3); only the first §9 gate ticked (L186) |
| **S0** | `docs/infrastructure/qdrant-dev-collection-spec.v1.0.0.md` | superseded for implementation detail; unchanged |
| **A4** | `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md` | "Accepted for implementation on the feature branch; merge remains subject to PR review" (L3). Titled "(D-39)", colliding with the sealed D-39 (P5R AMB-12) |
| **C** | `architecture-design/v0.9.3/00_CONVENTIONS_AND_GLOSSARY.md` | wins on identifiers, enums, units, time (L5); package is the "controlling proposed baseline" (README L6, D-01) |
| **E** | `…/E_DATA_MODEL.md` | **owner-accepted** under D-29 (register L65; Q §2.3 ticked) |
| **F, G, H, I, K, L, M, N, O** | `…/F_MODULES_AND_CONTRACTS.md`, `G_INGESTION_AND_SOURCE_LIFECYCLE.md`, `H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` (PROPOSED, L3), `I_LANGGRAPH_WORKFLOW.md`, `K_SECURITY_AND_THREAT_MODEL.md`, `L_EVALUATION_AND_OBSERVABILITY.md`, `M_REPOSITORY_STRUCTURE.md`, `N_TEST_STRATEGY_AND_ACCEPTANCE.md`, `O_MILESTONE_PLAN.md` | controlling baseline; Q §2.3 items unticked |
| **A10, A13** | `…/B_ADRS/ADR-0010-rag-and-qdrant.md`, `…/B_ADRS/ADR-0013-model-gateway-and-preflight.md` | Proposed; Q §2.2 unticked |
| **A4s** | `…/B_ADRS/ADR-0004-modular-monolith.md` | sealed ADR with the same number as A4 (identifier collision) |
| **REG-D / REG-A / REG-R** | `…/registers/UNRESOLVED_DECISIONS_REGISTER.md`, `ASSUMPTIONS_REGISTER.md`, `RISK_REGISTER.md` | D-01, D-15, D-29 decided; D-17 open |
| **CHK** | `…/specs/chunking_experiments.v1.0.yaml` | freeze fields include `embedding_model_id`, `embedding_canary_hash`, `lexical_mode`, `lexical_config_hash` |
| **PF** | `…/specs/integration_preflight.v1.1.yaml` | P-EMB-01…07 and P-QD-01…06 |
| **AVR** | `…/specs/availability_rules.v1.1.yaml` | `period_matching_tolerance_days: 10` (L167) |
| **VAL** | `…/00_SPECIFICATION_VALIDATION_REPORT.md` | evidence log E-16, E-24, E-25 |
| **BASE** | `docs/PROJECT_SPECIFICATION.md`, `docs/architecture/TARGET_ARCHITECTURE.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/data/DATA_MODEL.json` | baseline `docs/` |
| **MP** | `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md` | controlling instruction of the package (README L9) |
| **EVAL** | `docs/evaluation/*`, `…/specs/evaluation_errata.v1.0.1.json` | searched: no Qdrant/payload dependency |
| **CODE** | PR4 and PR5 `cii/config.py`, `cii/preflight.py`, `cii/platform/vectorstore/*`, `tests/**`, `.env.example` | read; not changed |
| **VDOC** | `github.com/qdrant/landing_page` at `a774bf5fe6ad1d16f618a1c90eaa8f51b3792427` (Qdrant documentation source) | read 2026-11-23; files and SHA-256 in `EVIDENCE_LOG.md` E2.1 |
| **QAPI** | `github.com/qdrant/qdrant` tag `v1.20.2` (commit `23065a0bf6857c3e5da45f6c8939cc746cc0580e`), `docs/redoc/v1.20.x/openapi.json` | read 2026-11-23 |
| **TOK** | `tokenizer.json` of `intfloat/multilingual-e5-small` from two npm redistributions | `EVIDENCE_LOG.md` E1.1 |
| **VLEG** | Qdrant legal, privacy and security pages in `github.com/qdrant/landing_page` at `a774bf5…` | `EVIDENCE_LOG.md` E2.4 (LG-1 … LG-8); the binding Cloud terms and DPA at `cloud.qdrant.io` not read |
| **PR5I** | PR #5 implementation at `660f08f` (`qdrant_schema.py`, `qdrant.py`, `config.py`, contracts) | `EVIDENCE_LOG.md` E6; `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §12 |

Branches `main`, `implementation/m1-foundation`, PR #4 and PR #5 heads were fetched read-only; none
is modified.

**Evidence levels:** **R** repo-recorded · **D** vendor-documented (VDOC/QAPI), not observed on the
owner's cluster · **M** measured locally · **V** vendor claim cited by a repo document, not re-read ·
**L** live Qdrant 1.20.2 verification needed · **X** contractual or legal · **I** inference.

## 2. Verdict vocabulary

| Code | Meaning |
|---|---|
| **C** | Confirmed against the sources |
| **CN** | Confirmed, with a nuance or refinement stated |
| **O** | Overstated or partly wrong |
| **LV** | Cannot be established from the repository; needs live verification |

## 3. Independent validation of each claim in the existing AMB-08 proposal (P5)

Verdicts are unchanged from revision 1; notes marked **(rev 2)** add vendor-documented evidence.

| ID | P5 section | Claim | Verdict | Evidence and notes |
|---|---|---|---|---|
| PC-01 | §2.1 | `point_id = chunk_id` (C, H, A10, E) differs from S's `UUIDv5(new namespace, chunk_id)` | **C** | C L61; H L98; A10 L13; E L1156; S L109–118 |
| PC-02 | §2.1 | S needs a new namespace constant that no document defines | **CN** | True (C L48 defines only `NS_CII`). **N-01:** S §4 also requires it in the index manifest, which has no such column |
| PC-03 | §2.1 | `chunk_id` is a UUIDv5 by C's formula | **CN** | C L60. E's column comment (L981) abbreviates the formula; C wins (C L5) |
| PC-04 | §2.2 | One `issuer_id` cannot represent a co-registrant filing | **C** | F L771; H L128; N L41–42; E L756–768; N L34(b) |
| PC-05 | §2.2 | `ciks` list vs S's single `cik` | **C** | H L107; S L49 |
| PC-06 | §2.2 | `issuer_names` missing in S | **CN** | S L44–64. **N-06:** not index-aligned with `issuer_ids` |
| PC-07 | §2.2 | `filing_id` missing in S and needed | **CN** | Derivable `uuid5(NS_CII,"filing:"+accession)` (C L54); its index is redundant (D10) |
| PC-08 | §2.2 | Accession: F/E use `accession_number`, H's `accession` is the outlier | **CN** | H L110; C §2.1 uses `accession` as a form label (C L34) |
| PC-09 | §2.2 | S "cannot satisfy V4" | **O** | V4 (H L215) compares with `SecUrls` output from the registry's verified `archive_cik`; payload URLs are a convenience |
| PC-10 | §2.2 | S lacks `form_family`/`is_amendment` | **CN** | A `form` Match Any could emulate families but breaks H §4.3 and cannot express `OTHER` (C L116) |
| PC-11 | §2.2 | Date representation conflicts | **C** | S L52–53; H L113; C L245–246. **(rev 2)** date-only datetime strings documented (QD-9) |
| PC-12 | §2.2 | `fiscal_year` missing in S | **CN** | **N-02:** no canonical stored source in E/F either; rule in D11 |
| PC-13 | §2.2 | `section` vs `section_code` vocabularies | **C** | S L54; H L31–34; F `Locator` |
| PC-14 | §2.2 | Verbatim `text` missing in S | **C** | S L46; H L120 |
| PC-15 | §2.2 | With S, V5 fails for every C2/C3 chunk | **CN** | If `lexical_text` is used as evidence. **N-03:** S's `text_hash` equals `embed_text_sha256` |
| PC-16 | §2.2 | Locator shapes incompatible | **CN** | S L75–97 vs F L743–746 |
| PC-17 | §2.2 | Status names and values conflict; neither set in C §3 | **C** | S L99–107; H L119, L128; G L589; C L199, L77 |
| PC-18 | §2.2 | Schema-version value conflict | **C** | S L63; H L104; E L1137 |
| PC-19 | §2.3 | `cii_dev_v1` vs `cii_{env}_{index_id}`; one collection per index needed | **CN** | C L66, L274; H L93; A10 L13, L33. **N-08** |
| PC-20 | §2.3 | Required index sets differ | **CN** | S L124–133 vs H L102–124. **N-07** |
| PC-21 | §2.4 | S's remark that `lexical_text` is not in the sealed architecture is inaccurate | **C** | S L38 vs H L121, A10 L15 |
| PC-22 | §2.4 | Stemmer and stopwords required by H/A10, absent from S | **C** | H L95; A10 L15; S L29–32. **(rev 2)** documented on BM25 indexes (QD-3); acceptance on 1.20.2 is L-02 |
| PC-23 | §2.4 | Phrase matching only in S; compatibility with stemmer/stopwords must be confirmed live | **CN** | S L31; A4 L20. **(rev 2)** **N-21:** documented as independent of BM25 and filter-only (QD-2); the interaction remains L-02 |
| PC-24 | §2.4 | Scoring serialization conflicts; read-back not captured (AMB-17) | **CN** | **(rev 2)** both request forms documented (QD-1); only the read-back shape is L-01. **N-10:** smoke collection read-back (O-2) |
| PC-25 | §2.5 | A4 supersedes the IIT-embeddings assumption but does not mention H/A10 | **CN** | A4 L50 names three baseline files. **N-26:** 52 locations (§6) |
| PC-26 | §2.5 | Dense dimension fixed 384 in S/A4; "measured" in H/E | **C** | S L24; A4 L28; E L1132 |
| PC-27 | §2.5 | S does not state what text is embedded | **C** | S L144–160; H L80. **(rev 2)** prefix behaviour documented (CI-2, CI-3) |
| PC-28 | §3, §5 | No `cii_dev_v1` recorded; changing S costs no rebuild | **CN** | S gates unticked; A4 L49. **LV:** owner's O-1 |
| PC-29 | §3 | S's payload has no consumer except the validator's index list | **C** | `git grep` on both heads |
| PC-30 | §5 | A v1.0.1 collection "could not be migrated in place" | **O** | Only a point-ID change forces new points (**N-28**); renames and retypes are payload operations (rebuild analysis §9.3–§9.4) |
| PC-31 | §6 | The PR5 validator is an acceptable temporary read-only validator, not an M6 gate | **CN** | Checks S §2/§5 only; its lists change under D02/D04/D07/D10 |
| PC-32 | §5 | Lexical configuration hash is a frozen field | **C** | `CHK` freeze fields; L §3.4 |
| PC-33 | header | Reconciliation needed before any collection creation and M6 indexing | **CN** | `embed_text` format is fixed by **M3** chunkers (F L763–764) (N-04) |

**Tally (computed from the table):** 33 claims — **14 C**, **17 CN**, **2 O** (PC-09, PC-30), **0 LV**
as a sole verdict (live-only items are flagged inside PC-22, PC-23, PC-24, PC-28).

## 4. Findings new to this package (not in P5)

| ID | Finding | Evidence | Decision |
|---|---|---|---|
| N-01 | S §4 requires the point-ID namespace in the index manifest; E `index_manifest` has no such column | S L109–118; E L1125–1151 | D04 |
| N-02 | `fiscal_year` has no canonical stored source | H L114, L288; C L252; E L559, L685–750, L838, L1024 | D11 |
| N-03 | H defines `lexical_text` ≡ `embed_text`; S's `text_hash` is value-equal to `embed_text_sha256` | H L61, L121; E L992–993; S L57 | R3, D08 |
| N-04 | The exact `embed_text` serialization is unspecified, and `embed_text` is produced at M3 | H L61; F L763–764 | D06 |
| N-05 | Historical E5-small 512-token limit and pre-BGE cap analysis; superseded for the owner-selected IIT BGE provider. Do not reuse for BGE | S L146, L160; H L55–62; `CHK` L6 | D06 |
| N-06 | `issuer_names` (header filers) is not positionally aligned with `issuer_ids` | E L842; H L106–108 | P07 |
| N-07 | `ciks`, `form`, `chunker_id`, `chunk_id`, `filing_id` are indexed by H without a `RetrievalFilters` consumer | F L770–777; H L102–124 | D10 |
| N-08 | `chunker_short` and `index_version` are never defined; `Environment` values differ from the implemented env var | C L66, L216; H L136; P5R AMB-10 | D05 |
| N-09 | Payload-only differences need no re-embedding; only a point-ID change needs new points | rebuild analysis §9.3 | rebuild strategy |
| N-10 | The ADR-0004 smoke collection may already hold the BM25 read-back AMB-17 asks for | A4 L20, L49 | O-2, D07 |
| N-11 | Sealed text assuming IIT embeddings is wider than H §3/A10. **Superseded by N-26** | §6 | D12 |
| N-12 | H §5 `embed_query` and F §3 `query_dense(vector)` assume client-side vectors | F L373; H L85, L156; CI-1 | D12 |
| N-13 | Historical E5/XLM-R tokenizer evidence only; not applicable to BGE tokenizer or preprocessing | `EVIDENCE_LOG.md` E1 (M) | D06 |
| N-14 | Pipe-rendered tables tokenise at 2.41–2.53 characters per token; `ceil(chars/4)` under-counts them by up to 66 %; H's `0.8 × 512` cap admits table chunks of about 675 actual tokens | E1.3 (M) | D06b |
| N-15 | Every nominal target exceeds the 508-token budget for at least one profile (C1 2,048 chars → 525–844; C2 3,200 → 815–1,306; C3 1,600 → 412–660 plus header); C2 exceeds it for all | E1.3 (M) | D06b, D06c |
| N-16 | The contextual header costs 28–65 actual tokens; the H §2.1 template renders `period  \|` when `report_date` is null | E1.3 (M); H L61 (R) | D06a |
| N-17 | The tokenizer's normaliser turns newlines into whitespace: the `\n\n` separator costs 0 tokens and the model does not see paragraph breaks | E1.3 (M) | D06a |
| N-18 | C3's 40-row table groups (`CHK` L23) exceed the budget; about 13–15 rows fit with a capped header | E1.3 (M) | D06b |
| N-19 | Historical Qdrant Cloud Inference/E5 behaviour only; owner-selected IIT BGE service has separately owner-confirmed Qdrant-equivalent operational/API behaviour; do not infer E5 prefixes/model vector compatibility | CI-2 … CI-4, CI-6, CI-9 (D) | D06, D09, D12 |
| N-20 | Historical Qdrant Cloud Inference/E5 constraint only: the reviewed v1.20.x API has no embed-only path and the open-source server does not implement `Document` inference. This does not constrain the owner-selected IIT BGE client-side embedding path; CI uses fake embeddings and Qdrant raw-vector operations | CI-11, CI-12 (D); owner provider direction | D12 |
| N-21 | Phrase matching is independent of BM25 scoring and serves only the Phrase Match filter; no CII filter or query uses it | QD-2 (D); F L770–777, I L155 (R) | D07 |
| N-22 | BM25 `k`/`b` are query-time (named `k`, defaults 1.2/0.75); BM25 statistics are per shard and stale after deletes until optimisation | QD-4, QD-5 (D) | D07; LIN-03 |
| N-23 | G §5.3 already uses `fiscal_quarter_of`/`next_fiscal_year_end` with the 10-day 52/53-week tolerance of AVR L167 | G L274–281; AVR L167 (R) | D11 |
| N-24 | C §4 applied literally labels a 52/53-week year ending 2026-01-03 as FY2026 (the issuer's "fiscal 2025"); an 8-K `reportDate` is an event date, so an 8-K-derived label is wrong for earnings releases | C L252 (R); I | D11 |
| N-25 | `issuer.fiscal_year_end_mmdd` is the current submissions value; `filing_header_filer.fiscal_year_end_mmdd` is the value in the verified header as captured by CII. **Rev 3 correction:** that this is the value at filing is an inference (VAL L181 "SIC at filing"), not documented; the header can change (G L587) | E L559, L838; G L45, L71, L587; VAL E-16, L181 (R/I) | D11 |
| N-26 | The IIT-embedding text spans 52 locations in 29 files (§6), not 28 in 20; new ones include ADR-0010 L12, the C4 diagrams, G L547/L599, `CHK` L5, O L78, README L52, Q L118 and the master prompt | §6 (R) | D12, D08 |
| N-27 | Qdrant documents no collection rename; aliases switch atomically, so a naming change needs no data movement | QD-14 (D) | D05; rebuild §9.3 |
| N-28 | Point IDs cannot be changed in place, but vectors can be read back and re-upserted as raw vectors: a point-ID change forces new points, not re-embedding | QD-12, QD-13, CI-1 (D/I) | D04; rebuild §9.3 |
| N-29 | PR #5 at `660f08f` implements no payload model, status or environment enum, UUIDv5 helper or retrieval contract; its Qdrant surface is the read-only client, the v1.0.1 validator and a settings guard; PR #4 holds an identical copy of the validator rules | PR5I (R) | D08; §12 |
| N-30 | The v1.0.1 validator fails a collection built to the recommended design with 7 failures and 1 warning, and with at least 2 failures (`cik`, `section`) under every option combination; it checks no stemmer or stopwords and ignores extra indexes; 17 of 26 recommended fields are invisible to it | PR5I (R) | D07, D08, D10; §12.3 |
| N-31 | PR #5's collection-name allowlist `cii_[a-z0-9]+(?:_[a-z0-9]+)*` (≤ 64) accepts every proposed name and `cii_dev_v1`, without enforcing three `index_id` segments; F's `IndexId` regex admits names the allowlist rejects | PR5I; F §4.1 (R) | D05 |
| N-32 | PR #5's `CII_ENVIRONMENT` vocabulary (`local`, `test`, `staging`, `production`; default `local`) differs from C's `dev`, `ci`, `prod`; owner-selected D05-A maps the sole runtime value `production` to collection segment `prod`, but the default/config implementation still needs a separately approved change | PR5I; C L216 (R); D05-A owner direction | D05; AMB-10 implementation alignment |
| N-33 | The validator requires `lowercase is True` and `phrase_matching is True` in the read-back; if the live read-back omits default-valued parameters, it fails even a v1.0.1-conforming collection | PR5I (R); QAPI "Default: true" (D); L-01 | validator |
| N-34 | Stored cluster data stays in the deployment region (Seoul), but free-model inference runs in the US and telemetry and logs go to Qdrant's US management plane | LG-3, LG-4, CI-9 (D) | D12-R (accepted by the owner, 2026-11-23) |
| N-35 | The binding Cloud terms, Cloud privacy policy and DPA are at `cloud.qdrant.io` and were not read; the published website terms cover the website only; the published privacy policy covers account and access data, not inference payloads | LG-1, LG-2, LG-7 (D/X) | D12-R (not a gate under the owner decision) |
| N-36 | The repository defines no required data region; user queries "may contain personal data" and are masked only in `query_text_redacted`, logs and traces, not necessarily in text sent for embedding | K L18, L109; I L140 (R/I) | D12-R (owner decision: Seoul storage and US inference accepted; visitor advisory); R13 satisfied |
| N-37 | Every departure from S needs an owner-approved amendment of S; no spec v2.0.0 exists or is approved | S L3; D-01 (R) | D08; R14 |

## 5. Requirement → design traceability

| Requirement | Source | Demand on the Qdrant design | Design element | Decision |
|---|---|---|---|---|
| Citation V3 (registry equality) | H L214 | accession, form, date, section equal registry | P09–P16 verified against PostgreSQL | — |
| Citation V4 (URLs from verified `archive_cik`) | H L215; E `ck_archive_url_cik` | `archive_cik` + URLs | P08, P25, P26; I-05 | — |
| Citation V5 | H L217 | verbatim evidence text and its hash | P21, P22; never quote `lexical_text` | D09 |
| Tampered payload text rejected | K L68 (T-16), L133 (SEC-T-04) | text hash checked against PostgreSQL | I-06 | D09 |
| Issuer scope, co-registrants | F L771; H L128; N L41–42 | list payload + Match Any; refresh on link change | P05, P06 | R1 |
| Filters honoured | N L42 (`RET-I-02`); F L770–777 | one-to-one `must` mapping; status always filtered | payload proposal §6 | D01, D02, D10 |
| Deterministic rebuild, same point IDs | N L55 (`LIN-03`), L32 (`CT-03`) | deterministic IDs; stable top-10 | `point_id = chunk_id`; fresh collection without deletes (QD-5) | D04 |
| Index build/verify/activate/rollback; dimension mismatch; canary | N L41; H §3, §4.4 | manifest with dimension and canary hash | E L1125–1151 | D12 |
| Retrieval readiness | N L41 (`IDX-I-06`); G §6.5 | `chunk_index_entry.status = upserted` | E L1153–1163 | — |
| One chunker per collection; per-index rollback | A10 L13, L33; H §4.4 | collection per index | **Owner-selected D05-A:** `cii_prod_{index_id}` | D05 |
| Hybrid via client RRF with identical filters | A10 L17; H §5 | same filter for dense and lexical | payload proposal §6 | — |
| SEC deletion excluded but retained | G L589 | status flag in payload | `doc_status = withdrawn` | D01 |
| Corrections replace points | G L588 | delete old, upsert new | rebuild §9.3 | — |
| Recall@k on "same normalized artifact" | L L117 | artifact of a retrieved chunk | P19 | D10 |
| Frozen retrieval config | `CHK` freeze; L §3.4 | `lexical_config_hash`, `embedding_canary_hash` before freeze | `lexical_config`; canary | D07, D12 |
| Free-tier capacity | D-15; H §4.6; R-05 | sizing before every build | D09, D10, L-11 | D09, D10 |
| Lexical mode by capability | D-17; A-06 | full-text BM25 if ≥ 1.20 | `qdrant_fulltext_bm25` | D07 |
| Dense vectors from IIT BGE; Qdrant stores/searches raw vectors; rebuildable index and failure behaviour | Owner provider direction; PR #12 | model identity, dimension, canary and no cross-model mixing | payload proposal §10; D12 addendum | D06, D12 |
| 512-token hard limit, room for tokenizer and prefix | S §6 L160 | cap on actual tokens of `embed_text` | Historical E5 500-token working-budget proposal only; not approved for BGE | D06b |
| No caller prefix | S §6 L149; CI-2, CI-3 | `Document.text` = `embed_text` / raw query | R9 | D06a |
| CI without live calls | N L8 | provider client is mocked; Qdrant raw-vector store can be tested independently | deterministic fake embeddings | D12 |
| Enums registered | C L77, L5 | status enum in C §3 | D01 amendment | D01 |
| Date/time conventions | C L245–246, L252 | dates are dates; FY label rule | integer dates; derived FY | D02, D11 |
| No new canonical source for `fiscal_year` | E (D-29); standing instruction | derived payload value only | rule A1 | D11 |
| Contract versioning | F L958–962 | additive → minor; else major + ADR amendment | schema axes | D03 |
| Sealed package untouched | S L14; A4 L51 | no edit of `architecture-design/v0.9.3/` | D08-A instruments | D08 |
| No non-public or sensitive data to provider-managed inference before region, retention and terms are confirmed | S §8 L182; A4 L46, L60; K L18 | confirmation for each data class | owner decision D12-R (2026-11-23) confirms it for public SEC and financial information, project-authored material and anonymous visitor queries; B-USERS residency precondition met | D12-R, R13 |
| Departures from the approved spec need its amendment | S L3; D-01 | proposed changes inert until approved | R14 | D08 |

## 6. Register of IIT-embedding text (for D12 and the next architecture revision)

All entries **R**, found by `git grep` and read line by line (`EVIDENCE_LOG.md` E4). Text that
mentions IIT **chat** only, or embedding concepts that stay valid under Cloud Inference, is listed
after the register and needs no amendment. Vehicle: **NR** = next revision of the sealed package
(never edited in place); **SUP** = already superseded by A4 L50; **OWN** = owner or rubric authority;
**ARC** = archive copy, follows NR.

| # | File : lines | What it still says | Vehicle |
|---|---|---|---|
| IIT-01 | `architecture-design/v0.9.3/A_EXECUTIVE_SUMMARY.md` L24 | diagram node "IIT OpenAI-compatible chat + embeddings" | NR |
| IIT-02 | same L43 | "dense IIT embeddings + BM25" | NR |
| IIT-03 | same L63 | capstone row "IIT chat + embeddings" | NR / OWN |
| IIT-04 | `…/B_ADRS/ADR-0010-rag-and-qdrant.md` L7 | context requires "IIT embeddings" | NR |
| IIT-05 | same L12 | token sizes are estimates ("tokenizer unknown"), capped by "the embedding input limit measured at preflight" | NR (D06) |
| IIT-06 | `…/B_ADRS/ADR-0013-model-gateway-and-preflight.md` L7 | "embeddings come from an IIT OpenAI-compatible embeddings endpoint" | NR (D12) |
| IIT-07 | same L11 | `EmbeddingModel` port; `IIT_EMBED_BASE_URL` | NR (D12) |
| IIT-08 | same L14 | `IIT_EMBED_MODEL` | NR (D12) |
| IIT-09 | same L16–17 | preflight measures embeddings; capability flags "embedding dimension, batch size, max input tokens" | NR (D12) |
| IIT-10 | same L19 | quota guard records every model call, budgets from IIT quotas (embedding usage now comes from Qdrant) | NR (D12) |
| IIT-11 | same L26, L32–33 | `OpenAIEmbeddings` alternative; canaries; "≤ 30 embedding requests" | NR (D12) |
| IIT-12 | `…/C_C4_DIAGRAMS.md` L22 | IIT system node "OpenAI-compatible embeddings" | NR |
| IIT-13 | same L65 | container view "IIT chat and embeddings" | NR |
| IIT-14 | same L74 | app → IIT "query embeddings" | NR |
| IIT-15 | same L82 | worker → IIT "embeddings for indexing" | NR |
| IIT-16 | same L257–258 | dev/CI rows: `qdrant/qdrant` container with fake embeddings; cannot run Document inference (N-20) | NR (D12) |
| IIT-17 | `…/00_CONVENTIONS_AND_GLOSSARY.md` L166–167 | `ModelEndpoint.embeddings`; `ModelCallPurpose.embedding_index/embedding_query` | NR (D12) |
| IIT-18 | same L139 | `ChunkIndexStatus.embedded` (not separately observable with server-side inference) | NR (minor) |
| IIT-19 | same L309 | glossary example `embeddings.dimension` | NR |
| IIT-20 | `…/E_DATA_MODEL.md` L358, L495–501; `…/sql/0002_platform.sql` L82–88 | usage ledger with endpoint `embeddings`, purposes `embedding_*`, `input_items` | NR (D12) |
| IIT-21 | `…/E_DATA_MODEL.md` L1131–1133; `…/sql/0009_indexing.sql` L8–10 | `embedding_model_id` "confirmed by preflight", `embedding_dim` "measured at preflight", canary hash procedure | NR (fields compatible; procedure D12) |
| IIT-22 | `…/E_DATA_MODEL.md` L1157; `…/sql/0009_indexing.sql` L34 | `chunk_index_entry.status` value `embedded` | NR (minor) |
| IIT-23 | `…/F_MODULES_AND_CONTRACTS.md` L346–367 | `EmbeddingModel`, `EmbeddingRequest`, `EmbeddingResponse` | NR (D12) |
| IIT-24 | same L373 | `VectorStore.query_dense(vector: list[float])` | NR (D12) |
| IIT-25 | `…/G_INGESTION_AND_SOURCE_LIFECYCLE.md` L547 | chunk sanity "≤ embedding input limit (capability flag)" | NR (D06) |
| IIT-26 | same L599 | rebuildable from "the embedding endpoint" | NR |
| IIT-27 | same L624 | thread pool "for embedding batches" | NR (minor) |
| IIT-28 | `…/H_RETRIEVAL_AND_FINANCIAL_ENGINE.md` L62 | cap `0.8 × embeddings.max_input_tokens` from preflight | NR (D06) |
| IIT-29 | same L78–85 | §3 Embeddings: batching by preflight `max_batch`, canary re-embedding, LRU query cache | NR (D12) |
| IIT-30 | same L156 | `embed_query(req.query_text)` | NR (D12) |
| IIT-31 | `…/I_LANGGRAPH_WORKFLOW.md` L120 | `CapabilityFlags` `embeddings.*` | NR (D12) |
| IIT-32 | same L131 | executor model use "query embedding only" | NR (D12) |
| IIT-33 | `…/K_SECURITY_AND_THREAT_MODEL.md` L76 | secret `IIT_EMBED_API_KEY` | NR |
| IIT-34 | `…/M_REPOSITORY_STRUCTURE.md` L29, L48, L83 | `gateway.py (… EmbeddingModel)`, `indexing/embedder.py`, `FakeEmbeddingModel` | NR (D12) |
| IIT-35 | `…/N_TEST_STRATEGY_AND_ACCEPTANCE.md` L8, L18 | `FakeEmbeddingModel`; `EmbeddingModel` port conformance | NR (D12) |
| IIT-36 | same L41 | `IDX-I-03` dimension mismatch, `IDX-U-04` canary change (tests stay valid; procedure changes) | NR (minor) |
| IIT-37 | same L87 | **M1 exit criterion** "IIT chat + embeddings reachable … embedding dimension measured" | OWN (B-M1) |
| IIT-38 | `…/O_MILESTONE_PLAN.md` L10 | mandatory capstone "IIT chat + embeddings" | OWN (rubric) |
| IIT-39 | same L78 | stop-the-line on "embeddings quota … before M3 continues" | NR |
| IIT-40 | `…/specs/integration_preflight.v1.1.yaml` L10, L19, L48–55, L83 | `embedding_requests_max`; P-HOST-05 "IIT chat and embeddings endpoints"; `iit_embeddings` P-EMB-01…07; `embeddings` capability flags | NR (D12) |
| IIT-41 | `…/specs/chunking_experiments.v1.0.yaml` L5–L6 | "tokenizer of the IIT model is unknown"; cap of `capabilities.embeddings.max_input_tokens` | NR (D06) |
| IIT-42 | `…/registers/ASSUMPTIONS_REGISTER.md` L8 | A-02 IIT embeddings endpoint | NR |
| IIT-43 | `…/registers/RISK_REGISTER.md` L8, L26 | R-02 IIT quota for embeddings; R-20 "silently changed by IIT" (analogue applies to Cloud Inference) | NR |
| IIT-44 | `…/P_RISKS_ASSUMPTIONS_DECISIONS.md` L25 | R-02 summary "embeddings for three chunkers" | NR |
| IIT-45 | `…/00_SPECIFICATION_VALIDATION_REPORT.md` L121, L191 | "unknown embedding quota"; baseline retained "IIT chat and embeddings endpoints" | NR |
| IIT-46 | `…/README.md` L52 | preflight conditions "IIT chat and embedding checks (A-01 … A-03)" | NR |
| IIT-47 | `…/Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` L118 | "IIT chat/embedding checks (A-01 … A-03)" | NR |
| IIT-48 | `…/release/architecture-design-0.9.3.zip` | sealed archive copies of IIT-01 … IIT-47 | ARC |
| IIT-49 | `docs/PROJECT_SPECIFICATION.md` L116, L190 | IIT embeddings endpoint; "Dense embeddings from IIT endpoint" | SUP |
| IIT-50 | `docs/architecture/TARGET_ARCHITECTURE.md` L25 | "IIT embeddings → Qdrant" | SUP |
| IIT-51 | `docs/REQUIREMENTS_TRACEABILITY.md` L6 | hosted-embeddings row | SUP |
| IIT-52 | `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md` L85, L419 | requirement "IIT-provided OpenAI-compatible embeddings endpoint" | OWN |

**Counts:** 52 locations in 29 files (the ZIP counted once). By vehicle: NR 45 (IIT-03 is also OWN),
OWN only 3 (IIT-37, IIT-38, IIT-52), ARC 1, SUP 3. No embedding port exists in code (P5R AMB-05);
PR #5's `cii/contracts/enums.py` `ModelCallPurpose` mirrors IIT-17's values `embedding_index` and
`embedding_query` (at both `84b9cc7` and `660f08f`) and follows IIT-17's amendment (implementation
PR, not counted as architecture text).

**Reviewed and needing no amendment** (embedding concepts valid under Cloud Inference, or IIT chat
only): E L183, L993 (`embed_text_sha256`); C L66, L164, L231 (`index_id`, `EventStage.embed`,
`EMBED_*` codes); `CHK` L27, L30, L39, L44, L54; F L235, L760, L764, L915; G L28, L500, L510, L581;
H L55, L70–74, L136; L L41, L130; A_EXEC L67; D L190, L329; ADR-0008 L19; ADR-0010 L32; ADR-0016
L7–L25 (IIT network path for chat); VAL L67, `VALIDATION_REPORT_0.9.3.md` L178; root `README.md` L39;
`cii/preflight.py` (IIT chat only). Historical packages `architecture-design/v0.9.1/`, `v0.9.2/` and
`architecture-design-0.9.2.zip` are superseded and need no amendment.

## 7. Field-level traceability (payload field → sources → decision)

| Field | S | H | F / E | C | Decision |
|---|---|---|---|---|---|
| `payload_schema_version` | L63 | L104 | F L960; E L1137 | — | D03 |
| `chunk_id` | L47 | L105 | F L757; E L981 | L60 | D04 |
| `filing_id` | — | L105 | F L515; E L686 | L54 | D10 |
| `doc_status` | `document_status` L64 | L119 | `DerivedRowStatus` (C L199) | L77 | D01 |
| `issuer_ids` / `ciks` | `issuer_id`/`cik` L48–49 | L106–107 | F L771; E L756–768 | — | R1 |
| `issuer_names` | — | L108 | E L835 | — | — |
| `archive_cik` | — | L109 | E `filing.archive_cik` | L36 | — |
| `accession_number` | L50 | `accession` L110 | F `Filing`; E L687 | L34 | R4 |
| `form`, `form_family`, `is_amendment` | `form` L51 | L111–112 | E L688–690 | L38, L116 | D10 |
| filing / report dates | L52–53 | `…_int` L113 | F L773–774; E L691–692 | L245–246 | D02 |
| `fiscal_year` | — | L114 | F L775, L797 | L252 | D11 |
| `section_code` | `section` L54 | L115 | F `Locator`; E `document_section` | — | R5 |
| `content_type` | — | L117 | E L991 | L133 | — |
| `chunker_id` | `chunker_version` L61 | L118 | E L987 | L67 | D10 |
| `normalized_artifact_id` | `artifact_id` L55 | — | F L756–761; E L985 | — | D10 |
| `locator` | L59, L75–97 | L123 | F L743–746 | — | R6 |
| `text`, `text_sha256` | — | L120, L122 | F L763–764; E L992 | — | D09, R2 |
| `lexical_text` | L46 | L121 | `ChunkText.embed_text` | — | D06, D07, R7 |
| `embed_text_sha256` | `text_hash` L57 | (§2.1 L61) | E L993 | — | R3 |
| `sec_document_url`, `sec_filing_index_url` | `source_url` L58 | L124 | F L826; E `filing.sec_*` | — | — |
| `source_artifact_id`, `source_sha256`, `parser_version`, `embedding_model` | L55–56, L60, L62 | — | E `source_artifact`, `document_section`, `index_manifest` | — | D10 |

## 8. Mapping to existing registers

| Item | Where | Relation to this package |
|---|---|---|
| AMB-05 (EmbeddingModel vs Cloud Inference) | P5R §6 | D12 |
| AMB-06 (`VectorStore` write port deferred) | P5R §6 | D12; M6 |
| AMB-08 (Qdrant spec vs H/C) | P5R §6 | **this package; open until the owner decides** |
| AMB-09 (collection name) | P5R §6 | D05 |
| AMB-10 (env variable values) | P5R §6 | D05 `{env}` mapping |
| AMB-12 (D-39 identifier collision) | P5R §6 | D08 note |
| AMB-17 (BM25 `scoring` read-back not captured) | P5R §6 | D07; L-01; O-2 |
| AMB-18 (P-QD-02 creates a temporary collection) | P5R §6 | canary prefix (D05); rebuild analysis §10.3 |
| D-15 (Qdrant Free; sizing before M6) | REG-D L23, L62 | D09, D10, L-11 |
| D-17 / A-06 (BM25 mode by capability) | REG-D L25; REG-A | D07 |
| R-05, R-20 | REG-R L11, L26 | D09/D10 (capacity), D12 (canary) |

## 9. Decision → artifacts affected (future work; none is performed here)

"Spec v2.0.0" below names the **proposed** instrument of D08-A; it does not exist, and none of
these artifacts changes before the owner approves a drafted amendment. D09–D11 have owner-selected
design directions, but their selections do not approve the amendment text or authorize implementation.

| Decision | Document instrument (D08-A) | Code / tests / fixtures (future implementation PR) |
|---|---|---|
| D01 status | conventions enum registration; spec v2.0.0 | `cii/contracts/enums.py`; status index/filter; validator |
| D02 dates | spec v2.0.0 | filter translator; required index lists; fixtures |
| D03 schema version | spec v2.0.0 with supersession of H §4.2 | `PayloadV1` + JSON Schema snapshot; manifest writer |
| D04 point ID | amendment note | UUIDv5 helpers, `CT-03` vectors; drop the `chunk_id` index from the required list |
| D05 naming | spec v2.0.0; conventions definitions | `cii/config.py` default and derivation; preflight messages |
| D06 embedding input and size | spec v2.0.0; H §2.1 and `CHK` L5–L6 amendment in the next revision | Owner-selected IIT BGE-small-en-v1.5 provider; M3 must measure BGE-compatible serialization, dense-unit planner, accepted budget and table/overflow distributions; no E5 cap transfers |
| D07 BM25 | spec v2.0.0; `lexical_config` record | text-index request; validator (stemmer/stopwords/scoring; phrase matching per decision); fixtures |
| D08 authority | spec v2.0.0 + A4 amendment note | — |
| D09 text placement | spec v2.0.0 (owner-selected A; approval still pending) | payload writer/reader; sizing |
| D10 index set / echoes | spec v2.0.0 (owner-selected B, keyword/E1/D1; approval still pending) | required index lists |
| D11 fiscal year | spec v2.0.0 (owner-selected A1; approval still pending; rule and test table) | `fiscal_year_label()` shared with G §5.3 helpers; I-15 in `verify` |
| D12 embedding port/canary/residency | A13/F/PF/N/C4 amendment in the next revision (§6 register); no A4 amendment (residency decided by the owner, D12-R) | dual-mode `VectorStore`; fakes; canary procedure; usage ledger; preflight spec. Residency decided by the owner (D12-R): No additional query-redaction or local-embedding architecture is required for the intended public/project-data use case. CII does not promise confidentiality for arbitrary visitor input and advises visitors not to submit sensitive, personal or confidential information. No additional privacy infrastructure is introduced for this MVP. |

## 10. Attestation: sealed artifacts and branches

At the start of this workstream (`47e765825ac221908fbcca6b86c3d37f1fa25f18`) the following git object
IDs were recorded. They are unchanged on this branch after revision 2 (checked with the command
below; this package adds and edits files only under `docs/architecture-proposals/`). Revisions 3
and 4 were checked the same way.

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

```bash
git diff --stat 47e765825ac221908fbcca6b86c3d37f1fa25f18 HEAD -- architecture-design docs/infrastructure docs/decisions docs/evaluation config SHA256SUMS.json cii tests prompts
```

Expected output: empty. Branch heads of PR #4 and PR #5 are read with `git ls-remote` and are not
written to.
