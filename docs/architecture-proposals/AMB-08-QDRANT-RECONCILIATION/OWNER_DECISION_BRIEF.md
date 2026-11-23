# AMB-08 — Qdrant Architecture Reconciliation: Owner Decision Brief

**Status:** PROPOSAL — an owner decision package, **not** an approved architecture change.
**AMB-08 is not resolved by this document.** No decision below is made on the owner's behalf; every
"Recommended" entry is a recommendation. Nothing here edits `architecture-design/v0.9.3/`, replaces
`docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`, or changes ADR-0004 (Qdrant) or ADR-0013.
**Date:** 2026-11-23 · **Branch:** `feat/amb08-qdrant-reconciliation` · **Base:** PR #4 head
`47e765825ac221908fbcca6b86c3d37f1fa25f18` (`feat/d39-qdrant-cloud-retrieval-decision`).
**Reference:** PR #5 head `84b9cc79d575370920902d2d01653b15a4332e4c` (read only).

| Document | Purpose |
|---|---|
| **`OWNER_DECISION_BRIEF.md`** (this file) | What was found, what is recommended, what you must decide, what blocks M6 |
| `OPEN_DECISIONS.md` | The 12 decisions `AMB08-D01 … D12`: options, consequences, recommendation, delay impact, M6 impact, owner tick-boxes |
| `CANONICAL_PAYLOAD_PROPOSAL.md` | The complete recommended payload table, filters, indexes, hash semantics, invariants, example |
| `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` | Compatibility with every artifact, point-ID/issuer/citation/BM25/embedding analyses, versioning, rebuild and migration, live-verification plan |
| `TRACEABILITY_MATRIX.md` | Source inventory, verdict on each claim of the existing AMB-08 proposal, requirement tracing, register of outdated IIT-embedding text |

## 1. Bottom line

1. **The conflict is real.** The owner-approved Qdrant collection spec v1.0.1 ("S") and the sealed
   architecture (conventions, data model, contracts, retrieval design, ADR-0010) define incompatible
   point IDs, issuer scope, payload names and types, text/hash semantics, status and date
   representations, collection names, indexes and lexical configuration.
2. **Three differences are hard incompatibilities, not naming choices:** a single `issuer_id` cannot
   represent a co-registrant filing that `RetrievalFilters.issuer_ids` must find from either issuer;
   S's text hash (of the lexical text) cannot serve citation rule V5 for C2/C3 chunks; and one
   collection `cii_dev_v1` cannot host the three chunker experiments M6 compares.
3. **Recommended direction:** align S to the architecture, not the reverse, through a new spec
   v2.0.0 plus a short ADR-0004 amendment note, leaving the sealed package untouched. Nothing in the
   repository shows a collection or point created under S (the owner can confirm with a read-only
   list), so aligning costs no rebuild.
4. **Twelve decisions** are needed; each has a recommendation. Accepting them all yields the
   canonical design in §3.
5. **M6:** none of the decisions blocks M2, M4 or M5. `D06` (what text is embedded) constrains the M3
   chunkers; the rest must close before the first experiment collection or manifest row is created;
   `D07` must also close before the retrieval freeze (§5).
6. **Not verified here:** Qdrant behaviour on the live 1.20.2 server, and the vendor documentation —
   the documentation host did not resolve from this session. Eleven items (L-01 … L-11) need live
   verification; three read-only owner actions can settle part of them (§6).

## 2. What was verified, and how

**Sources read:** PR #4 (head `47e7658`) and PR #5 (head `84b9cc7`) and their code, tests and
fixtures; the existing AMB-08 proposal and PR #5's ambiguity register; spec v1.0.1 (and v1.0.0);
ADR-0004 (Qdrant); sealed conventions, data model (E), contracts (F), ingestion lifecycle (G),
retrieval design (H), evaluation (L), test strategy (N), milestones (O), security (K), registers,
ADR-0010 and ADR-0013, `chunking_experiments` and `integration_preflight` specs, baseline `docs/`
files, evaluation datasets (searched: no Qdrant/payload dependency). Full inventory:
`TRACEABILITY_MATRIX.md` §1.

**The existing AMB-08 proposal was not relied on.** Each of its 33 claims was re-checked against the
sources (`TRACEABILITY_MATRIX.md` §3):

| Verdict | Count | Meaning |
|---|---|---|
| Confirmed (C) | 14 | Holds as stated |
| Confirmed with nuance or refinement (CN) | 17 | Holds; precision added |
| Overstated (O) | 2 | **PC-09** "S cannot satisfy V4" — V4 compares with registry-derived URLs, so payload URLs are a convenience; **PC-30** "could not be migrated in place" — only a point-ID change forces new points |
| Rejected outright | 0 | — |

**Twelve findings are new** (`TRACEABILITY_MATRIX.md` §4). The ones that change the decisions:

* **N-01** S requires the point-ID namespace to be recorded in the index manifest; the data model has no
  column for it.
* **N-02** `fiscal_year` has no canonical stored source anywhere (rule needed: D11).
* **N-03** S's `text_hash` equals the data model's `embed_text_sha256`, **not** `text_sha256` — the hash
  reconciles by renaming, and V5 stays on `text_sha256`.
* **N-04** The exact embedded-string serialization is unspecified, and it is produced at **M3**, not M6.
* **N-05** E5-small's 512-token limit puts the chunk-size cap near 409 estimated tokens, below the
  nominal C1 (512) and C2 (800) targets.
* **N-07** Five fields H indexes have no filter consumer; a filter-driven set needs 11 indexes, not 16.
* **N-10** The ADR-0004 smoke collection, if it still exists, may already answer the BM25 read-back
  question (AMB-17) with a read-only request.
* **N-11** Text assuming IIT embeddings survives in **28 locations across 20 files**; ADR-0004
  supersedes only 3 baseline files.

## 3. Recommended canonical design (all items remain subject to your decision)

| # | Area | Recommended canonical | Basis | Status |
|---|---|---|---|---|
| 1 | Point identity | `point_id = chunk_id` (deterministic UUIDv5) | C §2.2 L61; H §4.1 L98; A10 L13; E L1156 | **OPEN D04** (Rec A) |
| 2 | Payload schema | H's `payload.v1` with corrections: `accession_number`; added `normalized_artifact_id`, `embed_text_sha256`; 26 fields (`CANONICAL_PAYLOAD_PROPOSAL.md` §3) | H §4.2; F; E | **OPEN D03, D09, D10** |
| 3 | Multi-issuer support | `issuer_ids` + `ciks` lists, MatchAny, ≥ 1; `issuer_id`/`cik` retired | F L771; H §4.3; `RET-I-06`, `IDX-U-07` | Settled by requirement; ratify with D08 |
| 4 | Citation evidence | Store **both** verbatim `text` (no header) and `lexical_text` (= embedded text); never quote `lexical_text` | H §2.1 L61, §4.2; V5 | **OPEN D09** (Rec A) |
| 5 | Hash semantics | `text_sha256` → V5; `embed_text_sha256` → lexical/embedded text (S's `text_hash`); `source_sha256` = original bytes, optional echo | E L992–993; H L217 | Settled; naming ratified D08 |
| 6 | Filing/report dates | integer `YYYYMMDD` (`filing_date_int`, `report_period_end_int`) | H L113; C L245–246 | **OPEN D02** (Rec A) |
| 7 | Status enum | `{active, withdrawn, superseded}`, field `doc_status`, allow-list filter `== active`; register the enum in conventions | H L119, L128; G L589 | **OPEN D01** (Rec A) |
| 8 | Collection naming | `cii_{env}_{index_id}`, three-segment `index_id`; reserved canary prefix; define `chunker_short`, `index_version` | C L66, L274; H §4.1, §4.5 | **OPEN D05** (Rec A) |
| 9 | Required payload indexes | 11, filter-driven: `issuer_ids`, `form_family`, `is_amendment`, filing-date field, report-period field, `fiscal_year`, `section_code`, `content_type`, `accession_number`, status field, `lexical_text` (text/BM25) | F L770–777; S §5 principle | **OPEN D10** (Rec B) |
| 10 | Dense embedding | Qdrant Cloud Inference, `intfloat/multilingual-e5-small`; named vector `dense`; 384; Cosine; caller sends `embed_text` and raw query, **no** manual prefix | A4 L28; S §2, §6 | Approved direction (R, prefix claim V); format **OPEN D06**; port **OPEN D12** |
| 11 | BM25 | `qdrant_fulltext_bm25` on `lexical_text`: `word`, lowercase, English Snowball stemmer, English stopwords, BM25 scoring, phrase matching *if* live-verified; scoring serialization taken from the live read-back | H L95; A10 L15; S L29–32 | **OPEN D07** (Rec A, conditional) |
| 12 | Schema versioning | `payload_schema_version` string on every point and in `index_manifest`; version axes in `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §8 | E L1137; F §7 | **OPEN D03** (Rec `payload.v1`) |
| 13 | Rebuild/migration | New collection per non-additive change; no migration needed today; in-place only for payload-only changes | A4 L31; G §9.4; H §4.4 | Rec; scenarios §9 of the analysis |

## 4. Decisions required

Full text, options and consequences: `OPEN_DECISIONS.md`. "Blocks" tags are defined in §5.

| ID | Decision | Recommended | If delayed, what breaks | Blocks M6? |
|---|---|---|---|---|
| D01 | Status enum | **A** `{active, withdrawn, superseded}`, `doc_status` | enum, `PayloadV1`, always-on status filter and its index cannot be written | Yes · B-CREATE |
| D02 | Date representation | **A** integer `YYYYMMDD` | date indexes and filter translator undefined; indexes must exist before bulk upsert | Yes · B-CREATE |
| D03 | Payload schema version | **A** `payload.v1` + explicit supersession of H §4.2 | `index_manifest.payload_schema_version` is `NOT NULL`: no manifest, no collection | Yes · B-CREATE |
| D04 | Point-ID rule | **A** `point_id = chunk_id` | required-index set (`chunk_id`), upsert mapper, `CT-03` vectors undecided | Yes · B-CREATE |
| D05 | Collection naming | **A** `cii_{env}_{index_id}` + canary prefix | `index_manifest.qdrant_collection` unwritable; config default stays inconsistent | Yes · B-CREATE |
| D06 | Embedding input format | **A** H-literal, fixed serialization, no caller prefix | M3 chunk sets cannot freeze `embed_text`; no first embedding | Yes · **B-M3**, B-BUILD |
| D07 | BM25 phrase matching and scoring | **A** full config, conditional on live check | text-index request unwritable; `lexical_config_hash` cannot freeze | Yes · B-CREATE, B-FREEZE |
| D08 | Authority and amendment vehicle | **A** spec v2.0.0 + ADR-0004 note; sealed package untouched | every other decision lacks a home document | Yes (root) · B-CREATE |
| D09 | Citation-text placement | **A** store `text` and `lexical_text` | payload and sizing cannot be fixed; V5 input undefined | Yes · B-CREATE |
| D10 | Index set and provenance echoes | **B** 11 indexes; store `normalized_artifact_id`; omit S's four echoes; display fields in `locator` | indexes cannot be created before ingestion; sizing impossible | Yes · B-CREATE |
| D11 | `fiscal_year` rule | **A** derive at index time; null when ambiguous | value cannot be computed; `fiscal_years` filter unimplementable | Yes · B-BUILD |
| D12 | Embedding port, canary, amendment of IIT text | **A** Document-aware `VectorStore`; canary from a canary collection | `embedding_canary_hash NOT NULL` cannot be produced; M1 exit text contradicts the approved direction | Yes · B-BUILD · B-M1 |

**Quick reply:** "accept all recommendations" or list the decisions you override (and, for D05, the
environment mapping `dev` ↔ the implemented env value; for D06, the `SEP` string; for D10, the three
sub-choices). Suggested order: D08 → D01–D05, D09–D11 → D06, D07, D12.

## 5. What blocks M6

| Gate point | Meaning | Decisions |
|---|---|---|
| **B-M3** | before M3 chunker output (`ChunkText.embed_text`) is final | D06 |
| **B-CREATE** | before the first collection or `index_manifest` row (first M6 experiment index) | D01, D02, D03, D04, D05, D07, D08, D09, D10 |
| **B-BUILD** | before the first embedding or upsert | D06, D11, D12 |
| **B-FREEZE** | before the retrieval freeze | D07 (`lexical_config_hash`) |
| **B-M1** | wording of the M1 exit criterion | D12 (N §7 L87 requires "IIT chat + embeddings reachable") |

* **Not blocked:** M2 (catalogue), M4 (availability/XBRL), M5 (corpus freeze with no index; O §3).
* **M1:** no AMB-08 decision blocks M1 *code*; only the exit-criterion wording conflicts (D12).
* **After the owner decides:** the remaining blockers are the live items L-01 … L-11, which need a
  separately authorised canary step (§6). M6 experiment indexes cannot be created until both are done.
* **Capacity** is a separate M6 gate (D-15, H §4.6, stop-the-line O §4): the free tier (1 GiB RAM,
  4 GB disk) must hold the text index, payload text and a rollback copy; unmeasured.

## 6. Evidence boundaries

**Evidence levels** used throughout: **R** repo-recorded; **V** vendor claim cited by a repo
document, not re-verified; **L** needs live Qdrant 1.20.2; **I** inference by the author.

**What could not be verified in this session.** A documentation fetch of the Qdrant pages failed
(`getaddrinfo ENOTFOUND qdrant.tech`: the host is outside this session's allowed network). No live
cluster was contacted, by instruction. So the following are **not established**: the BM25 `scoring`
serialization; stemmer/stopword parameters and support on a BM25 index; phrase-matching
interaction and cost; BM25 `k`/`b`; integer/datetime index parameters and absent-key filter
semantics; Cloud Inference prefix, truncation, determinism and embed-only path; payload-index
re-creation cost; free-tier capacity. They are listed as L-01 … L-11 with the decision each feeds
(`COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §10).

**Three read-only actions you can run locally** (credentials stay on your machine; nothing is shared):

| ID | Action | Resolves |
|---|---|---|
| O-1 | List collections | confirms no `cii_dev_v1` exists (so no migration) |
| O-2 | Read `cii_inference_smoke_20261123` **if it still exists** | BM25 text-index parameters and read-back shape (AMB-17) |
| O-3 | Read server version and cluster limits | version; RAM/disk for sizing |

Write tests (stemmer/stopword/phrase compatibility, Cloud Inference canary, payload operations) need
a throwaway canary collection with synthetic data and **separate authorization**; a proposed matrix is
in the analysis §10.3 and was **not executed**.

## 7. Where this package differs from the existing AMB-08 proposal

Agreed: point ID, `issuer_ids`/`ciks`, verbatim `text` + `text_sha256`, `accession_number`, spec
v2.0.0 as the vehicle, new collection per incompatible change. Differences:

| Topic | Existing proposal | This package |
|---|---|---|
| Decisions | 3 | 12 (adds authority, citation-text placement, index set, `fiscal_year`, embedding input, embedding port) |
| Required indexes | H's list plus operational keys | 11 filter-driven; five H-indexed fields have no consumer |
| Hash naming | `text_hash` not discussed beyond V5 | S's hash survives as `embed_text_sha256` |
| `fiscal_year` | assumed available | no canonical source; needs a rule |
| Scope of `embed_text` decision | M6 | constrains **M3** chunkers |
| In-place migration | "could not be migrated" | payload-only changes can; point-ID change cannot |
| V4 claim | S cannot satisfy V4 | overstated |
| Canary under Cloud Inference | needs a hash procedure | proposes canary-collection read-back (D12-A) |
| IIT-embedding text | H §3 / A10 | 28 locations in 20 files |

## 8. Boundaries kept

No edit to `architecture-design/v0.9.3/`, to spec v1.0.1 (or v1.0.0), ADR-0004 (Qdrant) or ADR-0013;
no change to PR #4 or PR #5 branches (both fetched read-only; this branch was cut from PR #4's
verified head); no change to evaluation datasets, errata or manifests; no indexing code; no
collection created; no point upserted; no embedding generated; no live Qdrant contact; no
credentials requested; no owner decision made. Verification command and start-state object IDs:
`TRACEABILITY_MATRIX.md` §10.

## 9. What happens after you decide

1. You tick the owner lines in `OPEN_DECISIONS.md` (or reply in one message).
2. A **separate** follow-up PR (not this one) can add: spec v2.0.0, the ADR-0004 amendment note, the
   conventions/enum amendment text, then the implementation PR (`PayloadV1`, validator, fixtures,
   `CT-03` vectors) per `COMPATIBILITY_AND_REBUILD_ANALYSIS.md` §11.
3. A separately authorised live canary step closes L-01 … L-11.
4. AMB-08 is closed in PR #5's register only after your approval; this package does not close it.
