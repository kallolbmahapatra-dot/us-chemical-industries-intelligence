# ADR-0008: Source Registry and End-to-End Lineage

**Status:** Proposed (2026-11-23; amended in package 0.9.1 — decision 1a; amended in package 0.9.2 — C-07 deterministic candidate ordering; amended in package 0.9.3 — C-07 ordering computed in the application, transient-abort rule, provenance) · **Relates to:** ADR-0002 (baseline), master prompt §5 · **Decisions:** D-29

## Context

The defining feature of CII is an auditable chain *issuer → SEC filing → SEC source URL → downloaded original → storage URI → parsed artifact → facts → sections → chunks → Qdrant points → answer citations*. Validation found that the baseline draft model keys filings per CIK (wrong for co-registrant submissions, V-08), puts hashes on filings (V-09), mixes original and derived artifacts (V-10) and binds chunks to a single index (V-11).

## Decision

1. **Filing identity**: `filing.accession_number` is **globally unique**; `filing_id = uuid5("filing:" + accession)`. `filing_issuer(filing_id, issuer_id, cik, evidence)` records every catalogued CIK whose submissions list the accession and/or that appears as a `FILER` in the verified header.
1a. **Archive CIK resolution** (amended in package 0.9.1, R2-02 — replaces "first catalogued CIK"; ordering clarified in 0.9.2, C-07): the accession prefix identifies the *submitting* entity, which may be a filing agent **[C]** (E-09, E-30), so it is stored separately as the generated column `filing.submitter_cik` and never used for URLs by assumption. The CIK used in Archive URLs is `filing.archive_cik`, set only when a probe of `{accession}-index-headers.html` under that CIK returns 200, the header's accession matches and the CIK is listed as a `FILER` (G §2.1). Candidates form a deterministic list computed **in the application** from the *set* of linked CIKs (package 0.9.3, C-07): submitter if it is a catalogued filer, the other catalogued filers in ascending **integer** CIK order, then the submitter if not linked; invalid and duplicate values are excluded with recorded reasons. Database row order, collation and padding cannot change the list (0.9.2 relied on `ORDER BY cik ASC`, which the 0.9.2 test could not exercise). `archive_cik` is the first candidate whose probe is accepted after every earlier candidate was *definitively* rejected (404/410 or header mismatch); a transient failure aborts the attempt instead of skipping to the next candidate, so network conditions cannot change the selection. The rule version, ordered candidates, exclusions, probes and the selected candidate are stored (`filing.archive_candidates`, `archive_resolution_attempts`). A filing agent is never accepted because acceptance requires the candidate to be a header `FILER`; once `archive_cik_status = verified`, repeated ingestion runs return the stored result without re-probing — re-resolution is triggered only by `integrity_check` or a 404 on the verified path. `submitter_is_filer` records whether the submitter was a filer (false = third-party agent). Every `FILER` section is stored in `filing_header_filer`; co-registrants keep one filing, one archive path and one set of artifacts. Unresolved filings fetch no documents and emit no SEC links (`SEC_ARCHIVE_PATH_UNRESOLVED`). Database CHECKs tie the stored URLs to `archive_cik`.
2. **The filing registry stores metadata for every in-scope-form filing** found in the submissions history inside the corpus window (10-K, 10-Q, 8-K families, NT notices, deregistration/delisting forms), whether or not documents are downloaded. Download and processing are tracked by four stage statuses (`fetch_status`, `parse_status`, `validate_status`, `index_status`) and `last_successful_stage`.
3. **Artifacts** (`source_artifact`) have `artifact_class`:
   * `original`: exact SEC bytes; requires `sec_source_url` (host `www.sec.gov` or `data.sec.gov`), `retrieved_at`, `http_status`, available HTTP metadata (ETag, Last-Modified, Content-Type), `mime_type`, `byte_size`, `sha256`; unique on `(sec_source_url, sha256)`.
   * `derived`: requires `producer_name`, `producer_version`, `producer_config_hash` and, for document derivatives, `derived_from_artifact_id`; unique on `(derived_from_artifact_id, artifact_type, producer_name, producer_version, producer_config_hash)`.
4. **Storage locations** (`storage_location`) are separate rows: provider, bucket, object key, generated `storage_uri`, codec, retention class, `checksum_verified_at`; exactly one active primary per artifact.
5. **Revisions and corrections**: if the same SEC URL later returns different bytes, a new artifact row is created with `revision = previous + 1` and `supersedes_artifact_id`; the old one becomes `superseded`; nothing is overwritten. Frozen corpus manifests keep pointing at the artifact revision they froze.
6. **Document lineage**: `document_section` and `document_chunk` reference the filing, the original artifact, the normalized artifact and (chunks) the chunk-set artifact. `chunk_index_entry(index_id, chunk_id, point_id)` maps chunks to Qdrant points per index; `index_manifest` records collection, embedding model, measured dimension, lexical mode, payload schema version and Qdrant server version.
7. **Answer lineage**: `answer_evidence` rows link each evidence label of a query run to a chunk, fact or calculation and store the validated citation fields (accession, form, dates, section, SEC URL, quote, validation status).
8. **Facts lineage**: every `financial_fact` has a NOT NULL `source_artifact_id` (Company Facts snapshot or XBRL instance) and `accession_number`; `filing_id` is resolved when the accession is registered.
9. **Lineage read model**: `v_filing_lineage` and `ArtifactRegistry.lineage(filing_id)` return the whole chain for UI "Sources" pages, audits and tests.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Filing key = (CIK, accession) | Duplicates co-registrant filings; double-counts documents. |
| Archive CIK = first catalogued CIK, or = accession prefix (superseded design) | Order-dependent and unverified; the prefix is a filing agent for agent-filed submissions, whose archive path does not serve the filing (E-30). Without an explicit `ORDER BY`, repeated runs could select a different CIK when database row ordering changes. |
| Per-issuer URL variants for co-registrants | Alias paths are observed (E-31) but unverified per filing; one verified canonical URL keeps citations reproducible. |
| Qdrant payload as the provenance record | A rebuildable index is not a registry (baseline). |
| Chunk text in PostgreSQL | Database size; duplication with chunk-set artifacts and payloads. Hash + offsets in PostgreSQL are enough for integrity checks. |

## Consequences

* Positive: every answer citation can be traced back to bytes with a verifiable hash; re-indexing never loses provenance; experiments coexist.
* Negative: more tables (43 in total, E §2) — mitigated by single-owner rules per table and generated lineage views. One extra 404 probe per filing only when no catalogued filer path works.

## Verification

* Lineage completeness test (N §4): for a sample of answers, walk citation → chunk → section → normalized artifact → original artifact → storage object → SHA-256 recomputation → SEC URL; the URL's CIK equals `filing.archive_cik` and is a header filer; all links must resolve.
* Archive-resolution tests on real SEC examples (N §3, SEC-U-08): agent-filed `0001193125-15-118890` → `archive_cik = 0001122304`, `submitter_is_filer = false`; multi-filer `0001751788-26-000147` → both filers stored, `archive_cik = 0001751788`, one artifact set, retrieval scoped to either issuer finds the filing. SEC-U-08 (e)–(k) (C-07, package 0.9.3): agent-filed co-registrant submission with two and three valid catalogued filers in every permutation, with duplicates and unpadded values → same `archive_cik` (lowest integer CIK) and identical provenance; agent never selected even if its path served the header; duplicate, empty and invalid candidate sets; transient failure aborts without probing the next candidate; idempotence. Executed against the reference model (`tests/test_archive_cik.py`); the 0.9.2 test (e) used the self-filed submission, where the submitter is first by rule, so it could not detect an ordering defect.
* Database constraints: CHECKs on artifact classes and on archive-CIK/URL consistency (`ck_archive_verified`, `ck_archive_url_cik`, `ck_urls_need_archive`), partial unique indexes, foreign keys.
* M3 gate: 100 % of fetched documents have a verified primary storage location and matching SHA-256 and were fetched from a verified archive CIK.
