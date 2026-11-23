# N — Test Strategy and Acceptance Criteria

**Status:** PROPOSED. Test IDs are referenced by milestone gates (O) and the approval checklist (Q).

## 1. Principles

1. **No live SEC or IIT calls in CI.** CI uses recorded SEC fixtures (`tests/fixtures/sec/`) served by `FakeSecServer`, and deterministic `FakeChatModel` / `FakeEmbeddingModel`. Live calls happen only in preflight (M1) and in explicitly invoked integration runs.
2. **Contracts first.** `cii/contracts` and the ports have conformance suites that every adapter and fake must pass.
3. **Determinism.** Every deterministic component (sectioner, chunkers, RRF, selector, calculation engine, expected-coverage algorithm, citation validator) has golden or property tests; results must be byte-identical across runs.
4. **Evaluation ≠ unit tests.** Model quality is measured by the evaluation protocols (L), not asserted in CI; CI asserts that the evaluation harness computes metrics correctly on synthetic fixtures.

## 2. Test pyramid

| Layer | Scope | Tooling | Runs |
|---|---|---|---|
| Unit | pure functions per module | pytest, hypothesis | every commit |
| Contract | Pydantic schemas (JSON Schema snapshots), port conformance (ObjectStore, ChatModel, EmbeddingModel, VectorStore, JobQueue, SecClient) | pytest | every commit |
| Golden | normalizer, sectioners, chunkers, expected-coverage table, metric catalogue on fixture facts, citation validator | pytest + fixture files | every commit |
| Integration | PostgreSQL 16 + local Qdrant container + local object store + fakes; migrations up/down; job queue; ingestion → index → retrieval; calculations end-to-end | pytest + docker compose (dev profile) | every merge to main |
| E2E smoke | Streamlit `AppTest` flows: catalogue filter/select, issuer details, ask (fake LLM), financial calculation, admin gate | pytest | every merge to main |
| Security | SEC-T-01 … SEC-T-14 (K §10) | pytest, gitleaks, pip-audit, image scan | every merge; full suite before M9 |
| Resilience | agent failure modes (§5) | pytest with fault-injecting fakes | every merge from M8 |
| Live integration | preflight; small live ingestion of one issuer | CLI | on demand (M1, M3) |

Coverage target: ≥ 85 % line coverage for `contracts`, `sec`, `registry`, `xbrl`, `finance`, `retrieval.citations`, `guardrails`, `catalogue.expected_coverage`; ≥ 70 % overall.

## 3. Key test specifications by module

| Module | Tests (IDs) |
|---|---|
| contracts | CT-01 JSON Schema snapshot equality; CT-02 identifier regexes (valid/invalid tables); CT-03 deterministic UUIDv5 vectors (fixed expected IDs) |
| sec | SEC-U-01 URL builder (CIK int/zero-padded, accession dashes, document-name validation, host allowlist); SEC-U-02 token bucket with fake clock (≤ configured rate over 1,000 requests, burst bound); SEC-U-03 response matrix (§G 3.2) incl. breaker opening on 403 / 2×429; SEC-U-04 User-Agent required; SEC-U-05 schema-snapshot tolerance (extra fields ok, missing required field fails); SEC-U-06 ZIP safety; SEC-U-07 index-headers parser on fixtures (TYPE/SEQUENCE/FILENAME, **every** FILER section with CIK/name/SIC/file number) |
| archive resolution (ingestion + registry) | **SEC-U-08** resolver on recorded real SEC responses (fixtures re-recorded at M1 with the CII User-Agent, P-SEC-07): (a) *third-party filing agent* — `0001193125-15-118890` (DEF 14A; single FILER CIK 0001122304; header 200 under `/data/1122304/`, client error under the prefix CIK `/data/1193125/`, E-30): with 0001122304 catalogued → `archive_cik = 0001122304`, `submitter_cik = 0001193125`, `submitter_is_filer = false`, no request to the agent path; with only the prefix available → probe 404 → `SEC_ARCHIVE_PATH_UNRESOLVED`, no document fetched; chemical-sector variant `0001193125-26-352325` (FILER 0000029915) behaves the same; (b) *multi-filer submission* — `0001751788-26-000147` (10-Q; FILER sections 0001751788 Dow Inc. and 0000029915 The Dow Chemical Company; header identical under both CIK directories, E-31): with both catalogued → candidate order [0001751788], `archive_cik = 0001751788`, `submitter_is_filer = true`, two `filing_header_filer` rows (SIC 2821, file numbers 001-38646 / 001-03433), both `filing_issuer` rows `submissions_and_header`, one artifact set, one `co_registrant_with` proposal, each issuer's `filing_header` SIC observation from its own section; (c) header-mismatch candidate (synthetic edit of (b), labelled synthetic) → rejected with `SEC_ARCHIVE_HEADER_MISMATCH`, next candidate accepted; (d) unresolved filing dated today → retryable; dated 3 business days ago → `failed` and listed on the admin page; **(e) deterministic selection (C-07)**: re-running `resolve_archive_cik` for the multi-filer (b) with `filing_issuer` rows returned in reversed database order (0000029915 before 0001751788) produces the same `archive_cik = 0001751788` because `archive_candidates` applies `ORDER BY cik ASC`; a second call when `archive_cik_status = verified` returns the stored result without re-probing (idempotent). **REG-I-04** database CHECKs: a `verified` row without header artifact, a URL whose CIK segment differs from `archive_cik`, or a URL on an unresolved filing are rejected |
| catalogue | CAT-U-01 candidate predicate truth table; CAT-U-02 observation interval algorithm (A→B→A sequences, multi-ticker); CAT-U-03 domicile derivation table; CAT-U-04 eligibility rules per SIC, keyword flags, stickiness, material change; CAT-U-05 review CSV import validation and atomicity; CAT-I-01 discovery idempotence on the same stored ZIP fixture |
| availability | **AV-U-01** window boundaries: 365 dates (`end − start = 364`; check 2026-11-23 ET → 2025-11-24 … 2026-11-23, filing on 2025-11-23 excluded, on 2025-11-24 included; window ending 2028-02-29 starts 2027-03-02; check at 23:59 and 00:01 ET); `ck_window_365_dates` rejects a 366-date row; reporting status at 548 dates (`today − 547` inclusive, `today − 548` inactive); AV-U-02 expected-report table: December FYE, June FYE, 52/53-week FYE, large-accelerated vs other deadlines, 10-KT, new registrant, 20-F filer, inactive; AV-U-03 tier rules from synthetic measurements; AV-U-04 coverage on Company Facts fixtures (tag precedence, durations, units); **AV-U-05** business calendar: generated 2026 holidays equal the OPM 2026 table, Saturday 2028-01-01 → Friday 2027-12-31, Sunday holiday → Monday, EDGAR closures 2024-12-24, 2025-01-09, 2025-12-24/26, `calendar_coverage = rules_only` outside the verified range; **AV-U-06** Rule 12b-25 boundary vectors TV-NT-01 … TV-NT-15 (G §5.3.2) — each asserts statutory, adjusted, notice-deadline, extended, regulatory and operational dates and the `LateNoticeReason`; plus "NT exists but is late" and "NT exists without the Part II box" never extend; **TV-NT-11 … TV-NT-15 (C-06)**: both representations checked → extension; only REP_EFFORT checked → no extension (`representation_partial`); only REP_FILING_WITHIN checked → no extension (`representation_partial`); neither checked → no extension (`representation_not_made`); one undetermined → no extension until reviewed (`representation_undetermined`); **AV-U-07** Part II parser v2 on recorded NT 10-K / NT 10-Q fixtures (all_checked, partial_checked, none_checked, undetermined, ambiguous rendering); parse hit rate reported at M4 (A-27); **AV-U-08** (C-06) per-representation detail: parser correctly identifies REP_EFFORT and REP_FILING_WITHIN independently in fixtures with heterogeneous checkbox states |
| registry | REG-U-01 storage key derivation; REG-U-02 idempotent register_original; REG-U-03 revision on changed bytes; REG-I-01 put protocol crash points (orphan blob adoption); REG-I-02 lineage completeness walk; **REG-U-04** verified counting rules (each rule has a positive and a negative fixture; no fixture needs an index); REG-I-03 partial unique index blocks double counting; **REG-U-05** planner dedupe: a co-registrant accession with primary + 2 EX-99 linked to two corpus issuers is planned as 3 documents (not 6, and not 3 − 1), and a byte-identical EX-99 in a second accession is planned but excluded after download as `duplicate_sha256` keeping the earlier filing; ceiling rule trims planned documents above 2,000; **CS-U-01** config loader rejects an exhibit condition naming an unselected 8-K item (e.g. 7.01) |
| ingestion | ING-G-01 normalizer golden outputs (iXBRL hidden header removed, tables rendered, anchors, offsets); ING-G-02 10-K/10-Q/8-K sectioner goldens on ≥ 8 real fixture filings from different filing agents; ING-G-03 chunkers C1–C3 goldens (offsets, no empty chunks, cap respected, tables intact); ING-U-04 document selection per form; ING-U-05 quality gates |
| xbrl | XB-U-01 projection from Company Facts fixture (period types, durations, fy/fp stored as reported); XB-U-02 natural-key upsert and conflict detection; XB-U-03 selector policies (basis filing, fallback, variants, recast warning) |
| finance | FIN-G-01 every metric on hand-computed fixture facts; FIN-P-02 property: same inputs → same `calc_key` and value; FIN-U-03 missing-data semantics table; FIN-U-04 unit mismatch; FIN-U-05 Decimal only (no float in engine — static check); FIN-U-06 comparison alignment notes |
| indexing | IDX-I-01 build → verify → activate → rollback; IDX-U-02 sizing estimate; IDX-I-03 dimension mismatch stops build; IDX-U-04 canary change detection; IDX-U-05 sparse BM25 weights deterministic; **IDX-I-06** retrieval readiness: `v_corpus_retrieval_readiness` equals the verified count when every document has an upserted chunk, and lists the missing document when one document's chunks failed to embed; `verify` writes `corpus_documents_total/ready`; **IDX-U-07** payload `issuer_ids`/`ciks` contain both co-registrants and are refreshed after a new `filing_issuer` link |
| retrieval | RET-P-01 RRF properties (monotonic, deterministic tie-break, k effect); RET-I-02 filters honoured (never returns out-of-scope CIK); RET-U-03 duplicate collapse; RET-U-04 sufficiency rules; RET-U-05 packer budget respected; **RET-I-06** retrieval scoped to either co-registrant finds the joint filing and attributes it to the scope issuer; CIT-U-01…09 one test per validation rule V1–V8 and V4a (V4 rejects a URL built from the filing-agent prefix CIK and accepts only the archive-CIK URL) |
| guardrails | GR-U-01 injection pattern corpus (positive/negative); GR-U-02 advice/legal phrase corpus; GR-U-03 evidence sanitizer; GR-U-04 PII masking |
| agents | AG-U-01 JSON extraction edge cases; AG-U-02 plan validation (scope, tools per intent, metric enum); AG-U-03 deterministic fallback planner per intent; AG-U-04 state transitions table (each row) |
| evaluation | EV-U-01 Recall@k span-overlap logic incl. re-anchoring by quote; EV-U-02 refusal precision/recall incl. CII-US-078 rule; EV-U-03 calc accuracy tolerance; EV-U-04 Wilson intervals and paired bootstrap on synthetic data; **EV-U-05** held-out lock: inserting an `evaluation_run` with `case_selection` `heldout` or `all` and no `freeze_id` fails (`ck_heldout_needs_freeze`); the runner raises `EVAL_HELDOUT_LOCKED` for a `custom` list containing a held-out case without a freeze and `EVAL_FREEZE_MISMATCH` when one frozen field (e.g. `rrf_k`) differs; **(C-08) enforcement boundary**: a direct INSERT into `evaluation_run` with `case_selection = 'custom'` and no `freeze_id` succeeds at the database level (the CHECK does not cover `custom`), but the `EvaluationRunner` rejects it — confirming that enforcement for custom lists is application-level only; additionally, the `cii_app` role is verified to lack INSERT privilege on `evaluation_run`; **EV-U-06** selection invariance: the chunker selection and the prompt-strategy selection are identical when every held-out metric is replaced by random values (they read dev runs only); tie rule `max(0.02, 1/n_dev)` applied; **EV-I-01** protocol order on fixtures: golds frozen → dev runs → selection report → freeze → held-out run → evidence packs, and each artifact references the right freeze |
| observability | OBS-U-01 redaction (secrets, PEM, connection strings, PII); OBS-U-02 no reasoning content in generation records; OBS-U-03 trace schema validation |

## 4. Lineage and reproducibility tests

| ID | Test |
|---|---|
| LIN-01 | For 20 random answer citations: citation → `answer_evidence` → chunk → section → normalized artifact → original artifact → primary storage object → SHA-256 recomputed → equals recorded → SEC URL equals the URL built from `filing.archive_cik`, which is one of the filing's header filers; 100 % must pass |
| LIN-02 | For 20 random calculations: re-run from stored fact IDs → identical value and `calc_key`; each input fact → source artifact → stored Company Facts snapshot contains the value |
| LIN-03 | Rebuild a Qdrant index from storage + PostgreSQL into a new collection → same point IDs and same top-10 results for the dev subset (deterministic retrieval) |
| LIN-04 | Discovery rerun from stored candidate extracts → identical issuer/observation/decision state |

## 5. Agent resilience tests (M8)

| ID | Injected fault | Expected outcome |
|---|---|---|
| RES-01 | planner returns prose instead of JSON twice | deterministic fallback plan; run completes; `plan_source = deterministic_fallback` |
| RES-02 | planner returns JSON with an out-of-scope CIK | repair, then fallback; no out-of-scope retrieval |
| RES-03 | `hybrid_retrieve` times out once | retried once; succeeds or warning recorded |
| RES-04 | Qdrant unavailable | `abstained` with clear message; calculations still possible |
| RES-05 | synthesizer cites unknown labels | critic repair once; then stripped or abstained |
| RES-06 | synthesizer outputs a number not in evidence | V6 violation → repair → strip |
| RES-07 | synthesizer emits `<think>` reasoning | stripped before state, storage and trace |
| RES-08 | LLM 429 then success | one retry; ledger records both calls |
| RES-09 | quota exceeded | `budget_exhausted`; UI message |
| RES-10 | deadline reached during synthesis | `timed_out`; no unvalidated text shown |
| RES-11 | repair produces the same violations | loop guard → abstain/strip, no second repair |
| RES-12 | longest path (with repair) under `recursion_limit = 10` | completes in 9 node executions |
| RES-13 | refusal path | ≤ 3 node executions, no LLM call when rules decide |
| RES-14 | evidence contains injection text | flagged and excluded; answer unaffected |
| RES-15 | calculation `not_computable` | answer explains the missing input, no number invented |

## 6. Security tests

The security tests SEC-T-01 … SEC-T-14 are defined in K §10 (what each proves); this document schedules them (layer and cadence in §2, gates in §7). SEC-T-01 includes all five adversarial evaluation cases plus a 40-item regression corpus of injection variants maintained in `tests/security/injection_corpus.yaml`.

## 7. Milestone acceptance criteria (gate checklists)

| Gate | Acceptance criteria (all required) |
|---|---|
| **M0** Scope & design approved | Q checklist signed; blocking decisions D-01, D-14, D-15, D-16, D-23, D-29, D-30, D-32 resolved; errata overlay approved (D-26); baseline checksums re-sealed by owner (D-38) |
| **M1** Integration preflight | host checks P-HOST-01 … 10 passed on the host chosen under D-23 (Windows 11 + WSL 2 profile or Linux host), with P-HOST-05/06 run from inside a CII container; `integration_preflight_run.status = passed` (or `partial` with every failure accepted in writing); capability flags file generated; SEC live request with configured User-Agent ok and measured rate ≤ 5 req/s; archive-resolution check P-SEC-07 passed and its fixtures recorded; IIT chat + embeddings reachable with TLS verification on; embedding dimension measured; Qdrant version and lexical mode determined; PostgreSQL ≥ 15 with session-mode advisory lock; object-store round trip; Langfuse (or local sink) trace with planted canary redacted; CT-*, SEC-U-* green |
| **M2** Catalogue | discovery run succeeded from the bulk ZIP; CAT-I-01 idempotence passes; every candidate has exactly one effective decision; review queue exported; manual decisions imported with rationale; catalogue report published with **actual** counts by SIC, classification and reporting status |
| **M3** Registry & ingestion | for a pilot set (≥ 5 issuers, including at least one agent-filed and, if catalogued, one co-registrant filing): filings registered, archive CIKs verified from header evidence, documents fetched from `archive_cik`, 100 % verified storage locations, sections and chunks created, LIN-01 on pilot passes; SEC-U-08, REG-I-04, ING-G-* green; failure handling demonstrated (404 exhibit, unresolved archive path, quarantine) |
| **M4** Availability & XBRL coverage | every research-eligible issuer has a successful availability run < 48 h; tier distribution and reason-code histogram published (actual numbers, including `NT_FILED_PENDING` / `NT_EXTENSION_NOT_APPLIED`); concept-coverage report per issuer; NT Part II parser hit rate reported (A-27); EDGAR closure list reviewed (A-26); AV-U-* green; thin catalogue page shows tiers (if D-33 approved) |
| **M5** Corpus frozen | corpus manifest frozen with `verified_document_count` and breakdown — **no index required**; verified unique documents within the D-11 range (≥ 500 and ≤ 2,000 by default, or the agreed target), reported as measured; every corpus filing `archive_cik_status = verified`; REG-U-04/REG-U-05/REG-I-03/CS-U-01 green; bindings v1 frozen; database size and storage usage reported |
| **M6** Retrieval & prompting baseline | dev and held-out golds frozen before the first experiment run; dev-only retrieval selection report committed; retrieval freeze recorded; held-out retrieval results produced under that freeze; serving index built over the frozen corpus and verified (LIN-03) with **retrieval readiness = verified documents** (`corpus_documents_ready = corpus_documents_total`, or every gap listed and accepted, IDX-I-06); evidence packs frozen under the retrieval freeze; prompt freeze recorded after dev-only prompt tuning; P1/P2/P3 report with all L §5 metrics on dev, held-out and all 80 cases, failure taxonomy, latency and tokens; agent strategy selected on dev results (L §3.2); EV-U-05/06, EV-I-01 green |
| **M7** Financial tools | FIN-* green; calculation accuracy measured on financial golds; every metric's definition approved (D-19); LIN-02 passes |
| **M8** Agent & guardrails | RES-01…15 and SEC-T-01/02/03/05 green; agent freeze recorded after dev-only tuning; agent evaluation on 80 cases under that freeze reported vs the frozen baseline run of the selected strategy; refusal precision/recall reported |
| **M9** UI, observability, deployment | E2E smoke green; Compose deployment on the target host (D-23) with access gate and ports bound to 127.0.0.1 unless TLS + gate (P-HOST-09); SEC-T-* full suite, image scan and secret scan green; traces visible in the chosen backend; runbook (start, stop, rebuild index, rotate keys, add an EDGAR closure to the calendar, Windows host sleep/VPN checklist if applicable) written |
| **M10** Report & demo | final evaluation report with all metrics, failure taxonomy and corpus accounting; technical report and demo script; reproducibility package (versions, manifests, config hashes) archived |

## 8. Requirements traceability (master prompt → design → verification)

| Master prompt requirement | Design section | Verification |
|---|---|---|
| §1 Dynamic SEC-derived universe, no hard-coded tickers, CIK identity | ADR-0006, ADR-0007, G §4 | CAT-I-01, M2 report |
| §1 SIC discovery + business classification + adjudication; pharma excluded | ADR-0007, `eligibility_rules` spec | CAT-U-01, CAT-U-04 |
| §1 US-listed vs US-domiciled | G §4.6, D-08 | CAT-U-03, UI filter |
| §1 Core/Adjacent/Excluded/Review Required | conventions §3.1, ADR-0007 | CAT-U-04 |
| §1 DB-backed searchable multi-select | J §3, `v_catalogue` | E2E smoke |
| §1 Availability and freshness per issuer; rolling 365 days | ADR-0015, G §5, conventions §4 (365 dates), `edgar_business_calendar` spec | AV-U-01, AV-U-05, AV-U-06, M4 |
| §1 Multi-year corpus, 500 unique documents (traceability: 500–2,000, D-11) | G §6, `corpus_selection` spec | REG-U-04, REG-U-05, M5 (verified count), M6 (retrieval readiness) |
| §1 Refuse unrelated questions and personalised advice | K §6, I §4.6 | SEC-T-01/05, refusal metrics |
| §2 Fixed technology constraints | ADR-0004 … 0016 | Q checklist |
| §2 No assumptions on endpoint capabilities | ADR-0013, preflight spec | M1 |
| §3 Twelve separated responsibilities with interfaces | F §1–§3, M §3 | import-linter |
| §4 Discovery details (SIC history, names, tickers, domicile, review, duplicates, delisted, run history) | G §4 | CAT-* |
| §5 Source registry and storage lineage, URL ≠ storage URI, keys, versioning, corrections, dedupe, retention | ADR-0008, E, G §2.1, §7–§10 | LIN-01, SEC-U-08, REG-* |
| §6 SEC sources and request process; Tier A/B/C/RR; not four filings | G §2–§3, §5, ADR-0014/0015 | SEC-U-*, AV-U-* |
| §7 Financial fact model, Company Facts limits, deterministic engine, non-equivalences | ADR-0009, H Part II | FIN-*, XB-* |
| §8 Parsing, ≥ 3 chunking experiments, dense + BM25 + RRF, filters, citations, abstention, Recall@5/10 separate | ADR-0010, H Part I, L §3.1 | ING-G-*, RET-*, CIT-*, M6 |
| §9 LangGraph P→E→C, typed state, contracts, retries, timeouts, JSON, loops, budgets, ≤ 10 steps, ≥ 3 tools | ADR-0011, I, F §5 | AG-*, RES-* |
| §10 Responsible AI and security, threat model, tests | K | SEC-T-* |
| §11 Streamlit UX | J | E2E smoke |
| §12 ERD, tables, keys, enums, JSONB, migrations, retention, typed interfaces | E, F | migrations up/down, CT-* |
| §13 80-query evaluation, three strategies, metrics, Langfuse fields; no tuning on held-out cases | ADR-0012, L §2–§3.4 | EV-U-05, EV-U-06, EV-I-01, M6, M8 reports |
| §14 Minimal implementation, milestone gates, baseline before agents | A §5, O | gate reviews |
| §15 Output order A–Q | README | this package |
| §16 Quality rules (no invented facts, labels, owners, provenance) | conventions §1, validation report | review |
