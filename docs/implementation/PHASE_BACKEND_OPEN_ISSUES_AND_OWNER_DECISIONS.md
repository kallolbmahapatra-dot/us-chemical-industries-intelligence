# Phase 2 (backend) — open issues and owner decisions

**Branch:** `feat/backend-full-application-20261125` (parent `remediation/consolidated-audit-20261125`)
**Status:** none of the items below has been decided by the implementation. Where the code needed a value to run, it
uses the conservative choice named in the "Interim behaviour" column, and that choice can be reversed by
configuration or a small, local change. Items are ordered by what blocks a first live deployment.

Legend: **Blocks** = what cannot happen until the decision is made. **Rec.** = the implementation's recommendation,
for the owner to accept or reject.

## A. Live-operation authorizations (ADR-0017; the global constraints)

Nothing in this phase contacted SEC, Supabase, Qdrant or the IIT services from code (see the test-evidence report,
"Services contacted"). Each live action below has a code gate that is **off** by default.

| # | Decision | Gate (default) | Blocks | Rec. |
|---|---|---|---|---|
| A-1 | Authorize SEC EDGAR egress for the worker | `CII_SEC_EGRESS_AUTHORIZED=false` | discovery, availability refresh, ingestion | Authorize from one worker host only, after the owner sets `CII_SEC_USER_AGENT` to a monitored contact address. Rate stays 5/s (ceiling 9/s). |
| A-2 | Run migrations 0001–0017 on the Supabase database | `CII_MIGRATION_CONFIRM_DATABASE` must equal the database name | every Postgres-backed feature | Run on a fresh Supabase project first; roles created out of band (E §3.13, preflight P-PG-04); then the PG integration suite against it. |
| A-3 | Create the Supabase Storage bucket and allow uploads | `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET` must equal the bucket | artifact storage, ingestion | Private bucket, S3 protocol keys scoped to that bucket; verify `If-None-Match: *` (A-5) before the first upload. |
| A-4 | Allow writes to one named Qdrant collection | `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` (exact name) | index build | Only after B-1 and B-2; build into a new collection name, never mutate the existing one. |
| A-5 | Verify that Supabase Storage honours `If-None-Match: *` on PutObject | — | safe concurrent uploads | One authorized test upload of a synthetic object. The adapter always does HEAD first and then a conditional PUT; if the server ignored the header, the only exposure is the window between the two, and because keys are content addresses the bytes written there decode to the same content. |
| A-6 | Provision the chat API key and the Qdrant key in the deployment secret store | — | research chat; retrieval | Separate secrets per service (the code already reads separate chat and embedding keys). |
| A-7 | Provision `CII_SESSION_HMAC_KEY` (≥ 32 random characters) | API refuses to build sessions without it | public API | Generate per environment; rotate = all visitor sessions end. |

## B. Architecture gates left open by ADR-0017 / AMB-08

| # | Decision | Interim behaviour | Blocks | Rec. |
|---|---|---|---|---|
| B-1 | D06 dense-unit token budget (`CII_DENSE_UNIT_TOKEN_BUDGET`, 16..511) | no default; dense planning refuses to run without it | dense units, index build | 480 tokens: leaves room for the BGE special tokens under the 512 limit; confirm on the M3 sample. |
| B-2 | Pinned BGE tokenizer artifact and its SHA-256 (`CII_BGE_TOKENIZER_PATH`, `_SHA256`, `_REVISION`) | no tokenizer ⇒ planning reports `tokenizer_unavailable`; nothing is truncated silently | dense units | Pin the `tokenizer.json` of `BAAI/bge-small-en-v1.5` at a fixed revision, commit its hash to configuration (the file itself can be fetched at build time). The sandbox could not download it (Hugging Face blocked). |
| B-3 | Qdrant schema v2.0.0 (payload.v1, 11 payload indexes) — approve the proposal | validator implemented and labelled non-normative | index build | Approve as written in `docs/implementation/qdrant-schema-reconciliation-proposal.md`. |
| B-4 | Physical dense layout: `multivector_maxsim` (one point per chunk, one vector row per dense unit, MaxSim) or `single_vector` (exactly one dense unit per chunk) | **no default**; `CII_DENSE_LAYOUT` is required for retrieval and index builds | index build | `multivector_maxsim`: it represents chunks of any length without truncation, whereas `single_vector` fails every chunk that needs more than one dense unit (`layout_single_vector_multi_unit`). Confirm with the D06 Qdrant conformance experiment on the target server version. The offline end-to-end test runs with `multivector_maxsim`. |
| B-5 | Score aggregation for dense roll-up (D06 item 6) | `max_score` | — | Keep max until the dev-subset evaluation compares max vs. top-2 mean. |
| B-6 | Relevance threshold τ (H §6) | disabled | abstention quality | Calibrate on the dev subset (M6). |
| B-7 | Measured chat context window (`CII_IIT_CHAT_MAX_CONTEXT_TOKENS`) | no default; research chat stays unavailable (`/status` says why, `/research` answers 503) | research chat | Run the preflight against the IIT chat service from an allowed network and set the measured value. |

## C. Product, privacy and content

| # | Decision | Interim behaviour | Blocks | Rec. |
|---|---|---|---|---|
| C-1 | Visitor advisory text (`config/visitor_advisory.v1.yaml`) | status `draft`; every verification flag `false`; acceptance is still enforced | public launch | Owner/legal review of the text. |
| C-2 | Provider logging and retention (IIT, Supabase, Qdrant, hosting edge) — D-24 | the advisory makes **no** zero-collection claim | public launch | Obtain written retention terms from each provider; only then set the matching `verification` flags to true. |
| C-3 | Retention period for visitor sessions and questions (D-24: 30 days) | `retention_gc` job type exists in the schema; no scheduled GC job is wired | public launch | Keep 30 days; schedule GC before launch. |
| C-4 | HTTP API v1 shape: the backend's API (`API_CONTRACT_V1.md`) vs. the UI-proposed `cii-api-v1.yaml` (PR #21; ADR-0018 and A1–A7, added to the parent during this phase) | backend API implemented and tested; compatibility layer **not** built; deviations recorded in `API_CONTRACT_ALIGNMENT_UI_V1.md` | UI integration over HTTP | Approve ADR-0018 and take the UI paths and envelope as the public v1, with the backend's amendments (no session secret in URL paths, SSE optional). The backend then adds a compatibility router over the existing facades (next phase). A3, A4 and A6 values need owner approval. |
| C-5 | Contract 2.2.0 `CalculationResult.reasons` | implemented; UI's model forbids unknown fields | UI parsing calculation results | Accept; UI adds the field. |
| C-6 | Availability reason texts: UI wording vs. sealed templates | sealed templates used | — | Keep sealed templates; UI may localise. |

## D. Domain-data decisions

| # | Decision | Interim behaviour | Rec. |
|---|---|---|---|
| D-1 | Supplementary reported-value metrics (`revenue_fy`, … `total_liabilities`) under D-19 | shipped in a separate file, status `implementation_addition_pending_owner_approval` | Approve; they only report filed values with provenance. |
| D-2 | A cash concept group (cash and equivalents) | not offered; no metric uses cash | Add `cash_and_equivalents` to `concept_groups` v1.1 if the UI needs it. |
| D-3 | Foreign and Canadian EDGAR location codes | only the 50 states, DC and 5 territories seeded (0016); unknown codes give `us_domiciled = NULL`, never false | Load the SEC table from a verified snapshot (owner-run, one request). |
| D-4 | Rule 12b-25 (NT) late-notice assessment (G §5.3.1) | not implemented; a notice never extends a deadline; `NT_EXTENSION_NOT_APPLIED` warning | Implement the Part II parser in the next phase. |
| D-5 | Reason codes not in the rules file: `ENTITY_TYPE_UNKNOWN`, `SIC_MISSING`, `SIC_OUTSIDE_DISCOVERY_RANGE` | emitted by eligibility/discovery | Add to `eligibility_rules` v1.1. |
| D-6 | Missing `entityType` | `review_required` (not `HR_NON_OPERATING`) | Keep (fail to review, not to exclusion). |
| D-7 | Discovery from the bulk submissions ZIP | not implemented (`NotImplementedInPhaseError`); discovery takes an explicit candidate CIK list | Owner supplies the seed list for the first run; bulk discovery later. |

## E. Engineering items

| # | Item | Status | Rec. |
|---|---|---|---|
| E-1 | SigV4 signing implemented over the hardened httpx transport instead of boto3 | passes the AWS SigV4 test vectors; no boto3 dependency | Accept (keeps the TLS/redirect/size controls in one transport); revisit if Supabase needs features beyond Put/Get/Head. |
| E-2 | Secret scanning (gitleaks) not run locally | running the binary in the sandbox was refused by the session's safety classifier; CI runs gitleaks | Rely on CI; see E-3. |
| E-3 | Pushed commits contain **synthetic** strings that gitleaks may flag (no real credential): `825fda9` (guardrail tests: an API-key-shaped string, an AWS-key-shaped string and a private-key PEM header), `b4133c1` (a database URL with an embedded made-up password, in observability tests) and `84deb16` (`assert key == "<sha-256 hex>"` in `tests/unit/contracts/test_deterministic_ids.py`, the `generic-api-key` finding also reported on UI PR #21) | all removed or renamed in the tree at HEAD; history still has them, and CI scans full history | Owner chooses: (a) an exact file/rule/value allowlist in `.gitleaks.toml` per finding (what the remediation register recommends for the PR #21 finding), or (b) rewriting this feature branch's history (force-push to this branch only). A squash merge keeps them out of the target branch either way. Rec. (a), limited to the exact values. |
| E-4 | `CorpusService` (500-document corpus planning/freezing, M5) | not implemented | Next phase. |
| E-5 | Canary re-embedding check and index sizing check (H §4.6) | not implemented | Next phase, before the first production index. |
| E-6 | Environment naming O-06 / O-11 | single environment slug `prod` (AMB-08 D05) | Confirm. |
| E-7 | Python enum member names differ from the UI branch's (values identical) | documented | UI compares values, not names. |
| E-9 | Registry ports for ingestion: `FilingQuarantine` and `StoredArchiveResolutionReader` (contract candidates) | not wired: quarantine after repeated terminal failures and stored-probe reuse are inactive | Add both to `FilingRegistry` (registry owner) and pass them in the composition root. |
| E-10 | Tracing | `trace_id` is always `None`; local tracer exists but the agent does not emit spans | Wire `TracerFacade` into the agent before evaluation runs (M8). |
| E-11 | Stored answers in history | calculations and freshness of a stored answer come back empty (no column holds them) | Add an answer snapshot column or rebuild from `calculation_result` by `calc_id`. |
| E-12 | Job types without handlers | `companyfacts_refresh` (covered by availability refresh), `integrity_check`, `retention_gc`, `eval_run`, `preflight` stay queued | Implement `retention_gc` before launch (C-3); the rest in later phases. |
| E-13 | Domicile in in-memory (development) mode | the in-memory catalogue repository has no EDGAR location codes, so `us_domiciled` is `NULL` and the default issuer list (US-domiciled only) is empty; PostgreSQL is seeded by 0016 | Seed the in-memory repository from the same reference list, or accept (development only). |
| E-14 | `filing.index_status` when the serving index changes | set to `succeeded`/`failed` by builds and activation of the serving index (BE-D-19); filings indexed only in a retired index keep `succeeded` | Decide whether activation resets filings absent from the new serving index. |
| E-15 | Where Company Facts are loaded into `financial_fact` | the availability evaluation loads the registered snapshot (BE-D-19); the F table assigns this to a `companyfacts_refresh` handler | Keep in availability (one SEC request per refresh) or move to a dedicated handler. |
| E-8 | Live smoke checks (`python -m cii.live_checks`) | not run: sandbox egress blocked SEC, Qdrant, Hugging Face and the IIT ports | Owner runs them from an allowed network (`docs/implementation/pr5-live-verification-procedure.md`). |
