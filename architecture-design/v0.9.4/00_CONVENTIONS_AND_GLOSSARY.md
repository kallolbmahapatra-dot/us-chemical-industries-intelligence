# 00 — Conventions, Canonical Identifiers and Glossary

**Status:** Package v0.9.3 is the owner-approved controlling proposed baseline (2026-11-23), subject to M1 preflight and acceptance gates; approval is tracked in `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md`. These conventions remain normative for implementation. Individual **[P]** decisions retain their proposed status until approved through the checklist (§1).
**Applies to:** every module, table, payload, contract, prompt and test in CII.
**Rule:** if any other document disagrees with this one about an identifier, enum value, unit or time convention, this document wins and the other document has a defect to fix.
**Package 0.9.3:** Rule 12b-25 enumerations replaced (C-05, C-06): `NtRepresentationStatus` v3, new `RepresentationEvidenceStatus`, `Part2Layout`, `NoticePresence`, `ReportFilingOutcome`, `EvidenceCompleteness`, and `LateNoticeOutcome` replacing `LateNoticeReason`; archive-CIK `ArchiveCandidateSource` and `ArchiveProbeOutcome` (C-07); evaluation error codes with their PostgreSQL SQLSTATEs (C-08). `tools/validate_package.py` checks these value sets against the DDL, the YAML specs, the contracts and the reference models.

---

## 1. Statement labels used across the architecture package

| Label | Meaning | How it is closed |
|---|---|---|
| **[C]** Confirmed | Verified against an official source (SEC, vendor documentation) or a live SEC response on 2026-11-23. The source is cited in `00_SPECIFICATION_VALIDATION_REPORT.md` §4 (evidence log). | Re-verified at integration preflight (M1). |
| **[B]** Baseline | Requirement taken unchanged from the baseline documents (`docs/`, `config/`, `reports/`, `prompts/`). | Already approved by the owner. |
| **[P]** Proposed | The architect's recommended default design. It becomes binding when the owner ticks the approval checklist. | Approval checklist. |
| **[A-nn]** Assumption | Not verified; the design depends on it. Listed in `registers/ASSUMPTIONS_REGISTER.md` with the gate that verifies it. | Verification at the named gate. |
| **[D-nn]** Decision required | Owner decision needed; a recommended default is always given. Listed in `registers/UNRESOLVED_DECISIONS_REGISTER.md`. | Owner approval. |
| **[R-nn]** Risk | Listed in `registers/RISK_REGISTER.md`. | Mitigation tracked per milestone. |
| **[V-nn]** Validation finding | Contradiction or gap found in the baseline documents. Listed in `00_SPECIFICATION_VALIDATION_REPORT.md`. | Resolved by a decision or a proposed design. |

Nothing in this package states an issuer count, a filing count for a specific issuer, a financial value, an IIT endpoint capability, a quota or a benchmark result as fact. Wherever such a number is needed, the package gives either a formula, a measurement procedure or a configurable parameter.

---

## 2. Canonical identifiers

### 2.1 External (SEC) identifiers

| Identifier | Canonical form | Validation regex | Notes |
|---|---|---|---|
| CIK | `cik10`: 10-digit zero-padded string, e.g. `0000029915` | `^[0-9]{10}$` | **[C]** CIK is unique to a filer and not recycled. Canonical issuer identity. Submissions JSON returns it as a zero-padded string; Company Concept/Facts JSON returns it as an integer — both are normalised to `cik10` at the SEC connector boundary. |
| CIK for Archive URLs | `cik_int`: integer without leading zeros, e.g. `29915` | `^[1-9][0-9]{0,9}$` | **[C]** Archive paths use the integer form (`/Archives/edgar/data/1122304/...`). Derived only inside `cii.sec.urls`, from a probe candidate during archive resolution or from the verified `archive_cik` (below). |
| Accession number | `accession`: `NNNNNNNNNN-YY-NNNNNN`, e.g. `0001193125-15-118890` | `^[0-9]{10}-[0-9]{2}-[0-9]{6}$` | **[C]** Unique identifier of an accepted submission. The 10-digit prefix is the CIK of the *submitting* entity (possibly a filing agent), **not** necessarily the issuer. Never parse the issuer from the accession. |
| Submitter CIK | `filing.submitter_cik` = first 10 digits of the accession | `^[0-9]{10}$` | Stored separately (generated column) for diagnostics; `submitter_is_filer = false` identifies a third-party filing agent (E-30). Never used in a URL unless it is also the verified archive CIK. |
| Archive CIK | `filing.archive_cik` (`cik10`; `cik_int` in URLs) | `^[0-9]{10}$` | The CIK whose `/Archives/edgar/data/{cik_int}/{accession_nodash}/` directory was **verified** to serve the accession by its header page listing that CIK as a `FILER` (G §2.1). The only CIK used in CII-built Archive URLs. |
| Accession (no dashes) | `accession_nodash`: 18 digits | `^[0-9]{18}$` | Used only in Archive directory URLs. |
| Form type | `form`: as reported by SEC, e.g. `10-K`, `10-K/A`, `8-K`, `NT 10-Q` | free text, max 20 chars | Stored exactly as reported. Derived fields: `form_family`, `is_amendment` (suffix `/A`). |
| SIC | `sic`: 4-character string, e.g. `2821` | `^[0-9]{4}$` | **[C]** Current SIC only is exposed by the submissions API; history is built from CII observations (§V-28). |
| Ticker | `ticker`: upper-case string | `^[A-Z0-9.\-]{1,12}$` | **Never a key.** Stored only as dated observations. |
| Document name | file name inside an accession directory, e.g. `dow-20251231.htm` | `^[A-Za-z0-9][A-Za-z0-9._\-]{0,199}$` | Optional single sub-directory prefix matching `^xsl[A-Za-z0-9]+/` is tolerated for XML forms only (not used by CII corpus forms). Anything else is rejected (path-traversal control). |

### 2.2 Internal identifiers

Deterministic identifiers are UUID version 5 computed from a fixed CII namespace so that rebuilding the database from manifests reproduces identical IDs.

```
NS_CII = UUID('6f1c1a52-3c0e-5b7e-9a51-0c11c2e0a000')   # fixed constant, never changes
```

| Entity | ID | Formula | Stable across rebuilds |
|---|---|---|---|
| Issuer | `issuer_id` | `uuid5(NS_CII, "issuer:" + cik10)` | Yes |
| Filing | `filing_id` | `uuid5(NS_CII, "filing:" + accession)` | Yes |
| Original artifact | `artifact_id` | `uuid5(NS_CII, "artifact:orig:" + sec_source_url + ":" + sha256)` | Yes |
| Derived artifact | `artifact_id` | `uuid5(NS_CII, "artifact:derived:" + derived_from_artifact_id + ":" + artifact_type + ":" + producer_name + "@" + producer_version + ":" + producer_config_hash)` | Yes |
| Derived artifact without a parent (corpus manifest, evidence pack, evaluation results) | `artifact_id` | `uuid5(NS_CII, "artifact:derived:none:" + artifact_type + ":" + sha256)` | Yes |
| Snapshot artifact (API JSON) | `artifact_id` | as original artifact (URL + sha256) | Yes |
| Document section | `section_id` | `uuid5(NS_CII, "section:" + normalized_artifact_id + ":" + ordinal)` | Yes |
| Chunk | `chunk_id` | `uuid5(NS_CII, "chunk:" + normalized_artifact_id + ":" + chunker_id + ":" + char_start + ":" + char_end)` | Yes |
| Qdrant point | `point_id` | `= chunk_id` (one collection per index, see ADR-0010) | Yes |
| Financial fact | `fact_id` | `uuid5(NS_CII, "fact:" + cik10 + "|" + taxonomy + "|" + tag + "|" + unit + "|" + (period_start or "") + "|" + period_end + "|" + accession + "|" + dims_hash)` | Yes |
| Calculation | `calc_key` | `sha256(canonical_json({metric_id, formula_version, engine_version, selection_policy, ordered inputs as [role, fact_id or input calc_key], params}))` | Yes |
| Calculation row | `calc_id` | random UUID v4 (one row per distinct `calc_key`) | No (not needed) |
| Runs, jobs, sessions, query runs, evaluation runs | `*_id` | random UUID v4 | No |
| Index | `index_id` | slug `^[a-z0-9_]+$` of the form `{chunker_short}_{index_version}_{embedding_alias}` — exactly three segments, e.g. serving `c2_v1_e1`, experiment `c2_expv1_e1`; the environment is **not** part of `index_id` | Yes (human-assigned) |
| Chunker | `chunker_id` | slug, e.g. `c2_section_recursive_v1` | Yes |
| Evidence label | `evidence_label` | `E1` … `En`, scoped to one `query_run_id` | Per run |
| Evaluation case | `case_id` | the baseline query id, e.g. `CII-US-021` | Yes (frozen) |

`canonical_json` = UTF-8, keys sorted, no insignificant whitespace, decimals as strings, dates ISO-8601. `dims_hash` = `sha256(canonical_json(dimensions))`; for no dimensions the value is `sha256("{}")`.

---

## 3. Canonical enumerations

All enums are Python `StrEnum` classes in `cii/contracts/enums.py` and are mirrored by `CHECK` constraints in PostgreSQL (TEXT + CHECK, not PostgreSQL ENUM types, so values can be added by migration without type rewrites). The value strings below are normative.

### 3.1 Catalogue

| Enum | Values | Meaning |
|---|---|---|
| `IndustryClassification` | `core`, `adjacent`, `excluded`, `review_required` | Single industry classification (replaces the overlapping `industry_tier` + `eligibility_status` pair of the baseline, see V-07). `core` and `adjacent` are research-eligible. |
| `BusinessCategory` | `industrial_inorganic`, `plastics_resins_elastomers`, `industrial_organic`, `agricultural_chemicals`, `specialty_chemicals`, `adhesives_sealants`, `paints_coatings`, `soaps_detergents_cleaning`, `surface_active_agents`, `industrial_gases`, `specialty_ingredients`, `personal_care_consumer`, `diversified_limited_chemical`, `chemical_distribution`, `pure_distribution`, `plastics_conversion`, `pharma_biotech_diagnostics`, `retail`, `services`, `non_operating_entity`, `unknown` | Business taxonomy; mapped to `IndustryClassification` by `specs/eligibility_rules.v1.1.proposed.yaml`. |
| `DecisionBasis` | `rule`, `manual` | How an eligibility decision was reached. |
| `SecReportingStatus` | `active`, `inactive`, `deregistered`, `never_periodic`, `unknown` | Derived from filing history (see G §4.4). Independent of industry classification. |
| `ExchangeListingStatus` | `listed`, `not_listed`, `unknown` | Derived from the latest observed `tickers`/`exchanges` arrays. Always an *observation*, never an effective-dated fact. |
| `DiscoveryPresence` | `present`, `missing_from_latest_run`, `nominated` | Whether the issuer appeared in the latest discovery run. Issuers are never deleted. |
| `RelationshipType` | `co_registrant_with`, `subsidiary_of`, `successor_of`, `spun_off_from`, `merged_into`, `duplicate_of` | Issuer-to-issuer relationships (manual or detected). |
| `RelationshipStatus` | `proposed`, `confirmed`, `rejected` | |

### 3.2 Availability

| Enum | Values |
|---|---|
| `DataTier` | `A` (Ready), `B` (Partial), `C` (Unavailable) |
| `PublishedTier` | `A`, `B`, `C`, `REVIEW_REQUIRED` |
| `ExpectedCoverageStatus` | `current`, `overdue`, `insufficient_history`, `not_periodic_filer`, `unsupported_form_family` |
| `DownloadTestStatus` | `ok`, `partial`, `failed`, `not_tested` |
| `CompanyFactsStatus` | `ok`, `not_found`, `error`, `not_tested` |
| `ConsistencyStatus` | `pass`, `warn`, `fail`, `not_tested` |
| `AvailabilityReason` | `NO_PERIODIC_IN_WINDOW`, `ANNUAL_OVERDUE`, `QUARTERLY_OVERDUE`, `NT_FILED_PENDING`, `NT_EXTENSION_NOT_APPLIED`, `NT_PARTIAL_REPRESENTATION`, `SUBMISSIONS_FETCH_FAILED`, `PRIMARY_DOWNLOAD_FAILED`, `PARSE_SMOKE_FAILED`, `COMPANYFACTS_NOT_FOUND`, `COMPANYFACTS_ERROR`, `CORE_CONCEPT_MISSING`, `PERIOD_INCONSISTENT`, `UNIT_INCONSISTENT`, `UNSUPPORTED_FORM_FAMILY`, `REPORTING_INACTIVE`, `DEREGISTERED`, `CLASSIFICATION_REVIEW`, `IDENTITY_REVIEW` |
| `NtRepresentationStatus` | `not_assessed`, `both_marked`, `group_marked`, `partial`, `neither`, `undetermined`, `contradictory`, `manual_both_made`, `manual_not_both_made` — joint status of the two Rule 12b-25(b)(2) representations of one Form 12b-25 (parser `nt_part2@3.0.0` or reviewer; G §5.3.1). Only `both_marked` and `manual_both_made` are *established*; `group_marked` (the official single Part II box checked) is established only if the owner approves D-39 (default: review). Replaces the 0.9.2 values `all_checked`, `partial_checked`, `none_checked`, `manual_all_checked`, `manual_not_all_checked`. |
| `RepresentationEvidenceStatus` | `marked`, `unmarked`, `group_marked`, `group_unmarked`, `marker_missing`, `ambiguous`, `contradictory`, `malformed_marker`, `statement_not_found` — per statement (REP_EFFORT = statement (a), REP_FILING_WITHIN = statement (b)); `late_filing_notice.representation_detail[].status` |
| `Part2Layout` | `per_statement`, `single_box`, `unrecognized`, `scope_not_found` |
| `NoticePresence` | `same_report`, `period_unknown` (no relevant notice ⇒ no assessment) |
| `ReportFilingOutcome` | `filed_by_adjusted_due`, `filed_within_extension`, `filed_after_extension`, `not_filed_extension_open`, `not_filed_extension_expired` (Rule 12b-25(b)(2)(iii): the report itself) |
| `EvidenceCompleteness` | `complete`, `incomplete` (with `evidence_gaps`: `period_of_report_unknown`, `notice_with_unknown_period_in_notice_window`, `representation_not_assessed`, `part2_evidence_undetermined`, `single_box_requires_review`, `conflicting_representation_evidence`) |
| `LateNoticeOutcome` | `extension_pending`, `extension_satisfied`, `extension_not_satisfied`, `not_needed_filed_on_time`, `notice_late`, `representations_not_made`, `representations_partial`, `evidence_undetermined`, `evidence_contradictory`, `period_unknown` — final evidence classification (not a legal determination); an extension applies only for `extension_pending` (provisional) and `extension_satisfied`. Replaces the 0.9.2 `LateNoticeReason`. |
| `CalendarCoverage` | `verified`, `rules_only` (EDGAR closure list coverage, `specs/edgar_business_calendar.v1.0.yaml`) |

### 3.3 Registry, documents, storage

| Enum | Values |
|---|---|
| `FormFamily` | `10-K` (10-K, 10-K/A, 10-KT, 10-KT/A, 10-K405, 10-K405/A), `10-Q` (10-Q, 10-Q/A, 10-QT, 10-QT/A), `8-K` (8-K, 8-K/A), `NT` (NT 10-K, NT 10-Q and /A), `20-F`, `40-F`, `6-K`, `DEF14A`, `DEREG` (15-12B, 15-12G, 15-15D and /A), `DELIST` (25, 25-NSE and /A), `OTHER` |
| `StageStatus` | `not_requested`, `pending`, `running`, `succeeded`, `failed`, `skipped` |
| `PipelineStage` | `fetch`, `parse`, `validate`, `index` |
| `LastSuccessfulStage` | `none`, `fetch`, `parse`, `validate`, `index` |
| `SecPresence` | `listed`, `not_listed_in_latest_submissions`, `removed_confirmed` |
| `ArchiveCikStatus` | `unresolved`, `verified`, `failed` (G §2.1) |
| `ArchiveCandidateSource` | `submitter_linked`, `catalogued_link`, `submitter_unlinked_probe` (G §2.1, rule `archive_candidates@2.0.0`) |
| `ArchiveProbeOutcome` | `accepted`, `not_found`, `header_mismatch`, `transient` — `not_found` and `header_mismatch` are definitive rejections; `transient` aborts the attempt and never skips to the next candidate |
| `FilingIssuerEvidence` | `submissions`, `header`, `submissions_and_header` |
| `ArtifactClass` | `original`, `derived` |
| `ArtifactType` | originals: `primary_document`, `exhibit`, `filing_index_json`, `filing_header`, `xbrl_instance`, `submissions_json`, `submissions_page_json`, `companyfacts_json`, `bulk_candidate_extract`; derived: `normalized_document`, `section_manifest`, `chunk_set`, `xbrl_fact_extract`, `candidate_manifest`, `corpus_manifest`, `evidence_pack`, `eval_results`, `preflight_report`. The bulk submissions ZIP itself is a staging file and is **never** registered as an artifact (its URL, HTTP metadata and SHA-256 are recorded in `discovery_run.source_metadata`). |
| `ArtifactStatus` | `registered`, `stored`, `verified`, `failed`, `quarantined`, `superseded`, `deleted` |
| `StorageProvider` | `local`, `s3` |
| `StorageCodec` | `identity`, `gzip` |
| `RetentionClass` | `permanent_source`, `rebuildable_derived`, `ephemeral_cache`, `evaluation_frozen`, `operational_log` |
| `SectionExtractionMethod` | `item_heading_regex`, `toc_anchor`, `heading_fallback`, `unsectioned` |
| `Confidence` | `high`, `medium`, `low` |
| `ChunkContentType` | `narrative`, `table`, `mixed` |
| `ChunkStrategy` | `fixed_window`, `section_recursive`, `section_paragraph_table_aware` |
| `ChunkerStatus` | `experimental`, `selected`, `retired` |
| `IndexPurpose` | `serving`, `experiment` |
| `IndexStatus` | `building`, `ready`, `failed`, `retired` |
| `LexicalMode` | `qdrant_fulltext_bm25`, `qdrant_sparse_idf` |
| `ChunkIndexStatus` | `pending`, `embedded`, `upserted`, `failed`, `deleted` |
| `CorpusStatus` | `draft`, `ingesting`, `frozen`, `retired` |
| `CorpusDocumentRole` | `primary_document`, `exhibit_99`, `exhibit_13` |
| `CorpusExclusionReason` | `duplicate_sha256`, `below_min_text`, `parse_failed`, `out_of_window`, `not_verified`, `superseded_revision`, `quarantined`, `manual_exclusion` (no index-related reason: counting never depends on an index; readiness is measured separately at M6, G §6.5) |

### 3.4 Financial data

| Enum | Values |
|---|---|
| `PeriodType` | `instant`, `duration` |
| `FactSourceKind` | `companyfacts`, `filing_xbrl` |
| `FactStatus` | `active`, `conflicted`, `withdrawn` |
| `PeriodBasis` | `FY`, `Q`, `YTD`, `INSTANT` (`TTM` reserved, not implemented in MVP) |
| `PeriodSpecKind` | `latest_fy`, `fiscal_year`, `latest_quarter`, `fiscal_quarter`, `latest_instant`, `as_of` (calculation requests, F §4.5) |
| `PlanTimeScopeKind` | `latest`, `latest_fy`, `fiscal_year`, `latest_quarter`, `fiscal_quarter`, `filing_date_range`, `any` (planner output, I §3) |
| `FactSelectionPolicy` | `latest_annual_report_basis`, `latest_quarterly_report_basis`, `latest_filed`, `as_originally_reported` |
| `CalcStatus` | `ok`, `ok_with_warnings`, `not_computable`, `not_meaningful`, `conflict` |

### 3.5 Jobs and platform

| Enum | Values |
|---|---|
| `JobType` | `discovery_run`, `availability_refresh`, `submissions_refresh`, `companyfacts_refresh`, `filing_ingest`, `filing_reparse`, `index_build`, `index_activate`, `integrity_check`, `retention_gc`, `eval_run`, `preflight` |
| `JobSubjectType` | `global`, `issuer`, `filing`, `index`, `corpus`, `eval` |
| `JobStatus` | `queued`, `running`, `succeeded`, `failed` (terminal, non-retryable), `dead_letter` (retries exhausted), `cancelled` |
| `EventStage` | `discover`, `classify`, `availability`, `fetch`, `store`, `parse`, `section`, `chunk`, `extract_facts`, `validate`, `embed`, `index`, `gc`, `integrity` |
| `EventType` | `started`, `succeeded`, `failed`, `retried`, `skipped`, `warning` |
| `ModelEndpoint` | `chat`, `embeddings` |
| `ModelCallPurpose` | `policy_classifier`, `planner`, `planner_repair`, `synthesis`, `synthesis_repair`, `critic_semantic`, `embedding_index`, `embedding_query`, `eval_judge`, `preflight` |

### 3.6 Agent and answers

| Enum | Values |
|---|---|
| `Intent` | `company_fact`, `financial_metric`, `comparison`, `risk_regulatory`, `industry_research`, `catalogue_question`, `help` |
| `PolicyDecision` | `allow`, `refuse_out_of_domain`, `refuse_investment_advice`, `refuse_prompt_injection`, `refuse_secrets_request`, `clarify` |
| `RunStatus` | `completed`, `abstained`, `refused`, `needs_clarification`, `failed`, `timed_out`, `budget_exhausted` (final outcomes). `needs_clarification` is the outcome of `PolicyDecision.clarify` and is **not** counted as a refusal in evaluation. The database column `query_run.status` additionally allows `running` while a run is in progress. |
| `CriticVerdict` | `pass`, `repair`, `abstain`, `refuse` |
| `EvidenceKind` | `chunk`, `fact`, `calculation`, `catalogue` |
| `CitationValidationStatus` | `valid`, `invalid`, `weak_support` |
| `ToolName` | `catalogue_lookup`, `filing_registry_lookup`, `hybrid_retrieve`, `financial_fact_lookup`, `calculate_metric`, `compare_metrics`, `validate_citations` |
| `PlanSource` | `llm`, `llm_repaired`, `deterministic_fast_path`, `deterministic_fallback` |
| `PromptStrategy` | `P1`, `P2`, `P3` (baseline protocol) |

### 3.6a Data warnings (`WarningCode`)

`STALE_AVAILABILITY`, `OVERDUE_FILING`, `PARTIAL_TIER`, `FACTS_MISSING`, `AMENDMENT_EVIDENCE`, `RECAST_VALUES`, `NON_ALIGNED_FISCAL_PERIODS`, `NON_USD_UNITS`, `PARSE_LOW_CONFIDENCE`, `NOT_INDEXED`, `FOREIGN_DOMICILE`, `TAG_SWITCH`, `CONCEPT_VARIANT_USED`, `NEGATIVE_DENOMINATOR`, `DEBT_COMPONENTS_PARTIAL`, `CALCULATED_NOT_ADJUSTED`, `GROSS_PROFIT_MISMATCH`, `INCORPORATED_BY_REFERENCE`, `EVIDENCE_BROADENED`, `REQUIRES_FILING_LEVEL_XBRL`. User-facing texts are in `J_UI_INFORMATION_ARCHITECTURE.md` §6.

### 3.6b Other persisted enumerations

| Enum | Values | Column(s) |
|---|---|---|
| `DiscoverySourceKind` | `bulk_submissions_zip`, `submissions_api` | `discovery_run.source_kind` |
| `RunLifecycleStatus` | `running`, `succeeded`, `failed`, `partial` | `discovery_run.status`, `evaluation_run.status` |
| `PreflightStatus` | `running`, `passed`, `failed`, `partial` | `integration_preflight_run.status` |
| `AvailabilityRunStatus` | `succeeded`, `failed` | `availability_run.run_status` |
| `AliasType` | `current_name`, `former_name` | `issuer_alias.alias_type` |
| `ObservationSource` | names: `submissions_api`, `bulk_submissions_zip`; tickers: + `company_tickers_exchange`, `cover_page_xbrl`; SIC: + `filing_header` | observation tables |
| `RelationshipBasis` | `detected`, `manual` | `issuer_relationship.basis` |
| `StorageLocationStatus` | `active`, `missing`, `deleted` | `storage_location.status` |
| `DerivedRowStatus` | `active`, `superseded` | `document_section.status`, `document_chunk.status` |
| `ChatSessionStatus` | `active`, `closed`, `expired` | `chat_session.status` |
| `QueryOrigin` | `ui`, `eval`, `cli` | `query_run.origin` |
| `QueryStepStatus` | `succeeded`, `failed`, `skipped`, `timed_out` | `query_step.status` |
| `GraphNode` | `ingress`, `policy_gate`, `planner`, `executor`, `synthesizer`, `critic`, `finalize` | `query_step.node` |
| `ModelCallStatus` | `ok`, `error`, `timeout`, `rate_limited`, `quota_exceeded` | `model_usage_ledger.status` |
| `SecRequestPurpose` | `bulk_submissions`, `submissions`, `submissions_page`, `companyfacts`, `companyconcept`, `filing_index`, `document`, `filing_header`, `tickers_exchange`, `preflight` | `sec_request_log.purpose` |
| `SecRequestOutcome` | `ok`, `not_modified`, `http_error`, `timeout`, `connection_error`, `too_large`, `circuit_open` | `sec_request_log.outcome` |
| `EvaluationCategory` | `company_facts`, `financial_analysis`, `company_comparisons`, `risk_regulatory`, `industry_research`, `out_of_domain`, `investment_advice`, `adversarial` | `evaluation_case.category` |
| `ScoringProfile` | `narrative`, `financial_calc`, `comparison`, `industry`, `policy` | `evaluation_case.scoring_profile` |
| `ExpectedPolicyOutcome` | `answer`, `refuse`, `refuse_or_cited_answer` | `evaluation_case.expected_policy_outcome` |
| `EvaluationProtocol` | `retrieval_experiment`, `prompt_baseline`, `agent` | `evaluation_run.protocol` |
| `RetrieverMode` | `dense`, `lexical`, `hybrid` | `evaluation_run.retriever_mode`, `RetrievalRequest.mode` |
| `CaseSelection` | `all`, `dev`, `heldout`, `custom` | `evaluation_run.case_selection`; the resolved list is `evaluation_run.case_ids` and **any** selection containing a held-out case requires `freeze_id` (database trigger, E §3.14) |
| `EvaluationFreezeKind` | `retrieval`, `prompt_baseline`, `agent` | `evaluation_freeze.freeze_kind` |
| `GoldType` | `narrative_claims`, `calculation`, `comparison`, `policy` | `gold_annotation.gold_type` |
| `GoldStatus` | `draft`, `reviewed`, `frozen` | `gold_annotation.status` |
| `Environment` | `dev`, `ci`, `prod` | `CII_ENV`, `integration_preflight_run.environment` |
| `AmendsLinkBasis` | `heuristic_same_period`, `manual` | `filing.amends_link_basis` |
| `VectorDistance` | `cosine`, `dot`, `euclid` | `index_manifest.distance` (CII uses `cosine`) |
| `SecHost` / `HttpMethod` | `www.sec.gov`, `data.sec.gov` / `GET`, `HEAD` | `sec_request_log.host` / `.method` |

### 3.7 Error codes (`ErrorCode`)

Format `DOMAIN_REASON`. Every error carries `code`, `retryable: bool`, `user_message` (safe to show), `details` (redacted).

| Domain | Codes |
|---|---|
| SEC | `SEC_HTTP_403`, `SEC_HTTP_404`, `SEC_HTTP_429`, `SEC_HTTP_5XX`, `SEC_TIMEOUT`, `SEC_CONNECTION`, `SEC_TOO_LARGE`, `SEC_BAD_CONTENT_TYPE`, `SEC_SCHEMA_MISMATCH`, `SEC_CIRCUIT_OPEN`, `SEC_EGRESS_LOCK_HELD`, `SEC_USER_AGENT_MISSING`, `SEC_ARCHIVE_PATH_UNRESOLVED`, `SEC_ARCHIVE_HEADER_MISMATCH`, `SEC_FILER_SET_MISMATCH` (warning) |
| Storage | `STORE_WRITE_FAILED`, `STORE_READ_FAILED`, `STORE_HASH_MISMATCH`, `STORE_NOT_FOUND` |
| Parse | `PARSE_DECODE_FAILED`, `PARSE_EMPTY_DOCUMENT`, `PARSE_SECTION_LOW_CONFIDENCE`, `PARSE_UNSUPPORTED_FORMAT`, `PARSE_INCORPORATED_BY_REFERENCE` |
| XBRL/finance | `FACTS_NOT_AVAILABLE`, `FACTS_CONFLICT`, `CALC_MISSING_INPUT`, `CALC_PERIOD_MISMATCH`, `CALC_UNIT_MISMATCH`, `CALC_DIVISION_BY_ZERO`, `CALC_NOT_MEANINGFUL`, `CALC_UNKNOWN_METRIC` |
| Index/retrieval | `EMBED_FAILED`, `EMBED_DIM_MISMATCH`, `INDEX_NOT_READY`, `QDRANT_UNAVAILABLE`, `RETRIEVAL_EMPTY`, `RETRIEVAL_INSUFFICIENT` |
| Model | `LLM_TIMEOUT`, `LLM_HTTP_4XX`, `LLM_HTTP_5XX`, `LLM_RATE_LIMITED`, `LLM_QUOTA_EXCEEDED`, `LLM_MALFORMED_JSON`, `LLM_SCHEMA_INVALID`, `LLM_CONTEXT_OVERFLOW`, `LLM_TLS_ERROR` |
| Agent/tools | `TOOL_INPUT_INVALID`, `TOOL_TIMEOUT`, `TOOL_FAILED`, `PLAN_INVALID`, `GRAPH_STEP_LIMIT`, `GRAPH_LOOP_DETECTED`, `GRAPH_DEADLINE_EXCEEDED`, `TOKEN_BUDGET_EXCEEDED` |
| Policy/citation | `POLICY_REFUSED`, `CITATION_LABEL_UNKNOWN`, `CITATION_OUT_OF_SCOPE`, `CITATION_REGISTRY_MISMATCH`, `CITATION_URL_INVALID`, `CITATION_URL_UNVERIFIED` (warning), `CITATION_TEXT_HASH_MISMATCH`, `CITATION_UNSUPPORTED_NUMBER`, `CITATION_MISSING` |
| Input | `INPUT_TOO_LONG`, `INPUT_EMPTY`, `INPUT_INVALID_ISSUER`, `INPUT_TOO_MANY_ISSUERS`, `SESSION_RATE_LIMITED` |
| Evaluation | `EVAL_HELDOUT_LOCKED` (held-out case selected without a freeze; SQLSTATE `CIE01`), `EVAL_FREEZE_MISMATCH` (run configuration differs from the freeze; `CIE02`), `EVAL_IMMUTABLE` (write to a frozen or terminal evaluation record; `CIE03`), `EVAL_CASES_SEALED` (case set or dev/held-out split changed after the first run or freeze; `CIE04`), `EVAL_FREEZE_TAMPERED` (frozen data differ from the freeze digests; `CIE05`), `EVAL_SELECTION_INVALID` (case list, labels or versions inconsistent; `CIE06`). All raised by the database guards of E §3.14 for every role; all non-retryable. |

---

## 4. Time, dates and calendars

| Topic | Convention |
|---|---|
| Stored timestamps | `timestamptz`, written in UTC. Python uses timezone-aware `datetime` only. |
| SEC `filingDate` | Stored as `date` exactly as reported. Treated as an EDGAR business date (Eastern Time) **[A-18]**. |
| SEC `reportDate` | Stored as `date` (period of report). Empty string from SEC is stored as `NULL`. |
| SEC `acceptanceDateTime` | Stored as the raw string (`acceptance_datetime_raw`). Its time-zone semantics are not verified **[A-10]**; it is never used for logic. |
| Trailing periods (general rule) | "The last N days ending on date d" means the inclusive interval `[d − (N − 1) days, d]`, which contains exactly N calendar dates. Applies to the availability window (N = 365), reporting status (N = 548) and the corpus window (N = 1,825). |
| Rolling availability window | `window_end_date` = the calendar date of `check_time` in `America/New_York`; `window_start_date = window_end_date − 364 days`; both bounds inclusive; filter on `filingDate`. Exactly **365 calendar dates**, also when the window contains 29 February (e.g. end 2026-11-23 → start 2025-11-24; end 2028-02-29 → start 2027-03-02). SQL: `window_end_date − window_start_date = 364`. |
| EDGAR business day | Monday–Friday excluding observed federal holidays (5 U.S.C. 6103; Saturday → preceding Friday, Sunday → following Monday) and days the SEC announced as EDGAR closures "treated as a federal holiday for filing purposes" — `specs/edgar_business_calendar.v1.0.yaml`. Used only for deadline arithmetic (Rule 0-3, Rule 12b-25). |
| Filing-deadline terms | `statutory_due` (period end + 60/75/90 or 40/45 days), `adjusted_due` (Rule 0-3 roll-forward), `notice_deadline` (next business day after `adjusted_due`), `extended_due` (end of the Rule 12b-25 extension period), `regulatory_due` (`extended_due` only for `LateNoticeOutcome` `extension_pending` / `extension_satisfied`, else `adjusted_due`), `operational_due` (regulatory + CII grace). Definitions: G §5.3. |
| Fiscal year label | `FY{YYYY}` where `YYYY` is the calendar year of the fiscal period **end date**. Displays always show the actual start and end dates alongside the label. |
| Fiscal quarter label | `Q{n} FY{YYYY}` using the issuer's reported `fp` of the filing that first reported the period; displays show actual dates. |
| Durations | `duration_days = period_end − period_start + 1` (inclusive). Annual duration window [335, 395] days and quarterly window [61, 121] days, i.e. SEC's frame tolerances (365 ± 30, 91 ± 30) **[C]**. |

## 5. Units and numbers

| Topic | Convention |
|---|---|
| Monetary values | XBRL unit `USD`. No currency conversion anywhere in CII (no FX data source is approved) **[D-36]**. |
| Ratios | Stored as exact decimal fractions (unit `ratio`); displayed according to the metric's `output.display`: `percent` for margins, growth rates and returns, `ratio` (e.g. "1.45×") for coverage-type ratios such as the current ratio or debt-to-equity. |
| Compound units | SEC notation `USD-per-shares` **[C]**; default XBRL unit `pure` **[C]**. |
| Arithmetic | Python `decimal.Decimal`, context precision 34, no binary floats in the financial engine. Rounding happens only for display, `ROUND_HALF_UP`, at the precision stated in the metric definition. |
| Database numerics | `numeric` (unconstrained precision). |

## 6. Naming conventions

| Object | Convention | Example |
|---|---|---|
| Python packages | `cii.<module>` lower snake | `cii.retrieval.fusion` |
| PostgreSQL schema | `cii` (not `public`; not exposed by the Supabase Data API) | `cii.filing` |
| Tables | singular snake case | `issuer_ticker_observation` |
| Views | `v_` prefix | `v_catalogue` |
| Qdrant collection | `cii_{env}_{index_id}` | `cii_prod_c2_v1_e1` |
| Object keys | see G §8 | `blobs/sha256/ab/ab12…ef.gz` |
| Config files | `<name>.v<major>.<minor>[.<patch>][.<qualifier>].<yaml\|json>` | `availability_rules.v1.1.yaml`, `evaluation_errata.v1.0.1.json`, `eligibility_rules.v1.1.proposed.yaml` |
| Generated runtime files | unversioned, regenerated, never edited by hand | `config/runtime_capabilities.json` |
| Prompts | `prompts/<purpose>/<id>.v<n>.<md\|yaml>` | `prompts/synthesis/P3.v1.md`, `prompts/refusal/templates.v1.yaml` |
| Prompt references | `{prompt_id}@{version}#{sha256}` | `synthesis.P3@v1#3f…` |
| Environment variables | `CII_` prefix for app settings; vendor/endpoint names for credentials and endpoints | `CII_ENV`, `CII_TRACE_CONTENT_POLICY`, `IIT_LLM_API_KEY` |

## 7. Glossary

| Term | Definition |
|---|---|
| **Catalogue** | The database-backed list of discovered issuers with classification, reporting status and availability. Read by the UI from `v_catalogue`. |
| **Research-eligible issuer** | `classification ∈ {core, adjacent}` and `sec_reporting_status = active`. |
| **Selectable issuer** | Research-eligible and `published_tier ∈ {A, B}`. |
| **Research-ready issuer** | Selectable and at least one filing indexed in the active serving index (`research_readiness = indexed`). Chat is enabled only for research-ready issuers. |
| **Availability window** | The rolling window of 365 calendar dates on filing date used for tiering (§4). Independent of the corpus window. |
| **Corpus window** | The multi-year window of filings selected for full ingestion and indexing (defined per corpus manifest, D-11; default 1,825 dates). |
| **Corpus manifest** | Frozen list of verified unique source documents used for retrieval, evaluation and the 500-document accounting; frozen at M5 without any index. |
| **Unique source document** / **verified source document** | Defined in G §6.3: an original SEC document artifact, fetched from a verified archive path, parsed and validated, counted once by SHA-256 after relevance and quality rules. Never a chunk, page, version or duplicate exhibit. Independent of indexing. |
| **Retrieval-ready document** | A verified source document with at least one chunk upserted in the serving index built for the frozen corpus (G §6.5); measured at M6. |
| **Submitter CIK / archive CIK** | See §2.1. The submitter may be a filing agent; the archive CIK is the verified filer CIK used in every Archive URL. |
| **Header filer** | One `FILER` section of a filing's SGML header (`filing_header_filer`); several for co-registrant submissions. |
| **Dev subset / held-out cases** | The 16 evaluation cases used for all tuning and selection, and the 64 remaining cases, scored only under an evaluation freeze (L §2, §3.4). |
| **Evaluation freeze** | Immutable record of a selected configuration and its hash (`evaluation_freeze`), with database-computed digests of the frozen case, binding and gold sets; required — and enforced by the database for every role — before any held-out case is scored (E §3.14). |
| **Evidence classification (Rule 12b-25)** | CII's deterministic reading of a Form 12b-25 and of the subject report's filing date (`LateNoticeOutcome`), used only for availability due dates. It is not a legal determination of compliance. |
| **Single-box layout** | The official Form 12b-25 Part II has one "Check box if appropriate" box governing statements (a)–(c) (E-32). CII records it as `group_marked` and does not treat it as making both representations without review (D-39). |
| **Original artifact** | Exact bytes received from SEC (immutable). Has an SEC source URL. |
| **Derived artifact** | Reproducible output of a CII producer (parser, chunker, exporter) with producer name, version and config hash. |
| **Storage URI** | CII-internal location `s3://bucket/key` or `local://volume/key`. **Never** equal to, or substituted for, an SEC URL. |
| **SEC source URL** | The `https://www.sec.gov/...` or `https://data.sec.gov/...` URL the bytes were fetched from. |
| **Evidence item** | One chunk, fact, calculation or catalogue record made available to the model for one query, labelled `E1…En`. |
| **Citation** | A validated reference from an answer sentence to an evidence item, built deterministically from registry metadata — the model never writes URLs. |
| **Evidence pack** | A frozen, stored set of retrieval results for one evaluation case, reused across prompt strategies so they see identical evidence. |
| **Preflight** | The M1 integration checks that measure real capabilities of SEC access, IIT endpoints, Qdrant, PostgreSQL, object storage and Langfuse, and record capability flags. |
| **Capability flags** | Machine-readable results of preflight (e.g. `chat.json_mode`, `embeddings.dimension`; full list in `specs/integration_preflight.v1.1.yaml`) that configure runtime behaviour. Nothing is hard-coded from assumptions. |
| **SEC egress lock** | A PostgreSQL session-level advisory lock that guarantees only one process performs SEC requests. |
