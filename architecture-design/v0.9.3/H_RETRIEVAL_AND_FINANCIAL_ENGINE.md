# H — Retrieval and Financial Calculation Architecture

**Status:** PROPOSED. Parameters: `specs/chunking_experiments.v1.0.yaml`, `specs/concept_groups.v1.0.yaml`, `specs/metric_catalogue.v1.0.yaml`. Every numeric parameter below is a configurable default, tuned only on the evaluation dev subset (L §3.4).
**Package 0.9.1:** dev-only selection and retrieval freeze (§2.2, R2-01); co-registrant payload and verified archive URLs in citations (§4.2, §8, R2-02); serving index readiness over the frozen corpus (§2.2 step 8, R2-03).

---

## Part I — Documents and retrieval

## 1. Parsing and normalization

### 1.1 HTML → normalized block stream

| Step | Rule |
|---|---|
| Decode | charset from HTTP header or `<meta charset>`; fallback UTF-8 then Windows-1252; record the decision |
| Clean | drop `script`, `style`, `head`, comments, elements with `display:none`; remove the inline-XBRL hidden header (`ix:header`); unwrap `ix:*` elements keeping their text |
| Blocks | walk the DOM in document order emitting blocks: `heading` (h1–h6, or short bold/upper-case standalone lines), `paragraph`, `list_item`, `table`, `page_break` |
| Tables | layout tables (single column or ≤ 1 non-empty cell per row) are flattened to paragraphs; data tables keep a cell matrix, detected header rows, and a text rendering as pipe-delimited rows (`\| Net sales \| 2025 \| 2024 \|`) |
| Anchors | each block records the nearest preceding `id`/`name` anchor (`html_anchor`) |
| Page hints | page breaks from CSS `page-break-before/after` or page-break `<hr>`; a short numeric block just before a break becomes the page number hint; labelled "approximate" everywhere |
| Text normalization | Unicode NFKC, non-breaking spaces → spaces, collapse runs of whitespace, preserve paragraph boundaries as `\n\n`; nothing else (no case folding — quotes must stay verbatim) |
| Offsets | every block has `char_start`/`char_end` in the concatenated normalized text; all sections, chunks, gold spans and citations use these offsets |

The normalized document is stored as a derived artifact (`normalized_document`, JSONL: one header line with producer/version/source SHA-256, then one line per block). Producer: `cii.ingestion.html_normalizer@<semver>`.

### 1.2 Section codes

| Form | Codes |
|---|---|
| 10-K | `10K.COVER`, `10K.ITEM_1`, `10K.ITEM_1A`, `10K.ITEM_1B`, `10K.ITEM_1C`, `10K.ITEM_2`, `10K.ITEM_3`, `10K.ITEM_4`, `10K.ITEM_5`, `10K.ITEM_6`, `10K.ITEM_7`, `10K.ITEM_7A`, `10K.ITEM_8`, `10K.ITEM_9`, `10K.ITEM_9A`, `10K.ITEM_9B`, `10K.ITEM_9C`, `10K.ITEM_10` … `10K.ITEM_16`, `10K.SIGNATURES`, `10K.UNSECTIONED` |
| 10-Q | `10Q.COVER`, `10Q.P1_ITEM_1` … `10Q.P1_ITEM_4`, `10Q.P2_ITEM_1`, `10Q.P2_ITEM_1A`, `10Q.P2_ITEM_2` … `10Q.P2_ITEM_6`, `10Q.SIGNATURES`, `10Q.UNSECTIONED` |
| 8-K | `8K.ITEM_{n}_{mm}` (e.g. `8K.ITEM_2_02`), `8K.SIGNATURES`, `8K.UNSECTIONED` |
| Exhibits | `EX99.BODY`, `EX13.MDA`, `EX13.FINANCIAL_STATEMENTS`, `EX13.NOTES`, `EX13.BODY` |

Item lists follow the SEC forms **[C]** (validation report E-18, E-19, E-14). Sub-structure inside a section (financial statements, "Note 12 — Debt", MD&A sub-headings) is carried in `heading_path`.

### 1.3 Sectioning algorithm (10-K; 10-Q analogous with Part I/II tracking)

1. Candidate headings: heading-like blocks matching `^\s*item\s*(1a|1b|1c|1|2|3|4|5|6|7a|7|8|9a|9b|9c|9|10|11|12|13|14|15|16)\b\s*[\.\:\-–—]?\s*(.{0,150})$` (case-insensitive); 10-Q additionally tracks `^\s*part\s+(i|ii)\b`.
2. Table-of-contents suppression: a run of ≥ 6 candidate headings within < 3 % of the document's characters in its first 15 % is a TOC; its candidates are discarded (TOC hyperlinks, if present, give `toc_anchor` targets used preferentially).
3. Choose, for each item code, the first candidate after the TOC that preserves monotonic item order; resolve duplicates by preferring the candidate followed by the most content before the next item.
4. Section = text from its heading to the next chosen heading.
5. Flags: `incorporated_by_reference` (section < 1,500 chars and contains "incorporated by reference" or refers to Exhibit 13 / proxy statement), `stub` (< 300 chars), `table_heavy` (> 60 % of characters in tables).
6. Confidence: `high` = Items 1, 1A, 7, 8 found in order and coverage ≥ 60 %; `medium` = ≥ 3 items in order; `low` = fallback heading segmentation. If no item is found, the extraction method is `unsectioned` (confidence `low`) and one `10K.UNSECTIONED` section spans the document (still indexed, flagged).

8-K: item headings `^\s*item\s*([1-9])\.(0[1-9]|10)\b`; EX-99: heading-based sub-structure only; EX-13: headings matched against "management's discussion", "consolidated statements", "notes to (the) consolidated financial statements".

Golden-file tests (N §3) pin the sectioner on a fixture set of real filings representing different filing agents and layouts.

## 2. Chunking strategies and experiments

### 2.1 Strategies

| Id | Strategy | Size (estimated tokens) | Overlap | Boundaries | Embedded text |
|---|---|---|---|---|---|
| `c1_fixed_window_v1` | `fixed_window` | 512 | 64 | ignores sections (chunk tagged with the section at its start; `crosses_section` flag) | chunk text only (baseline) |
| `c2_section_recursive_v1` | `section_recursive` | 800 | 100 | never crosses a section; recursive split on paragraph → line → sentence → word (LangChain `RecursiveCharacterTextSplitter` with character limits derived from the token estimate) | contextual header + text |
| `c3_section_paragraph_table_v1` | `section_paragraph_table_aware` | 400 | 0 | never crosses a section; packs whole paragraphs; every data table is its own chunk (row groups ≤ 40 rows with header rows repeated) | contextual header + text |

* Contextual header (C2, C3): `"{issuer_names} | {form} | period {report_date} | filed {filing_date} | {section_title}"`, where `issuer_names` are the conformed names of the header filers in header order (joined by " / "; for more than two filers the first two + "+n"). The header is embedded and lexically indexed but **never quoted**; `text_sha256` covers the text only, `embed_text_sha256` covers header + text.
* Token estimate `ceil(chars / 4)`, deterministic. Hard cap: `0.8 × embeddings.max_input_tokens` from preflight (if the endpoint truncates silently, chunks must never reach the cap).
* Tables never split mid-row; very wide tables are kept whole up to the cap.

### 2.2 Experiment protocol (M6)

Partition (D-25, errata overlay `is_dev_subset`): **dev** cases are the only cases whose metrics may influence any choice; **held-out** cases are scored once, after the configuration is frozen, and never re-used for selection.

1. Sub-corpus = filings referenced by evaluation bindings plus the same issuers' other filings in the frozen corpus window (size reported, not assumed).
2. For each strategy build an experiment index `c{n}_expv1_{embedding_alias}` (e.g. `c2_expv1_e1`) over the sub-corpus.
3. **Dev runs** (`evaluation_run.case_selection = dev`): for every dev case with gold spans run dense-only, lexical-only and hybrid retrieval with the same filters and `final_k = 10`; tune `rrf_k`, `dense_k`, `lexical_k` over the grid in the chunking spec and calibrate the sufficiency threshold τ (§6) on the same dev cases.
4. Report Recall@5, Recall@10, MRR@10 per strategy × retriever on dev cases, plus chunks per document, embedding requests and index size (`reports/retrieval_selection_<date>.md`).
5. **Selection rule (dev only)**: highest hybrid macro Recall@10 on dev cases with gold spans; differences below `max(0.02, 1 / n_dev_cases_with_gold_spans)` are ties, broken by hybrid Recall@5, then hybrid MRR@10, then lower embedding cost, then `chunker_id` (total order).
6. **Retrieval freeze**: `FreezeService.freeze(kind = retrieval)` records the winning chunker, retriever mode, `rrf_k`/`dense_k`/`lexical_k`/`final_k`, per-issuer rules, τ, embedding model + canary hash and lexical configuration, with the dev run IDs and the selection report (E §3.11 `evaluation_freeze`). From here on the configuration is immutable; a change creates a new freeze and both results are reported.
7. **Held-out confirmation**: one run with `case_selection = heldout` (or `all`) that references the freeze; the database guard rejects any run whose resolved case list contains a held-out case without `freeze_id` — for every selection and role — and any run whose frozen fields differ from the freeze (`EVAL_HELDOUT_LOCKED`, `EVAL_FREEZE_MISMATCH`; E §3.14, package 0.9.3); the runner's hash check remains as an early application-level check. Held-out numbers are reported next to the dev numbers and cannot change the selection.
8. The winner becomes `chunker_config.status = selected` and is indexed over the **full frozen corpus** as the serving index; `IndexService.verify` measures retrieval readiness of every verified document (G §6.5) — an M6 exit criterion. Experiment collections are retired after the M6 report is frozen.

## 3. Embeddings

* Inputs: `embed_text` of chunks; queries embedded raw (no header).
* Batching: batch size = preflight `embeddings.max_batch` (fallback 1); requests pass the quota guard and the usage ledger.
* Retries: 429/5xx/timeouts with exponential back-off (max 4); permanent errors mark `chunk_index_entry.status = failed` without aborting the build; builds are resumable (only `pending`/`failed` entries are retried).
* Dimension check: every vector's length must equal `index_manifest.embedding_dim` (measured) → else `EMBED_DIM_MISMATCH` and the build stops.
* Model-change detection: before each build and nightly, re-embed the five canary texts; a different canary hash blocks building into an existing index and raises an alert (R-20).
* Query embeddings are cached in-process (LRU 512 entries keyed by SHA-256 of the query text and model ID).

## 4. Qdrant design

### 4.1 Collection

| Setting | Value |
|---|---|
| Name | `cii_{env}_{index_id}` |
| Dense vector | named `dense`, size = measured dimension, distance `Cosine` |
| Lexical | `qdrant_fulltext_bm25`: full-text payload index on `lexical_text` with `scoring: true`, `word` tokenizer, lowercase, English Snowball stemmer, English stopwords (BM25 `k = 1.2`, `b = 0.75` per query); or `qdrant_sparse_idf`: named sparse vector `bm25` with `modifier: idf`, CII-computed BM25 term weights from `lexical_text` (k1 = 1.2, b = 0.75, average length from the corpus, same tokenizer/stemmer/stopwords, 32-bit stable term hash) |
| Storage | vectors and payload `on_disk` if the sizing check (§4.6) exceeds 50 % of cluster RAM; optional int8 scalar quantization (originals kept) above 70 % |
| Shards / replicas | 1 / 1 (single-node tier; BM25 statistics then cover the whole collection) |
| Point ID | `chunk_id` |

### 4.2 Payload schema `payload.v1`

| Field | Type | Indexed | Notes |
|---|---|---|---|
| `payload_schema_version` | keyword | no | `payload.v1` |
| `chunk_id`, `filing_id` | keyword | yes | UUID strings |
| `issuer_ids` | keyword list | yes | every catalogued issuer linked to the filing (`filing_issuer`); one element except for co-registrant filings; refreshed by `IndexService.refresh_payload_issuers` when links change |
| `ciks` | keyword list | yes | `cik10` of the same issuers, same order |
| `issuer_names` | text list | no | display; header filer names in header order |
| `archive_cik` | keyword | no | the verified archive CIK used in the URLs below |
| `accession` | keyword | yes | |
| `form`, `form_family` | keyword | yes | |
| `is_amendment` | bool | yes | |
| `filing_date_int`, `report_period_end_int` | integer | yes (range) | `YYYYMMDD` |
| `fiscal_year` | integer | yes | CII fiscal-year label (conventions §4) |
| `section_code` | keyword | yes | |
| `section_title`, `heading_path` | text / list | no | display, header |
| `content_type` | keyword | yes | narrative/table/mixed |
| `chunker_id` | keyword | yes | |
| `doc_status` | keyword | yes | `active` / `withdrawn` / `superseded` |
| `text` | text | no | verbatim chunk text (no header) — the only text ever quoted; hash-checked |
| `lexical_text` | text | full-text index with BM25 scoring (`qdrant_fulltext_bm25`) / source of the sparse BM25 weights (`qdrant_sparse_idf`) | contextual header + text for C2/C3; text only for C1 |
| `text_sha256` | keyword | no | integrity check by citation validator |
| `locator` | object | no | `Locator` contract |
| `sec_document_url`, `sec_filing_index_url` | keyword | no | citations; built only from `archive_cik` (G §2.1) |

### 4.3 Filters

`RetrievalFilters` (F §4.7) map one-to-one onto Qdrant `must` conditions (`MatchAny` for lists, `Range` for dates and years). `doc_status = active` is always added. Issuer filters are mandatory: there is no unscoped retrieval. `filters.issuer_ids` is matched with `MatchAny` against the payload list `issuer_ids`, so a co-registrant filing is found from either issuer; the returned chunk is **attributed** to the first scope issuer (request order) contained in its `issuer_ids`, and the other linked issuers are returned as `co_issuers` (F §4.7). Comparisons issue one retrieval per issuer, so attribution is unambiguous there.

### 4.4 Lifecycle

`create_index` (collection + payload indexes) → `build` (resumable) → `verify` (point count equals chunk count for the scope; 50 random points: payload equals registry metadata, `text_sha256` matches) → `activate` (transaction: set previous `is_serving_active = false`, new `true`) → previous serving index kept for rollback → `retire` (drop collection, keep manifest).

### 4.5 Naming and versions

`index_id = {chunker_short}_{index_version}_{embedding_alias}`, e.g. `c2_v1_e1`; `embedding_alias` maps to the model ID and canary hash in configuration.

### 4.6 Sizing check (run before every build)

```
vector_ram ≈ N_points × dimension × 4 bytes × 1.5        # Qdrant rule of thumb [C]
payload    ≈ Σ len(text) + metadata  (on disk when on_disk = true)
text_index ≈ measured after a pilot build on 5 % of the scope, then extrapolated
```

`N_points` and `dimension` are measured; the build aborts with a clear message if the estimate exceeds the configured cluster RAM/disk budget (free tier: 1 GB RAM, 4 GB disk **[C]**; D-15).

## 5. Hybrid retrieval algorithm

```python
def retrieve(req: RetrievalRequest) -> RetrievalResult:
    idx   = manifest(req.index_id) if req.index_id else serving_index()
    filt  = qdrant_filter(req.filters) & doc_status_active
    dense = lexical = []
    if req.mode in ("hybrid", "dense"):
        dense = vs.query_dense(idx.collection, embed_query(req.query_text), filt, req.dense_k)
    if req.mode in ("hybrid", "lexical"):
        lexical = vs.query_lexical(idx.collection, lexical_query(req.query_text, idx), filt, req.lexical_k)
    fused = rrf(dense, lexical, k=req.rrf_k)            # score(d) = Σ_r 1 / (k + rank_r(d)), ranks start at 1
    if req.collapse_duplicates:
        fused = collapse_by_text_sha(fused, prefer="latest_filing_date")
    final = enforce_per_issuer_min(fused, req.filters.issuer_ids, req.per_issuer_min)[: req.final_k]
    suff  = assess_sufficiency(final, req)
    if not suff.sufficient and not req_already_broadened:
        return retrieve(broaden(req))                    # once: drop section filter, widen dates to corpus window, k × 2
    return RetrievalResult(items=sanitize(final), sufficiency=suff, ...)
```

* Ties in RRF are broken by dense rank, then lexical rank, then `filing_date` descending, then `chunk_id` (total order → deterministic results).
* "Latest" questions: the planner adds a filing-date filter for the latest 10-K/10-Q from `filing_registry_lookup` rather than relying on ranking.
* Comparisons (2–5 selected issuers): the executor issues one retrieval per issuer (`final_k = 4` each) so every issuer is represented and attributable.
* Industry research (selected issuers, or up to 12 research-ready issuers when nothing is selected, D-37): one retrieval across the scope with `per_issuer_min = 1` and `final_k = min(max(8, 2 × n_issuers), 24)`; the packer (§7) then trims to the evidence budget, keeping at least one item per issuer while budget allows.

## 6. Evidence sufficiency and abstention

| Check | Rule | If failed |
|---|---|---|
| Issuer coverage | every targeted issuer has ≥ 1 final item | broaden once; then answer only for covered issuers with a `NOT_INDEXED`/`FACTS_MISSING` warning, or abstain if none |
| Relevance | item passes lexical coverage ≥ 0.3 of query content terms **or** dense score ≥ τ (τ calibrated on the dev subset at M6; disabled until calibrated) | item dropped |
| Section expectation | intent-specific: `risk_regulatory` needs ≥ 1 item from Item 1A/Item 3/Item 7/notes or 10-Q Part II Items 1/1A; `company_fact` any section; financial narrative Item 7/8 | broaden once; else warning |
| Recency | "latest" queries need evidence from the latest indexed 10-K/10-Q of each issuer | warning `OVERDUE_FILING`/`STALE_AVAILABILITY` when applicable |
| Readiness | issuer `research_readiness = indexed` | refuse to run retrieval for that issuer; explain |

If no evidence survives, the agent **abstains**: it states what is missing and what is available (e.g. "No indexed 10-K for fiscal 2025; latest indexed annual report: FY2024, filed …").

## 7. Evidence packing and token budget

```
budget_total   = capabilities.chat.max_context_tokens          # measured/documented at M1, never assumed
reserve_output = prompt.max_tokens (synthesis default 700)
fixed          = tokens(system prompt) + tokens(instructions) + tokens(question)
safety         = 0.10 × budget_total
evidence_budget= budget_total − reserve_output − fixed − safety
```

Evidence items are packed in rank order as `[E#] {issuer} | {form} | filed {date} | period {date} | {section}` + text. An item that does not fit is reduced to its highest-scoring sentences (deterministic in-chunk BM25) with an ellipsis marker; items that still do not fit are dropped and recorded. Calculations are packed as compact tables (metric, value, unit, period, inputs with labels). The packer is a pure function — its output is what the evidence pack stores for evaluation.

## 8. Citation construction and validation

### 8.1 Construction

1. The synthesizer must write evidence labels in square brackets (`[E3]`); prompts forbid URLs, accession numbers and invented labels.
2. `CitationBuilder` splits the draft into sentences, extracts labels per sentence, maps them to `EvidenceItem`s and builds `Citation` objects **from registry data** (filing, artifact, section, SEC URLs) — never from model text.
3. Quote = the sentence of the cited chunk with the highest overlap with the answer sentence, verbatim, truncated to 300 characters.
4. SEC link = the chunk's own `sec_document_url` (the primary document, or the exhibit such as EX-99.1/EX-13 the chunk came from) + `#{anchor_id}` when an anchor exists; the filing index page URL is always attached. Every Archive URL is built by `SecUrls` from the filing's **verified `archive_cik`** (G §2.1) — never from the accession prefix or from the cited issuer's CIK. Fact and calculation citations link to the basis filing's primary document and index page when that filing's archive CIK is verified (the `companyfacts_refresh` handler resolves basis filings in advance); otherwise they carry the accession number, form and date without a link and the warning `CITATION_URL_UNVERIFIED`. Catalogue citations carry no SEC link and show the availability check time instead.
5. Co-registrant filings: the citation names the cited (attributed) issuer and lists the other catalogued header filers as `joint_filers` ("filed jointly with …"); the link is the single archive-CIK URL, which is valid for every filer of the submission.

### 8.2 Validation rules

| Rule | Check | Error code | Severity |
|---|---|---|---|
| V1 | label exists in the evidence set | `CITATION_LABEL_UNKNOWN` | invalid |
| V2 | evidence issuer ∈ run scope | `CITATION_OUT_OF_SCOPE` | invalid |
| V3 | accession, form, filing date, section equal registry rows (kinds chunk, fact, calculation) | `CITATION_REGISTRY_MISMATCH` | invalid |
| V4 | every SEC URL (document and filing index) equals the `SecUrls` output for the filing's verified `archive_cik`, accession and document name — host `www.sec.gov`, path prefix `/Archives/edgar/data/{int(archive_cik)}/{accession_nodash}/`, and `archive_cik` ∈ the filing's `filing_header_filer` CIKs (kinds chunk, fact, calculation; catalogue citations carry no SEC URL). A URL built from any other CIK — e.g. the accession prefix of a filing agent — fails. | `CITATION_URL_INVALID` | invalid |
| V4a | a fact/calculation citation whose basis filing has `archive_cik_status ≠ verified` carries no URL | `CITATION_URL_UNVERIFIED` | warning (citation stays valid as a text reference) |
| V5 | `sha256(evidence text) == document_chunk.text_sha256` (kind chunk) | `CITATION_TEXT_HASH_MISMATCH` | invalid (index integrity alarm) |
| V6 | each number in the sentence (currency, %, multipliers, years excluded) appears in the cited text after normalization, or equals a cited calculation's input/output within display rounding | `CITATION_UNSUPPORTED_NUMBER` | invalid |
| V7 | each factual sentence (contains a number, an issuer name, or a disclosure verb) has ≥ 1 valid label | `CITATION_MISSING` | invalid |
| V8 | content-word Jaccard overlap sentence ↔ cited text ≥ 0.15 | — | `weak_support` (warning) |

Critic handling of violations: I §4.6.

## 9. Handling of special content

| Content | Handling |
|---|---|
| Tables | Kept as structured blocks; rendered as pipe rows; C3 makes them standalone chunks with repeated header rows; `content_type = table`; numbers may be quoted with citations but never used for arithmetic. |
| Financial statements (Item 8 / 10-Q Part I Item 1) | Chunked with `heading_path` naming the statement; financial questions are answered from facts and calculations, and the statement chunk of the basis filing is attached as the presentation citation. |
| Footnotes / notes | "Note N — Title" headings populate `heading_path`; enables retrieval for contingencies, environmental, debt and segment notes. |
| Duplicate disclosures | Identical text across filings collapsed to the most recent filing (unless a period filter applies); near-duplicates remain, recency used as tie-breaker. |
| Amendments | Indexed with `is_amendment`; answers flag `AMENDMENT_EVIDENCE`; cover-only amendments are not indexed (below minimum text). |
| Incorporated by reference | Flagged stubs; EX-13 fetched and sectioned for Items 7/8; Part III stubs remain flagged (proxy statements are out of MVP scope). |
| Custom XBRL / segment data | Not in Company Facts **[C]**: text and tables retrievable and citable; calculations requiring them return `not_computable` with `REQUIRES_FILING_LEVEL_XBRL` until the deferred filing-level XBRL phase. |
| Prompt-injection-like text in filings | Sanitized and flagged (K §5); never followed. |

---

## Part II — XBRL facts and the deterministic calculation engine

## 10. XBRL financial facts

### 10.1 Company Facts structure used **[C]**

`facts.{taxonomy}.{tag}` → `label`, `description`, `units.{unit}[]` with items `{start?, end, val, accn, fy, fp, form, filed, frame?}`. SEC documents that Company Facts returns "all the company concepts data for a company" (E-01, E-04), i.e. the same per-concept structure as Company Concept. Observed properties in a live Company Concept response (E-17): the same period appears once per reporting filing; values can change across filings after recasts; `fy`/`fp` describe the reporting filing; `frame` is present for at most one fact per calendar period; `cik` is an integer. Field-level behaviour of Company Facts is re-confirmed by the schema-snapshot test at M1.

### 10.2 Limitations (stated in UI and report)

1. Only non-custom taxonomies (us-gaap, ifrs-full, dei, srt) **[C]** — company extension elements are absent.
2. Only entity-wide facts **[C]** — no segment/dimensional facts (segment revenue, geographic splits, co-registrant subsidiaries reported via dimensions).
3. No `decimals`/precision, no presentation labels as shown by the company, no calculation linkbase — none of these appear among the fact fields **[C]** (E-17).
4. Tag choice varies across issuers and years (e.g. different revenue elements) → concept groups with precedence (to be measured per issuer at M4).
5. Values are as reported in each filing; recast values appear as additional facts under later accessions, not as replacements **[C]** (E-17).
6. Processing delay after a filing (typically under a minute **[C]**, longer at peaks) can make Company Facts lag the latest 10-K momentarily.

### 10.3 Projection

For each `taxonomy:tag` in `concept_groups.v1.0.yaml` (and `dei:EntityCommonStockSharesOutstanding`, `dei:EntityPublicFloat`): every unit, every item → one `financial_fact` (`period_type = duration` if `start` present else `instant`; `dimensions = {}`; `source_kind = companyfacts`; `source_artifact_id` = snapshot). Natural-key upsert updates `last_seen_at`/`source_artifact_id`; a value change under the same key sets both rows' `status = conflicted` (excluded from selection, surfaced on the admin page). `filing_id` resolved from the registry when the accession is known.

### 10.4 Concept groups (excerpt; full list in the spec file)

| Group | Period type | Tag precedence (us-gaap) | Variant tags (used only with warning `CONCEPT_VARIANT_USED`) |
|---|---|---|---|
| `revenue` | duration | `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `RevenueFromContractWithCustomerIncludingAssessedTax`, `SalesRevenueNet` (legacy), `SalesRevenueGoodsNet` (legacy) | — |
| `cost_of_revenue` | duration | `CostOfRevenue`, `CostOfGoodsAndServicesSold`, `CostOfGoodsSold` (legacy) | `CostOfGoodsAndServicesSoldExcludingDepreciationDepletionAndAmortization` |
| `gross_profit` | duration | `GrossProfit` | — |
| `operating_income` | duration | `OperatingIncomeLoss` | — |
| `net_income` | duration | `NetIncomeLoss` | `ProfitLoss` (includes non-controlling interests — never substituted silently) |
| `total_assets` | instant | `Assets` | — |
| `current_assets` / `current_liabilities` | instant | `AssetsCurrent` / `LiabilitiesCurrent` | — |
| `total_liabilities` | instant | `Liabilities` | — |
| `stockholders_equity` | instant | `StockholdersEquity` | `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest` |
| `operating_cash_flow` | duration | `NetCashProvidedByUsedInOperatingActivities` | `NetCashProvidedByUsedInOperatingActivitiesContinuingOperations` |
| `capex` | duration | `PaymentsToAcquirePropertyPlantAndEquipment` | `PaymentsToAcquireProductiveAssets` |
| `d_and_a` | duration | `DepreciationDepletionAndAmortization`, `DepreciationAndAmortization`, `DepreciationAmortizationAndAccretionNet` | `Depreciation` |
| `interest_expense` | duration | `InterestExpense`, `InterestExpenseNonoperating`, `InterestExpenseDebt` | `InterestAndDebtExpense` |
| `long_term_debt_total` | instant | `LongTermDebt` | — |
| `long_term_debt_noncurrent` / `long_term_debt_current` | instant | `LongTermDebtNoncurrent` / `LongTermDebtCurrent` | — |
| `short_term_borrowings` / `commercial_paper` | instant | `ShortTermBorrowings` / `CommercialPaper` | — |

The precedence lists are **proposals**: the M4 concept-coverage report shows, per issuer, which tags actually exist, and the owner approves the final lists (D-19).

### 10.5 Period resolution

| `PeriodSpec.kind` | Resolution |
|---|---|
| `latest_fy` | latest 10-K family filing of the issuer (originals; a later 10-K/A for the same `report_date` becomes the basis if it carries facts) → FY end = its `report_date`; FY start = prior FY end + 1 day (from facts' `start` of the basis filing) |
| `fiscal_year` (N) | the FY whose end date falls in calendar year N (CII label rule) |
| `latest_quarter` | latest 10-Q family filing → quarter end = `report_date`; quarter duration facts 61–121 days |
| `fiscal_quarter` (N, q) | 10-Q whose facts carry `fy = N`, `fp = Qq` for its own current period |
| `latest_instant` | the later of the latest 10-Q `report_date` and the latest 10-K `report_date`; basis filing = that filing (latest balance sheet) |
| `as_of` (date) | latest instant ≤ date among basis filings |

For INSTANT-basis metrics (e.g. `debt_to_equity_v1`), `latest_fy` and `fiscal_year` resolve to the balance sheet at that fiscal year end in the basis 10-K; `latest_instant` resolves to the latest balance sheet (10-Q or 10-K). Fourth quarters are not reported on 10-Q **[C]**; derived Q4 values are out of MVP scope (deferred).

### 10.6 Fact selection policies

```python
def select(req: FactSelectionRequest) -> FactSelection:
    cands = facts(issuer=req.issuer_id, tags=group.precedence + group.variants, unit=group.unit,
                  dims_hash=EMPTY, status="active", period_type=group.period_type)
    cands = [f for f in cands if period_matches(f, req.period, tol_days=10,
                 duration=(335, 395) if req.period.basis == "FY" else (61, 121))]
    if not cands: return MISSING
    if req.policy in ("latest_annual_report_basis", "latest_quarterly_report_basis"):
        basis = [f for f in cands if f.accession_number == req.basis_accession]
        pool, reason = (basis, "basis_filing") if basis else (cands, "latest_filed")   # fallback warns RECAST_VALUES if values differ
    elif req.policy == "latest_filed":         pool, reason = cands, "latest_filed"
    else:                                      pool, reason = cands, "earliest_filed"
    pool = sort(pool, key=(tag_rank(group), filed_date desc if reason != "earliest_filed" else filed_date asc, accession))
    chosen = pool[0]
    if conflicting_values(pool, same_tag=chosen.tag, same_accession=chosen.accession_number): return CONFLICT
    warn VARIANT if chosen.tag in group.variants; warn RECAST_VALUES if other accessions report a different value
    return FactSelection(selected=chosen, candidates=cands[:10], reason=reason, warnings=...)
```

Prior-year comparatives (e.g. FY t−1 revenue for growth) are taken from the **same basis filing** (the latest 10-K reports both years), which keeps both inputs on one presentation basis and one citation.

## 11. Deterministic calculation engine

### 11.1 Metric definition contract (YAML, validated by `MetricDefinition`)

`specs/metric_catalogue.v1.0.yaml` is normative; this is one of its entries verbatim:

```yaml
- id: operating_margin_fy
  name: Operating margin, fiscal year (operating-income based)
  formula_version: "1"
  basis: FY
  definition: "OperatingIncomeLoss / Revenue for the same fiscal year, both from the basis filing"
  inputs: [{role: op_income, group: operating_income, period: "fy(t)"}, {role: revenue, group: revenue, period: "fy(t)"}]
  expression: {op: div, args: [op_income, revenue]}
  companion: {prior_period: "fy(t-1)", change_unit: percentage_points}
  output: {unit: ratio, display: percent, decimals: 1}
  constraints: [denominator_positive]
  not_equivalent_to: ["EBIT margin — CII does not define EBIT as operating income"]
  eval_cases: [CII-US-023, CII-US-036]
```

Per-metric `default_policy` and `missing_data` are optional overrides; when absent the catalogue-level `defaults` apply (FY → `latest_annual_report_basis`, Q → `latest_quarterly_report_basis`, INSTANT → `latest_quarterly_report_basis`; missing data → `not_computable`).

`definition_hash = sha256(canonical_json({id, formula_version, basis, definition, inputs, expression, companion, output, constraints, resolved policy, resolved missing_data}))` — `name`, `not_equivalent_to` and `eval_cases` are documentation and excluded. Any change to a hashed field requires a new `formula_version`.

### 11.2 Metric catalogue v1 (proposed, D-19)

| Metric id | Formula (v1) | Basis | Notes / non-equivalences | Eval cases |
|---|---|---|---|---|
| `revenue_growth_yoy_fy` | Revenue(t) / Revenue(t−1) − 1 | FY | same tag for both years preferred; `TAG_SWITCH` warning otherwise | 021, 036 |
| `gross_margin_fy` | (Revenue − CostOfRevenue) / Revenue | FY | shows both inputs; `GrossProfit` used as cross-check only (warning if > 0.5 % apart); cost tag excluding D&A → variant warning | 022 |
| `operating_margin_fy` | OperatingIncome / Revenue (+ prior-year value and change in percentage points) | FY | **not** EBIT margin | 023, 036 |
| `current_ratio` | AssetsCurrent / LiabilitiesCurrent at the latest balance-sheet date | INSTANT | latest 10-Q or 10-K balance sheet | 024 |
| `total_debt_v1` | LTD_total + ShortTermBorrowings (+ CommercialPaper only if ShortTermBorrowings absent), LTD_total = LongTermDebt or (LongTermDebtNoncurrent + LongTermDebtCurrent) | INSTANT | **debt ≠ total liabilities**; excludes operating and finance lease liabilities; `DEBT_COMPONENTS_PARTIAL` when short-term components are absent | 025, 039, 044 |
| `debt_to_equity_v1` | total_debt_v1 / StockholdersEquity (parent) | INSTANT | NCI-inclusive equity only as explicit variant; negative equity → `not_meaningful` | 025, 039 |
| `operating_cash_flow_margin_fy` | NetCashProvidedByUsedInOperatingActivities / Revenue | FY | | 026, 039 |
| `ebitda_oi_plus_da_v1` | OperatingIncome + D&A (cash-flow-statement tag) | FY | **calculated, not issuer-adjusted EBITDA** (`CALCULATED_NOT_ADJUSTED` always attached); issuer-reported "Adjusted EBITDA" may be quoted separately from text with citation, never mixed | 027 |
| `revenue_growth_yoy_quarter` | Revenue(latest 10-Q quarter, 3-month) / Revenue(same quarter prior year) − 1 | Q | comparatives from the same 10-Q; Q4 not supported (deferred) | 028, 045 |
| `free_cash_flow_v1` | OperatingCashFlow − Capex (PaymentsToAcquirePropertyPlantAndEquipment) | FY | **FCF ≠ operating cash flow**; sign convention: capex reported as a positive outflow amount | 029 |
| `return_on_assets_avg_fy` | NetIncome(t) / ((Assets end t + Assets end t−1) / 2) | FY | both balance sheets from the basis 10-K | 030 |
| `net_profit_margin_fy` | NetIncomeLoss / Revenue | FY | parent net income | 031 |
| `working_capital` | AssetsCurrent − LiabilitiesCurrent | INSTANT | USD | 032 |
| `interest_coverage_oi_v1` | OperatingIncome / InterestExpense | FY | operating-income-based (not EBIT); interest tag recorded in trace | 033 |
| `operating_income_growth_yoy_fy` | OperatingIncome(t) / OperatingIncome(t−1) − 1 | FY | negative base → `not_meaningful` | 034 |
| `cash_conversion_fy` | OperatingCashFlow / NetIncomeLoss | FY | NetIncome ≤ 0 → `not_meaningful` | 035 |
| `capex_fy` | PaymentsToAcquirePropertyPlantAndEquipment | FY | reported value (no arithmetic) | 039, 062 |

### 11.3 Missing-data and validity semantics

| Situation | Status | Behaviour |
|---|---|---|
| Required input absent in all precedence/variant tags | `not_computable` | reason `CALC_MISSING_INPUT` per role; no substitution |
| Only a variant tag present | `ok_with_warnings` | `CONCEPT_VARIANT_USED` |
| Denominator = 0 | `not_meaningful` | `CALC_DIVISION_BY_ZERO` |
| Denominator < 0 where the metric requires positive (margins on negative revenue, D/E with negative equity, growth on negative base) | `not_meaningful` | `NEGATIVE_DENOMINATOR` |
| Units differ (e.g. EUR vs USD) | `not_computable` | `CALC_UNIT_MISMATCH` (no FX) |
| Periods misaligned beyond tolerance | `not_computable` | `CALC_PERIOD_MISMATCH` |
| Conflicting values for the chosen key | `conflict` | `FACTS_CONFLICT` |
| Values recast across filings | `ok_with_warnings` | `RECAST_VALUES` with both values in the trace |

Missing values are never treated as zero, except where the definition says so explicitly (none in v1).

### 11.4 Evaluation and rounding

Expression trees are evaluated with `Decimal` (precision 34). The stored `value` is unrounded; display rounding is `ROUND_HALF_UP` to the metric's `output.decimals` in its `output.display` form (`percent`: margins, growth and returns, 1 decimal; `ratio`: coverage-type ratios such as current ratio, debt-to-equity and cash conversion, 1–2 decimals as specified; `currency_millions`: USD millions, 1 decimal). The answer text may only contain the display value; the critic compares displayed numbers with the calculation output using the same rounding.

### 11.5 Comparisons

* Same metric for each issuer with the same `PeriodSpec`; alignment `same_fiscal_year_label` (default) or `latest_each`.
* Fiscal-year ends differing by more than 31 days → `NON_ALIGNED_FISCAL_PERIODS` with both date ranges shown.
* Different tags for the same group across issuers → listed in non-comparability notes.
* Any issuer with `not_computable` is shown as such; the comparison is never filled by the LLM.

### 11.6 Calculation trace and reproducibility

The `CalculationTrace` (F §4.5) stores metric id, formula version, definition hash, engine version, period label and dates, selection policy, every input (role, fact ID, taxonomy:tag, value, unit, period, accession, form, filed date, SEC filing URL, candidates considered, selection reason), each operation with its intermediate result, the raw and display values, rounding rule and warnings. `calc_key` hashes everything that determines the value; recomputing a stored `calc_key` must reproduce the identical value (property test), and the UI offers the trace as a downloadable JSON/CSV.
