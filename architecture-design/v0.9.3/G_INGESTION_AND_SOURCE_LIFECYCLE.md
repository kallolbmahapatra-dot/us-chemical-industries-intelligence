# G — SEC Integration, Ingestion and Source Lifecycle

**Status:** PROPOSED. Machine-readable parameters: `specs/sec_access_policy.v1.1.yaml`, `specs/eligibility_rules.v1.1.proposed.yaml`, `specs/availability_rules.v1.1.yaml`, `specs/edgar_business_calendar.v1.0.yaml`, `specs/corpus_selection.v1.0.yaml`. All SEC behaviour referenced as **[C]** is evidenced in the validation report §4.
**Package 0.9.3:** C-05 the late-notice classification keeps notice existence, the two Part II representations, evidence completeness and the actual filing of the report within the extension apart, and never infers an extension from a notice (§5.3, §5.3.1); C-06 Part II parser v3 with bounded structural checkbox association and explicit single-box, undetermined and contradictory results (§5.3.1); TV-NT-01 … 28 (§5.3.2); C-07 archive-CIK candidates ordered by integer CIK in the application, transient probe failures abort instead of skipping, provenance stored (§2.1). Executable reference models and tests: `reference/`, `tests/`.
**Package 0.9.2:** C-06 representation parser v2 validates each Rule 12b-25(b)(2) representation independently (§5.3.1); C-07 deterministic archive-CIK selection with explicit `ORDER BY cik ASC` and idempotent re-run guarantee (§2.1).
**Package 0.9.1:** archive-CIK resolution (§2.1, R2-02); 365-date window (§5.1, R2-04); Rule 12b-25 handling (§5.3, R2-05); corpus freeze independent of indexing, retrieval readiness at M6 (§6, R2-03); three-level dedupe (§6.2, §10, R2-06); 8-K exhibit rule (§7.2, R2-07); 500–2,000 range (§6, R2-08).

---

## 1. End-to-end lifecycle

```mermaid
flowchart LR
  A["Discovery run<br/>bulk submissions ZIP"] --> B["Issuer catalogue<br/>identity, observations, decisions"]
  B --> C["Availability run<br/>365-date window, tiers"]
  C --> D["Corpus planning<br/>dry run on metadata"]
  D --> E["Filing registry<br/>metadata for tracked forms"]
  E --> R["Archive-CIK resolution<br/>header evidence"]
  R --> F["Fetch originals<br/>headers, primary docs, exhibits"]
  F --> G["Object storage<br/>content-addressed, gzip"]
  F --> H["Normalize + sectionize"]
  H --> I["Chunk C1, C2, C3"]
  I --> J["Validate"]
  B --> L["Company Facts<br/>projection to financial_fact"]
  J --> M["M5 corpus freeze<br/>verified unique-document count"]
  L --> M
  M --> N["Evaluation bindings, golds"]
  M --> K["M6 embed + index<br/>experiments on sub-corpus, then serving index on the frozen corpus"]
  K --> Q["M6 retrieval readiness<br/>every verified document indexed"]
  N --> P["Evidence packs<br/>after the retrieval freeze"]
  Q --> P
```

---

## 2. SEC sources used

| Purpose | URL pattern **[C]** | Artifact type stored | Cache policy | Used by |
|---|---|---|---|---|
| Census | `https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip` | `bulk_candidate_extract` per candidate (ZIP itself ephemeral) | once per discovery run | catalogue |
| Issuer refresh and filing history | `https://data.sec.gov/submissions/CIK{cik10}.json` | `submissions_json` | TTL 12 h + conditional GET | catalogue, availability, registry |
| Older filing pages | `https://data.sec.gov/submissions/{file name from filings.files[]}` | `submissions_page_json` | immutable once older than 1 year; else TTL 12 h | catalogue (`refresh_issuer(history_since)`), which upserts the filing registry for the corpus window |
| Financial facts | `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json` | `companyfacts_json` | TTL 24 h + conditional GET | availability, xbrl |
| Targeted concept (debug/refresh) | `https://data.sec.gov/api/xbrl/companyconcept/CIK{cik10}/{taxonomy}/{tag}.json` | not stored (diagnostics) | none | operator tools only |
| Document list + header facts (also the archive-path probe, §2.1) | `https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_nodash}/{accession}-index-headers.html` | `filing_header` | immutable (re-fetch only in integrity checks) | ingestion |
| Documents | `https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_nodash}/{document_name}` | `primary_document`, `exhibit` | immutable | ingestion, availability download test |
| Human filing index (cited) | `https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_nodash}/{accession}-index.html` (listed inside the accession directory, E-29) | not fetched — URL stored for citations | — | citations |
| Optional sizes | `…/{accession_nodash}/index.json` | `filing_index_json` | immutable | ingestion (only if needed) |
| Optional ticker cross-check | `https://www.sec.gov/files/company_tickers_exchange.json` | not stored | weekly | catalogue diagnostics |

Not used: EDGAR full-text search, HTML company-browse pages, frames API (MVP), Financial Statement data sets (MVP), any non-SEC source (D-12).

`{cik_int}` in every Archives row is `filing.archive_cik` after §2.1 has verified it — never the accession prefix by assumption and never "the first catalogued CIK".

### 2.1 Archive path (CIK) resolution contract

**Evidence [C]:** the accession prefix is the CIK of the submitting entity, which may be a filing agent (E-09). For the SEC documentation example `0001193125-15-118890` the header lists one FILER (CIK 0001122304); the header page resolves under `/data/1122304/` and returns a client error under the prefix CIK `/data/1193125/` (E-29, E-30). For the co-registrant 10-Q `0001751788-26-000147` the header lists two FILER sections (CIKs 0001751788 and 0000029915) and the same header page resolves under both CIK directories (E-31).

**Contract** — `IngestionPipeline.resolve_archive_cik(filing_id) -> ArchiveCikResolution` (F §2.3); persisted by `FilingRegistry.record_archive_resolution` (F §2.4):

| Step | Rule |
|---|---|
| Inputs | `filing.accession_number`; `filing.submitter_cik` (generated from the prefix); the **set** `L` of catalogued CIKs linked in `filing_issuer` (issuers whose submissions list the accession) — treated as a set: database row order, duplicates and zero-padding have no effect (C-07, package 0.9.3); `submitter_known_non_filer` (true when an earlier verified header of the same accession showed the submitter is not a FILER) |
| Candidate validation | each value is normalized to the 10-digit form (`^[0-9]{1,10}$`, integer > 0, zero-padded); invalid values are excluded with reason `invalid_cik`, repeated values with reason `duplicate`, a known non-filer submitter with reason `known_non_filer_submitter`; exclusions are recorded, never probed |
| Candidate order (deterministic, rule `archive_candidates@2.0.0`) | computed in the application by `FilingRegistry.archive_candidates` as a pure function of the inputs: (1) `submitter_cik` if it is in `L` (`submitter_linked`); (2) the other CIKs of `L` in ascending **integer** order (`catalogued_link`) — never a collation-dependent string sort and never database return order (an `ORDER BY` in the query is allowed but not relied on); (3) `submitter_cik` last if not in `L` (`submitter_unlinked_probe`; it may be an uncatalogued co-registrant; a filing agent is never accepted, see Accept). Zero candidates (no valid submitter and empty `L`) → `SEC_ARCHIVE_PATH_UNRESOLVED` without any probe |
| Selection | `archive_cik` = the **first candidate in that order whose probe is accepted, after every earlier candidate was definitively rejected**; once `archive_cik_status = verified`, repeated ingestion runs return the stored result without re-probing and **never change the selected CIK** (idempotent; re-resolution only by `integrity_check` or a 404 on the verified path, see Re-resolution row below) |
| Probe | `GET …/data/{cik_int}/{accession_nodash}/{accession}-index-headers.html` through `SecClient` (rate limiter, User-Agent, breaker as §3) |
| Accept | HTTP 200 **and** the header's `ACCESSION NUMBER` equals the accession **and** the candidate CIK appears as `CENTRAL INDEX KEY` of a `FILER` section |
| Reject and continue (definitive) | 404/410 → `SEC_HTTP_404` (no retry); 200 with another accession or without the candidate among the filers → `SEC_ARCHIVE_HEADER_MISMATCH` |
| Transient failure (abort) | 429, 5xx, timeout, connection error, open breaker or any other status → the attempt stops **without probing later candidates** and is retried as a whole later (`SEC_HTTP_429` / `SEC_HTTP_5XX` / `SEC_TIMEOUT` / `SEC_CONNECTION` / `SEC_CIRCUIT_OPEN`, retryable). Skipping to the next candidate would let a network fluke select a different CIK (C-07) |
| On acceptance | `archive_cik` = candidate, `archive_cik_status = verified`, `archive_cik_verified_at`, `archive_header_artifact_id` = the stored header; one `filing_header_filer` row per FILER section (ordinal, CIK, conformed name, SIC, state, fiscal year end, form type, file number); `submitter_is_filer` = (`submitter_cik` ∈ header filers); every catalogued header filer gets/updates its `filing_issuer` row (`evidence = submissions_and_header`, or `header` if its submissions did not list the accession); a submissions-linked CIK missing from the header filers raises the warning event `SEC_FILER_SET_MISMATCH` (link kept, reviewer notified); all SEC URLs of the filing are built from `archive_cik` |
| All candidates failed | `SEC_ARCHIVE_PATH_UNRESOLVED`: retryable while the filing date is within 2 business days (next-day dissemination, E-12), otherwise `archive_cik_status = failed`, `fetch_status = failed`, listed on the admin page; no document is fetched and no SEC link is emitted |
| Provenance | `filing.archive_candidates` = {`rule_version`, ordered `candidates` [{ordinal, cik, source}], `excluded` [{value, reason, role}], `selected` {cik, ordinal, source, basis = `first_accepted_in_canonical_order`}}; `filing.archive_resolution_attempts` = [{ordinal, cik, http_status, outcome (`ArchiveProbeOutcome`), at}] — enough to re-derive the selection without SEC access |
| Re-resolution | only by `integrity_check` or when a later fetch under `archive_cik` returns 404: the stored `archive_cik` is re-probed first and kept if accepted; only a definitive rejection re-runs the full contract once (still failing → `failed`) |

**Determinism guarantee (C-07).** For the same accession, the same set `L`, the same submitter flag and the same definitive probe outcomes, the selected `archive_cik` and the stored provenance are identical — whatever order the database returns the `filing_issuer` rows in, whatever padding or duplicates they contain, and whatever transient failures happened on the way. Tested by SEC-U-08 (e)–(k) with two and three valid candidates in every permutation (N §3); executable reference model `reference/cii_ref/archive_cik.py`.

Cost: one request per filing in the normal case (the probe *is* the header fetch the ingestion needs anyway); one extra 404 only when no catalogued filer path works. Other filer directories of a multi-filer submission also serve the documents (E-31), but CII emits only `archive_cik` URLs so every citation has one canonical, verified link.

**Who calls it:** the fetch stage (§7.1) before any document download; the `companyfacts_refresh` handler for basis filings of projected facts in the latest two fiscal years and four quarters whose archive CIK is still unresolved (so fact and calculation citations can carry verified links, H §8); the availability download test (§5.4) and the NT assessment (§5.3.1) through the fetch stage.

---

## 3. SEC request process

### 3.1 Request pipeline (inside `cii.sec.SecClient`, worker process only)

1. **Egress guard**: process holds the advisory lock `hashtext('cii.sec_egress')`; otherwise raise `SEC_EGRESS_LOCK_HELD` (ADR-0014).
2. **Circuit breaker**: if open (until `worker_heartbeat.sec_breaker_open_until`), raise `SEC_CIRCUIT_OPEN` (job re-queued for after the open window).
3. **URL**: built by `SecUrls` from validated components; host must be `www.sec.gov` or `data.sec.gov`.
4. **Cache check** (API JSON only): if a snapshot younger than TTL exists → return it (`from_cache = True`, no request).
5. **Token bucket**: acquire 1 token (rate 5/s, burst 5; config hard ceiling 9).
6. **Send** with headers `User-Agent: "{CII_SEC_UA_ORG} {CII_SEC_UA_EMAIL}"`, `Accept-Encoding: gzip, deflate`, conditional headers when a previous ETag/Last-Modified exists. Timeouts: connect 10 s, read 60 s. Stream body to the staging directory, computing SHA-256 of the **decoded** bytes incrementally; abort beyond `max_bytes`.
7. **Classify response** (§3.2), log to `sec_request_log`, retry or return.
8. **Validate**: content type family (JSON for data.sec.gov APIs, HTML/XML/text for archives), JSON parse into tolerant Pydantic models, required-field check (schema snapshot).

### 3.2 Response handling matrix

| Response | Outcome | Retry | Side effects |
|---|---|---|---|
| 200 | `ok` | — | return body/staging file |
| 304 (conditional) | `not_modified` | — | reuse the previous snapshot artifact; update `retrieved_at` in the cache index only |
| 404 | `http_error` | no | `SEC_HTTP_404`; filing documents → `fetch_status = failed`; API → `not_found` (e.g. Company Facts absent) |
| 403 | `http_error` | no | `SEC_HTTP_403`; **opens the circuit breaker** (possible undeclared-tool block); operator alert |
| 429 | `http_error` | yes | honour `Retry-After`; two 429 within 60 s → breaker open 10 min |
| 5xx | `http_error` | yes | back-off |
| timeout / connection error | `timeout` / `connection_error` | yes | back-off |
| body > `max_bytes` | `too_large` | no | `SEC_TOO_LARGE` |
| wrong content type / schema | — | no | `SEC_BAD_CONTENT_TYPE` / `SEC_SCHEMA_MISMATCH`; snapshot quarantined |

Back-off: `delay = min(60, 1 · 2^(attempt−1)) · U(0, 1)` (full jitter), max 5 attempts per request; total job-level attempts are separate (job queue).

### 3.3 Throughput budgeting

| Operation | Requests | At 5 req/s |
|---|---|---|
| Discovery run | 1 (ZIP) | seconds plus download time |
| Availability for N issuers | 2 N (submissions + Company Facts) + up to 2 per issuer when a new 10-K/10-Q needs a download test → 2 N … 4 N | e.g. N = 300 → 600–1,200 requests → 2–4 min |
| Ingest one filing | 1 header + 1 primary + k exhibits | ≈ 2–6 requests |
| Corpus of D documents in F filings | ≈ F + D | e.g. 600 requests ≈ 2 min of pure request time |

N, D and F are measured at runtime; the table is a planning formula, not a forecast.

### 3.4 Identification

`CII_SEC_UA_ORG` (organisation/project name) and `CII_SEC_UA_EMAIL` (a monitored mailbox) are mandatory configuration for the worker (D-32). The values are not secrets but are kept out of code and logged only as configured-or-not.

### 3.5 Caching rules

* API JSON snapshots: stored as original artifacts (content-addressed), so a cache hit is also an audit record of exactly what was used.
* Archive documents: never re-downloaded once `verified`, except by `integrity_check` jobs (§9.2).
* Bulk ZIP: never cached beyond its discovery run.

### 3.6 Safe handling of SEC payloads

| Payload | Controls |
|---|---|
| Bulk ZIP | entry-name allowlist `^CIK[0-9]{10}(-submissions-[0-9]{3})?\.json$` (observed naming, **[A-24]**); reject absolute paths and `..`; per-entry uncompressed cap 50 MB; total uncompressed cap 20 GB; compression-ratio cap 200:1; entries streamed, never extracted to arbitrary paths |
| JSON | size caps; `json.loads` with no object hooks; Pydantic validation; unexpected types → `SEC_SCHEMA_MISMATCH` |
| HTML | parsed with `lxml` HTML parser (no network, no entity expansion); scripts/styles dropped; never rendered as HTML in the UI |
| XML (deferred XBRL instances) | `lxml.etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)` |
| SGML header pages | parsed as text with bounded regular expressions; document names validated against `DocumentName` |

---

## 4. Issuer discovery and catalogue

### 4.1 Candidate predicate (ADR-0006)

```
is_candidate(entry) :=
      (2800 <= int(entry.sic) <= 2899 and entry.sic not in {2833, 2834, 2835, 2836})
   or entry.cik in known_issuer_ciks
   or entry.cik in nominations
   or entry.sic in supplemental_sics            # empty by default (D-06)
```

Evaluation order per ZIP entry: (1) CIK from the entry name; (2) if the CIK is known or nominated → full JSON parse; (3) otherwise a bounded scan extracts the `"sic"` value from the raw bytes; if the value is in the discovery range (minus exclusions) or in `supplemental_sics` → full parse; if no `"sic"` key is found → full parse; else skip. The scan is an optimisation only — every candidate is decided on the parsed JSON.

Excluded-by-SIC entries that are not already known are counted per SIC code in `discovery_run.counts.excluded_by_sic` (audit) and not stored.

### 4.2 Identity resolution

* Identity key: `cik10`. Two CIKs are never merged; at most a `duplicate_of` or `co_registrant_with` relationship is proposed (§4.9).
* `current_name` = submissions `name`. `normalized_name` = upper case, `&` → `AND`, punctuation removed, whitespace collapsed, trailing EDGAR state suffixes like `/DE/` removed, corporate suffixes (`INC`, `CORP`, `CO`, `LTD`, `PLC`, `NV`, `SA`, `AG`, `LLC`, `LP`) normalised.
* Former names from `formerNames[]` with SEC `from`/`to` dates **[C]** become `issuer_alias(former_name)` rows.

### 4.3 Observation intervals (SIC, tickers, names)

For each source and each observed value:

```
latest = current open observation for (issuer, source[, value key])
if value equals latest.value:      latest.last_observed_at = now; latest.last_run_id = run
else:
    if latest exists:              latest.is_current = false        # interval closed at its last_observed_at
    insert new observation(value, first_observed_at = now, last_observed_at = now, is_current = true)
```

Tickers are multi-valued: the comparison is per `(ticker, exchange)` pair; pairs missing from the latest observation are closed. `tickers[i]` is paired with `exchanges[i]` (**[A-07]**, verified at M1 on samples; if arrays differ in length, exchange is stored as NULL and a warning is logged). UI text always says "observed on/through", never "effective".

For ingested filings, the SIC from **the issuer's own `FILER` section** of the verified header (`filing_header_filer` row with the issuer's CIK; §2.1) becomes a `filing_header` observation dated by the filing date (one row per issuer and accession). In a multi-filer header each co-registrant gets the SIC of its own section.

### 4.4 SEC reporting status

```
periodic = filings in families {10-K, 10-Q, 20-F, 40-F} (originals)
if a DEREG form (15-12B, 15-12G, 15-15D) is filed after the latest periodic report → deregistered
elif no periodic report in available history                                     → never_periodic
elif latest periodic filing_date >= today_ET − 547 days                           → active    # 548 calendar dates incl. today
else                                                                              → inactive
```

The 548-date (≈ 18-month) threshold is configurable (`availability_rules.sec_reporting_status.active_if_periodic_within_dates`) and follows the trailing-period convention of conventions §4 (N dates ending today = `[today − (N − 1), today]`).

### 4.5 Exchange listing status

`listed` if the latest submissions snapshot has non-empty `tickers` **and** non-empty `exchanges`; `not_listed` if both are empty; `unknown` otherwise. A `DELIST` form (25, 25-NSE) after the latest periodic report adds review reason `IDENTITY_REVIEW` but does not change the observation-based status.

### 4.6 Domicile and incorporation (D-08)

Field names below are those observed in live submissions responses (`stateOfIncorporation`, `addresses.business.{stateOrCountry, isForeignLocation, country, countryCode}`, `entityType` value `operating`) **[C]** (E-16).

```
incorporation_code        = submissions.stateOfIncorporation (as reported; may be empty)
ref                       = ref_edgar_location_code[incorporation_code]
incorporation_jurisdiction= ref.name
incorporation_country     = ref.iso_country
us_domiciled              = ref.is_us_state_or_dc            (NULL if code empty or unknown)
business_address_country  = 'US' if addresses.business.isForeignLocation in (0, null) and stateOrCountry is a US state code
                            else ISO mapping of addresses.business.countryCode / stateOrCountry
```

A foreign-incorporated issuer with a US listing is shown as "Incorporated in <jurisdiction> · US-listed"; the default UI filter `us_domiciled = true` can be widened by the user (spec §3.3).

### 4.7 Eligibility

Rules, auto-approval and stickiness: ADR-0007 and `specs/eligibility_rules.v1.1.proposed.yaml`. The Item 1 excerpt used as review evidence is taken from the latest ingested 10-K normalized text (first 4,000 characters of section `10K.ITEM_1`); if no 10-K is ingested yet, the review export lists the latest 10-K URL instead and the reviewer opens it.

### 4.8 Manual review and override process

1. `cii catalogue review export --out data/manifests/catalogue/reviews/review_<date>.csv` — columns: `cik, name, current_sic, sic_description, entity_type, current_classification, suggested_category, reason_codes, latest_10k_url, item1_excerpt_artifact_id, spot_check (bool)`, plus empty `decision_classification, decision_business_category, rationale, evidence_note`.
2. Reviewer fills the decision columns. Allowed classifications: `core | adjacent | excluded | review_required`; rationale ≥ 20 characters; evidence note required.
3. `cii catalogue review import --file … --reviewer <id>` validates every row, then in **one transaction** inserts `issuer_eligibility_decision(decision_basis = manual, decided_by = 'reviewer:<id>')`, supersedes the previous decision and updates the denormalized columns. Any invalid row aborts the whole import.
4. The CSV (with decisions) is committed to git for audit. Re-importing the same file is idempotent (same decisions detected and skipped).

### 4.9 Duplicates, co-registrants, mergers and spin-offs

| Situation | Signal | Handling |
|---|---|---|
| Co-registrant filing (parent + subsidiary file one submission) | the same accession appears under two catalogued CIKs; the verified header lists several `FILER` sections (E-31) | one `filing` row, one archive CIK (§2.1), one set of artifacts; `filing_issuer` links every catalogued filer (`evidence`), `filing_header_filer` keeps every filer including uncatalogued ones; chunk payloads carry all linked `issuer_ids` so retrieval scoped to either issuer finds the filing (H §4.2); citations use the single `archive_cik` URL and name the joint filers; `issuer_relationship(co_registrant_with, detected, proposed)`; reviewer may set `subsidiary_of`. Subsidiary registrants without tickers default to hidden in the catalogue (`exchange_listing_status = not_listed`) but remain queryable. |
| Name change | `formerNames` | alias rows; CIK unchanged — no action needed. |
| Merger / acquisition | target stops filing; acquirer 8-K item 2.01; DEREG forms | reviewer records `merged_into` with evidence; target becomes `deregistered`/`inactive`; history retained. |
| Spin-off | new CIK appears with chemical SIC; parent 8-K item 2.01 | new issuer discovered normally; reviewer may record `spun_off_from`; no data copied between CIKs. |
| Exact duplicate entity | rare SEC duplicate CIKs for one company | `duplicate_of` relationship; the duplicate is excluded from default views; never merged. |

### 4.10 Delisted and inactive issuers

Never deleted. `inactive`/`deregistered` issuers keep their filings, facts and decisions; they are hidden from the default selectable list (spec §5.1 Tier C rule) but remain visible through a "include inactive" filter and remain citable in historical answers.

### 4.11 Discovery run history and cadence

* Every run writes `discovery_run` with config, source metadata, counts and the candidate-manifest artifact; issuers keep `first_discovery_run_id` / `last_seen_run_id`.
* Cadence: weekly (Sunday 06:00 ET) + on demand; single-issuer refresh nightly as part of availability; nominations trigger an immediate `submissions_refresh`.

---

## 5. Availability (ADR-0015)

### 5.1 Window

`window_end_date = (check_time in America/New_York).date()`; `window_start_date = window_end_date − 364 days`; filings with `window_start_date ≤ filingDate ≤ window_end_date` are in the window (both inclusive), i.e. exactly **365 calendar dates**, also when the window contains 29 February. Example: check on 2026-11-23 ET → window 2025-11-24 … 2026-11-23; a filing dated 2025-11-23 is outside. Enforced by `ck_window_365_dates` (E §3.5) and AV-U-01.

### 5.2 Counts displayed

| Field | Definition |
|---|---|
| `tenk_count` / `tenk_amendment_count` | forms `10-K`, `10-KT`, `10-K405` / their `/A` variants in window |
| `tenq_count` / `tenq_amendment_count` | `10-Q`, `10-QT` / `/A` variants |
| `eightk_selected_count` | `8-K`, `8-K/A` whose `items` intersect the selected item set (D-10; default `1.01, 1.05, 2.01, 2.02, 2.05, 2.06, 4.02, 8.01`) |
| `latest_tracked_*` | latest filing among the above |
| `latest_periodic_*` | latest 10-K/10-Q family original |

### 5.3 Expected-report algorithm

```python
def expected_coverage(periodic_originals, nt_notices, fye_mmdd, category, check_date, rules, cal) -> ExpectedCoverage:
    # cal = EDGAR business calendar (specs/edgar_business_calendar.v1.0.yaml); rules = availability_rules.v1.1
    # (rules.deadlines = deadlines_days; nt_extension_days and operational_grace_calendar_days live under due_date_rules)
    if not periodic_originals:
        return UNSUPPORTED_FORM_FAMILY if has_20f_or_40f else NOT_PERIODIC_FILER
    last = max(periodic_originals, key=lambda f: f.report_date)
    dclass = deadline_class(category)                       # large_accelerated | accelerated | other | unknown
    fye = fye_mmdd or month_day(latest_10k_report_date)     # 52/53-week tolerant
    tol = rules.period_matching_tolerance_days              # 10
    if last.form_family == "10-K":                          # includes 10-KT
        nxt_form, nxt_end = "10-Q", add_months(last.report_date, 3)
    else:
        q = fiscal_quarter_of(last.report_date, fye, tol_days=tol)   # 1..3
        nxt_form = "10-K" if q == 3 else "10-Q"
        nxt_end  = next_fiscal_year_end(last.report_date, fye) if q == 3 else add_months(last.report_date, 3)

    statutory_due = nxt_end + days(rules.deadlines[nxt_form][dclass])   # 10-K: 60/75/90; 10-Q: 40/40/45 [C]
    adjusted_due  = cal.on_or_next_business_day(statutory_due)           # Rule 0-3 [C]
    notice_deadline = cal.next_business_day(adjusted_due)                # Rule 12b-25(b)(1) [C]
    extended_due  = cal.on_or_next_business_day(adjusted_due + days(rules.nt_extension_days[nxt_form]))  # C&DI 135.03/135.04
    matching = [f for f in periodic_originals if f.form_family == nxt_form and abs(f.report_date - nxt_end) <= tol]
    report_filed_date = min((f.filing_date for f in matching), default=None)   # the original report, never an amendment
    dd = DueDates(statutory_due, adjusted_due, notice_deadline, extended_due)
    nt = assess_late_notice(nt_notices, nxt_form, nxt_end, dd, check_date, report_filed_date, rules)   # §5.3.1 (C-05)
    regulatory_due  = nt.regulatory_due_date if nt else adjusted_due     # extended only for extension_pending / _satisfied
    anchor = nt.operational_anchor_date if nt else adjusted_due         # extended_due also for extension_not_satisfied
    operational_due = anchor + days(rules.operational_grace_calendar_days)   # 10; CII tolerance (lag), not regulatory

    filed = report_filed_date is not None
    status = "overdue" if (check_date > operational_due and not filed) else "current"
    if status == "current" and len(periodic_originals) < 2:
        status = "insufficient_history"
    return ExpectedCoverage(status=status, deadline_class=dclass, next_expected_form=nxt_form,
                            next_expected_period_end=nxt_end, statutory_due_date=statutory_due,
                            adjusted_due_date=adjusted_due, late_notice=nt, regulatory_due_date=regulatory_due,
                            operational_due_date=operational_due, ...)
```

`deadline_class` maps the SEC `category` string case-insensitively: contains "large accelerated" → `large_accelerated`; else contains "accelerated filer" and not "non-accelerated" → `accelerated`; else contains "non-accelerated" or "smaller reporting" → `other`; empty/unknown → `unknown` (uses the `other` deadlines and adds a warning).

Reason codes: `ANNUAL_OVERDUE` / `QUARTERLY_OVERDUE` when `status = overdue` (the message shows `regulatory_due_date`); the late-notice reason is taken from `LateNoticeAssessment.availability_reason` (§5.3.1, spec `late_filing_notices.classification.availability_reason`): `NT_FILED_PENDING` for `extension_pending`; `NT_PARTIAL_REPRESENTATION` for `representations_partial`; `NT_EXTENSION_NOT_APPLIED` for `notice_late`, `representations_not_made`, `evidence_undetermined`, `evidence_contradictory`, `period_unknown` and `extension_not_satisfied` (the detail names the outcome); no reason code for `extension_satisfied` or `not_needed_filed_on_time`.

### 5.3.1 Late-filing notices (Rule 12b-25) — validated, never assumed

Facts used **[C]** (E-32): a periodic report is deemed timely if the Form 12b-25 is filed **no later than one business day after the report's due date**, the registrant **represents in Part II** that the reasons could not be eliminated without unreasonable effort or expense and that the report will be filed within **15 calendar days (annual) / 5 calendar days (quarterly)** after the prescribed due date, and the report is filed within that period (Rule 12b-25(b)). When the due date falls on a Saturday, Sunday or holiday, the report is due on the next business day (Rule 0-3), the notice is timely on the business day after that, and the 15/5-day clock runs from the adjusted due date (C&DI 135.03); an extension ending on a weekend or federal holiday rolls to the next business day (C&DI 135.04); there are no further extensions (C&DI 135.05); a registrant that does not expect to file within the extension must not check the Part II box (C&DI 135.02).

**Separation of evidence (C-05, package 0.9.3).** The assessment records six things separately and derives the outcome only at the end. No step infers one from another: the existence of a Form 12b-25 is never evidence that its representations were made, one representation is never evidence of the other, and a representation that the report *will be* filed within the extension is never evidence that it *was*. The result is an evidence classification for availability due dates, not a legal determination.

| # | Dimension | Field (`LateNoticeAssessment`, F §4.4) | Source |
|---|---|---|---|
| 1 | Notice existence | `notice_presence` (`NoticePresence`) | NT filings of the expected form family whose period matches within tolerance (`same_report`), or with unknown period inside the notice window (`period_unknown`) |
| 2 | Effort representation — Rule 12b-25(b)(2)(i) | `representation_detail[REP_EFFORT]` | Part II statement (a): parser v3 or reviewer |
| 3 | Filing-within representation — (b)(2)(ii) | `representation_detail[REP_FILING_WITHIN]`; joint `representation` (`NtRepresentationStatus`) | Part II statement (b): parser v3 or reviewer; combined with 2 by a fixed table |
| 4 | Evidence completeness | `evidence_completeness`, `evidence_gaps` | unknown period, unassessed or undetermined representation, single-box review (D-39), unknown-period notice in the window, conflicting notices |
| 5 | Report actually filed — (b)(2)(iii) | `report_outcome` (`ReportFilingOutcome`) | earliest original periodic report for the expected period against `adjusted_due`, `extended_due` and `check_date` |
| 6 | Final classification | `outcome` (`LateNoticeOutcome`), `extension_applied`, `regulatory_due_date`, `availability_reason` | fixed precedence below (spec `late_filing_notices.classification.precedence`) |

```python
def assess_late_notice(nt_notices, nxt_form, nxt_end, dd, check_date, report_filed_date, rules) -> LateNoticeAssessment | None:
    # dd = DueDates(statutory_due, adjusted_due, notice_deadline, extended_due); reference model reference/cii_ref/rule_12b25.py
    tol = days(rules.late_filing_notices.period_matching_tolerance_days)
    family  = [n for n in nt_notices if n.target_form_family == nxt_form]          # NT 10-K <-> 10-K/10-KT; NT 10-Q <-> 10-Q/10-QT
    same    = [n for n in family if n.period_of_report is not None and abs(n.period_of_report - nxt_end) <= tol]
    unknown = [n for n in family if n.period_of_report is None and nxt_end < n.filing_date <= dd.notice_deadline]
    report  = classify_report(report_filed_date, dd, check_date)                   # dimension 5, independent of any notice
    if not same and not unknown:
        return None                                                                # dimension 1: no relevant notice
    if not same:
        return outcome("period_unknown", gaps=["period_of_report_unknown"])
    if report == "filed_by_adjusted_due":
        return outcome("not_needed_filed_on_time")                                 # the notice changes nothing
    timely = sorted((n for n in same if nxt_end < n.filing_date <= dd.notice_deadline),
                    key=lambda n: (n.filing_date, n.accession))
    if not timely:
        return outcome("notice_late")                                              # an NT/A after the deadline cannot cure it
    classes = {representation_class(n.representation_status) for n in timely}    # dimensions 2-3: every timely notice, jointly
    gaps = evidence_gaps(timely, unknown)                                          # dimension 4
    if len(classes) > 1 or classes == {"contradictory"}:
        return outcome("evidence_contradictory", gaps=gaps + ["conflicting_representation_evidence"])
    cls = classes.pop()
    if cls == "undetermined" or gaps:  return outcome("evidence_undetermined", gaps=gaps)
    if cls == "not_made":              return outcome("representations_not_made")
    if cls == "partial":               return outcome("representations_partial")
    # cls == "established": the extension holds only if the report is actually filed within it — Rule 12b-25(b)(2)(iii)
    return outcome({"not_filed_extension_open":    "extension_pending",          # provisional; re-evaluated every run
                    "filed_within_extension":      "extension_satisfied",
                    "filed_after_extension":       "extension_not_satisfied",
                    "not_filed_extension_expired": "extension_not_satisfied"}[report])
# classify_report: filed <= adjusted_due -> filed_by_adjusted_due; filed <= extended_due -> filed_within_extension;
#   filed later -> filed_after_extension; not filed: check_date <= extended_due -> not_filed_extension_open, else _expired.
# representation_class: established = {both_marked, manual_both_made} (+ group_marked only if D-39 approves auto-acceptance);
#   not_made = {neither, manual_not_both_made}; partial = {partial}; undetermined = {undetermined, not_assessed, group_marked};
#   contradictory = {contradictory}.
# outcome(): extension_applied = outcome in {extension_pending, extension_satisfied}; regulatory_due_date = dd.extended_due if
#   extension_applied else dd.adjusted_due; availability_reason from the spec table; extended_due_date always reported.
```

* **Inputs per NT filing** (`late_filing_notice`, E §3.5): target form family from the form name; `period_of_report` from the header `CONFORMED PERIOD OF REPORT`, else the submissions `reportDate`, else the "For Period Ended" line of the document (**[A-25]**); `representation_status` and `representation_detail` from the Part II parser v3 or a reviewer.
* **Part II parser v3** (`nt_part2@3.0.0`; spec `late_filing_notices.representation_parser`; reference model `reference/cii_ref/nt_part2_parser.py`; **[A-27]**, **[A-28]**). It extracts and classifies evidence for review; it never determines compliance (C-06):
  1. *Scope*: the text between the single `PART II — RULES 12b-25(b) AND (c)` heading and the first following `PART III — NARRATIVE` heading; a missing or repeated heading gives `undetermined`, so the cover-page "Check one" boxes and the Part IV Yes/No boxes are never read.
  2. *Statements*: located by their labels `(a)`, `(b)`, `(c)` — references such as "Rule 12b-25(b)" are not labels — and validated by required keywords inside each statement's span. Statement (a) is REP_EFFORT, statement (b) is REP_FILING_WITHIN; statement (c) (the Rule 12b-25(c) accountant's statement) only bounds the spans and is never a (b)(2) representation. The preamble's "without unreasonable effort or expense" is therefore never mistaken for statement (a).
  3. *Bounded association* — there is no nearest-marker search: a marker belongs to a statement only if it ends at most 8 characters before the statement's label or starts at most 8 characters after it; a marker that qualifies for two statements, or for none, belongs to no statement.
  4. *Layout*: `per_statement` (statements (a) and (b) each have exactly one marker and every marker in scope belongs to a statement) or `single_box` (exactly one marker in scope, belonging to statement (a) — the official form's single box); anything else is `unrecognized`.
  5. *Status*: each statement gets a `RepresentationEvidenceStatus`; the joint `NtRepresentationStatus` follows the fixed table of the spec — `both_marked` only when (a) and (b) each carry their own checked marker; `partial` when exactly one is checked and the other unchecked; `neither` when both are unchecked or the single box is unchecked; `contradictory` when a checked and an unchecked marker belong to the same statement; `group_marked` when the single box is checked — never `both_marked`, because one marker does not establish both representations; it needs review unless the owner approves automatic acceptance (D-39); `undetermined` in every other case (missing, malformed, ambiguous or unassociated markers, statement text not found, unbounded scope).
  6. *Correction of 0.9.2*: G §5.3.1 (0.9.2) cited E-32 for "individual representations may have different checkbox states". E-32 records the opposite — the official Part II carries one check box for the bracketed statements. Per-statement boxes are a rendering variant (**[A-28]**, measured on recorded fixtures at M4).
* **Review** (`cii availability nt-review export | import`): every `evidence_undetermined`, `evidence_contradictory` and `period_unknown` outcome is listed; a reviewer records `manual_both_made` or `manual_not_both_made` with a rationale of at least 20 characters (`ck_nt_manual_review`); the parser result stays in `representation_detail` for audit; the next availability run uses the review.
* **Documents fetched**: header + primary document of an NT only when it targets the expected report of a research-eligible issuer (≤ 2 requests per notice); NT documents are never corpus documents.
* **Calendar coverage**: dates outside the calendar's verified closure range are computed with rule-based holidays only and `ExpectedCoverage.calendar_coverage = rules_only` (shown in the issuer's availability details).

### 5.3.2 Boundary vectors (golden tests AV-U-06; computed with the calendar spec)

Executed against the reference model by `tests/test_rule_12b25.py` (package 0.9.3). TV-NT-01 … 15 restate the 0.9.2 vectors: the date arithmetic is unchanged; Part II states use the 0.9.3 `NtRepresentationStatus` values and every vector states the check date and whether the report was filed (both are now inputs, C-05). "—" in *Report filed* means not filed by the check date.

| # | Case | Period end | Adjusted due | Notice deadline | Extended due | NT filed / Part II | Check date / report filed | Outcome → regulatory due |
|---|---|---|---|---|---|---|---|---|
| TV-NT-01 | C&DI 135.03 pattern, large accelerated 10-K (statutory Sun 2024-03-31) | 2024-01-31 | Mon 2024-04-01 | Tue 2024-04-02 | Tue 2024-04-16 | 2024-04-02 / `both_marked` | 2024-04-10 / — | `extension_pending` → 2024-04-16 |
| TV-NT-02 | notice one business day late | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-03 / `both_marked` | 2024-04-10 / — | `notice_late` → 2024-04-01 |
| TV-NT-03 | timely notice, nothing marked (C&DI 135.02) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `neither` | 2024-04-10 / — | `representations_not_made` → 2024-04-01 |
| TV-NT-04 | timely notice, parser undetermined | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `undetermined` | 2024-04-10 / — | `evidence_undetermined` → 2024-04-01; after review `manual_both_made` → `extension_pending` → 2024-04-16 |
| TV-NT-05 | 10-Q (40 d), extension ends on Saturday (C&DI 135.04) | 2026-03-31 | Mon 2026-05-11 | Tue 2026-05-12 | Mon 2026-05-18 | 2026-05-12 / `both_marked` | 2026-05-13 / — | `extension_pending` → 2026-05-18 |
| TV-NT-06 | 10-Q (45 d), extension ends on a federal holiday | 2025-11-30 | Wed 2026-01-14 | Thu 2026-01-15 | Tue 2026-01-20 | 2026-01-15 / `both_marked` | 2026-01-16 / — | `extension_pending` → 2026-01-20 |
| TV-NT-07 | notice window across EDGAR closures Dec 24–26, 2025 | 2025-11-08 | Tue 2025-12-23 | Mon 2025-12-29 | Mon 2025-12-29 | 2025-12-29 / `both_marked` | 2025-12-29 / — | `extension_pending` → 2025-12-29 |
| TV-NT-08 | due date on an EDGAR closure (statutory Thu 2025-01-09) | 2024-11-30 | Fri 2025-01-10 | Mon 2025-01-13 | Wed 2025-01-15 | 2025-01-13 / `both_marked` | 2025-01-14 / — | `extension_pending` → 2025-01-15 |
| TV-NT-09 | as TV-NT-08, notice on 2025-01-14 | 2024-11-30 | 2025-01-10 | 2025-01-13 | 2025-01-15 | 2025-01-14 / `both_marked` | 2025-01-14 / — | `notice_late` → 2025-01-10 |
| TV-NT-10 | notice for a different period | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | period 2023-10-31 | 2024-04-10 / — | no assessment (`late_notice = null`) → 2024-04-01 |
| TV-NT-11 | both representations marked per statement (C-06) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `both_marked` | 2024-04-10 / — | `extension_pending` → 2024-04-16 |
| TV-NT-12 | only REP_EFFORT marked (C-06) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `partial` | 2024-04-10 / — | `representations_partial` → 2024-04-01 |
| TV-NT-13 | only REP_FILING_WITHIN marked (C-06) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `partial` | 2024-04-10 / — | `representations_partial` → 2024-04-01 |
| TV-NT-14 | neither representation marked (C-06) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `neither` | 2024-04-10 / — | `representations_not_made` → 2024-04-01 |
| TV-NT-15 | ambiguous rendering (C-06) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `undetermined` | 2024-04-10 / — | `evidence_undetermined` → 2024-04-01 |
| TV-NT-16 | report filed within the extension (C-05) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `both_marked` | 2024-04-20 / 2024-04-15 | `extension_satisfied` → 2024-04-16 |
| TV-NT-17 | **misleading**: both marked, report filed after the extension (C-05) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `both_marked` | 2024-04-30 / 2024-04-17 | `extension_not_satisfied` → 2024-04-01 |
| TV-NT-18 | **misleading**: both marked, report never filed (C-05) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `both_marked` | 2024-04-17 / — | `extension_not_satisfied` → 2024-04-01 |
| TV-NT-19 | report filed by the adjusted due date despite a notice | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `both_marked` | 2024-04-10 / 2024-04-01 | `not_needed_filed_on_time` → 2024-04-01 |
| TV-NT-20 | **incomplete**: representation not assessed | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `not_assessed` | 2024-04-10 / — | `evidence_undetermined` → 2024-04-01 |
| TV-NT-21 | **incomplete**: period of report unknown | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02, period unknown / `both_marked` | 2024-04-10 / — | `period_unknown` → 2024-04-01 |
| TV-NT-22 | **contradictory**: NT `both_marked` and timely NT/A `neither` | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-01 and 2024-04-02 | 2024-04-10 / — | `evidence_contradictory` → 2024-04-01 |
| TV-NT-23 | **contradictory** Part II evidence (checked and unchecked marker on one statement) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `contradictory` | 2024-04-10 / — | `evidence_contradictory` → 2024-04-01 |
| TV-NT-24 | official single box checked (default, D-39) | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `group_marked` | 2024-04-10 / — | `evidence_undetermined` (`single_box_requires_review`) → 2024-04-01 |
| TV-NT-25 | as TV-NT-24 with D-39 auto-acceptance approved | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 / `group_marked` | 2024-04-10 / — | `extension_pending` → 2024-04-16 |
| TV-NT-26 | late NT, later NT/A reviewed `manual_both_made` | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-03 and 2024-04-05 | 2024-04-10 / — | `notice_late` → 2024-04-01 |
| TV-NT-27 | notice filed before the period end | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-01-30 / `both_marked` | 2024-04-10 / — | `notice_late` → 2024-04-01 |
| TV-NT-28 | **incomplete**: unknown-period notice next to a same-period notice | 2024-01-31 | 2024-04-01 | 2024-04-02 | 2024-04-16 | 2024-04-02 ×2 (one period unknown) | 2024-04-10 / — | `evidence_undetermined` → 2024-04-01 |

`operational_due = operational_anchor + 10 calendar days`, where the anchor is `extended_due` when the issuer relied on a timely notice with established representations (`extension_pending`, `extension_satisfied`, `extension_not_satisfied`) and `regulatory_due` otherwise; the anchor only absorbs dissemination and refresh lag and never changes the outcome. E.g. TV-NT-01 is `overdue` only from 2024-04-27 if no 10-K for the period has been filed; TV-NT-18 keeps regulatory due 2024-04-01 (`extension_not_satisfied`, reason `NT_EXTENSION_NOT_APPLIED`) and becomes `overdue` from 2024-04-27; TV-NT-03 (`representations_not_made`) is `overdue` from 2024-04-12. Property test AV-U-09 (N §3) checks, over every combination of status, notice date, check date and report date, that `extension_applied` implies a timely notice, established representations and a report filed (or still due) within the extension.

### 5.4 Download test

For the latest 10-K and the latest 10-Q **in the window**: if the primary document is not yet `verified` in storage, `IngestionPipeline.fetch_and_smoke_test` resolves the archive CIK (§2.1), fetches the header page and primary document, stores them (they become corpus candidates — no wasted requests), and runs the parse smoke test: decode → normalize → sectionize; pass if ≥ 3 distinct 10-K item sections (≥ 2 for 10-Q) are recognized with `medium` or `high` confidence.

### 5.5 Company Facts coverage and consistency

* **Latest fiscal year** = period ending at the latest 10-K `reportDate` (± 10 days).
* **Required groups** (Tier A): `revenue`, `net_income`, `total_assets`, `stockholders_equity`, `operating_cash_flow` — tag precedence in `specs/concept_groups.v1.0.yaml`; unit `USD`; flows with `duration_days ∈ [335, 395]`; stocks as instants at the fiscal year end.
* **Optional groups** (enable individual metrics): exactly the `optional_groups` list of `specs/availability_rules.v1.1.yaml` — `cost_of_revenue`, `gross_profit`, `operating_income`, `current_assets`, `current_liabilities`, `total_liabilities`, `capex`, `interest_expense`, `d_and_a`, `long_term_debt_total`, `long_term_debt_noncurrent`, `long_term_debt_current`, `short_term_borrowings`, `commercial_paper`, `income_tax`, `pretax_income` (16 groups; with the 5 required groups the coverage denominator is 21).
* `xbrl_coverage_ratio = present groups / (required + optional groups)`.
* **Period consistency**: `pass` if required flow facts for the latest FY exist with annual durations and end within ± 10 days of the 10-K `reportDate`; `warn` if Company Facts lags the latest 10-K (facts only for the prior FY — possible processing delay); `fail` if only non-annual durations exist for annual concepts.
* **Unit consistency**: `pass` if all required monetary groups are in `USD`; `fail` if any required group exists only in another currency (calculations disabled; no FX).

### 5.6 Tier rules

| Tier | Conditions (all) |
|---|---|
| **A — Ready** | `sec_reporting_status = active`; `expected_coverage = current`; `primary_download_status = ok`; `companyfacts_status = ok`; all required groups present; period and unit consistency `pass` |
| **B — Partial** | `sec_reporting_status = active`; at least one periodic primary document downloadable and smoke-tested; not A |
| **C — Unavailable** | otherwise (includes `UNSUPPORTED_FORM_FAMILY`, `NO_PERIODIC_IN_WINDOW`, all downloads failed) |
| **REVIEW_REQUIRED** (published) | classification `review_required`, or an open identity review (proposed `duplicate_of`/`merged_into`, DELIST signal) |

Each failing condition appends an `AvailabilityReason` code; the UI renders the codes with explanations (J §6).

### 5.7 Refresh triggers

| Trigger | Scope | Job |
|---|---|---|
| Nightly 05:00 ET | all research-eligible issuers | `availability_refresh` (batch) |
| After discovery | new or changed research-eligible issuers | `availability_refresh` |
| User "refresh" button | one issuer; 15-minute cool-down per issuer | `availability_refresh` (priority 10) |
| Admin | any scope | CLI |

### 5.8 Staleness

`is_stale = now − last_success_at > 48 h` (configurable). A stale issuer remains selectable but every answer carries `STALE_AVAILABILITY`.

---

## 6. Corpus planning and the 500-document target

**Target (D-11).** The baseline states the target three ways: "the 500 unique-document capstone target" (master prompt), "at least 500 unique, relevant source documents if required by the capstone rubric" (spec §13) and "500–2,000 source documents (if rubric requirement applies)" (requirements traceability). The design keeps all three: **at least 500** verified unique documents (`verified_documents_min`), **at most 2,000** unless the owner decides otherwise (`verified_documents_max`), planning target 600 (20 % margin). Whether the rubric makes the range mandatory is confirmed with the mentor under D-11; it remains a project target either way, and the actual count is always published.

### 6.1 Two windows, never mixed

| Window | Definition | Purpose |
|---|---|---|
| Availability window | rolling 365 calendar dates on `filingDate` (§5.1) | tiers, freshness, UI counts |
| Corpus window | fixed at corpus creation: `filing_date ∈ [corpus_start, corpus_end]` inclusive (default `corpus_end = freeze date`, `corpus_start = corpus_end − 1,824 days`, i.e. 1,825 dates = 5 × 365, D-11) | retrieval corpus, evaluation, 500-document accounting |

### 6.2 Planner (metadata-only dry run)

`cii corpus plan --rules config/corpus_selection.v1.0.yaml --dry-run` (implementation copy of `specs/corpus_selection.v1.0.yaml`) first runs `DiscoveryService.refresh_issuer(cik, history_since = corpus_start)` for each candidate issuer (submissions plus the `files[]` pages the window requires, upserted into the filing registry), then computes from the registry, **without downloading documents**. Deduplication happens at three levels; the first two are planned, the third is measured after download:

| Level | Key | When exact | How it enters the plan |
|---|---|---|---|
| 1 Accession | `accession_number` (the registry key; a co-registrant submission is one `filing` row linked to several issuers) | always (metadata) | each accession is planned once, attributed to the first of its corpus issuers in priority order |
| 2 Document | `(accession, document_name)` inside the accession | after the header page is fetched (`--refine-with-headers`, 1 request per accession; these headers are needed for ingestion anyway) | primary document + allowlisted exhibits from the header's `TYPE` list; before refinement 1 EX-99 per qualifying 8-K, flagged `estimate` |
| 3 Content | SHA-256 of the downloaded bytes | after fetch | not planned (unknowable); absorbed by the safety margin; the counter (§6.3) keeps the earliest occurrence |

```
A = distinct accessions of tracked-form filings (10-K, 10-Q families; selected 8-K) in the corpus window,
    over the issuers added so far, each accession counted once
planned_documents = Σ_{a ∈ A} ( 1 [primary]
                                + |EX-99.* in a's header|  if a is a selected 8-K with item 2.02 or 8.01   # estimate 1 before headers
                                + |EX-13 in a's header|    if a is a 10-K with Items 7/8 incorporated by reference )
add issuers in priority order until planned_documents ≥ 500 × (1 + 0.20)
while planned_documents > 2,000: drop the lowest-priority issuer's earliest fiscal year (ceiling rule)
```

A shared accession is therefore never subtracted from a document total: its documents are planned once because the accession is planned once, and identical bytes in *different* accessions are removed only by the SHA-256 rule after download.

Issuer priority (deterministic): (1) issuers required by evaluation bindings (must-include list), (2) `core` before `adjacent`, (3) `published_tier = A` before `B`, (4) `us_domiciled = true` first, (5) descending `dei:EntityPublicFloat` of the latest 10-K when present in Company Facts (size proxy from SEC data, **[A-16]**; absent → last), (6) CIK ascending.

Illustrative arithmetic (not a forecast): with only 10-K + 10-Q documents an issuer-year contributes about 4 documents, so ≈ 125 issuer-years reach 500 (e.g. 25 issuers × 5 years or 42 issuers × 3 years). Selected 8-K exhibits raise the per-issuer-year count. The real numbers come from the planner output and are published in the corpus report.

### 6.3 Verified unique-document counting rules (no index involved)

A document is **counted as a verified unique source document** in a corpus manifest if and only if all hold:

1. It is an `original` artifact of type `primary_document` or `exhibit`.
2. Its filing is in the corpus window and linked (`filing_issuer`) to a corpus issuer.
3. Its role is allowed: primary document of a 10-K/10-Q family filing; primary document of a selected 8-K **with normalized text ≥ 2,000 characters** (cover-only 8-Ks excluded); exhibit of SEC type `EX-99.*` attached to a selected 8-K with item 2.02 or 8.01; `EX-13` attached to a 10-K whose Items 7/8 are incorporated by reference.
4. Fetched with HTTP 200 from the verified archive path (§2.1), SHA-256 verified, latest revision (earlier revisions are "versions", never counted).
5. Parsed with ≥ 1 non-stub section and ≥ 1,000 characters of normalized text, and the validate stage succeeded (§7.3).
6. Its SHA-256 has not been counted already in this corpus — the earliest occurrence by (filing date, accession, document sequence) is kept (partial unique index `ux_corpus_counted_sha`).

No rule depends on Qdrant, embeddings or any index, so the corpus can be counted and frozen at M5 before indexing starts at M6. Never counted: chunks, pages, filing header pages, index JSON, XBRL instances, Company Facts or submissions snapshots, derived artifacts, duplicate exhibits (same SHA-256), cover-only amendments. Substantive amendments (10-K/A, 10-Q/A ≥ 1,000 characters) are counted and reported separately (D-11).

The corpus report publishes `verified_document_count`, the breakdown by form family, filing year, issuer, role, co-registrant documents and exclusion reason, and the list of excluded documents with reasons. If the count is below 500 or above 2,000 the report says so; nothing is padded or silently trimmed.

### 6.4 Freezing (M5)

`cii corpus freeze` (a) recounts with §6.3, (b) exports the manifest JSON (artifact IDs, SHA-256, SEC URLs, storage URIs, counting decisions) as a `corpus_manifest` derived artifact — stored content-addressed like every other blob and referenced by `corpus_manifest.manifest_artifact_id` — and writes a copy to `data/manifests/corpus/<name>-<version>.json` in git, (c) sets `status = frozen`. Preconditions: every corpus filing has `archive_cik_status = verified` and a terminal fetch/parse/validate status; **no index is required**. Frozen manifests are immutable; later corrections create a new version.

### 6.5 Retrieval readiness (M6 acceptance)

After the retrieval freeze (L §3.4), the serving index is built over the frozen manifest (`index_manifest.corpus_manifest_id`). A verified document is **retrieval-ready** when at least one active chunk of the serving chunker has `chunk_index_entry.status = upserted` in that index (`v_corpus_retrieval_readiness`, E §3.12). `IndexService.verify` records `corpus_documents_total` and `corpus_documents_ready` on the index manifest. **M6 exit:** `corpus_documents_ready = corpus_documents_total`, or every gap is listed with its reason (e.g. embedding failure after retries) and accepted by the owner. The 500-document claim in reports cites the verified count from §6.3 together with the M6 readiness figure; the two are never conflated.

---

## 7. Filing ingestion pipeline

### 7.1 Stages and contracts

| Stage | Input | Output | Idempotency key | Statuses |
|---|---|---|---|---|
| fetch | `filing_id` | archive CIK verified (§2.1; the accepted probe is the `filing_header` artifact); original document artifacts with verified primary storage, all downloaded from `archive_cik` | `fetch:{accession}` | `fetch_status` (+ `archive_cik_status`) |
| parse | original primary/exhibit artifacts | `normalized_document` + `section_manifest` derived artifacts; `document_section` rows | `parse:{artifact_id}:{parser_version}` | `parse_status` |
| chunk | normalized artifact + sections | `chunk_set` artifacts; `document_chunk` rows per chunker | `chunk:{normalized_artifact_id}:{chunker_id}` | part of `parse_status` |
| validate | sections + chunks | quality report in `ingestion_event`; pass/fail | `validate:{normalized_artifact_id}` | `validate_status` |
| index | chunks of the serving chunker | `chunk_index_entry` rows, Qdrant points | `index:{index_id}:{filing_id}` | `index_status` |

### 7.2 Document selection within a filing

| Filing form | Fetched documents |
|---|---|
| 10-K, 10-K/A, 10-KT | `filing_header`; primary document (SEC TYPE = form); `EX-13` **only if** the sectioner flags Items 7 or 8 as `incorporated_by_reference` |
| 10-Q, 10-Q/A | `filing_header`; primary document |
| 8-K, 8-K/A with selected items | `filing_header`; primary document; `EX-99.*` exhibits when items include 2.02 or 8.01 |
| NT 10-K, NT 10-Q (and /A) | `filing_header` and primary document **only** when the notice targets the expected report of a research-eligible issuer (§5.3.1); never corpus documents |
| DEREG, DELIST forms | metadata only (no download) |

The exhibit condition may only name items of the selected item list (`corpus_selection.documents.invariants`, CS-U-01). Item 7.01 (Regulation FD) is not selected by default; selecting it is a D-10 option, which then adds 7.01 to both the item list and the EX-99 condition. Graphics, XBRL instances, R files, `EX-101.*`, `EX-104` and other exhibits are not fetched in MVP. Optional allowlist extension (e.g. `EX-21` subsidiaries list) requires D-10.

### 7.3 Quality gates (validate stage)

| Gate | Rule | Failure effect |
|---|---|---|
| Decodable | text decoding succeeded | `PARSE_DECODE_FAILED` → parse failed |
| Non-empty | normalized text ≥ 1,000 chars | `PARSE_EMPTY_DOCUMENT` → not counted |
| Section coverage | 10-K: recognized items cover ≥ 60 % of characters; 10-Q: ≥ 50 % | `PARSE_SECTION_LOW_CONFIDENCE` → validate passes with warning; chunks carry `PARSE_LOW_CONFIDENCE` |
| Order | recognized item order monotonic within each part | demote confidence to `low` |
| Required sections | 10-K: Items 1, 1A, 7 present (or flagged incorporated by reference); 10-Q: Part I Items 1 and 2 | warning; EX-13 fetch triggered if incorporated by reference |
| Chunk sanity | every chunk ≤ embedding input limit (capability flag); no empty chunk; offsets within document | hard fail (re-chunk) |

### 7.4 Failure handling

* Retryable errors re-queue the job (max 3 attempts, back-off 1 min, 5 min, 30 min); terminal errors set the stage status to `failed` with `last_error_code`.
* A filing failing the same stage twice with the same code is **quarantined** (`filing.quarantined_at`, `filing.quarantine_reason`): its artifacts are kept, its documents are excluded from corpus counting (`exclusion_reason = quarantined`) and it is listed on the admin page; an operator clears the quarantine through the CLI after fixing the cause.
* Partial success is explicit: e.g. primary document stored but an exhibit 404 → `fetch_status = succeeded`, warning event, exhibit not counted.

---

## 8. Storage keys, codecs and put protocol

* **Key**: `blobs/sha256/{sha[0:2]}/{sha}` + `.gz` for gzip codec, where `sha` = SHA-256 of the original (decoded) bytes.
* **Bucket**: `cii-{env}-artifacts` (private; S3 credentials server-side only). Local adapter: volume `cii-artifacts` under `/var/lib/cii/artifacts`.
* **URI**: `s3://cii-prod-artifacts/blobs/sha256/ab/ab…ef.gz` or `local://cii-artifacts/blobs/…` — stored in `storage_location.storage_uri`; never shown as a citation link.
* **Codec**: gzip (mtime 0, level 6) for `text/*`, JSON, JSONL, XML, HTML; identity otherwise.
* **Put protocol** (atomic from the registry's point of view):
  1. download to staging with incremental SHA-256 → `sha`;
  2. `head(key)`; if absent → compress (if gzip) and `put`; if present → verify stored size matches the recorded size of any existing location, else raise `STORE_HASH_MISMATCH`;
  3. in one DB transaction insert `source_artifact` (or select existing by `(sec_source_url, sha256)`) and its primary `storage_location`;
  4. delete the staging file.
  A crash between 2 and 3 leaves an orphan blob that the next run adopts (same key); a crash before 2 leaves only a staging file (swept by GC).
* **Verification**: `ArtifactRegistry.verify` streams the blob, decompresses, recomputes SHA-256, compares, sets `checksum_verified_at`; mismatch → `quarantined` and an `integrity_check` job re-downloads.

---

## 9. Versioning, corrections, amendments and rebuilds

### 9.1 Versions

| Thing | Version carrier | Effect of a change |
|---|---|---|
| Parser / sectioner | `producer_version` on derived artifacts; `document_section.parser_version` | new derived artifacts and sections; old ones `superseded`; chunks rebuilt; index rebuilt or patched |
| Chunker | `chunker_config.version` + `config_hash` | new `chunker_id`; new chunks; new index |
| Embedding model | `index_manifest.embedding_model_id` + canary hash | new index required; serving index switched after verification |
| Eligibility / availability rules | `rules_version` on decisions and runs | re-evaluation produces new rows; history kept |
| Metric definitions | `formula_version` + `definition_hash` | new `calc_key`; old results remain reproducible |

### 9.2 SEC corrections (post-acceptance corrections) and deletions

* **Detection**: (a) `integrity_check` job (on demand in MVP; weekly scheduling deferred) re-fetches the header page of corpus filings under `archive_cik` and compares `date_as_of_change`, the FILER list and SHA-256; a changed FILER list updates `filing_header_filer` / `filing_issuer` and the chunk payload `issuer_ids`; (b) any re-download whose SHA-256 differs for the same URL.
* **Correction**: new artifact revision (`revision + 1`, `supersedes_artifact_id`), old revision `superseded`, filing re-processed, serving index updated (new points upserted, old points deleted), frozen manifests untouched.
* **Deletion at source**: accession missing from the latest submissions for two consecutive refreshes → `sec_presence = not_listed_in_latest_submissions`; confirmed by a 404 on the header page → `removed_confirmed`; documents excluded from serving retrieval (`doc_status = withdrawn` in payload), artifacts retained for audit.

### 9.3 Amendments

* `10-K/A`, `10-Q/A`, `8-K/A` are separate filings with their own artifacts and chunks (`is_amendment = true`).
* `amends_filing_id` is set heuristically when exactly one original of the same form family and `report_date` exists for the issuer (`amends_link_basis = heuristic_same_period`); otherwise left NULL for manual linking.
* Retrieval includes amendments by default; answers citing an amendment carry `AMENDMENT_EVIDENCE`; financial facts from amendments participate in selection policies (ADR-0009).

### 9.4 Rebuild from storage

Qdrant collections are rebuildable from `document_chunk` + chunk-set artifacts + the embedding endpoint: `cii index create … && cii index build --scope corpus:<id> && cii index verify && cii index activate`. PostgreSQL derived tables (sections, chunks, facts) are rebuildable from original artifacts by re-running parse/chunk/projection with recorded versions. Original artifacts are the only non-rebuildable data (besides decisions, golds and evaluation records, which are backed up as exported manifests).

---

## 10. Deduplication rules

| Level | Rule |
|---|---|
| Blob | content-addressed key → identical bytes stored once |
| Original artifact | unique `(sec_source_url, sha256)`; re-fetching identical content is a no-op; one archive path per accession (§2.1), so a co-registrant document has one URL and one artifact |
| Filing (planner level 1) | unique accession; co-registrants linked, not duplicated |
| Document in a filing (planner level 2) | `(accession, document_name)` from the header's document list |
| Counted document (level 3) | unique SHA-256 per corpus manifest; earliest occurrence kept (§6.3 rule 6) |
| Chunk text | identical `text_sha256` across filings of the same issuer is kept (provenance differs) but `duplicate_of_chunk_id` points at the earliest-filed occurrence; retrieval collapses duplicates to the most recent filing unless a period filter selects otherwise |
| Facts | natural key with accession and `dims_hash`; re-projection updates `last_seen_at` only |

---

## 11. Job framework

* **Dequeue**: `SELECT … FROM cii.ingestion_job WHERE status='queued' AND scheduled_at <= now() ORDER BY priority, scheduled_at FOR UPDATE SKIP LOCKED LIMIT 1`; set `running`, `lease_owner`, `lease_expires_at = now() + 5 min`; heartbeat every 60 s extends the lease.
* **Recovery**: a sweeper re-queues `running` jobs whose lease expired (worker crash) without incrementing attempts beyond `max_attempts`.
* **Idempotency keys**: `discovery:{iso_week}`, `availability:{cik}:{date}` (scheduled) or `availability:{cik}:{15-minute bucket}` (user), `filing_ingest:{accession}:{parser_version}`, `index_build:{index_id}:{filing_id}`, `eval:{eval_run_id}`.
* **Priorities**: 10 user-triggered, 50 ingestion, 100 scheduled batch, 200 GC.
* **Schedule** (worker-internal, ET): Sunday 06:00 discovery; daily 05:00 availability; daily 07:00 retention GC; every 24 h free-tier keep-alive (only if enabled).
* **Concurrency**: one job at a time per worker by default; a small thread pool (≤ 2) for embedding batches inside `index_build`; SEC requests always pass the shared token bucket.

---

## 12. Retention

See E §7. GC runs daily, is idempotent and logs every deletion as an `ingestion_event(stage = gc)`.
