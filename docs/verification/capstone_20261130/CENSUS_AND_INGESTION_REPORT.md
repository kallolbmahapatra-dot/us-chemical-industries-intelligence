# Census and ingestion report (production, 2026-11-30)

All counts are from production (`cii-production`), read with the read-only role after the `corpus` stage, or from the
bootstrap status page of the Render instance. Evidence: `bootstrap/stage2_corpus_status.json`,
`coverage_after_corpus/coverage.{json,md}` (the project's own coverage logic run over the read-only endpoint).

## Execution

| Item | Value |
|---|---|
| Where | Render `cii-web`, `bootstrap` role, stage `corpus`, deploy `dep-dc6b9gc9v7es73dako7g`, commit `2e02216` |
| Settings | `CII_BOOTSTRAP_CENSUS=true`, `CII_INGEST_CHUNKERS=c2_section_recursive_v1`, `CII_DISCOVERY_TRACK_INACTIVE_FILINGS=false`, forms `10-K`, 1 per issuer |
| Platform measured by the stage | cgroup memory 512 MiB, CPU quota 0.15, 67.7 GB free in `/tmp` |
| Duration | 3,268.6 s (54.5 min): discovery ≈ 23 min, then availability with Company Facts and ingestion |
| Result | no errors; `bootstrap_finished` with `errors: []` |

## Funnel

| Step | Count |
|---|---:|
| SEC filers scanned (bulk `submissions.zip`) | 994,712 |
| Census candidates discovered (discovery SICs, supplemental SICs, 16 nominations) | **1,355** (1,321 new, 4 changed, 0 failed) |
| by SEC reporting status | active 175, deregistered 529, never periodic 372, inactive 279 |
| Active operating issuers | 155 |
| Core or adjacent, active | 108 |
| Evaluated for availability | 109 |
| **Eligible issuers** (core/adjacent, active, tier A or B) | **107** (core 57, adjacent 50; tier A 99, B 8; US 90, foreign 6, undetermined 11) |
| Ingested (latest 10-K parsed) | 107 issuers / 108 filings selected and ingested, **0 failed** |
| **Distinct eligible companies** | **101** (core 51, adjacent 50) |

Issuers counted once with another (approved relationships and co-registrants): Huntsman International LLC → Huntsman
Corp (co-registrant); EIDP, Inc. → Corteva (co-registrant); The Dow Chemical Company → Dow Inc. (co-registrant);
Union Carbide → The Dow Chemical Company (subsidiary); Westlake Chemical Partners → Westlake (controlled); Kronos
Worldwide → Valhi (subsidiary). 107 − 6 = 101.

Not eligible among the active operating core/adjacent candidates: one core issuer at tier C and one issuer still
`review_required` (CS Diagnostics, low-confidence sectioning). Availability failure reasons recorded across evaluated
issuers: CORE_CONCEPT_MISSING 7, PERIOD_INCONSISTENT 3, QUARTERLY_OVERDUE 2, NT_EXTENSION_NOT_APPLIED 2,
NO_PERIODIC_IN_WINDOW 1 (most on tier-B issuers that remain eligible).

## Classification decisions in production

All 154 committed review decisions were imported (0 skipped, 0 errors). The seven owner-decided classifications read
back from production exactly as recorded: Ecolab adjacent/`soaps_detergents_cleaning`; The Dow Chemical Company
core/`plastics_resins_elastomers`; Westlake Chemical Partners core/`industrial_organic`; Entegris
adjacent/`specialty_chemicals`; Qnity Electronics adjacent/`specialty_chemicals`; Valhi core/`industrial_inorganic`;
ASP Isotopes adjacent/`industrial_gases`.

## Data volumes after the corpus stage

| Table / store | Production |
|---|---:|
| `cii.issuer` | 1,355 |
| `cii.filing` (no filing-row history for non-active issuers) | 27,981 |
| `cii.financial_fact` (Company Facts of 109 issuers, 40 projected tags) | 328,285 |
| `cii.document_chunk` (C2 for new filings; the 18 earlier filings keep C1/C3) | 32,367 (17,356 C2) |
| database size | 428.5 MB (`pg_database_size`), migration revision 0018 |

The counts equal the local measurement on a restored copy (`FREE_TIER_CAPACITY_REPORT.md` run B) row for row, and the
size matches the projection (≈ 442 MB including the index stage).

## Lineage

Every ingested filing is registered with its accession, SEC URL and the content-addressed artifact (SHA-256 of the
original bytes) stored in `cii-artifacts`; Company Facts JSON and submissions snapshots are stored the same way.
Artifact hashes are re-checked on read. No unsupported issuer is substituted for a named one (unchanged behaviour,
covered by `tests/integration_app/test_named_company_not_replaced.py`).
