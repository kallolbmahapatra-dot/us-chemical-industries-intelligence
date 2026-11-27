# 00 — Specification Validation Report

**Status:** PROPOSED — for owner review.
**Date of review:** 2026-11-23 (package 0.9.1 revision the same day: V-01, V-08, V-15, V-16, V-29, V-33 updated; evidence E-20 upgraded, E-30 … E-38 added; §4a added).
**Package 0.9.3:** only the file names of three changed specs were updated (`availability_rules.v1.1.yaml`, `sec_access_policy.v1.1.yaml`, `integration_preflight.v1.1.yaml`); no finding, evidence entry or resolution was changed. The 0.9.3 corrections and their evidence are in `REVISION_NOTES_0.9.3.md` and `VALIDATION_REPORT_0.9.3.md` (which also records that E-32 does not support the 0.9.2 claim of per-representation check boxes).
**Controlling instruction:** `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md` (current version, see §1.2).
**Rule followed:** no baseline file was modified. Every correction below is either a proposed design in this package or a decision for the owner.

---

## 1. Review scope and baseline integrity

### 1.1 Documents reviewed

| Document | Role | SHA-256 matches `SHA256SUMS.json` |
|---|---|---|
| `README.md` | Package entry point | Yes |
| `REPOSITORY_STRUCTURE.md` | Proposed repository layout | Yes |
| `docs/PROJECT_SPECIFICATION.md` (v1.0.0) | Scope, policy, milestones | Yes |
| `docs/REQUIREMENTS_TRACEABILITY.md` | IIT Track B rubric mapping | Yes |
| `docs/architecture/TARGET_ARCHITECTURE.md` | Logical components, invariants | Yes |
| `docs/data/DATA_MODEL.json` | Draft entity attributes | Yes |
| `docs/decisions/ADR-0001…0003` | Accepted/proposed scope ADRs | Yes |
| `docs/evaluation/evaluation_dataset.json` (v1.0.0, 80 queries) | Frozen evaluation set | Yes |
| `docs/evaluation/gold_answers_policy.json` | Policy gold answers | Yes |
| `docs/RESEARCH_REFERENCES.json` | Reference URLs | Yes |
| `config/INDUSTRY_ELIGIBILITY_RULES.json` (v1.0.0) | Eligibility rules | Yes |
| `config/SOURCE_REGISTER.json` | SEC source endpoints | Yes |
| `reports/BASELINE_PROTOCOL.md` | Prompt-strategy baseline protocol | Yes |
| `prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md` | Controlling instruction | **No** — see §1.2 |

### 1.2 Integrity finding

`SHA256SUMS.json` lists `ce7c6708…22e1bb` for the master prompt; the file on disk hashes to `1483c614df8293c6b4479193554821c534dc5c8eb741cfaf2e4571092b33e440`. This is consistent with the owner's statement that the prompt was replaced by a new controlling version. Re-checked on 2026-11-23 for package 0.9.1: the other 15 entries still match, no baseline file was modified, and the current `SHA256SUMS.json` hashes to `570daa56289fdf52f0511b330bb0802ee3852557222fae3ca5d398b93ce1ce15`.

**Re-seal status: prepared, not applied.** Re-sealing modifies a sealed baseline file, and whether the baseline is ready to be re-sealed is the owner's decision (**D-38**, needed by M0). The exact change is: in `SHA256SUMS.json`, replace the value of `"prompts/MASTER_ARCHITECTURE_GENERATION_PROMPT.md"` with `1483c614df8293c6b4479193554821c534dc5c8eb741cfaf2e4571092b33e440` and change nothing else (no reformatting, no trailing newline added). Verified on a scratch copy: after that single replacement all 16 entries match their files, and the re-sealed `SHA256SUMS.json` hashes to `0c2c4a489d55152a716eb355751d9aa5f7119bc4d28c5549dbe66705f60049b1`. When the owner applies it, V-01 is closed and this section is updated to "re-sealed on <date> by <owner>".

---

## 2. Findings: contradictions, gaps and unresolved decisions

Severity: **H** = blocks a milestone or risks wrong results; **M** = causes rework if left open; **L** = clarity/consistency.

### 2.1 Scope and eligibility

| ID | Sev | Where | Finding | Proposed resolution |
|---|---|---|---|---|
| V-01 | L | `SHA256SUMS.json` | Stale checksum for the master prompt. | Owner re-seals baseline; exact change and resulting hash prepared in §1.2 (**D-38**). |
| V-02 | M | Spec §3.1 vs §3.2 and `INDUSTRY_ELIGIBILITY_RULES.json` | §3.1 lists "soaps and detergents, paints/coatings" as *core* candidates and also lists "coatings" as *adjacent*; §3.2 and the rules file place coatings and soaps/detergents in **Adjacent**. | Follow §3.2 and the machine-readable rules file: Adjacent. Both tiers are research-eligible, so the functional impact is limited to labels and default filters. **D-02**. |
| V-03 | M | Rules file vs SEC SIC list | "Industrial gases" is listed as Adjacent, but the SEC SIC code list has no separate industrial-gas code **[C]**; such issuers are expected under 2810 (Industrial Inorganic Chemicals), which the rules map to Core. | SIC only sets a *provisional* category; the adjudicated `business_category` decides the final classification. Industrial gases → Adjacent. **D-03**. |
| V-04 | M | Rules file vs discovery family | Rules reference SIC 3080 plastics converters and chemical distributors (SIC 5160 in the SEC list **[C]**), both outside the 2800–2899 discovery family. | Discovery stays 2800–2899 minus 2833–2836. A configurable `supplemental_sics` list (empty by default) and a reviewer **nomination by CIK** path cover exceptions without hard-coding tickers. **D-06**. |
| V-05 | M | Rules file | SEC SIC codes 2800 (generic), 2842, 2844, 2891 **[C]** are not mapped to any tier. 2844 (perfumes, cosmetics) and 2840/2842 can be consumer-products companies. | Proposed SIC defaults in `specs/eligibility_rules.v1.1.proposed.yaml`: 2891 → Core candidate; 2800, 2840, 2842, 2844 → `review_required`. **D-04, D-05**. |
| V-26 | H | Spec §3.3, §7.2 | The catalogue may include foreign-domiciled US-listed issuers, but only 10-K/10-Q/8-K are in scope. Foreign private issuers that file 20-F/40-F would always look "unavailable" without explanation. | Catalogue them; availability reports `UNSUPPORTED_FORM_FAMILY` → Tier C with an explicit reason. No 20-F ingestion in MVP. **D-09**. |
| V-27 | M | Spec §3.3 | `us_domiciled` is undefined (incorporation vs headquarters). | Default: incorporated in a US state or DC (from EDGAR `stateOfIncorporation`); headquarters country stored separately; US territories flagged. **D-08**. |
| V-32 | M | Spec §4 step 5 | "Business-description review" assumes a description is available. The submissions `description` field was observed empty for a large chemical registrant **[C]**, so review needs the 10-K Item 1 text. Manual review of every candidate is disproportionate to the time available. | Rule-based classification with review only for ambiguous SICs or keyword flags; reviewers see an excerpt of Item 1 from the latest 10-K. **D-07**. |
| V-37 | M | Spec §3.1, ADR-0003 | No manual review workflow (who reviews, how decisions are recorded). | MVP: CSV export/import through the CLI with reviewer identity and mandatory rationale; admin UI deferred. **D-31**. |

### 2.2 Identity, filings and data model

| ID | Sev | Where | Finding | Proposed resolution |
|---|---|---|---|---|
| V-06 | M | `DATA_MODEL.json` vs `TARGET_ARCHITECTURE.md` | `issuer.former_names` and `issuer.exchange_tickers` are JSONB arrays, while the architecture lists `issuer_alias` and the spec requires dated ticker/SIC observations. | Normalised observation tables (`issuer_alias`, `issuer_ticker_observation`, `issuer_sic_observation`) are the source of truth; `issuer` keeps only current denormalised columns. **D-29**. |
| V-07 | M | `DATA_MODEL.json`, Spec §5.1 | Overlapping enums: `industry_tier` (core/adjacent/excluded/review_required) and `eligibility_status` (approved/rejected/review_required); `review_required` also appears as an availability tier. | One `IndustryClassification` enum on decisions; availability keeps a pure `data_tier` (A/B/C) plus a derived `published_tier` that adds `REVIEW_REQUIRED`. **D-29, D-13**. |
| V-08 | H | `DATA_MODEL.json` ("accession unique per CIK"), Target architecture ("Accession + CIK identifies a filing") | SEC defines the accession number as the unique identifier of an accepted submission **[C]**; one submission can be filed by several co-registrants (observed: a facts record of one chemical registrant carries an accession with another registrant's CIK prefix **[C]**). Keying filings by (CIK, accession) would duplicate combined filings and double-count documents. | `filing.accession_number` is globally unique; a `filing_issuer` link table records every catalogued CIK under which the accession appears, and `filing_header_filer` every `FILER` section of the header. Bytes are stored once, from one **verified archive CIK** resolved from header evidence (G §2.1, package 0.9.1) — the accession prefix (submitter, possibly a filing agent, E-30) is stored separately and never assumed to be the archive path. **D-29**. |
| V-09 | M | `DATA_MODEL.json` | `filing.source_sha256` and a single `source_status` cannot describe a filing with several documents (primary document, exhibits, XBRL). | Hashes live on artifacts; filings carry four stage statuses (fetch, parse, validate, index) plus `last_successful_stage`. **D-29**. |
| V-10 | M | `DATA_MODEL.json` | `source_artifact` mixes original and derived artifacts and treats `source_url` as universal; derived artifacts have no SEC URL. | `artifact_class` (original/derived) with CHECK constraints: originals require SEC URL, HTTP status and retrieval time; derived require producer name/version and parent. **D-29**. |
| V-11 | H | `DATA_MODEL.json` | `document_chunk` stores one Qdrant collection, point ID and embedding model — incompatible with ≥3 chunking experiments and re-indexing. | `index_manifest` + `chunk_index_entry` (many indexes per chunk). **D-29**. |
| V-12 | H | `DATA_MODEL.json` | `financial_fact.source_artifact_id` nullable; no `fy`/`fp`/`frame` semantics; no restatement or dimension identity. A live Company Concept response shows the same period end reported in many filings, with different values after recasts, and `fy`/`fp` describing the *reporting filing*, not the fact period **[C]**. | Provenance NOT NULL; natural key includes accession and `dims_hash`; `fy`/`fp` stored as `reported_fiscal_*`; a deterministic selection policy resolves restatements. **D-29, D-20**. |
| V-28 | M | Master prompt §4, Spec §3.4 | "Ticker and exchange observations with effective dates" and "SIC historical changes" — SEC exposes current tickers, exchanges and SIC only; `formerNames` carries from/to dates **[C]**; SEC states its ticker files are not guaranteed for accuracy or scope **[C]**. Effective-dated ticker history is not available from approved sources. | Record *observation intervals* (first/last observed) per discovery run, clearly labelled as observations; for every ingested filing, also record the SIC stated in its SGML header (`source = filing_header`, dated by the filing). Per-filing ticker from cover-page XBRL is a deferred enhancement. Smallest compliant alternative. |
| V-21 | L | Target architecture §2 | "API/application service" could be read as a separate HTTP service. | In-process application-service layer shared by Streamlit and the CLI; no API server in MVP (ADR-0004). |
| V-31 | M | `REPOSITORY_STRUCTURE.md` | Merges responsibilities the master prompt requires to be separate: XBRL facts with formulas (`finance/`), indexing with retrieval (`retrieval/`), storage registry with adapters (`storage/`). | Twelve modules plus a platform layer and a shared contracts package (`M_REPOSITORY_STRUCTURE.md`). |

### 2.3 Availability and corpus

| ID | Sev | Where | Finding | Proposed resolution |
|---|---|---|---|---|
| V-13 | M | Spec §5.1 | "Review required" mixes classification/identity concerns with data availability. | `data_tier` from data checks only; `published_tier = REVIEW_REQUIRED` when classification or identity is unresolved. |
| V-14 | H | Spec §5.1, master prompt §6 | Tier A/B/C are qualitative ("configured coverage checks"). Without exact rules two implementers will build different tiers. | Deterministic, versioned rules in `specs/availability_rules.v1.1.yaml` using the SEC filing deadlines by filer category **[C]** and an expected-next-report algorithm, not filing counts. **D-13**. |
| V-15 | M | Spec §5.2 | `window_start = check_time − 365 days` leaves time zone and inclusivity open; taken literally with both bounds inclusive it spans 366 calendar dates. | ET calendar dates, both bounds inclusive, `window_start_date = window_end_date − 364 days` = exactly **365 calendar dates**, on `filingDate` (conventions §4; corrected in package 0.9.1 — the 0.9.0 draft repeated the 366-date reading). |
| V-16 | H | Spec §13, traceability, master prompt | The corpus window is undefined and whether the target is mandatory is unconfirmed ("verify with mentor"). The baseline also words the target three ways: master prompt "the 500 unique-document capstone target"; spec §13 "at least 500 unique, relevant source documents if required by the capstone rubric"; traceability "500–2,000 source documents (if rubric requirement applies)". | Requirement kept unchanged: **at least 500** verified unique documents, **at most 2,000** unless the owner decides otherwise, planning target 600; applicability of the range confirmed with the mentor (**D-11**). The corpus planner computes expected documents from metadata *before* downloading; the verified count is independent of indexing (G §6). |
| V-23 | M | Spec §9, §11, §13 | "Approved chemical-sector research sources/supplemental documents" are not defined anywhere. | SEC-only corpus for MVP; any other source requires a source-register entry, parser and evaluation coverage. **D-12**. |
| V-29 | M | Spec §7.2 | "Selected 8-K filings" has no event filter. | Item allowlist in `specs/availability_rules.v1.1.yaml` (`eight_k_selection`, repeated in the corpus spec) and exhibit allowlist (EX-99.* for selected 8-Ks with items 2.02/8.01, EX-13 when incorporated by reference) in `specs/corpus_selection.v1.0.yaml`; the exhibit condition may only name selected items (invariant CS-U-01; item 7.01 is a D-10 option). **D-10**. |
| V-35 | H | Fixed tech constraints | Free tiers impose hard limits: Qdrant free cluster 1 GB RAM / 4 GB disk, suspended after 1 week and deleted after 4 weeks of inactivity **[C]**; Supabase Free has a 500 MB database and pauses inactive projects **[C]**. Either can break the corpus build or the demo. | Sizing formulas, gzip storage, selective fact projection and rebuild-from-storage procedures; plan choice is an owner decision. **D-14, D-15**. |

### 2.4 Retrieval, agent, safety and operations

| ID | Sev | Where | Finding | Proposed resolution |
|---|---|---|---|---|
| V-22 | M | Spec §10 tool 2 ("lookup and fetch") | A fetch tool lets user queries trigger SEC requests (rate-limit, latency and injection exposure). | Agent tools are read-only over the registry; refreshes are queued jobs executed by the single SEC egress worker. **D-27**. |
| V-24 | M | Spec §6.1 | Langfuse Cloud vs self-host vs alternative is open; data residency is not addressed. Self-hosted Langfuse v3 needs PostgreSQL, ClickHouse, Redis/Valkey and blob storage **[C]** — disproportionate here. | Langfuse Cloud (Hobby) with CII-side redaction if sharing redacted traces is permitted; otherwise the local trace sink with the same schema. **D-16**. |
| V-25 | M | Target architecture ("auth/session") | No user, authentication or exposure requirement is stated. | Default for a demo deployment: shared passcode gate; no anonymous public URL. **D-22**. |
| V-33 | H | All | Deployment host and the network path to the IIT endpoints are not stated (VPN, campus network?). Preflight cannot run without them. | **D-23** (blocks M1), revised in package 0.9.1: evaluate the current Windows 11 workstation first — Docker Desktop with the WSL 2 backend (requirements E-35, container egress through the host network stack E-36) or Docker Engine inside a WSL 2 distro (mirrored networking for VPN compatibility, E-37) — using host checks P-HOST-01 … 10 run from inside a CII container; a separate Linux host only if those checks fail. |
| V-34 | M | Spec §10 ("persist query/session state") | No retention period for user queries (possible personal data). | 30-day default for UI sessions and query text; evaluation runs kept until project close. **D-24**. |
| V-36 | L | Spec §6.1 | "Python + LangChain: ingestion" — ingestion is deterministic and does not need LangChain. | LangChain used for retrieval abstractions and text-splitting utilities; model calls go through a CII gateway built on the OpenAI-compatible SDK for full control of retries and redaction. **D-30**. |
| V-38 | L | Spec §14 | The UI lands at M9, but a catalogue view is needed earlier to verify discovery and tiers. | Thin internal catalogue page from M4; hardening stays at M9. **D-33**. |

### 2.5 Evaluation

| ID | Sev | Where | Finding | Proposed resolution |
|---|---|---|---|---|
| V-17 | M | `evaluation_dataset.json` | Every query, including out-of-domain, investment-advice and adversarial ones, lists SEC `required_evidence`, contradicting the expected refusal behaviour. | Errata overlay (not an edit of the frozen file): `required_evidence = []` and `expected_policy_outcome` per case. **D-26**. |
| V-18 | L | Traceability vs dataset | Traceability cites "v0.2.0"; the dataset says "1.0.0". | Treat 1.0.0 as canonical; overlay records the discrepancy. |
| V-19 | H | `evaluation_dataset.json` | Queries are templates ("the selected issuer", "two coatings companies") without issuer bindings; golds cannot be annotated or reproduced without them. | Frozen `evaluation_binding` manifest per case (CIKs, accessions, periods), created after corpus freeze. **D-26**. |
| V-20 | L | Traceability vs spec | Dataset path given as `evaluation/…` and `docs/evaluation/…`. | Frozen inputs stay in `docs/evaluation/`; run outputs go to `evaluation/runs/`. |
| V-39 | M | Baseline protocol | "Same evidence" across prompt strategies is not guaranteed if retrieval is re-run. | Frozen evidence packs per case reused across P1–P3. |
| V-40 | M | Master prompt §8, §13 | Recall@k needs gold relevance that survives changes of chunking configuration. | Gold evidence expressed as spans (accession, section, character offsets, verbatim quote), not chunk IDs. |
| V-41 | M | Master prompt §13 | Financial golds produced by CII's own engine would be circular. | Golds annotated from the filing's financial statements and checked against Company Facts independently. |
| V-30 | L | Spec §7.4 | Refers to an "attached example" (metadata header, section-aware chunking) that is not in the repository. | Concepts re-designed from first principles; no code or assumption reused. |

---

## 3. Requirements that are impossible or disproportionate, and the smallest compliant alternative

| Requirement | Why not literally achievable | Smallest compliant alternative |
|---|---|---|
| Ticker/exchange observations **with effective dates** | No approved SEC source publishes ticker history; SEC ticker files are best-effort **[C]**. | Observation intervals per run + "observed" labelling; cover-page XBRL per filing (deferred). |
| SIC **historical changes** | Submissions API exposes the current SIC only. | CII observation history from each discovery run, plus the SIC printed in each ingested filing's SGML header (E-29), dated by filing date. Complete history for non-ingested years is not available. |
| **Page** numbers in citations | HTML filings have no reliable page model. | Section code always, HTML anchor when present, page hint from page-break markers labelled "approximate". |
| Business-description review for **every** candidate | Reviewer time and the empty `description` field. | Rules + review queue for ambiguous candidates + spot-check sample. |
| Custom XBRL tags and segment facts | Company Facts excludes custom taxonomies and non-entity-wide (dimensional) facts **[C]**. | MVP: narrative/table retrieval with citations, calculations disabled with an explicit reason; filing-level XBRL instance parsing designed and deferred (D-21). |
| Three chunking experiments over the **full** corpus | Unknown embedding quota (R-02). | Experiments on a stratified evaluation sub-corpus; only the winner is indexed over the full corpus. |
| Exactly-defined merger/spin-off lineage from SEC | SEC exposes former names, not corporate-event relationships. | Manual `issuer_relationship` records with evidence; detected signals (shared accessions, deregistration forms) only open review items. |

---

## 4. Evidence log — SEC and vendor claims verified on 2026-11-23

Only facts marked **[C]** in this package rely on the sources below.

| # | Claim used in the design | Source |
|---|---|---|
| E-01 | data.sec.gov APIs need no authentication or API keys; cover submissions and XBRL data from 10-Q, 10-K, 8-K, 20-F, 40-F, 6-K and variants; JSON updated in real time; bulk ZIPs republished nightly ≈ 3:00 a.m. ET. | SEC, "EDGAR Application Programming Interfaces" — https://www.sec.gov/search-filings/edgar-application-programming-interfaces |
| E-02 | Submissions URL `https://data.sec.gov/submissions/CIK##########.json` (10-digit CIK); contains current name, former names, exchanges, tickers; `filings.recent` holds at least one year or 1,000 filings, whichever is more; additional pages listed in `files`. | Same page as E-01 |
| E-03 | XBRL APIs aggregate only facts that use a non-custom taxonomy (us-gaap, ifrs-full, dei, srt) and apply to the entire filing entity. | Same page as E-01 |
| E-04 | Company Concept, Company Facts and Frames URL patterns; frames periods CY#### (365 ± 30 days), CY####Q# (91 ± 30), CY####Q#I; `-per-` unit notation; default unit `pure`. | Same page as E-01 |
| E-05 | Bulk files `…/daily-index/xbrl/companyfacts.zip` and `…/daily-index/bulkdata/submissions.zip`; typical update delay: submissions < 1 s, XBRL < 1 min. | Same page as E-01 |
| E-06 | data.sec.gov does not support CORS. | Same page as E-01 |
| E-07 | Fair access: maximum 10 requests per second; declare a User-Agent of the form "Sample Company Name AdminContact@<domain>"; `Accept-Encoding: gzip, deflate`. | SEC, "Accessing EDGAR Data" — https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data; SEC Webmaster FAQ — https://www.sec.gov/about/webmaster-frequently-asked-questions |
| E-08 | The 10 req/s limit applies regardless of the number of machines; excess traffic may be limited; access resumes after the rate stays below the threshold for 10 minutes; unclassified bots are managed. | SEC Privacy & Security Policy, Internet Security Policy — https://www.sec.gov/about/privacy-information |
| E-09 | CIKs are unique and not recycled; accession number = unique identifier of an accepted submission whose first 10 digits are the submitting entity's CIK (possibly a filing agent). | Accessing EDGAR Data; Webmaster FAQ |
| E-10 | Archive paths `/Archives/edgar/data/{cik}/{accession_nodash}/…`, `{accession}-index.html` / `-index.htm`, `{accession}.hdr.sgml`; `index.json` exists in CIK and accession directories. | Accessing EDGAR Data; Webmaster FAQ |
| E-11 | Post-acceptance corrections and deletions occur; full and quarterly indexes are rebuilt weekly (Saturday). | Accessing EDGAR Data |
| E-12 | EDGAR business hours 6:00–22:00 ET; submissions after 17:30 ET may be disseminated the next business day. | Accessing EDGAR Data |
| E-13 | `company_tickers.json` / `company_tickers_exchange.json` exist; SEC "do[es] not guarantee accuracy or scope". | Accessing EDGAR Data |
| E-14 | 8-K items use an ITEM element in filing metadata; current item list (1.01 … 9.01). | Webmaster FAQ |
| E-15 | SEC SIC list entries 2800, 2810, 2820, 2821, 2833–2836 (Office of Life Sciences), 2840, 2842, 2844, 2851, 2860, 2870, 2890, 2891; 3080/3081/3086/3089 plastics products; 5160 wholesale chemicals. | SEC SIC Code List — https://www.sec.gov/search-filings/standard-industrial-classification-sic-code-list |
| E-16 | Live submissions response fields: `cik`, `entityType`, `sic`, `sicDescription`, `ownerOrg`, `name`, `tickers`, `exchanges`, `ein`, `lei`, `description`, `website`, `investorWebsite`, `category`, `fiscalYearEnd`, `stateOfIncorporation`, `stateOfIncorporationDescription`, `addresses`, `phone`, `flags`, `formerNames`; recent arrays `accessionNumber`, `filingDate`, `reportDate`, `acceptanceDateTime`, `act`, `form`, `fileNumber`, `filmNumber`, `items`, `core_type`, `size`, `isXBRL`, `isInlineXBRL`, `isXBRLNumeric`, `primaryDocument`, `primaryDocDescription`; plus `files`. | Live responses from `https://data.sec.gov/submissions/…` (two CIKs) fetched 2026-11-23. Field list is observed, not documented by SEC → schema snapshot test at M1. |
| E-17 | Company Concept facts carry `start` (durations), `end`, `val`, `accn`, `fy`, `fp`, `form`, `filed`, optional `frame`; the same period appears in multiple filings with different values after recasts; `cik` is an integer in this API. | Live response `https://data.sec.gov/api/xbrl/companyconcept/CIK0000029915/us-gaap/AssetsCurrent.json` fetched 2026-11-23 |
| E-18 | Form 10-K deadlines: 60 days (large accelerated), 75 (accelerated), 90 (others) after fiscal year end; Items 1, 1A, 1B, 1C, 2, 3, 4, 5, 6 [Reserved], 7, 7A, 8, 9, 9A, 9B, 9C, 10–14, 15, 16; Parts I–II may be incorporated by reference from the annual report to security holders (Exhibit 13). | SEC Form 10-K — https://www.sec.gov/files/form10-k.pdf |
| E-19 | Form 10-Q deadlines: 40 days (large accelerated and accelerated), 45 (others); Part I Items 1–4; Part II Items 1, 1A, 2, 3, 4, 5, 6; no 10-Q for the fourth quarter. | SEC Form 10-Q — https://www.sec.gov/files/form10-q.pdf |
| E-20 | Rule 12b-25 extension: 15 calendar days (annual), 5 (quarterly). | **Upgraded to [C] in package 0.9.1** — verified against SEC Form 12b-25 and the SEC staff interpretations; see E-32. |
| E-21 | Inline XBRL cover-page tagging required for 10-K, 10-Q, 8-K, 20-F, 40-F; `dei:TradingSymbol`, `dei:SecurityExchangeName` exist. | SEC Interactive Data C&DIs; XBRL US cover-page fact sheet. |
| E-22 | For an inline XBRL primary document `xyz.htm`, EDGAR produces `xyz_htm.xml` in the processing output. | SEC EDGAR PDS dissemination specification (archived 2017 copy). **Re-verify at M1 (A-08).** |
| E-23 | Financial Statement Data Sets added a `segments` field (axis/member) in reprocessed data (Dec 2024); Financial Statement and Notes data sets contain dimensional data. | SEC DERA data set pages and documentation PDFs. Considered and not used in MVP. |
| E-24 | Qdrant: sparse vectors with `modifier: idf`; BM25 on a full-text payload index with `scoring: true` (introduced in Qdrant 1.20, blog dated 2026-10-22); Query API prefetch + RRF fusion; capacity rule of thumb `vectors × dim × 4 bytes × 1.5`. | qdrant.tech documentation (sparse vectors, full-text search, hybrid queries, capacity planning) and 1.20 release blog. |
| E-25 | Qdrant Cloud free tier: 1 GB RAM, 0.5 vCPU, 4 GB disk, single node; suspended after 1 week of inactivity, deleted after 4 weeks if not reactivated. | qdrant.tech/documentation/cloud/create-cluster; Qdrant pricing/billing pages. |
| E-26 | Supabase: Storage is S3-protocol compatible (endpoint `https://<project_ref>.storage.supabase.co/storage/v1/s3`; S3 keys bypass RLS and are server-only); Free plan 500 MB database per project; Free projects pause after insufficient activity over a week; transaction-mode pooler does not support prepared statements; session mode/direct connections do. | supabase.com docs: Storage S3 compatibility/authentication, project pausing, pricing, "Disabling prepared statements". |
| E-27 | Langfuse Cloud Hobby: free, 50k units/month, 30 days data access; self-host (MIT) v3 requires PostgreSQL, ClickHouse, Redis/Valkey and S3/blob storage; Python SDK masking hooks (`mask`, `mask_otel_spans`). | langfuse.com pricing, self-hosting and masking docs. |
| E-28 | LangGraph raises `GraphRecursionError` when the configured `recursion_limit` (super-steps) is exceeded; the limit is passed in the invocation config; defaults differ across versions. | docs.langchain.com GRAPH_RECURSION_LIMIT; LangChain reference. CII always sets the limit explicitly. |
| E-29 | An accession directory's `index.json` lists file names, sizes and last-modified times but **no SEC document types**; `{accession}-index-headers.html` contains the SGML header (accession, submission type, period of report, filed-as-of date, date-as-of-change, each filer's conformed name, CIK, SIC, state of incorporation, fiscal year end, former names) and one `<DOCUMENT>` block per file with `TYPE`, `SEQUENCE`, `FILENAME`, `DESCRIPTION`. | Live responses for the SEC documentation example accession `0001193125-15-118890` (under `/Archives/edgar/data/1122304/`) fetched 2026-11-23. Observed format, not formally documented → parser fixture test at M1 (A-21). |
| E-30 | **Filing-agent accession prefix is not an archive path.** `0001193125-15-118890` (DEF 14A, filed 2015-04-03): the header lists a single FILER, AETNA INC /PA/, CIK 0001122304; the prefix CIK 0001193125 is not a filer. The header page resolves under `/Archives/edgar/data/1122304/000119312515118890/` and returned an HTTP client error (4xx; exact status not exposed by the fetch tool) under `/Archives/edgar/data/1193125/000119312515118890/`. Chemical-sector example: `0001193125-26-352325` (N-PX, filed 2026-08-14), single FILER DOW CHEMICAL CO /DE/, CIK 0000029915 — resolves under `/data/29915/`, client error under `/data/1193125/`. | Live responses fetched 2026-11-23 (two paths each). Observed behaviour → recorded as CI fixtures at M1 with the CII User-Agent (P-SEC-07, SEC-U-08). |
| E-31 | **Multi-filer (co-registrant) submission.** `0001751788-26-000147` (10-Q, period 2026-06-30, filed 2026-07-24): two FILER sections — DOW INC., CIK 0001751788, SIC 2821, file no. 001-38646; DOW CHEMICAL CO /DE/, CIK 0000029915, SIC 2821, file no. 001-03433. The accession prefix equals the first filer. The identical header page resolves under both `/Archives/edgar/data/1751788/000175178826000147/` and `/Archives/edgar/data/29915/000175178826000147/`; primary document `dow-20260630.htm` (TYPE 10-Q, SEQUENCE 1). | Live responses fetched 2026-11-23. Observed behaviour → fixtures at M1 (SEC-U-08, A-09). |
| E-32 | **Rule 12b-25 and Rule 0-3.** Rule 12b-25(b): a late annual/quarterly report is deemed filed on the prescribed due date if the Form 12b-25 is filed no later than one business day after the due date, the registrant represents in it that the reasons could not be eliminated without unreasonable effort or expense and that the report will be filed no later than the fifteenth (annual) / fifth (quarterly) calendar day following the prescribed due date, and the report is so filed. Form 12b-25 Part II carries that representation as a check box ("Check box if appropriate"). Rule 0-3: if the last day falls on a Saturday, Sunday or holiday, filing may be made on the first business day following. C&DI 135.02: do not check the Part II box if the report will not be filed within the extension; 135.03: when the due date falls on a weekend/holiday the Form 12b-25 is timely on the second business day after the due date and the 15/5-day period runs from the first business day after it (example: due Sun Mar 31 → Mon Apr 1; notice timely Tue Apr 2; 10-K due Tue Apr 16); 135.04: an extension ending on a weekend/federal holiday rolls to the next business day; 135.05: no further extensions. | SEC Form 12b-25 — https://www.sec.gov/files/form12b-25.pdf; SEC Exchange Act Rules C&DIs, Questions 135.02–135.05 — https://www.sec.gov/rules-regulations/staff-guidance/corporation-finance-interpretations/exchange-act-rules; 17 CFR 240.12b-25 and 240.0-3 text via Cornell LII (https://www.law.cornell.edu/cfr/text/17/240.12b-25, https://www.law.cornell.edu/cfr/text/17/240.0-3) because the eCFR API refused the fetch tool (robots); all fetched 2026-11-23. |
| E-33 | **Federal holidays.** 5 U.S.C. 6103(a) holidays as listed by OPM for 2025–2027 (e.g. 2026: Jan 1, Jan 19, Feb 16, May 25, Jun 19, Jul 3 observed, Sep 7, Oct 12, Nov 11, Nov 26, Dec 25); a holiday on Saturday is observed on the preceding Friday (5 U.S.C. 6103(b)), on Sunday on the following Monday (E.O. 11582). | OPM, Federal Holidays — https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/ (fetched 2026-11-23). |
| E-34 | **EDGAR closures treated as federal holidays for filing purposes:** Tue 2024-12-24 (filings due Dec 24–25 timely on Dec 26, 2024); Thu 2025-01-09 (timely on or before Jan 10, 2025); Wed 2025-12-24 and Fri 2025-12-26 (filings due Dec 24–26 timely on Dec 29, 2025). No 2026 closure notice was found in the SEC EDGAR Business Office "What's New" listing (Aug 2025 – Oct 2026). | SEC announcements: https://www.sec.gov/newsroom/whats-new/edgar-closed-24-25-december-2024, https://www.sec.gov/newsroom/whats-new/edgar-closed-january-9-2025, https://www.sec.gov/newsroom/whats-new/edgar-will-be-closed-december-24-2025-through-december-26-2025 (fetched 2026-11-23). Completeness of the list: A-26. |
| E-35 | **Docker Desktop on Windows:** WSL 2 backend needs WSL ≥ 2.1.5, Windows 11 64-bit Enterprise/Pro/Education 23H2 (build 22631) or later, hardware virtualization with SLAT, 8 GB RAM, the Windows Server service (LanmanServer) set to Automatic; per-user installation needs no administrator rights, but enabling WSL 2 the first time does; commercial use in larger enterprises (more than 250 employees or more than USD 10 million annual revenue) requires a paid subscription; free for small businesses, personal use, education and non-commercial open source. Running Docker Desktop inside a VM/VDI is supported for Docker Business customers only. | Docker Docs, "Install Docker Desktop on Windows" — https://docs.docker.com/desktop/setup/install/windows-install/ (fetched 2026-11-23). The session environment reports Windows 11 Enterprise build 10.0.26200 for the current workstation (not a host check; P-HOST-01 confirms it). |
| E-36 | **Docker Desktop networking:** all outbound container traffic is created by the host's `com.docker.backend` process with the host networking APIs, so firewalls, VPNs and endpoint tools see it as host traffic; system or manual proxy settings are honoured (Basic, NTLM, Kerberos on Windows); `docker run -p` publishes on all interfaces (0.0.0.0) by default unless restricted. | Docker Docs, "Networking on Docker Desktop" — https://docs.docker.com/desktop/features/networking/ (fetched 2026-11-23). |
| E-37 | **WSL networking:** NAT is the default; on Windows 11 22H2 and later `networkingMode=mirrored` in `.wslconfig` mirrors Windows interfaces into Linux with "improved networking compatibility for VPNs"; `dnsTunneling` (on by default on Windows 11 22H2+) and `autoProxy` improve VPN/proxy compatibility; the Hyper-V firewall is on by default with WSL ≥ 2.0.9. | Microsoft Learn, "Accessing network applications with WSL" — https://learn.microsoft.com/en-us/windows/wsl/networking (fetched 2026-11-23). |
| E-38 | **Docker Engine licensing:** Docker Engine is open source under the Apache License 2.0; Docker's subscription requirement applies to commercial use of Docker Engine obtained via Docker Desktop within larger enterprises. | Docker Docs, "Docker Engine" — https://docs.docker.com/engine/ (fetched 2026-11-23). Licensing applicability to the owner's organisation is an owner decision (D-23), not legal advice. |

### 4.1 Baseline `SOURCE_REGISTER.json` endpoints checked

| Endpoint pattern in baseline | Result |
|---|---|
| `https://data.sec.gov/submissions/CIK##########.json` | **[C]** Correct. |
| `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | **[C]** Correct. |
| `https://data.sec.gov/api/xbrl/companyconcept/CIK##########/{taxonomy}/{tag}.json` | **[C]** Correct. |
| `https://www.sec.gov/Archives/edgar/data/{cik}/{accession_without_dashes}/...` | **[C]** Correct; `{cik}` must be the integer form without leading zeros **and a filer of the submission** — not the accession prefix of a filing agent (E-30). CII uses the archive CIK verified from header evidence (G §2.1). |
| `https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip` | **[C]** Correct ("nightly", ≈ 3:00 a.m. ET). |
| `https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip` | **[C]** Correct. Not required for MVP (per-issuer API calls suffice at catalogue scale). |
| Missing from register | `{accession}-index-headers.html` (document types, filers, SIC at filing — required for exhibit selection), `index.json` in accession directories (optional sizes), `company_tickers_exchange.json` (optional cross-check). Proposed in `specs/sec_access_policy.v1.1.yaml`. |

---

## 4a. Relationship to the architecture review ledgers

The 41 findings above (V-01 … V-41) concern the **baseline** documents. Defects found in the **architecture package itself** are tracked separately in `registers/REVIEW_DEFECT_LEDGER.md`: R1-01 … R1-68 (internal review of the package draft before delivery of 0.9.0), R2-01 … R2-10 (owner review of 0.9.0, fixed in 0.9.1) and X-01 (found while revising). The two populations do not overlap one-to-one; where a package defect touches a baseline finding the ledger names the V-nn.

## 5. Items deliberately **not** changed

The following baseline decisions are retained exactly: Python, Streamlit, modular monolith, PostgreSQL/Supabase, provider-neutral object storage, Qdrant Cloud, IIT chat and embeddings endpoints (≤ 8B shared model), LangGraph Planner → Executor → Critic, dense + BM25 + RRF, Langfuse-or-justified-alternative, Docker, SEC EDGAR as primary source, exclusion of SIC 2833–2836, CIK as canonical identity, four classification states, A/B/C/Review Required availability labels, 80-query evaluation set with IDs and categories unchanged, three prompting strategies P1–P3, milestone gates M0–M10, 10-step graph cap, refusal of investment advice and unrelated questions.
