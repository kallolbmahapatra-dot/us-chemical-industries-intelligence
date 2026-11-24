# AMB-08 — Qdrant Reconciliation: Owner Decision Brief (revision 12)

**Status:** Proposal package; AMB-08 is not fully resolved or approved as a whole. Owner-selected
outcomes are D01-A through D05-A, the high-level D06 dense-unit direction plus D06 investigation
directions (Option B first, minimum splitting, explicit over-limit handling), the D07 no-phrase
direction, D08-A (drafting authority only), D09-A, D10-B with keyword/E1/D1 sub-choices, D11-A1,
and D12-R. D06's detailed unit contract, D07's formal specification amendment, and D12's integration
verification, canary procedure and M1 wording remain open; the IIT BGE provider direction is owner-selected. D08-A authorizes drafting a separately versioned spec
v2.0.0 and ADR-0004 amendment note; the complete resulting text requires separate approval.
v1.0.1 remains governing until then.
**D09–D11 are owner-selected design directions only. They do not approve the proposed v2.0.0 text
or authorize implementation or live Qdrant operations.** Spec
`docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` remains the only owner-approved
Qdrant collection contract, and the PR #4/#5 validators continue enforcing it until a complete
replacement is separately approved. Nothing here edits `architecture-design/v0.9.3/`, spec
v1.0.1, ADR-0004 or ADR-0013.
**Date:** 2026-11-24 (revision 11) · **Branch:** `docs/amb08-d09-d11-owner-decisions-20261124` (review branch; parent `feat/amb08-qdrant-reconciliation`, draft PR #7) ·
**Base:** PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18` · **Reviewed against:** PR #5 head
`660f08f91a007cb23ac5d695b2fe1fdca17030e3` (read only).

| Document | Purpose |
|---|---|
| **`OWNER_DECISION_BRIEF.md`** (this file) | Concise owner view: selected directions, unresolved evidence and consequences; records owner decisions |
| `OPEN_DECISIONS.md` | The 12 decisions: binding requirements, options, M2/M3/M6/M8 matrix (§0), owner tick-boxes |
| `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` | PR #5 conformance and validator outcome (§12), data residency (§13), token budget (§7.3), rebuild classes (§9), live checks (§10) |
| `CANONICAL_PAYLOAD_PROPOSAL.md` | Proposed payload, indexes, hashes, lexical and dense configuration, invariants |
| `TRACEABILITY_MATRIX.md` | Sources, claim verdicts, findings N-01 … N-37, IIT-embedding register (52 locations) |
| `EVIDENCE_LOG.md` | Tokenizer measurement, vendor documentation and legal pages at pinned commits, PR #5 review |

**Fact classes** used below: **D** vendor-documented (read at pinned commits; not observed on your
cluster) · **L** live-cluster fact still to observe · **X** contractual or legal (your Qdrant Cloud
agreement, DPA, IIT policy, applicable law) · **R** repository · **M** measured locally ·
**I** inference.

## Owner decision on record: CII data-handling scope (D12-R, 2026-11-23)

**Decided by the owner; not a recommendation.** Full record: `OPEN_DECISIONS.md` §AMB08-D12,
"D12-R — Owner decision recorded".

* **Product scope.** CII is a publicly accessible, anonymous chatbot: no login or authentication, no
  registration, no user accounts or profiles, no account-based workflows. It primarily processes
  public SEC filings, public financial information and project-authored evaluation or technical
  material.
* **Accepted conditions, not blockers:** Qdrant Cloud storage in the selected Seoul region; US-based
  Qdrant Cloud Inference; the geographic separation between the two; normal provider-side retention
  and telemetry associated with processing public and project information.
* **Visitor-data boundary.** CII does not intentionally request or collect personal information; the
  interface briefly advises visitors not to submit sensitive, personal or confidential information;
  no user identity, account, profile or consent-management infrastructure is introduced for this MVP;
  arbitrary visitor-submitted information is not represented as guaranteed confidential.
* **Not approval gates or architecture blockers for the capstone:** data residency or geographic
  processing restrictions for public or project data; provider retention of public SEC or
  project-authored information; enterprise-grade privacy architecture; authentication, user identity
  or account-management infrastructure; a broad security review of the Qdrant deployment.
* **Limit.** Applicable legal, institutional or provider requirements still apply if a concrete
  requirement is subsequently identified. Speculative concerns do not reopen this decision.

Effect: B-USERS's residency precondition is met (§9); the residency material in §4 and in
`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §13 is the factual record the decision was made on, not a
list of open items. This decision changes no proposed schema, payload, index, collection name,
embedding, chunking or retrieval choice.

## Owner decision on record: AMB08-D01 Option A (2026-11-24)

**Decided by the owner; not a recommendation.** The payload status field is `doc_status`, with
the allow-listed retrieval predicate `doc_status == active` and the values `active`,
`withdrawn`, and `superseded`. Unknown or missing values must fail closed. SEC-deleted filings
remain excluded from retrieval while their artifacts are retained, and points are upserted only
after validation. Withdrawal is a reversible payload status update and does not require re-embedding;
quarantine reasons remain authoritative in PostgreSQL rather than adding a separate Qdrant status.
The required enum registration and payload-contract change must be included in the separately
reviewed v2.0.0 amendment. Spec v1.0.1 remains governing until that complete amendment is separately
approved. L-10 (missing-key equality-filter behaviour) remains unverified and is not waived by this
decision.

**Additional owner direction — visitor-data retention (2026-11-24).** Because the MVP has no login,
registration, user accounts, or account-based workflows, it does not need long-term retention of
visitor-specific session, conversation, or query data for account continuity or cross-device
recovery. Keep such visitor data only for the minimum operational period justified by a concrete
product or technical need; do not introduce long-term user-history storage. This direction does not
set exact retention durations, change retention of public SEC filings or project-authored artifacts,
or resolve the separate M8 retention/persistence decisions (including D-24/D-28). It does not alter
the D12-R acceptance of normal provider-side retention and telemetry for public and project
information.

## Owner decision on record: AMB08-D02 Option A (2026-11-24)

**Decided by the owner; not a recommendation.** Store SEC filing date and report-period end as
integer `YYYYMMDD` values in `filing_date_int` and `report_period_end_int`, with integer range
indexes. The application/UI formats the integer as a readable date only at the presentation
boundary (for example, `20260331` → `31 Mar 2026`); the stored and indexed value remains an
integer. This preserves calendar-date semantics without introducing a UTC-midnight pseudo-instant.
A null report-period end remains an absent key and must not match a range filter. This decision is
about SEC `filingDate` and `reportDate`, not an ingestion `updated_at` timestamp or a separate
“last updated” metadata field.

The decision is documentation-only. Corresponding validator and fixture changes belong in the
separately reviewed v2.0.0 amendment; spec v1.0.1 governs until that amendment is separately
approved. L-05 (index read-back shape) and L-10 (absent-key range behaviour) remain live evidence
gates.

## Owner decision on record: AMB08-D03 Option A (2026-11-24)

**Decided by the owner; not a recommendation.** Use `payload.v1` for each Qdrant point's
`payload_schema_version` and the non-null `index_manifest.payload_schema_version`. The proposed
canonical payload table in `CANONICAL_PAYLOAD_PROPOSAL.md` supersedes H §4.2; the separately
approved amendment must enumerate the differences. Incorporate the useful improvements into this
first materialized `payload.v1` schema rather than introducing `payload.v2` merely to distinguish
the new canonical table from the older H table.

**Repository version audit (2026-11-24).** The owner-approved Qdrant collection specification
`qdrant-dev-collection-spec.v1.0.1.md` exists; its predecessor v1.0.0 is retained as superseded
history. No Qdrant spec v2.0.0 file exists; D08-A authorizes drafting it, not treating it as approved.
`payload.v2` is only an unselected proposal option, not an implemented schema. The separate
`2.0.0` in PR #5's `schemas/contracts.json` and `cii/contracts/__init__.py` is the application
contract-package version, not a Qdrant payload or collection-spec version. The v1.0.1 spec's
`payload_schema_version = 1.0.1` conflates the collection-spec label with the payload-schema
identifier; the architecture/data-model references and F §7 use the `payload.v1` convention.
No payload model or materialized point currently creates a compatibility migration.

This is documentation-only. The v1.0.1 specification remains governing until the complete v2.0.0
amendment is separately approved. No payload model, JSON Schema snapshot, manifest writer,
validator or collection is changed by this decision.

## Owner decision on record: AMB08-D04 Option A (2026-11-24)

**Decided by the owner; not a recommendation.** Use the canonical `chunk_id` directly as the
Qdrant `point_id` (`point_id = chunk_id`). The existing deterministic UUIDv5 `chunk_id` remains
unchanged and is shared across PostgreSQL, Qdrant, `chunk_index_entry` and `RetrievedChunk`.
Do not introduce a second `NS_POINT` namespace, manifest column or `chunk_id` payload index.
This follows C §2.2, H §4.1, A10 decision 3 and E's data-model intent; the conflicting S §4
mapping is to be reconciled only in the separately reviewed collection-spec amendment.

This is documentation-only. Spec v1.0.1 remains governing until the complete v2.0.0 amendment is
separately approved. No upsert mapper, index, schema or test vector was changed. L-07 remains a
minor live evidence check for the canonical UUID representation returned by Qdrant.

## 1. Bottom line

1. **The conflict is real.** Spec v1.0.1 cannot represent a co-registrant filing (one `issuer_id`),
   cannot serve citation rule V5 for C2/C3 chunks (it stores no verbatim text), and its single
   collection cannot host the three M6 chunker experiments.
2. **D08-A is now the owner's selected direction (2026-11-24):** draft an amendment of the spec
   (v2.0.0) and a corresponding ADR-0004 note for separate approval. This records authority to draft,
   not approval of the drafted text. Until that text is separately approved, v1.0.1 governs every
   collection and nothing in this package may be implemented as if v2.0.0 were in force.
3. **PR #5 at `660f08f`** implements no payload model yet; its v1.0.1 validator would fail a collection
   built to the proposal (7 failures, at least 2 under any option combination). That is expected and
   correct; the validator is replaced only after an amendment is approved (§2).
4. **D07's owner-selected direction (drop phrase matching) departs from the approved spec** and
   needs an explicit amendment (§3).
5. **Data handling (decided by the owner, D12-R):** stored points stay in the Seoul cluster,
   free-model inference runs in the US and telemetry and logs go to Qdrant's US management plane.
   You accepted these conditions and normal provider retention for public and project information;
   they are not blockers. The interface advises visitors not to submit sensitive information (owner
   decision section above; §4).
6. **Dense-unit planning:** the owner directs minimum splitting and explicit over-limit handling; the accepted BGE budget, tokenizer provenance, table policy and actual corpus distributions still require M3 evidence (§6).
7. **`fiscal_year` (D11-A1, owner-selected):** the rule makes no issuer-level assumption beyond
   the filing's own header; the header-FYE semantics inference still requires M3 verification (§7).
8. **D09–D11:** the owner has selected the text placement, filter-driven index set and sub-choices,
   and header-derived fiscal-year rule. The related L-05/L-08/L-11 and M3/L-10 evidence gates remain
   open; the decisions do not authorize implementation.

## 2. Review against PR #5 at `660f08f`

| Area | PR #5 implementation | Proposal | Result |
|---|---|---|---|
| Dense vector, model, lexical mode | PR #5 snapshot: `dense`, 384, Cosine, historical `intfloat/multilingual-e5-small`, `qdrant_fulltext_bm25` | historical PR #5 snapshot | **Historical match only**; new generation uses owner-selected IIT BGE and requires a new dense generation/full re-embedding |
| Collection name | allowlist `cii_[a-z0-9]+(?:_[a-z0-9]+)*`, ≤ 64; default `cii_dev_v1` | **OWNER-SELECTED D05-A:** `cii_prod_{index_id}`, canary/smoke `cii_prod_canary_{purpose}_{generation}` | **Pattern-compatible**; `CII_ENVIRONMENT=production` maps to `prod`; default changes only after the separately approved spec amendment |
| Identifier formats | `CIK`, `Accession`, `Sha256`, `ArchiveUrl`, `IndexId` | same formats | **Match** |
| Payload model, status enum, UUIDv5 `chunk_id`, retrieval contracts | not implemented | proposed | Nothing to conflict with yet (M6 work) |
| Index requirements | `chunk_id`, `cik`, `accession_number`, `form`, `section`, `document_status` keyword; `filing_date` datetime; `report_period_end` optional | 11 filter-driven indexes (D10-B), integer dates (D02-A) | **Mismatch**: 6 failures + 1 warning; only `accession_number` matches |
| `lexical_text` parameters | `word`, `lowercase`, **`phrase_matching` true**, BM25; stemmer and stopwords not checked | stemmer + stopwords, no phrase matching (D07-B) | **Mismatch** on phrase matching (1 failure); stemmer/stopwords unverifiable |
| Payload contents | never read by the validator | 26 fields | 17 of 26 fields invisible to the validator |

**Outcome:** 7 failures and 1 warning with every recommended option; at least 2 failures (`cik`,
`section`) under any option, because the issuer list (R1) and the section code (R5) follow from
binding requirements. One more latent risk: the validator demands `lowercase` and
`phrase_matching` to be present as `true` in the read-back; if the live read-back omits defaults, it
would fail even a v1.0.1 collection (N-33, L-01). Detail: analysis §12.

## 3. What needs an explicit amendment

* **D08 (authority).** Choosing A authorises *drafting* spec v2.0.0 and an ADR-0004 note; the draft
  binds only after a separate approval of its text. Until then the authority is unchanged: spec
  v1.0.1 governs, the validators stay, and you may still create a v1.0.1 collection once its §9
  gates pass (this package recommends against it until the decisions are taken).
* **D07 (phrase matching).** Option B departs from spec v1.0.1 §2 L31 ("Phrase matching | `true`")
  and its preflight gate (§9 L194). It **requires an explicit, owner-approved amendment** before any
  collection omits phrase matching. Option A needs no amendment for this parameter.
* **Every other departure from v1.0.1** needs the same amendment (R14): point ID, `issuer_ids`/`ciks`,
  `section_code`, `doc_status`, integer dates, schema-version string, collection name, index set,
  added fields (`text`, `text_sha256`, `normalized_artifact_id`, …), stemmer and stopwords.

## 4. Data residency

**Decided by the owner (D12-R, 2026-11-23; section "Owner decision on record" above).** The table
records the facts the decision was made on; the items marked X are accepted conditions or are
revisited only if a concrete legal, institutional or provider requirement is identified. None is an
open owner action or gate.

| Item | What is known | Class |
|---|---|---|
| Seoul cluster | cluster in AWS `ap-northeast-2` (owner-reported, A4 L12); "data in Qdrant clusters stored only in the cluster's deployment region" (LG-3) | R / D; confirm in the console (O-3, L) |
| Free Cloud Inference | inference runs in the US for non-EU clusters; "free models are hosted in the US region only" (CI-9) | D |
| Provider-managed processing | upserts and long inputs use "a dedicated remote inference service"; short queries "in the same network as the cluster" — which applies to a free model is not stated (CI-8 vs CI-9) | D (conflict) → L / X |
| Retention and logging | input "not stored" in the collection (CI-6); retention and logging by the inference service and sub-processors not documented; telemetry and logs pushed to Qdrant's US management plane (LG-4); no audit log on the free tier (LG-6) | D / **X** |
| Binding terms | Cloud terms, Cloud privacy policy and DPA are at `cloud.qdrant.io` (LG-1) and were **not** read; published website terms cover the website only (LG-2) | **X** |
| Cross-region transfer | SEC public text goes to the US for embedding (allowed by A4 decision 7); user query text may contain personal data (K L18) and may go to the US | D / I; law **X** |
| Required region | none beyond the accepted Seoul storage and US inference | owner decision D12-R |

**Alternatives assessed before the decision** (analysis §13.4; none is required now): **R-a** Cloud
Inference for public SEC text and project-authored queries now, user queries only after terms review and only redacted; **R-b** user queries embedded
locally (same model, FastEmbed) while SEC text uses Cloud Inference (needs a vector-equivalence
test); **R-c** all embedding local (A4 fallback; amends A4 decision 2); **R-d** EU cluster with a paid
model (only if the required region is the EU; changes model and D-15). Telemetry reaches the US under
every Managed Cloud option.

**Outcome.** Your decision is the confirmation of region, retention and terms that spec §8 L182 and
ADR-0004 L46/L60 ask for, for CII's data classes (public SEC and financial information,
project-authored material, anonymous visitor queries under the visitor-data boundary). Visitor
queries use the same Cloud Inference path; R13 is satisfied and B-USERS's residency precondition is
met. Obtaining the Cloud terms, DPA or sub-processor list and confirming IIT policy are no longer
owner actions. This brief gives no legal advice.

## 5. Three kinds of facts

| Class | Established | Still open |
|---|---|---|
| **Vendor-documented (D)** | Historical Qdrant Cloud Inference/E5 facts: Document input, E5 prefixes, truncation and US free-model hosting; Qdrant BM25/full-text configuration facts remain relevant | Historical E5 facts do not define the IIT BGE path; target Qdrant version/API conformance remains to be tested |
| **Live cluster (L)** | — (no cluster contacted) | L-01 read-back shape; L-02 stemmer/stopwords on 1.20.2; L-04 BM25 drift; L-05 index read-backs; L-06 context window, prefix counting, tokenizer identity, determinism; L-07; L-08; L-09; L-10 absent keys; L-11 capacity; existence of collections (O-1) |
| **Owner data-handling acceptance** | D12-R covers Qdrant Seoul storage and the previously selected US Cloud Inference path. Separately, owner accepts IIT BGE service retention/logging and data handling, including retention of submitted text | IIT physical processing region is not established by either acceptance; no independent legal or regional audit is claimed |

## 6. Embedding model and dense-unit sizing: current owner direction and open M3 work

**Owner-selected provider direction (2026-11-24):** IIT BGE-small-en-v1.5 is the dense embedding model. The owner confirms it is the same BAAI bge-small-en-v1.5 model and that the IIT embedding service's operational/API behaviour matches the Qdrant embedding-service contract. The supplied quickstart states 384 dimensions, a 512-model-token input limit and batches up to 16 texts. These confirmations supersede the earlier E5/XLM-R tokenizer/provider assumptions for the new dense generation.

**Historical evidence only:** the earlier XLM-R/E5 tokenizer measurements, E5 passage/query prefix counts, 508-token arithmetic and 500-token working-budget proposal describe the former multilingual-e5-small/Qdrant Cloud Inference path. They are not BGE measurements and are not an approved D06 cap. Do not use those figures to serialize or size BGE inputs.

**Owner-directed investigation scope (2026-11-24; not final D06 approval):** investigate Option B multivector/MaxSim first; retain Option A named slots as fallback; do not pursue Option C under D04-A absent a separate owner decision. Use minimum splitting—keep one unit when the complete serialized input fits, split only when necessary. Use explicit reason-coded over-limit/dense-exclusion handling; do not silently truncate or drop content. Whether lexical availability suffices and the generation-level completeness rule remain open.

**Still open under D06:** detailed serialization, planner/identity, accepted unit budget, tokenizer provenance, table/header/fragmentation policy, physical-layout final approval, score aggregation, completeness/readiness and capacity. M3 must measure actual CII corpus distributions using the complete candidate BGE serialization. The quickstart's 512-token maximum is a provider limit, not an owner-selected 500-token cap or automatic unit-size decision.

**Implementation boundary:** the owner-selected provider direction does not select a D06 physical layout or authorize implementation, embedding calls, collection creation or upserts. Spec v1.0.1 remains governing until the full v2.0.0 amendment is separately approved.
## 7. `fiscal_year`: assumption check

Rule A1 uses only the filing's own data: form (10-K/10-Q only; 8-K, exhibits and transition reports
→ null), `report_date`, and the fiscal-year end in the filing's verified SEC header for each
catalogued filer. It assumes no December year-end, no constant fiscal year-end across years and no
shared year-end for co-registrants (any disagreement → null). Its `reportDate` semantics are the ones
G and H already use. **One inference** remains: that the header's fiscal-year end is the value at
filing (the repository calls header SIC "at filing" but does not say so for the year-end, and SEC can
change header pages). It is to be checked on recorded headers at M3; if the header changes, the value
is recomputed. The label is CII's C §4 label, not the issuer's own name for the year (52/53-week years
ending in early January differ). Options A2, A1-R and B would add issuer-level assumptions and are not
the default. No new canonical source is created.

## Owner decision on record: AMB08-D05 Option A (2026-11-24)

**Decided by the owner; not a recommendation.** CII has one environment only: production. All
development, validation, tests and experiments are performed in that production environment.
Accordingly, `CII_ENVIRONMENT=production` maps to the collection-name segment `prod`; there are
no separate `dev`, `ci`, `local`, `test` or `staging` Qdrant environments.

Use `cii_prod_{index_id}` for every manifest-tracked collection, including the serving index and
each independently built experiment index. Reserve
`cii_prod_canary_{purpose}_{generation}` for canary/smoke collections outside
`index_manifest`. Environment is not part of `index_id`. Preserve one collection per chunker/index
and per-index rollback.

**Testing isolation is mandatory.** Running tests in the production environment does not mean
writing test points into the serving collection. Each experiment index has its own collection and
manifest identity; test and smoke collections remain separate. This decision does not authorize
live collection creation, embeddings, upserts, destructive testing or production data mutation.
Use synthetic or otherwise explicitly approved test inputs. L-09 (name constraints, collection
count/capacity and free-tier limits) must be checked, with cost and cleanup/retirement controls,
before collection creation.

**Implementation boundary.** Documentation only. Spec v1.0.1 remains governing until the complete
v2.0.0 amendment is separately approved. No config, validator, manifest writer, collection or test
implementation was changed.

## Owner decision on record: AMB08-D09 Option A (2026-11-24)

**Decided by the owner; not a recommendation.** Store both the verbatim canonical chunk
`text` and the separately prepared `lexical_text` in the Qdrant payload. Citation evidence and
quote excerpts use verbatim `text`; `lexical_text` is not an evidence source. The expected
payload-size increase (approximately 2× text bytes) remains subject to L-11 capacity measurement.

**Implementation boundary.** Documentation decision only. This does not amend spec v1.0.1 or
authorize payload writer/reader, validator, index or collection changes. The selection becomes
part of the governing collection contract only through the separately reviewed and owner-approved
v2.0.0 amendment. L-11 remains open.

## Owner decision on record: AMB08-D10 Option B and sub-choices (2026-11-24)

**Decided by the owner; not a recommendation.** Use the filter-driven 11-index set. The
`issuer_ids` index type is `keyword`; omit provenance echoes E1
(`source_artifact_id`, `source_sha256`, `parser_version`, `embedding_model`)); keep
`section_title` and `heading_path` inside `locator` only (D1). `normalized_artifact_id`
remains required for locator offsets and the Recall@k match key.

**Implementation boundary.** Documentation decision only. The PR #4/#5 validators, fixtures,
index creation and collections are unchanged. The selected index set becomes binding only through
the separately reviewed and owner-approved v2.0.0 amendment. L-05, L-08 and L-11 remain open.

## Owner decision on record: AMB08-D11 Option A1 (2026-11-24)

**Decided by the owner; not a recommendation.** Derive `fiscal_year` from the filing's
verified-header `fiscal_year_end_mmdd`, `report_date` and form using rule A1 in
`OPEN_DECISIONS.md`. Only 10-K/10-Q families receive a value. Transition reports, non-periodic
forms, missing or invalid inputs, inconsistent co-registrant year-ends and ambiguous 52/53-week
cases produce null (the payload key is absent). Recompute the derived value when the verified
header inputs change. No new canonical PostgreSQL source is introduced.

**Implementation boundary.** Documentation decision only. The derivation function, tests, payload
writer, validator and index are not changed. The rule enters the governing collection contract only
through the separately reviewed and owner-approved v2.0.0 amendment. The M3 header-FYE semantics
check and L-10 absent-key behaviour remain evidence gates.

## 8. Decisions (D01–D11 selected directions at recorded scope; D06 details and D12 implementation choices remain open)

| ID | Decision | Owner-selected direction / recommended default | Unresolved evidence | Consequences | Gate |
|---|---|---|---|---|---|
| D01 | Status enum | **A** `active/withdrawn/superseded`, `doc_status`, allow-list | L-10 | One enum registration; cheap status flips; renames S's field (amendment) | B-CREATE |
| D02 | Date encoding | **A** integer `YYYYMMDD` | L-05, L-10 | No time-zone pseudo-instants; replaces S's datetime index (amendment) | B-CREATE |
| D03 | Schema version | **OWNER-SELECTED A:** `payload.v1`; canonical payload table supersedes H §4.2 | none | First materialized schema; keep collection-spec and application-package versions separate | B-CREATE |
| D04 | Point ID | **OWNER-SELECTED A:** `point_id = chunk_id` | L-07 (minor) | One canonical identity; no second namespace or payload index; S §4 mapping reconciled in amendment | B-CREATE, B-BUILD |
| D05 | **OWNER-SELECTED A:** production-only `cii_prod_{index_id}`; canary/smoke `cii_prod_canary_{purpose}_{generation}` | L-09 | One production environment; tests/experiments isolated by collection, not in serving collection; `CII_ENVIRONMENT=production` maps to `prod` | B-CREATE |
| D06 | Dense-unit contract and sizing | **OWNER-SELECTED PROVIDER:** IIT BGE-small-en-v1.5. **OWNER-DIRECTED INVESTIGATION:** Option B first; minimum splitting; explicit reason-coded over-limit handling | Final physical layout, serialization, tokenizer/budget, table policy, lexical-only eligibility, completeness/readiness, score aggregation and capacity remain open | Offline B-first MaxSim conformance and M3 corpus measurements; no E5/XLM-R measurements or 500-token working cap carry forward | B-M3, B-BUILD |
| D07 | BM25 index | **B** stemmer + stopwords + BM25, no phrase matching | L-01, L-02, L-04, L-11 | **Departs from approved spec §2 L31: explicit amendment required**; adding phrase matching later rebuilds the index | B-CREATE, B-FREEZE |
| D08 | Authority and vehicle | **A** draft v2.0.0 + ADR-0004 note for approval | O-1 | Two steps: direction now, text approval later; v1.0.1 governs meanwhile | B-CREATE |
| D09 | Citation text | **OWNER-SELECTED A:** store verbatim `text` and `lexical_text` | L-11 | V5 evidence in every result; about 2× payload text (amendment adds the field) | B-CREATE |
| D10 | Index set | **OWNER-SELECTED B:** 11 filter-driven indexes; `issuer_ids` keyword; E1; D1; `normalized_artifact_id` required | L-05, L-08, L-11 | Every index has a consumer; replaces S §5's list (amendment); validator changes only after approval | B-CREATE |
| D11 | `fiscal_year` | **OWNER-SELECTED A1:** derive from verified-header FYE, form and `report_date` | M3 header check; L-10 | No new source; nulls for 8-K, transitions, mixed year-ends, ambiguous 52/53-week cases | B-BUILD |
| D12 | Embedding provider/store boundary, canary, residency | Owner-selected IIT BGE `EmbeddingProvider` supplies vectors; Qdrant `VectorStore` stores/searches raw vectors; chat client separate; CI uses fake embeddings. D12-R remains Qdrant-only; IIT retention/logging acceptance is separate and IIT region is unverified | L-06 rewritten for IIT integration; canary procedure and M1 wording | New dense generation/full re-embedding; no E5/BGE mixing; no live call/canary without separate authorization | B-BUILD, B-M1 |

Full matrix with alternatives and M2/M3/M6/M8 impact: `OPEN_DECISIONS.md` §0. D09–D11's
owner selections do not close their listed evidence gates or authorize implementation.

## 9. Gates

| Gate | Decisions |
|---|---|
| **B-M3** (soft: re-chunking only) | D06 |
| **B-CREATE** | D01, D02, D03, D04, D05, D07, D08, D09, D10 |
| **B-BUILD** | D04, D06, D11, D12 |
| **B-FREEZE** | D07 |
| **B-M1** | D12 |
| **B-USERS** | none open: residency precondition met by your D12-R decision; visitor advisory expected before first user-facing use |

M2, M4 and M5 are not blocked. Any collection also needs the approved amendment (R14) and the
separately authorised canary step for the live items.

## 10. Owner actions

1. **Read-only, on your machine:** O-1 list collections; O-2 read the smoke collection if it exists;
   O-3 server version, cluster region and limits, and the context window the console shows for the
   model.
2. **Documents to obtain:** none for data handling (owner decision D12-R). The Cloud terms, DPA,
   sub-processor list and IIT policy are revisited only if a concrete requirement is identified.
3. **Read-only evidence still needed:** L-09 collection-name constraints, collection-count/capacity limits and current cluster version/limits. The environment mapping is settled as `production` → `prod`.
4. **Decisions:** D09–D11 are recorded as owner-selected on 2026-11-24. D06's provider is now owner-selected as IIT BGE-small-en-v1.5, with operational/API equivalence to Qdrant confirmed by the owner; D06's detailed dense-unit contract remains open. D12's port/canary/M1 wording remains open; D07's no-phrase direction needs formal amendment text. D08's v2.0.0 and ADR-0004 amendment drafts require separate approval.

## 11. Boundaries kept

No live Qdrant, IIT, SEC or Supabase contact; no credentials; no collection, point or embedding;
no edit to the sealed package, spec v1.0.1, ADR-0004 or ADR-0013; PR #4 and PR #5 read only; no
decision made by the architect (the D12-R record documents the owner's own decision). Only public documentation, the vendor's public documentation repository and package
registries were read (`EVIDENCE_LOG.md` E5). Object-ID attestation: `TRACEABILITY_MATRIX.md` §10.
