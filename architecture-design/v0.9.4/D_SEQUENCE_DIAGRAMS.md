# D — Sequence Diagrams and State Machines

**Status:** PROPOSED. Names match module interfaces in `F_MODULES_AND_CONTRACTS.md` and tables in `E_DATA_MODEL.md`.

---

## D.1 Issuer discovery and refresh

```mermaid
sequenceDiagram
  autonumber
  participant SCH as Scheduler in worker / CLI
  participant JQ as Job queue - PostgreSQL
  participant W as Worker job runner
  participant CAT as catalogue.DiscoveryService
  participant SEC as sec.SecClient
  participant EDGAR as SEC www.sec.gov
  participant REG as registry.ArtifactRegistry
  participant OS as Object store
  participant DB as PostgreSQL cii
  participant ELG as catalogue.EligibilityService

  SCH->>JQ: enqueue discovery_run, idempotency key discovery:YYYY-Www
  W->>JQ: lease next job with FOR UPDATE SKIP LOCKED
  Note over W: SEC egress advisory lock acquired at worker start-up
  W->>CAT: run_discovery(source = bulk_submissions_zip)
  CAT->>DB: insert discovery_run (running, rules_version, discovery_config)
  CAT->>SEC: download_bulk_submissions(dest = staging path)
  SEC->>SEC: token bucket acquire at 5 req/s
  SEC->>EDGAR: GET /Archives/edgar/daily-index/bulkdata/submissions.zip
  EDGAR-->>SEC: 200 streamed to staging file
  SEC-->>CAT: SecDownload(path, sha256, size, last_modified)
  loop each ZIP entry named CIKnnnnnnnnnn.json
    CAT->>CAT: ZIP safety checks, CIK from entry name
    CAT->>CAT: known or nominated CIK - full JSON parse, else extract sic value cheaply and parse only if in scope
    CAT->>CAT: candidate predicate - SIC 2800-2899 minus 2833-2836, supplemental SICs, known CIK, nomination
    opt entry is a candidate
      CAT->>REG: register_original_bytes(bulk_candidate_extract, ZIP provenance)
      REG->>OS: head key, put gzip blob if absent
      REG->>DB: insert source_artifact and storage_location
      CAT->>DB: upsert issuer, append alias, ticker and SIC observations
      CAT->>ELG: evaluate(issuer snapshot, rules_version)
      ELG-->>CAT: rule decision, or none when a manual decision is sticky
      CAT->>DB: insert issuer_eligibility_decision, set issuer.current_decision_id
    end
  end
  CAT->>DB: mark issuers absent from this run as missing_from_latest_run
  CAT->>DB: propose co_registrant relationships for shared accessions
  CAT->>JQ: enqueue availability_refresh for new or changed research-eligible issuers
  CAT->>DB: discovery_run succeeded with counts
  W->>JQ: job succeeded, staging ZIP deleted
```

Single-issuer refresh (`submissions_refresh`) follows the same identity and eligibility steps using `GET https://data.sec.gov/submissions/CIK##########.json` instead of the ZIP.

---

## D.2 Filing ingestion and storage

```mermaid
sequenceDiagram
  autonumber
  participant W as Worker
  participant ING as ingestion.IngestionPipeline
  participant REG as registry
  participant SEC as sec.SecClient
  participant EDGAR as SEC www.sec.gov
  participant OS as Object store
  participant PSR as ingestion Parser and Sectioner
  participant CH as ingestion Chunkers
  participant DB as PostgreSQL
  participant JQ as Job queue

  W->>ING: ingest_filing(filing_id)
  ING->>REG: get_filing(filing_id), set fetch_status running
  Note over ING,REG: archive-CIK resolution, G 2.1 - skipped when archive_cik_status is verified
  ING->>REG: archive_candidates(filing_id) - set of linked CIKs, ordered in the application by integer CIK, submitter first if linked, last if not
  loop each candidate CIK until accepted
    ING->>SEC: get_filing_document_list(candidate_cik, accession)
    SEC->>EDGAR: GET /Archives/edgar/data/candidate_cik_int/accession_nodash/accession-index-headers.html
    alt HTTP 200 and accession matches and candidate listed as FILER
      EDGAR-->>SEC: SGML header with FILER sections and per-document TYPE, SEQUENCE, FILENAME, DESCRIPTION
      SEC-->>ING: FilingDocumentList - filers, SIC at filing, period, date as of change
    else HTTP 404 or header mismatch
      ING->>ING: record probe, try next candidate
    else 429, 5xx, timeout or breaker open
      ING->>ING: record probe, stop the attempt without probing later candidates, job retried later
    end
  end
  alt accepted
    ING->>REG: register_original(filing_header), record_archive_resolution - archive_cik, header filers, links
  else all candidates failed
    ING->>DB: SEC_ARCHIVE_PATH_UNRESOLVED, archive_cik_status failed or retry if filed within 2 business days
  end
  ING->>ING: select primary document and allowlisted exhibits by SEC document TYPE
  loop each selected document
    ING->>SEC: download_document(archive_cik, accession, document_name, max_bytes)
    SEC->>EDGAR: GET archive document
    alt HTTP 200
      EDGAR-->>SEC: byte stream
      SEC-->>ING: SecDownload(staging path, sha256, size, headers)
      ING->>REG: register_original(primary_document or exhibit)
      REG->>OS: head key, put gzip blob if absent
      REG->>DB: insert source_artifact original and storage_location primary
    else HTTP 404
      ING->>DB: ingestion_event failed SEC_HTTP_404, not retryable
    else HTTP 429, 5xx or timeout
      SEC->>SEC: exponential back-off with jitter, max 5 attempts, breaker on repeated 429
    end
  end
  ING->>DB: fetch_status succeeded, last_successful_stage = fetch
  ING->>PSR: normalize(primary bytes), sectionize(form_family)
  PSR-->>ING: NormalizedDocument and section drafts with confidence
  ING->>REG: register_derived(normalized_document), register_derived(section_manifest)
  ING->>DB: insert document_section rows, parse_status succeeded
  loop each configured chunker
    ING->>CH: chunk(document, sections, chunker_config)
    CH-->>ING: chunk drafts with offsets, hashes, locators
    ING->>REG: register_derived(chunk_set)
    ING->>DB: insert document_chunk rows
  end
  ING->>ING: quality gates - coverage, section order, empty sections, size
  ING->>DB: validate_status succeeded, or failed with reason codes
  ING->>JQ: enqueue index_build for the serving index when validated
```

---

## D.3 Availability refresh

```mermaid
sequenceDiagram
  autonumber
  participant SCH as Scheduler 05:00 ET
  participant JQ as Job queue
  participant W as Worker
  participant AV as catalogue.AvailabilityService
  participant SEC as sec.SecClient
  participant REG as registry.FilingRegistry
  participant ING as ingestion download test
  participant XB as xbrl.FactService
  participant DB as PostgreSQL

  SCH->>JQ: enqueue availability_refresh per research-eligible issuer with batch_id
  W->>JQ: lease job
  W->>AV: evaluate(issuer_id, check_time = now)
  AV->>AV: window_end_date = ET date of check_time, window_start_date = end minus 364 days, 365 dates
  AV->>SEC: get_submissions(cik) with TTL cache and conditional GET
  SEC-->>AV: SubmissionsDoc and snapshot artifact_id
  AV->>REG: upsert_filings_from_submissions(tracked forms)
  AV->>AV: in-window counts and dates, latest tracked and latest periodic filing
  AV->>AV: statutory due by filer category, adjusted due by business calendar, notice deadline
  opt NT notice for the expected report not yet assessed
    AV->>ING: fetch_primary(nt_filing_id) - header and primary document only
    ING-->>AV: header period of report and normalized NT text
    AV->>AV: Part II parser v3 - per-statement evidence, layout and joint status (both_marked, group_marked, partial, neither, undetermined, contradictory)
    AV->>DB: upsert late_filing_notice
  end
  AV->>AV: assess_late_notice - notice, representations, completeness and report filing kept apart - extension only for extension_pending or extension_satisfied, then operational grace
  opt latest 10-K or 10-Q in window not stored yet
    AV->>ING: fetch_and_smoke_test(filing_id)
    ING-->>AV: download status, artifact_id, parse smoke result
  end
  AV->>SEC: get_companyfacts(cik)
  alt HTTP 200
    SEC-->>AV: CompanyFactsDoc and snapshot artifact_id
    AV->>XB: coverage(doc, concept_groups, latest fiscal year)
    XB-->>AV: group coverage, period consistency, unit consistency
  else HTTP 404
    AV->>AV: companyfacts_status = not_found
  end
  AV->>AV: data_tier rules, then published_tier with classification and identity flags
  AV->>DB: insert availability_run with measurements, reason codes, rules_version
  W->>JQ: job succeeded
  Note over DB: v_catalogue shows the latest run per issuer, stale after 48 h
```

---

## D.4 User research query

```mermaid
sequenceDiagram
  autonumber
  actor U as Analyst
  participant UI as Streamlit research page
  participant RS as app_services.ResearchAppService
  participant G as LangGraph run
  participant GR as guardrails
  participant LLM as Model gateway - IIT chat
  participant T as Tools - catalogue, registry, retrieval, finance
  participant QD as Qdrant
  participant CV as Citation validator
  participant DB as PostgreSQL
  participant TR as Tracer

  U->>UI: question - selection and filters already saved in chat_session
  UI->>RS: ask(session_id, text)
  RS->>DB: load session selection and filters, rate-limit check, insert query_run running
  RS->>G: invoke(state, recursion_limit = 10, deadline = 90 s)
  Note over G,DB: every node appends its query_step row when it finishes - drives UI progress
  G->>GR: ingress - validate, normalize, PII and injection signals
  G->>GR: policy_gate - deterministic rules, LLM classifier only if ambiguous
  alt refused
    G-->>RS: finalize refusal envelope from policy template
  else allowed
    G->>LLM: planner prompt with plan templates and selected issuers
    LLM-->>G: plan JSON
    G->>G: parse and validate plan, one repair, else deterministic plan
    G->>T: executor dispatch - catalogue_lookup, hybrid_retrieve, calculate_metric
    T->>QD: dense query and BM25 query with CIK, form and date filters
    QD-->>T: ranked points with payload
    T-->>G: evidence items E1 to En, calculations, data warnings
    G->>LLM: synthesizer prompt - strategy and evidence pack
    LLM-->>G: draft answer using evidence labels
    G->>CV: critic - validate_citations and output policy checks
    alt critic verdict pass
      G-->>RS: finalize answer envelope
    else critic verdict repair, once
      G->>LLM: synthesizer repair prompt with violation list
      LLM-->>G: revised draft
      G->>CV: critic again
      G-->>RS: finalize answer, or abstention if violations remain
    end
  end
  Note over G,DB: finalize writes the final query_run fields and the answer_evidence rows
  RS->>TR: flush redacted trace
  RS->>DB: update chat_session.last_active_at
  RS-->>UI: AnswerEnvelope
  UI-->>U: answer, numbered citations with SEC links, warnings, data freshness
```

---

## D.5 Financial calculation

```mermaid
sequenceDiagram
  autonumber
  participant EX as Executor node
  participant CE as finance.CalculationEngine
  participant MC as finance.MetricCatalogue
  participant PR as finance.PeriodResolver
  participant FS as xbrl.FactSelector
  participant DB as PostgreSQL
  participant REG as registry

  EX->>CE: calculate(metric_id = operating_margin_fy, issuer_id, period = latest_fy, policy = default)
  CE->>MC: get(metric_id)
  MC-->>CE: MetricDefinition - formula v1, input roles, rules, definition_hash
  CE->>PR: resolve(latest_fy, issuer_id) from latest 10-K reportDate
  PR-->>CE: fiscal period end and basis accession
  loop each input role - operating_income, revenue
    CE->>FS: select(issuer, concept_group, period, latest_annual_report_basis)
    FS->>DB: financial_fact candidates - tags by precedence, USD, no dimensions, 335 to 395 days
    DB-->>FS: candidate facts
    FS-->>CE: selected fact with candidates and reasons, or MISSING
  end
  alt all inputs present and units consistent
    CE->>CE: evaluate expression with Decimal, validations, warnings
    CE->>REG: SEC filing URLs for input accessions
    CE->>DB: upsert calculation_result by calc_key, insert calculation_input rows
    CE-->>EX: CalculationResult ok, value, trace, citations
  else missing input or mismatch
    CE-->>EX: CalculationResult not_computable with reason codes and partial trace
  end
```

---

## D.6 Citation generation and validation

```mermaid
sequenceDiagram
  autonumber
  participant SY as Synthesizer node
  participant CB as retrieval.CitationBuilder
  participant CV as retrieval.CitationValidator
  participant DB as PostgreSQL registry
  participant CR as Critic node
  participant FN as Finalize node

  SY-->>CB: draft text with evidence labels and the evidence set
  CB->>CB: split sentences, extract labels, map labels to evidence items
  CB->>DB: load filing, artifact and chunk metadata for referenced items
  CB-->>CV: candidate citations built from registry data, never from model text
  CV->>CV: label exists and issuer is within the selection
  CV->>DB: accession, form, filing date and section match the registry
  CV->>CV: SEC URL equals the URL built from the verified archive CIK, which is a header filer
  CV->>CV: sha256 of evidence text equals document_chunk.text_sha256
  CV->>CV: numbers in each sentence appear in cited text or calculation outputs
  CV->>CV: every factual sentence carries at least one valid citation
  CV-->>CR: CitationReport - valid, invalid, weak_support, uncited sentences
  alt no violations
    CR->>FN: verdict pass
  else fixable violations and repair budget left
    CR->>SY: verdict repair with violation list
  else violations not fixable
    CR->>FN: verdict abstain, or strip unsupported sentences if the remainder still answers
  end
  FN->>FN: renumber citations 1 to n, attach quotes and SEC links
  FN->>DB: insert answer_evidence rows with validation status
```

---

## D.7 State machines

### D.7.1 Filing processing (stage statuses on `filing`)

```mermaid
stateDiagram-v2
  [*] --> Registered: metadata upserted from submissions
  Registered --> Resolving: selected for corpus, download test, NT check or fact citation
  Resolving --> Fetching: archive CIK verified from header evidence
  Resolving --> ArchiveUnresolved: every candidate path failed
  ArchiveUnresolved --> Resolving: retry within 2 business days or operator
  Fetching --> Fetched: selected documents stored and hashed
  Fetching --> FetchFailed: 404 or retries exhausted
  FetchFailed --> Fetching: operator or scheduled retry
  Fetched --> Parsing
  Parsing --> Parsed: normalized document and sections written
  Parsing --> ParseFailed: decode error or empty document
  Parsed --> Validated: quality gates pass
  Parsed --> ValidationFailed: quality gates fail
  ValidationFailed --> Parsing: new parser version
  Validated --> Indexing: serving index build
  Indexing --> Indexed: all chunks upserted
  Indexing --> IndexFailed: embedding or upsert errors
  IndexFailed --> Indexing: retry
  Indexed --> Parsing: parser or chunker version change
  Indexed --> Superseded: SEC correction detected, new artifact revision
  Superseded --> Fetching
  Registered --> RemovedAtSource: absent from SEC listings and confirmed
```

Mapping to columns: `Resolving/ArchiveUnresolved` → `archive_cik_status = unresolved/failed` (`verified` on leaving `Resolving` towards `Fetching`; a fact-citation resolution may stop at the verified archive CIK without fetching documents); `Fetching/Fetched/FetchFailed` → `fetch_status = running/succeeded/failed`; `Parsing/Parsed/ParseFailed` → `parse_status`; `Validated/ValidationFailed` → `validate_status`; `Indexing/Indexed/IndexFailed` → `index_status` (serving index only); `RemovedAtSource` → `sec_presence = removed_confirmed`; `Superseded` is not a filing column: the old artifact revision gets `status = superseded` and the filing's stage statuses are reset to `pending` for re-processing. A filing that fails the same stage twice with the same error code is **quarantined** (`quarantined_at`, `quarantine_reason` set; excluded from corpus counting) until an operator clears it. `last_successful_stage` records the furthest stage that succeeded for the current processing version.

### D.7.2 Job lifecycle (`ingestion_job.status`)

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: leased by the worker
  running --> succeeded
  running --> queued: retryable error, attempts below max, back-off
  running --> failed: non-retryable error
  running --> dead_letter: attempts exhausted
  running --> queued: lease expired after worker crash
  queued --> cancelled: operator
  dead_letter --> queued: operator requeue
  succeeded --> [*]
  failed --> [*]
  cancelled --> [*]
```

### D.7.3 Artifact lifecycle (`source_artifact.status`)

```mermaid
stateDiagram-v2
  [*] --> registered
  registered --> stored: blob written or already present
  stored --> verified: hash re-check ok
  stored --> failed: write or hash error
  failed --> registered: retry
  verified --> superseded: new revision of the same SEC URL
  verified --> quarantined: integrity check mismatch
  quarantined --> verified: re-download matches recorded hash
  superseded --> deleted: retention GC, derived and unreferenced only
```

Original artifacts are never `deleted` while referenced by a frozen corpus manifest, an evaluation run or a current filing.

### D.7.4 Eligibility decisions (each transition = new `issuer_eligibility_decision` row)

```mermaid
stateDiagram-v2
  [*] --> review_required: candidate with flags or ambiguous SIC
  [*] --> core: rule auto-approval
  [*] --> adjacent: rule auto-approval
  [*] --> excluded: hard rule
  review_required --> core: manual decision with rationale
  review_required --> adjacent: manual decision with rationale
  review_required --> excluded: manual decision with rationale
  core --> review_required: material change detected
  adjacent --> review_required: material change detected
  excluded --> review_required: material change or nomination
```

### D.7.5 Index lifecycle (`index_manifest`)

```mermaid
stateDiagram-v2
  [*] --> building
  building --> ready: point count equals chunk count and verification passed
  building --> failed
  ready --> ready_serving: activate - exactly one serving index
  ready_serving --> ready: another index activated
  ready --> retired
  failed --> retired
```

`ready_serving` = `status = 'ready'` and `is_serving_active = true` (enforced by a partial unique index).
