# AMB-08 — Evidence Log (revision 3)

**Status:** Historical evidence record, not an approved design contract. The E5-small/XLM-R
tokenizer measurements below are model-specific technical evidence only. The owner has not selected
an embedding provider; D06 selects dense units derived from canonical chunks, while the detailed
unit/input contract remains open. Do not interpret these measurements as a selected tokenizer, cap,
prefix rule, serialization or provider guarantee. They are retained for audit and conditional reuse.
**Date:** 2026-11-23 · **Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18`.
**Companions:** `OWNER_DECISION_BRIEF.md` (start there), `OPEN_DECISIONS.md`,
`CANONICAL_PAYLOAD_PROPOSAL.md`, `COMPATIBILITY_AND_REBUILD_ANALYSIS.md`, `TRACEABILITY_MATRIX.md`.

**Evidence levels** (used across the package from revision 2):

| Level | Meaning |
|---|---|
| **R** | Repo-recorded: read in this repository in this session |
| **D** | Vendor-documented: read in this session from the vendor's own documentation source at a pinned commit (E2). It states documented behaviour, **not** behaviour observed on the owner's cluster |
| **M** | Measured locally in this session (tokenizer counts, computed identifiers); no service contacted |
| **V** | Vendor claim cited by a repository document and **not** re-read in this session |
| **L** | Needs live verification on the owner's Qdrant Cloud cluster (1.20.2) |
| **X** | Contractual or legal: depends on the owner's Qdrant Cloud agreement, DPA, sub-processor terms, IIT policy or applicable law; neither documentation nor the cluster settles it. No legal advice is given |
| **I** | Inference by the author of this package |

**Boundaries.** No Qdrant cluster, IIT endpoint, SEC endpoint, Supabase project or other live
service was contacted. No credential was requested, read or used. Only public, unauthenticated
documentation and package registries were read (E5).

---

## E1. Historical conditional evidence: E5-small tokenizer and 512-token budget

**Applicability warning.** E1 is specific to `intfloat/multilingual-e5-small` and the earlier
Qdrant Cloud Inference scenario. It is not provider-neutral and is not a D06 selection. Reuse only
if a later provider-authority decision and detailed D06 contract make this exact model/input path
applicable; otherwise repeat measurements for the selected provider/model and unit serializer.

### E1.1 Provenance (M)

`huggingface.co` did not resolve from this session (E5), so the tokenizer was taken from two
independently published npm packages that redistribute the upstream model files. Only the tokenizer
and configuration files were extracted by streaming the tarballs; no package code was run and no
ONNX weights were stored.

| Copy | npm package | Version (published) | `tokenizer.json` SHA-256 | Notes |
|---|---|---|---|---|
| A | `dsh-plugin-discover-model` | 0.1.0 (2026-10-25) | `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39` | `config.json` `_name_or_path = intfloat/multilingual-e5-small`; package manifest records the same SHA-256 |
| B | `@jee1/memento-embedding-e5-small-ko-v2` | 1.0.0 (2026-11-15) | `cd98e5698b201ba914efb8c18b6709fa8735ab71dcad8d2b431e52e8bf68d932` | fine-tune of the same base; used only to cross-check the tokenizer |

Checks performed (M):

* Both files hold a `Unigram` model with an **identical** vocabulary of **250,002** entries; the
  normaliser and post-processor are identical; the pre-tokenizer and decoder differ only in
  serialisation (`add_prefix_space: true` versus `prepend_scheme: "always"`, the same behaviour).
* Every measurement in E1.3 gives **identical** results with copy A and copy B.
* `tokenizer_class = XLMRobertaTokenizer`, `model_max_length = 512` (`tokenizer_config.json`),
  `max_position_embeddings = 512` (`config.json`), consistent with S §6 L146 ("documented 512-token
  input limit").
* Sanity vector: `"Hello world"` encodes to `[0, 35378, 8999, 2]` (`<s> ▁Hello ▁world </s>`), the
  XLM-RoBERTa encoding.

What this does **not** establish: that Qdrant Cloud Inference uses byte-identical tokenizer files,
counts its context window the same way, or adds the prefix before counting (L-06).

### E1.2 Method (M)

* Tokenizer library `tokenizers==0.20.3` (PyPI), local only.
* **Content tokens** = `encode(text, add_special_tokens=False)`; the model input adds `<s>` and
  `</s>` (2 tokens, measured).
* **Estimated tokens** = `ceil(chars / 4)` (`CHK` L5, H §2.1 L62). **Characters** = Unicode code
  points after H §1.1 normalisation (NFKC, NBSP → space, whitespace runs collapsed, `\n\n` kept).
* Text profiles (no SEC filing text is stored in the repository and sec.gov was not contacted):
  the official Form 12b-25 wording held in `architecture-design/v0.9.3/tests/nt_fixtures.py`, and
  **synthetic** SEC-style samples written for this measurement (risk-factor narrative, cover-page
  regulatory text, chemistry terminology, number-heavy MD&A, and two data tables rendered as
  pipe-delimited rows per H §1.1). Appendix A holds the samples verbatim; every figure is invented.
* Worst case per profile: maximum content tokens over sliding windows (step 97 characters, cut at a
  space) of a repeated stream of that profile; ceilings by binary search on the window width.
* Queries: the 80 queries of `docs/evaluation/evaluation_dataset.json`, encoded with the provider
  `"query: "` prefix and the two special tokens.
* Script: Appendix B. Output of copy A equals output of copy B.

### E1.3 Results (M)

**Per profile** (one sample each):

| Profile | Chars | Estimated tokens | Actual tokens | Chars per token | Actual ÷ estimated |
|---|---|---|---|---|---|
| Narrative (risk factors) | 1,868 | 467 | 385 | 4.85 | 0.82 |
| Regulatory cover text | 940 | 235 | 226 | 4.16 | 0.96 |
| Form 12b-25 official wording | 1,184 | 296 | 298 | 3.97 | 1.01 |
| Chemistry terminology | 860 | 215 | 256 | 3.36 | 1.19 |
| Number-heavy MD&A | 1,263 | 316 | 318 | 3.97 | 1.01 |
| Data table (income statement) | 1,299 | 325 | 514 | 2.53 | 1.58 |
| Data table (long-term debt) | 1,094 | 274 | 454 | 2.41 | 1.66 |

**Fixed overheads:**

| Item | Tokens | Note |
|---|---|---|
| `<s>` + `</s>` | 2 | added to every model input |
| `"passage: "` before a chunk | 2 | `▁passage`, `:`; the trailing space merges with the next word |
| `"query: "` before a query | 3 | `▁que`, `ry`, `:` |
| `\n\n` separator between header and text | 0 | the normaliser maps newlines to whitespace: the model does not see paragraph breaks |
| Contextual header, single filer, short title | 28 | estimated 20 |
| Contextual header, two filers, MD&A title | 46 | estimated 43 |
| Contextual header, worst case (two filers + `+2`, `10-K/A`, long title) | 65 | estimated 57 |
| Contextual header, 8-K with empty `report_date` | 33 | the template renders `period  \|`; null handling is unspecified (N-16) |
| Longest of the 80 evaluation queries (full input) | 31 | mean 22; queries never approach the limit |

**Budget.** 512 positions − 2 special tokens − 2 prefix tokens = **508** tokens for `embed_text`
when Cloud Inference adds `"passage: "` (D, E2). A margin of 8 tokens gives the recommended working
budget of **500** (D06). With the header capped at 64 tokens (D06), C2/C3 text has **436** tokens.

**Worst actual tokens at each nominal target** (text only, no header):

| Width | Prose | Number-heavy MD&A | Tables | Verdict against 508 |
|---|---|---|---|---|
| C1 target 512 est. = 2,048 chars | 556 | 525 | 844 | all three exceed |
| C2 target 800 est. = 3,200 chars | 828 | 815 | 1,306 | all three exceed |
| C3 target 400 est. = 1,600 chars | 449 | 412 | 660 | tables exceed; prose + header of 28–65 reaches 477–514 |
| H cap `0.8 × 512` = 409 est. = 1,636 chars | 457 | 421 | 675 | tables exceed |

**Largest window (characters, estimated tokens) whose worst case fits a token budget:**

| Budget (actual tokens) | Use | Prose | Number-heavy MD&A | Tables |
|---|---|---|---|---|
| 508 | no margin | 1,857 (465) | 1,976 (494) | 1,216 (304) |
| 500 | C1 working budget | 1,816 (454) | 1,952 (488) | 1,188 (297) |
| 472 | C2/C3, header 28 | 1,697 (425) | 1,846 (462) | 1,119 (280) |
| 454 | C2/C3, header 46 | 1,626 (407) | 1,768 (442) | 1,074 (269) |
| 436 | C2/C3, header capped at 64 | 1,560 (390) | 1,691 (423) | 1,034 (259) |

**Table rows:** 16–33 tokens per row (mean 25.7) in the income statement, 23–46 (mean 30.3) in the
debt table; header rows 31 and 46. With a 64-token contextual header and a repeated table header
row, 436 − 46 = 390 tokens hold about 13–15 rows, not the 40 rows of `CHK` L23.

### E1.4 Limits of this evidence

* The profiles are single samples (one official form text, the rest synthetic). They establish the
  **mechanism** (tables and dense terminology tokenise at 2.4–3.4 characters per token, prose at
  about 4–4.9) and **order-of-magnitude** ceilings, not corpus statistics. The token distribution of
  the real chunk sets must be measured at M3 with the pinned tokenizer (D06), which needs no live
  service.
* Whether the provider's context window is exactly 512 including the prefix, and what it does past
  it, is L-06. The vendor documents silent truncation (E2), so overflow would not raise an error.

---

## E2. Qdrant vendor documentation (D)

`qdrant.tech` did not resolve from this session (E5). The same documentation is published from the
vendor's public repository `github.com/qdrant/landing_page`; it was read at commit
`a774bf5fe6ad1d16f618a1c90eaa8f51b3792427` (branch `master` on 2026-11-23). These pages describe the
**current** documentation, which may be newer than the owner's 1.20.2 server; the API schema below
is therefore also read from the server's own repository at the `v1.20.2` tag.

### E2.1 Files read

| Path under `qdrant-landing/content/documentation/` (or as stated) | SHA-256 |
|---|---|
| `cloud/inference.md` | `90ecc1b5b579a11888664835c6ba0080748467913a0981569b47dcff8c4e4525` |
| `inference/_index.md` | `6293a329ea5140bb1f98e7650982cb0374b95ec2deb656da83cf204528fd097e` |
| `inference/inference-api.md` | `9aaf4967751efc9e14d558bfd6381c91e288346c02ab6106f964f0c6e5b06b13` |
| `inference/cloud-inference.md` | `a99602a504e7dc86ea9dba71ad3636000da795f00733e45016b9d76221b68e8d` |
| `search/text-search/full-text-search.md` | `f190ad7e44a7006802c67f56947512f563f2fbb2e0fe885ce4b29ffcad7b8164` |
| `search/filtering.md` | `c9ded03160b2555a6114f01fa026aba3df5dc0e8e79524164abe75877edb5c4b` |
| `manage-data/indexing.md` | `fd4673ab37ce20aee2684354259fdf19e7f95f0bc57acb7bb82ee852338c0627` |
| `manage-data/payload.md` | `048a98bc28f8f3c4444b5a368ff20af9b40a63ed5e8659487c8463fedf6516ca` |
| `manage-data/points.md` | `0e2f7e5b66890ffffad2353da67250723bb43b033c8668fd316dc3f9fb50cb50` |
| `manage-data/collections.md` | `3c78cd82f349cddae10ba23c9e8870211bbab394b8fd0e6d3ea3328949e0934a` |
| `qdrant-landing/data/cloud_inference_models.json` | `83511f707178ccfc09751c5c84f528edeaf52c3525ef5f78fa4d9782f002c1bf` |
| `github.com/qdrant/qdrant` tag `v1.20.2` (commit `23065a0bf6857c3e5da45f6c8939cc746cc0580e`): `docs/redoc/v1.20.x/openapi.json` (`info.version = v1.20.x`) | `86eea457b136f628b28fd431daab56bbe6913b4b73090c7d64d8bec1957fa1b1` |

### E2.2 Cloud Inference input semantics

| ID | Documented statement (paraphrase; file : line) | Consequence for CII |
|---|---|---|
| CI-1 | Instead of vectors, requests pass Inference Objects; a `Document` is `{text, model, options}` (`inference-api.md` L8–22). OpenAPI v1.20.x: `Document` requires `text` and `model`; `options` "will be passed to the inference service as-is"; `VectorInput` accepts raw vectors **or** a `Document` | Upsert and query send `embed_text` / the raw query as `Document.text` with `model = intfloat/multilingual-e5-small`; raw vectors remain accepted |
| CI-2 | For a model from the E5 family the proxy prepends `"passage: "` on upsert and `"query: "` on query; "You don't need to add these prefixes yourself" (`cloud-inference.md` L40–44) | No caller prefix (S §6 L149 confirmed as documented) |
| CI-3 | "If your input text already starts with the correct prefix, it's left unchanged" (L46); applies to supported Qdrant-hosted models, not to external providers (L48) | A caller-added prefix would not double, but the hashes would then cover a different string; keep the rule "no caller prefix" |
| CI-4 | "If the input text exceeds the context window, it is truncated to fit within the limit"; the window size is shown in the console Inference tab (L26) | Overflow is **silent**: a chunk above the window loses its tail from the dense vector while BM25 still indexes the full `lexical_text`. The window value itself is L-06 |
| CI-5 | A vector-size mismatch makes the upsert fail with an error (L28) | `EMBED_DIM_MISMATCH` path remains meaningful |
| CI-6 | "When using inference at ingest time, the input used for inference is not stored. If you want to persist it in Qdrant, ensure that you explicitly include it in the payload" (`inference-api.md` L50–52) | `lexical_text` must be written to the payload explicitly; a vector cannot be re-derived from Qdrant alone |
| CI-7 | Identical inference objects in one request are embedded once (`inference-api.md` L60) | Batch deduplication; no effect on correctness |
| CI-8 | Short queries are served in the cluster's network; longer search inputs and upserts by a "dedicated remote inference service" (`cloud-inference.md` L14) | Upsert latency and availability depend on a separate service (A4 decision 6 abstention applies) |
| CI-9 | Inference runs in the EU for EU clusters and in the US for all other regions; "Free models are hosted in the US region only" (`cloud/inference.md` L15). `intfloat/multilingual-e5-small` is listed as Free, 384 dimensions (`cloud_inference_models.json`) | The Seoul cluster's inference runs in the US (answers A4 L46 on region). Retention is **not** documented |
| CI-10 | Usage is reported per request as `usage.inference.models.<model>.tokens` (OpenAPI `Usage`, `InferenceUsage`, `ModelUsage`) | Source for the usage ledger (D12) |
| CI-11 | The v1.20.x API has **no** embed-only path (no path contains `infer` or `embed`); inference is documented only inside upsert and query | An `EmbeddingModel` adapter that returns vectors without upserting is not available (D12-B) |
| CI-12 | In the open-source server schema, `Document` is marked "Work-in-progress, unimplemented … Requires inference infrastructure" | A local `qdrant/qdrant` container (C4 L257–258 dev/CI rows) cannot embed Documents; CI and local runs need a raw-vector path (D12) |
| CI-13 | The Python SDK switches between Cloud and local FastEmbed inference with `cloud_inference=True/False` (`cloud-inference.md` L50–67) | Local parity exists, but prefix handling on the local path is not documented (S §6 L151 warning stands) |

### E2.3 BM25, payload indexes, filters, points, collections

| ID | Documented statement (file : line) | Feeds |
|---|---|---|
| QD-1 | BM25 needs a full-text index with `scoring` set; `true` is a shorthand for type `bm25` (`indexing.md` L226–234). OpenAPI: `scoring` is `true`, `false` or `{type: "bm25"}`; "Changing it rebuilds the index" | D07; L-01 narrowed to the read-back shape |
| QD-2 | Phrase matching and BM25 scoring "are independent"; phrase matching serves the Phrase Match **filter** and must be configured at index creation (`indexing.md` L224, L334–344) | D07 (no CII filter uses Phrase Match) |
| QD-3 | Stemming (`snowball` with a language) and stopwords (languages and/or custom) are off by default and configurable on the full-text index used for BM25 (`indexing.md` L310–332; `full-text-search.md` L54–66, L85). OpenAPI: `stemmer: {type: "snowball", language: "english"}`; `stopwords: "english"` or `{languages: [...], custom: [...]}` | D07; L-02 narrowed to behaviour on SEC tokens |
| QD-4 | BM25 `k` and `b` are set **per query**, defaults 1.2 and 0.75, "named `k`, not `k1`" (`full-text-search.md` L39–52). OpenAPI `TextQueryInput.scoring.bm25 {k, b}` | D07; L-03 resolved by documentation |
| QD-5 | BM25 statistics are computed per shard; after deletes or updates they "can include outdated data until the optimizer rebuilds the affected segments", so scores can shift slightly (`full-text-search.md` L70–74) | L-04; `LIN-03` top-10 stability |
| QD-6 | A text query matches a point that contains at least one query term (`full-text-search.md` L35); OpenAPI `TextQuery` "Rank by BM25 over the text index of the payload field named by `using`" | Defines H §5 `lexical_query` |
| QD-7 | Enabling or disabling scoring re-creates the index, which Qdrant rebuilds from the stored payload, "so you don't need to upload your data again" (`indexing.md` L240) | Rebuild analysis §9: text-index changes need no re-upload |
| QD-8 | Payload index types: `keyword`, `integer` (lookup and range, both on by default), `bool`, `datetime`, `text`, `uuid` (`indexing.md` L29–37, L72–105) | D02, D10 |
| QD-9 | `datetime` accepts RFC 3339 and date-only `YYYY-MM-DD` ("midnight is assumed", UTC when no zone) (`payload.md` L144–176) | D02 option B is workable; still a pseudo-instant |
| QD-10 | Range applies to `integer`/`float` and, as a datetime range, to `datetime`; Match Any applies to `keyword` and `integer`; for arrays "at least one value" must match (`filtering.md` L137–281). A `uuid` index is "functionally the same as keyword" and more memory efficient (`payload.md` L178–196) | D02 option D not viable (no range on keyword); D10 index type |
| QD-11 | `IsEmpty` matches a missing, `null` or `[]` field; a match condition cannot match `null` (`filtering.md` L458–479) | L-10: absent keys are not matched by match/range (implied; confirm live) |
| QD-12 | Point IDs are unsigned 64-bit integers or UUIDs; UUID strings are accepted in every request (`points.md` L39–58). Upserting an existing ID replaces the whole point (L196–205) | D04; L-07 narrowed to read-back form |
| QD-13 | Points can be retrieved `with_vectors`; inference is usable "wherever you can use regular vectors" (`points.md` L246–256, L326–343) | Vectors can be copied without re-embedding (rebuild analysis §9) |
| QD-14 | Collection aliases switch atomically; there is no documented rename; copying a collection uses the external Migration Tool (`collections.md` L121–136, L390–423) | D05; rebuild analysis §9 (naming change) |

### E2.4 Vendor legal, privacy and security pages (D, with X limits)

Read at the same commit `a774bf5…` of `github.com/qdrant/landing_page` (blob-less git fetch). These
are the vendor's **published** statements; the binding Qdrant Cloud agreement, Cloud privacy policy
and DPA are hosted at `cloud.qdrant.io` and were **not** read (LG-1).

| File under `qdrant-landing/content/` | SHA-256 |
|---|---|
| `legal/terms_and_conditions.md` | `b30c8bcd2a0d11e311d414011cc413a4e0c93a3d2d0f615c9439a093357af435` |
| `legal/privacy-policy.md` | `e3ed68251121df75f5764942b7f9c547f0155a5ca25b7979169be05a20726118` |
| `documentation/cloud-security.md` | `fc3faa02e700701816282aecfb528f5d8ff0668b9dc216d7e9ca19f956cfa3e7` |
| `security/isolation-and-encryption.md` | `f13818cd471dcc11467ec98adddb4350e51f2dd8857ea60efb0d48342a28067a` |
| `security/faq.md` | `62bdb8b6abbb5031333b52e75dfc9be902848259f5d5f165cb6aa4223deb58e1` |
| `security/enterprise-ready.md` | `c38ee8176976aca44952805652bc3d01ef92eedf722ef7fa5e1f3fb106e6ab9a` |

| ID | Statement (file : line) | What it settles, and what it does not |
|---|---|---|
| LG-1 | "By using Qdrant Cloud, you agree to our Terms of Service … and Privacy Policy"; a DPA is offered "for customers subject to GDPR" — all three at `cloud.qdrant.io` (`cloud-security.md` L86–88) | Locates the binding documents. Their content, coverage of free-tier clusters and inference, retention and sub-processors are **X** |
| LG-2 | Website Terms and Conditions, "Last updated: December 10, 2021", define "Service" as "the Website" (`terms_and_conditions.md` L6, L25) | These are **not** the Cloud service terms |
| LG-3 | "In-region Data Residency: Data in Qdrant clusters stored only in the cluster's deployment region" (`isolation-and-encryption.md` L33–34) | Stored points (payload, vectors) stay in the cluster region. Says nothing about where inference runs |
| LG-4 | "Telemetry and Logs: Originate from Qdrant cluster, but then are pushed to Qdrant's US management plane" (`isolation-and-encryption.md` L24–25) | Some cluster-derived data reaches the US regardless of inference. Whether logs carry request content is **X/L** |
| LG-5 | Hybrid Cloud keeps the data plane in the customer's infrastructure, telemetry and configuration still shared; Private Cloud is air-gapped with no telemetry (`cloud-security.md` L50–68; `faq.md` L12) | Alternatives to Managed Cloud; Cloud Inference availability there is not documented in the pages read |
| LG-6 | Audit logging of API calls is "available on paid clusters" (`cloud-security.md` L27; `enterprise-ready.md` L16–17) | The free tier gives the owner no audit log of requests |
| LG-7 | The privacy policy covers the website and the Cloud Panel/Service: access log files with IP addresses kept "for a maximum of 90 days", then anonymised (L315–336); website logs deleted "at the latest after 14 days" (L149); transfers to US service providers rest on an adequacy decision or standard contractual clauses (L36–38) | Account and access data only; it does **not** address inference request content or its retention |
| LG-8 | "Qdrant does not access any data stored in Qdrant clusters" (`faq.md` L5); SOC 2 Type 2 and HIPAA claimed, reports in the Trust Center (`cloud-security.md` L15) | Vendor assertion; the reports were not read (**X**) |

---

## E3. Repository evidence for the `fiscal_year` rule (R)

| Item | Source | Use in D11 |
|---|---|---|
| Label rule `FY{YYYY}`, `YYYY` = calendar year of the fiscal period **end date** | C §4 L252 (conventions win on time, C L5) | defines the label |
| Quarter label uses the issuer's reported `fp` | C §4 L253 | not a payload input |
| `fiscal_year (N)` = the FY whose end date falls in calendar year N | H §10.5 L288 | same rule on the calculation side |
| `filing.report_date` (SEC `reportDate`; NULL when empty); `form`, `form_family` (10-K incl. 10-KT) | E L685–692; G §5.2 table L259–260 | inputs |
| `filing_header_filer.fiscal_year_end_mmdd` per FILER section of the **verified header**, as captured by CII | E L838; G §2.1 L71 | primary FYE input |
| Header page cached as immutable, re-fetched only by integrity checks; SEC can change it (`date_as_of_change`), and a change updates `filing_header_filer` and payload `issuer_ids` | G L45, L587 | recompute rule; the value-at-filing reading is an inference (next row) |
| The validation report describes header values as "SIC at filing" | VAL L181 | basis of the inference that the FYE is the value at filing; to verify at M3 |
| `issuer.fiscal_year_end_mmdd` (SEC submissions `fiscalYearEnd`, refreshed, i.e. the **current** value) | E L559; validation report E-16 L147 | fallback input only (option A2) |
| `financial_fact.reported_fiscal_year` = companyfacts `fy` of the **reporting** filing (M4) | E L1024 | cross-check (option B) |
| 52/53-week tolerance `period_matching_tolerance_days: 10` | `specs/availability_rules.v1.1.yaml` L167 | tolerance |
| `fiscal_quarter_of(report_date, fye, tol_days)`, `next_fiscal_year_end(report_date, fye)` used (not defined) | G §5.3 L274–281 | reuse, define once |
| `RetrievedChunk.fiscal_year: int \| None` | F L797 | null is a valid value |
| Filing-level XBRL (cover page) deferred | O §1 L12; ADR-0009 decision 7 | option C unavailable before deferred work |
| AV-U-02 tests December, June and 52/53-week FYE | N L36 | test table pattern |

---

## E4. Repository evidence for the IIT-embedding register

Produced with `git grep` over the whole tree (excluding this directory and ZIP archives) for IIT and
embedding terms, then read line by line; the register is `TRACEABILITY_MATRIX.md` §6. PR #5's head
(`84b9cc79d575370920902d2d01653b15a4332e4c`) was searched read-only: it contains no
`EmbeddingModel` code (AMB-05 defers it).

## E6. PR #5 implementation reviewed at `660f08f` (R, read only)

`git show` of PR #5's head `660f08f91a007cb23ac5d695b2fe1fdca17030e3` (fetched read-only; nothing
pushed). Files read: `cii/platform/vectorstore/qdrant_schema.py` (the v1.0.1 validator, "single
implementation of the schema rules"), `cii/platform/vectorstore/qdrant.py` (read-only client,
settings guard, `require_ready`), `cii/platform/vectorstore/base.py` (`VectorStoreInspector`),
`cii/config.py` (`validate_collection_name`, `CII_ENVIRONMENT`, Qdrant defaults),
`cii/contracts/ids.py`, `cii/contracts/enums.py`, `schemas/contracts.json` (contract 2.0.0: models
`ContractModel`, `ErrorPayload`, chat and storage models only), `tests/fixtures/qdrant/*`. PR #4's
`cii/preflight.py` (`47e7658`) holds an identical copy of the index and text-parameter rules. The
field-by-field comparison is `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §12.

## E5. Network and access log

| Host | Purpose | Result |
|---|---|---|
| `qdrant.tech` | vendor documentation | did not resolve (no response) |
| `huggingface.co`, `hf-mirror.com` | model card and tokenizer files | did not resolve |
| `raw.githubusercontent.com` | documentation source (`qdrant/landing_page`), Qdrant OpenAPI | HTTP 200 |
| `github.com` (git protocol) | `ls-remote`; blob-less fetches of `qdrant/qdrant` tag `v1.20.2` and `qdrant/landing_page` commit `a774bf5…` (legal and security pages, E2.4) | succeeded |
| `cloud.qdrant.io` | binding Cloud terms, privacy policy, DPA (LG-1) | not attempted: account-facing pages, outside a documentation read; owner action |
| `registry.npmjs.org` | the two tokenizer packages (E1.1) | HTTP 200 |
| `pypi.org` | `tokenizers==0.20.3` | HTTP 200 |
| `storage.googleapis.com` | FastEmbed model bucket | refused by the session proxy (HTTP 403); not retried |
| `api.github.com` | repository metadata | refused by the session proxy (HTTP 403); not needed |

Downloaded files were kept in the session scratchpad, outside the repository; none is committed.

---

## Appendix A. Synthetic text samples (verbatim; not SEC filings; all figures invented)

```python
NARRATIVE_RISK = (
    "Our operations are subject to hazards inherent in chemical manufacturing, including fires, explosions, "
    "toxic releases, mechanical failures, unscheduled downtime, transportation interruptions and natural "
    "disasters such as hurricanes and floods along the Gulf Coast. These hazards could cause personal injury "
    "and loss of life, severe damage to or destruction of property and equipment, and environmental "
    "contamination, and could result in the suspension of operations and the imposition of civil or criminal "
    "penalties. We maintain insurance coverage at levels we believe are customary in our industry, but we are "
    "not fully insured against all potential hazards, and the occurrence of a significant event that is not "
    "fully insured could have a material adverse effect on our results of operations, financial condition and "
    "cash flows.\n\n"
    "We depend on the availability of raw materials and energy at competitive prices. Our principal feedstocks "
    "include ethane, propane, naphtha and natural gas, and the prices of these feedstocks are volatile and are "
    "affected by global supply and demand, geopolitical developments, weather and regulatory changes. Because "
    "a substantial portion of our costs consists of feedstock and energy costs, increases in these costs that "
    "we are unable to pass through to our customers could reduce our margins. In addition, disruptions in the "
    "supply of feedstocks, including as a result of pipeline outages or force majeure declarations by our "
    "suppliers, could require us to reduce production rates or idle facilities.\n\n"
    "Changes in environmental, health and safety laws and regulations, including those relating to greenhouse "
    "gas emissions, per- and polyfluoroalkyl substances and the registration and evaluation of chemicals, "
    "could increase our compliance costs, restrict the products we may sell or require us to make significant "
    "capital expenditures."
)
MDA_NUMERIC = (
    "Net sales for 2025 were $42,964 million, down 3.7% from $44,622 million in 2024, primarily due to lower "
    "local prices (down 4.1%) and unfavorable currency (down 0.6%), partially offset by higher volume (up 1.0%). "
    "Gross margin was $4,512 million, or 10.5% of net sales, compared with $5,101 million, or 11.4%, in 2024. "
    "Selling, general and administrative expenses were $1,587 million (3.7% of net sales), compared with "
    "$1,616 million in 2024. Restructuring and asset related charges, net, were $743 million, including "
    "$412 million of asset write-downs related to the 2025 Restructuring Program. Interest expense and "
    "amortization of debt discount was $811 million, up $65 million from 2024. The effective tax rate was "
    "27.9% in 2025 compared with 18.6% in 2024.\n\n"
    "Cash provided by operating activities from continuing operations was $2,915 million in 2025, compared "
    "with $5,196 million in 2024. Capital expenditures were $2,934 million (2024: $3,107 million). At "
    "December 31, 2025, total debt was $17,840 million, of which $1,214 million was due within one year; "
    "cash and cash equivalents were $2,192 million and marketable securities were $85 million. The Company "
    "repurchased 4.2 million shares for $250 million and paid dividends of $1,972 million ($2.80 per share)."
)
TABLE_INCOME = (
    "| (In millions, except per share amounts) For the years ended Dec. 31 | 2025 | 2024 | 2023 |\n"
    "| Net sales | $ 42,964 | $ 44,622 | $ 44,622 |\n"
    "| Cost of sales | 38,452 | 39,521 | 39,742 |\n"
    "| Research and development expenses | 805 | 829 | 829 |\n"
    "| Selling, general and administrative expenses | 1,587 | 1,616 | 1,627 |\n"
    "| Amortization of intangibles | 287 | 315 | 336 |\n"
    "| Restructuring and asset related charges - net | 743 | 586 | 528 |\n"
    "| Equity in earnings (losses) of nonconsolidated affiliates | (110) | 165 | 268 |\n"
    "| Sundry income (expense) - net | 142 | 341 | 289 |\n"
    "| Interest income | 166 | 213 | 228 |\n"
    "| Interest expense and amortization of debt discount | 811 | 746 | 746 |\n"
    "| Income (loss) before income taxes | 477 | 1,728 | 1,600 |\n"
    "| Provision (credit) for income taxes | 133 | 322 | 296 |\n"
    "| Net income (loss) | 344 | 1,406 | 1,304 |\n"
    "| Net income attributable to noncontrolling interests | 62 | 90 | 60 |\n"
    "| Net income (loss) available for common stockholders | $ 282 | $ 1,316 | $ 1,244 |\n"
    "| Earnings (loss) per common share - basic | $ 0.40 | $ 1.85 | $ 1.75 |\n"
    "| Earnings (loss) per common share - diluted | $ 0.40 | $ 1.84 | $ 1.74 |\n"
    "| Weighted-average common shares outstanding - basic | 702.1 | 706.3 | 707.9 |\n"
    "| Weighted-average common shares outstanding - diluted | 704.5 | 709.0 | 711.2 |"
)
TABLE_DEBT = (
    "| Long-Term Debt (In millions) | Dec. 31, 2025 Average Rate | Dec. 31, 2025 | Dec. 31, 2024 Average Rate | Dec. 31, 2024 |\n"
    "| Promissory notes and debentures: Final maturity 2026 | 3.63 % | $ 1,214 | 3.63 % | $ 1,214 |\n"
    "| Final maturity 2027 | 4.55 % | 432 | 4.55 % | 432 |\n"
    "| Final maturity 2028 | 4.80 % | 600 | 4.80 % | 600 |\n"
    "| Final maturity 2029 | 7.38 % | 1,021 | 7.38 % | 1,021 |\n"
    "| Final maturity 2030 | 2.10 % | 1,000 | 2.10 % | 1,000 |\n"
    "| Final maturity 2031-2035 | 5.02 % | 2,836 | 4.95 % | 2,336 |\n"
    "| Final maturity 2036 and thereafter | 5.28 % | 9,288 | 5.14 % | 8,788 |\n"
    "| Other facilities: U.S. dollar loans, various rates and maturities | 4.81 % | 1,000 | 5.62 % | 1,000 |\n"
    "| Foreign currency loans, various rates and maturities | 3.37 % | 406 | 3.47 % | 431 |\n"
    "| Medium-term notes, varying maturities through 2054 | 4.35 % | 1,113 | 4.35 % | 1,113 |\n"
    "| Finance lease obligations | — | 643 | — | 629 |\n"
    "| Unamortized debt discount and issuance costs | — | (390) | — | (398) |\n"
    "| Long-term debt due within one year | — | (1,214) | — | (126) |\n"
    "| Long-term debt | — | $ 17,949 | — | $ 17,840 |"
)
CHEMISTRY = (
    "The Industrial Intermediates & Infrastructure segment produces ethylene oxide and glycols, propylene oxide "
    "and propylene glycol, polyether polyols, methylene diphenyl diisocyanate (MDI) and toluene diisocyanate "
    "(TDI), acrylic monomers, chlor-alkali products (caustic soda, chlorine) and vinyl chloride monomer. "
    "Titanium dioxide (TiO2) pigment volumes declined 6% in the third quarter. The Company announced the "
    "permanent shutdown of a 220 kilotonne per annum (KTA) ethylene cracker in Böhlen, Germany, and of "
    "chlor-alkali and vinyl assets in Schkopau, and is evaluating a 1,250 KTA mixed-feed cracker in Alberta "
    "with net-zero Scope 1 and 2 emissions. Per- and polyfluoroalkyl substances (PFAS), including PFOA "
    "(CAS No. 335-67-1) and PFOS (CAS No. 1763-23-1), are subject to TSCA Section 8(a)(7) reporting and to "
    "proposed restrictions under EU REACH Annex XVII."
)
REGULATORY = (
    "Indicate by check mark whether the registrant (1) has filed all reports required to be filed by Section "
    "13 or 15(d) of the Securities Exchange Act of 1934 during the preceding 12 months (or for such shorter "
    "period that the registrant was required to file such reports), and (2) has been subject to such filing "
    "requirements for the past 90 days. Yes ☒ No ☐ Indicate by check mark whether the registrant has "
    "submitted electronically every Interactive Data File required to be submitted pursuant to Rule 405 of "
    "Regulation S-T (§232.405 of this chapter) during the preceding 12 months. Yes ☒ No ☐ Indicate by check "
    "mark whether the registrant is a large accelerated filer, an accelerated filer, a non-accelerated filer, "
    "a smaller reporting company, or an emerging growth company. See the definitions of \"large accelerated "
    "filer,\" \"accelerated filer,\" \"smaller reporting company,\" and \"emerging growth company\" in Rule "
    "12b-2 of the Exchange Act."
)
HEADERS = {  # H §2.1 template "{issuer_names} | {form} | period {report_date} | filed {filing_date} | {section_title}"
    "typical_single": "Example Chem Corp | 10-K | period 2025-12-31 | filed 2026-02-20 | Risk Factors",
    "joint_two_filers": "Dow Inc. / The Dow Chemical Company | 10-K | period 2025-12-31 | filed 2026-02-06 | Management's Discussion and Analysis of Financial Condition and Results of Operations",
    "worst_case": "LyondellBasell Industries N.V. / LYB International Finance III, LLC +2 | 10-K/A | period 2025-12-31 | filed 2026-04-30 | Quantitative and Qualitative Disclosures About Market Risk; Notes to the Consolidated Financial Statements",
    "no_period_8k": "Example Chem Corp | 8-K | period  | filed 2026-03-02 | Item 2.02 Results of Operations and Financial Condition",
}
```

The issuer names in `HEADERS` exercise the header template's length only; the dates and section
pairings are synthetic.

## Appendix B. Measurement script (run with copy A and copy B; identical output)

```python
"""AMB-08 D06 evidence: E5-small (XLM-R tokenizer) token budget for CII chunks. Local only.
Usage: python amb08_tokenizer_budget.py <tokenizer.json> <repo_root> <samples_dir>
Requires: tokenizers==0.20.3. Contacts no service."""
import hashlib, json, math, sys, unicodedata
from tokenizers import Tokenizer

tok_path, repo, samples_dir = sys.argv[1:4]
sys.path.insert(0, samples_dir)
sys.path.insert(0, repo + "/architecture-design/v0.9.3/tests")
import nt_fixtures as nf  # official Form 12b-25 wording held in the repo (fixture)
import samples            # Appendix A, saved as samples.py

tok = Tokenizer.from_file(tok_path)
def n(s): return len(tok.encode(s, add_special_tokens=False).ids)
def norm(s):  # H §1.1
    s = unicodedata.normalize("NFKC", s).replace(" ", " ")
    return "\n\n".join(" ".join(p.split()) for p in s.split("\n\n") if p.strip())
def worst(text, width, step=97):
    mx = 0
    for st in range(0, max(1, len(text) - width), step):
        st2 = text.find(" ", st) + 1 if st else 0
        w = text[st2:st2 + width]; k = w.rfind(" ")
        mx = max(mx, n(w[:k] if k > 0 else w))
    return mx
def ceiling(text, budget):
    lo, hi = 200, 4000
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if worst(text, mid) <= budget else (lo, mid - 1)
    return lo

form = nf.PREAMBLE + nf.STMT_A + nf.STMT_B + nf.STMT_C + nf.PART3
prof = {"narrative_risk": norm(samples.NARRATIVE_RISK), "regulatory_cover": norm(samples.REGULATORY),
        "form_12b25_official": norm(form), "chemistry_terms": norm(samples.CHEMISTRY),
        "mda_numeric": norm(samples.MDA_NUMERIC), "table_income_stmt": samples.TABLE_INCOME,
        "table_debt": samples.TABLE_DEBT}
out = {"tokenizer_sha256": hashlib.sha256(open(tok_path, "rb").read()).hexdigest(),
       "special_tokens": len(tok.encode("x").ids) - n("x"),
       "profiles": {k: (len(v), math.ceil(len(v) / 4), n(v)) for k, v in prof.items()},
       "passage_prefix": sorted({n("passage: " + v) - n(v) for v in prof.values()}),
       "query_prefix": sorted({n("query: " + v) - n(v) for v in prof.values()}),
       "sep_extra": sorted({n("H | 10-K\n\n" + v) - n("H | 10-K") - n(v) for v in prof.values()}),
       "headers": {k: (len(h), math.ceil(len(h) / 4), n(h)) for k, h in samples.HEADERS.items()}}
ds = json.load(open(repo + "/docs/evaluation/evaluation_dataset.json", encoding="utf-8"))
q = [len(tok.encode("query: " + c["query"]).ids) for c in ds["queries"]]
out["queries"] = (len(q), max(q), round(sum(q) / len(q), 1))
streams = {"prose": "\n\n".join(prof[p] for p in ("narrative_risk", "regulatory_cover",
                                                   "form_12b25_official", "chemistry_terms")) * 4,
           "mda_numeric": prof["mda_numeric"] * 8,
           "tables": (prof["table_income_stmt"] + "\n" + prof["table_debt"] + "\n") * 5}
out["worst_at_width"] = {w: {k: worst(t, w) for k, t in streams.items()} for w in (2048, 3200, 1600, 1636)}
out["ceiling_chars"] = {b: {k: ceiling(t, b) for k, t in streams.items()} for b in (508, 500, 472, 454, 436)}
out["table_row_tokens"] = {k: [n(r) for r in prof[k].split("\n")] for k in ("table_income_stmt", "table_debt")}
print(json.dumps(out, indent=1))
```
