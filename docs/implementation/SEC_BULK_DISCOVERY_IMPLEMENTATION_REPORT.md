# SEC bulk issuer discovery: implementation and verification report (D-7)

**Date:** 2026-11-27. **Scope:** ADR-0006 step 1 (bulk `submissions.zip` census), G §3.6, G §4.1–§4.6
and §4.11, and the master catalogue export.

**Live SEC status: BLOCKED.** No SEC request was made. `CII_SEC_EGRESS_AUTHORIZED` is not set in
this environment, the contact address is still the `.env.example` placeholder (D-32), and owner
decision A-5 is open.

Every number below that describes issuers comes from **synthetic test data**. No real SEC census
exists yet.

## 1. Starting point

| Item | Value |
|---|---|
| Implementation base | PR #25 head `c19cae67b6798cd454cb3f0f8f163fc836905e85` (`claude/awesome-bell-hchifv`) |
| PR #25 base | `deployment/production-hosting-20261125` @ `8faa52e482034798382637c26f44e7b92304fe22` |
| PR #25 state | open, draft, not merged |
| PR #25 CI at `c19cae6` | 10 of 10 check runs succeeded (runs 45897589200 and 45897582820) |
| Work branch | `claude/compassionate-brahmagupta-vnxgem` (the session's push branch); PR #25 is unchanged |

The task suggested the branch name `feat/sec-bulk-issuer-discovery-20261127`. This session may
push only to its designated `claude/…` branch, and that branch also triggers CI on push. The
suggested name can be created from the result if the owner wants it.

## 2. Gap found on the starting head

D-7 (`docs/implementation/PHASE_BACKEND_OPEN_ISSUES_AND_OWNER_DECISIONS.md`) was still true:
`RuleBasedDiscoveryService.run_discovery` raised `NotImplementedInPhaseError` for
`bulk_submissions_zip`, and discovery ran only over an explicit CIK list, the known issuers and the
nominated issuers.

Already present and reused, unchanged:

* `HttpSecClient.download_bulk_submissions`: ZIP content family, 5 GiB cap, streaming, gate,
  limiter, breaker and request log.
* The URL builder, `ArtifactType.bulk_candidate_extract`, `ArtifactRegistry.register_original_bytes`,
  and the DDL values `bulk_submissions_zip` for `discovery_run.source_kind` and the observation
  sources.
* The eligibility engine, the availability service and the filing registry.

Missing, and implemented here, as ADR-0006 and G prescribe:

* the ZIP safety layer and the G §4.1 evaluation order over ZIP entries;
* per-candidate extracts and the bulk manifest;
* missing-issuer marking for bulk runs and the run accounting;
* the step 8 follow-up job;
* the catalogue export and the operator CLI.

## 3. What was built

### 3.1 `cii/catalogue/bulk.py`: the safe census reader

This module works only on a ZIP already on disk. It has no network, database or registry access.

**Archive checks, before any entry is read:**

* The declared entry count is read from the end-of-central-directory record (ZIP64 aware) and
  capped before `zipfile` indexes the archive.
* The sum of declared uncompressed sizes is capped at 20 GiB.
* A file that is not a ZIP, or an unreadable central directory, is refused.
* Assumption A-24 is checked: if there are no `CIK##########.json` entries, the run is refused
  with `bulk_zip_entry_naming`. Nothing is guessed.

**Entry checks:**

* Name allowlist `^CIK[0-9]{10}(-submissions-[0-9]{3})?\.json$`, taken from the policy file.
* Unsafe names are counted: absolute paths, `..` or `.` segments, backslashes, drive letters, NUL.
* Unexpected names are counted.
* Each entry is limited to 50 MB uncompressed and a 200:1 compression ratio. Entries flagged as
  encrypted, or compressed with anything other than stored or deflated, are refused.
* Entries are streamed into memory and never extracted.
* Page entries are counted and never read.
* Duplicate names: identical copies are read once; differing copies make the record `invalid`
  (`duplicate_conflict`).

**G §4.1 order:**

1. The CIK comes from the entry name.
2. Known and nominated CIKs are always parsed.
3. Otherwise the reader scans the first 8 KiB for the top-level `"sic"` key. The scan is
   string-aware, so a nested key never decides.
4. The entry is parsed when the SIC qualifies, the key is absent, or the value is escaped or not a
   string.
5. Every candidate is decided on the parsed JSON.

**Accounting:** every central-directory entry lands in exactly one bucket, and every examined
record in exactly one outcome. `reconciliation_checks` states seven identities, for example
`unique_valid_ciks == valid_records`.

### 3.2 `RuleBasedDiscoveryService.run_bulk_census`

A bulk run does the following, in order:

1. One `SecClient.download_bulk_submissions` request into a private temporary directory.
2. The reader.
3. For each candidate, its exact entry bytes are registered as a `bulk_candidate_extract` original
   (`register_original_bytes`). The provenance is the ZIP's URL, `retrieved_at`, status, ETag and
   Last-Modified; the content type is that of the JSON member.
4. The identity, observation (`source = bulk_submissions_zip`) and eligibility steps shared with
   the API path, through a small refactor of `_apply`.
5. `missing_from_latest_run` for known issuers absent from a fully read archive. A known issuer
   whose entry is unreadable is counted as failed, never as missing.
6. Counts, provenance and reconciliation are written to `discovery_run`.
7. A bulk `candidate_manifest`: every candidate with its entry SHA-256 and extract id, the invalid
   records and the absent known issuers.
8. The ZIP is deleted.

**Statuses:**

* Download and archive refusals are recorded as failed runs and re-raised, so the job queue
  retries retryable failures.
* An interrupted run is recorded as failed (`bulk_run_interrupted`).
* `partial` means at least one of: invalid records, unexpected or unsafe entries, a failed
  candidate, or a broken identity.

**Other modes:**

* A dry run downloads and reads the archive but stores nothing; candidates carry rules previews.
* `census_local_snapshot` replays a local ZIP without any SEC request or persistence, and records
  no invented HTTP provenance.
* SIC 2833–2836 filers (G §4.1 non-candidates) are parsed for reporting only. They are listed with
  the engine's `HR_SIC_PHARMA` trace and never stored.

### 3.3 `cii/catalogue/census_export.py` and `cii/cli/discovery.py`

**Export.** One canonical dataset produces the eight outputs. The written files are read back to
prove that:

* CSV and JSON hold the same CIKs in the same order;
* the review and excluded files are exact subsets of the master;
* the SIC totals equal the master rows, and every in-scope SIC reconciles with the archive.

The manifest records the SHA-256, size and row count of each file. Every output carries a
caller-set data label (`real_sec_data`, `synthetic_test_data` or `local_file_unverified`) and the
fixed qualification statement.

**CLI.**

* `bulk-census` (live) is refused before anything is composed unless egress is authorized.
  A stored run also needs a database and authorized artifact writes. `--preflight` runs
  `AvailabilityService.refresh_batch` with `download_test = False`.
* `census-file` (offline) builds its SEC client with egress refused.

### 3.4 Wiring

* **Job handler.** After a stored bulk run, the handler queues one `availability_refresh` job for
  new or changed core and adjacent issuers, with `download_test = False` (ADR-0006 step 8).
* **Location codes.** In-memory catalogue repositories get the US location-code seed from the
  migration 0016 file. Before this change, an offline run resolved no domicile at all.
* **Staging.** The composition gives discovery a `sec-bulk` staging directory.

## 4. Files

**Added:**

* `cii/catalogue/bulk.py`, `cii/catalogue/census_export.py`, `cii/catalogue/location_codes.py`
* `cii/cli/discovery.py`
* `tools/synthetic_bulk_census.py`
* `tests/fakes/bulk_zip.py`
* `tests/unit/catalogue/test_bulk_census.py`, `test_bulk_discovery.py`, `test_census_export.py`,
  `test_location_codes.py`
* `tests/unit/app_services/test_bulk_discovery_app.py`
* `tests/unit/cli/__init__.py`, `tests/unit/cli/test_discovery_cli.py`
* `tests/security/test_bulk_zip_safety.py`
* `tests/integration/test_bulk_discovery_pg.py`
* `docs/runbooks/SEC_BULK_CENSUS.md`, this report, and
  `docs/implementation/evidence/sec-bulk-discovery-20261127/synthetic/` (nine files)

**Modified:**

* `cii/catalogue/discovery.py`: the bulk path and the `_apply` input refactor. The API path's
  behaviour is unchanged.
* `cii/app_services/jobs.py`: the step 8 follow-up.
* `cii/app_services/composition.py`: the staging directory and the in-memory location codes.
* `tests/fakes/catalogue.py`: the scripted census download, `register_original_bytes` and
  `open_bytes`.
* `tests/unit/catalogue/test_discovery.py`: the test that asserted `NotImplementedInPhaseError`
  now asserts the implemented dispatch and refusal recording.

**Deliberately untouched:**

* `architecture-design/**`, the sealed packages;
* `db/migrations/**`: no migration, since the DDL already allows the bulk values;
* every `config/*.yaml`: rules, SEC policy and availability;
* `cii/contracts/**` and `schemas/contracts.json`: the contract check passes;
* the phase records `docs/implementation/PHASE_*` and `docs/decisions/*`;
* PR #25 and its branch.

## 5. Evidence by data category

| Category | What exists |
|---|---|
| **Real SEC data** | **None.** Live egress is blocked (A-5, D-32). No archive was downloaded, so there is no real archive hash, filer count, CIK count, SIC breakdown, tier count or availability coverage. |
| **Synthetic test data** | The evidence folder below and every automated test. |
| **Derived from existing database records** | None. No production or shared database was read or written. Integration tests used a disposable loopback PostgreSQL 16 created and dropped per test. |
| **Estimated** | Only the capacity figures of §7, measured on synthetic archives. |

### 5.1 Synthetic evidence (`docs/implementation/evidence/sec-bulk-discovery-20261127/synthetic/`)

**SYNTHETIC TEST DATA: every CIK, name and filing is invented. Not an SEC census.** Regenerate it
with `python tools/synthetic_bulk_census.py OUT`.

| Measure | Value (synthetic) |
|---|---|
| Archive | `synthetic_submissions.zip`, 8,057 bytes, SHA-256 `7043ef62…77b15aa`, acquisition `local_file` |
| ZIP entries | 18: 15 main, 3 page, 0 unexpected, 0 unsafe; 1 identical duplicate |
| Filer records examined | 14: 13 valid, 1 invalid (`json_invalid`) |
| Unique valid CIKs | 13 (= valid records) |
| SIC buckets | primary range 9, hard-excluded 2, outside range 1, missing 1 |
| Discovery candidates | 9; plus 2 hard-excluded census rows, for 11 master rows |
| Eligibility tier (master) | core 4, adjacent 1, review required 3, excluded 3 |
| Review queue rows | 4 (3 `review_required`, 1 random `spot_check`) |
| Legal domicile class | `us_state_or_dc` 10, `code_not_in_us_reference` 1 |
| Reporting status | active 10, never periodic 1 |
| Run status | `partial`, by design: one invalid record |
| Read-back checks | all hold; `master_cik_set_sha256 dca53fbc…d9492ec4` |

The per-SIC table is `sec_chemical_sic_reconciliation.csv` in that folder.

## 6. Acceptance criteria

| ID | Criterion | Status | Evidence |
|---|---|---|---|
| AC-01 | Bulk source implemented in the existing discovery service | **Met** | `run_discovery` dispatches to `run_bulk_census`; same service and the same `_apply` |
| AC-02 | Explicit-CIK discovery still works | **Met** | all pre-existing `test_discovery.py` tests pass unchanged except the replaced not-implemented test |
| AC-03 | Every valid filer record accounted for | **Met (synthetic)** | identities in `discovery_run.source_metadata.reconciliation`; `test_every_record_is_accounted_for_in_the_counts` |
| AC-04 | Unique CIK reconciliation demonstrated | **Met (synthetic)** | `unique_valid_ciks == valid_records` checked every run |
| AC-05 | Complete SIC-level breakdown | **Met (synthetic)** | `sec_chemical_sic_reconciliation.csv`; `counts.by_sic_all` for the whole archive |
| AC-06 | Existing eligibility rules reused | **Met** | `RuleBasedEligibilityService` and `evaluate_rules` only; no second engine |
| AC-07 | Core, adjacent, excluded and review preserved | **Met (synthetic)** | master rows of every tier; hard-excluded filers listed, not dropped |
| AC-08 | Foreign and US domicile distinguished | **Met, with a D-08 caveat** | `legal_domicile_class` plus SEC raw codes; `us_domiciled` stays NULL for non-US codes until the foreign codes are loaded |
| AC-09 | Runs auditable and repeatable | **Met (synthetic)** | run row, extracts, manifest, `candidate_set_sha256`; idempotent-rerun tests in memory and on PostgreSQL |
| AC-10 | CSV and JSON identical CIK sets | **Met** | manifest read-back checks; `test_csv_and_json_hold_the_same_cik_set_and_rows` |
| AC-11 | Filing availability preflight supported | **Met (offline)** | `--preflight` uses `refresh_batch(download_test=False)`; test proves no downloads |
| AC-12 | Unit and integration tests pass | **Met** | §8 |
| AC-13 | SEC egress controls preserved | **Met** | the gate is untouched; the CLI refuses earlier; tests prove no request without authorization |
| AC-14 | Real SEC verification evidenced or marked blocked | **Blocked (marked)** | §5; owner decisions A-5 and D-32 |
| AC-15 | No production database or external service modified | **Met** | disposable loopback PostgreSQL only; no provider contacted |

## 7. Capacity (estimated from synthetic archives)

* About 16,000 records per second on this container.
* Peak memory about 1.4 KB per ZIP entry plus about 130 MB baseline: 540 MB at 300,000 synthetic
  entries.
* The real entry count is unknown until the first dry run, which records it.

## 8. Tests

Commands (as in `docs/implementation/BACKEND_ENGINEERING_CONVENTIONS.md` §7). The disposable
loopback PostgreSQL 16 for this session ran at `127.0.0.1:54329`.

```bash
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres .venv/bin/python -W error -m pytest -W error -q
```

```bash
.venv/bin/ruff check cii app tests tools api_contract db
```

```bash
.venv/bin/python -m mypy cii
```

```bash
.venv/bin/python -m cii.contracts.export --check
```

```bash
uv lock --check
```

Results are in `SEC_BULK_DISCOVERY_TEST_RESULTS` below. CI on the pushed branch is separate from
live SEC acceptance, and passing CI is not live acceptance.

### SEC_BULK_DISCOVERY_TEST_RESULTS

Local run on 2026-11-27: Python 3.12.3, PostgreSQL 16.15 on loopback, warnings as errors.

| Run | Result |
|---|---|
| Full suite, with PostgreSQL | **6,110 passed, 1 failed, 0 skipped**, 149 s |
| The one failure | `tests/unit/platform/test_worker_cli.py::test_a_schedule_failure_is_logged_and_does_not_stop_the_worker`: **pre-existing and time-of-day dependent** (see below) |
| New tests: 126, all passing | reader 41, ZIP safety 19, discovery 34, export 13, location codes 3, application 3, CLI 7, PostgreSQL 6 |
| Existing `tests/unit/catalogue/test_discovery.py` | 23 passed |
| `ruff check cii app tests tools api_contract db` | clean |
| `mypy cii` (strict) | no issues in 257 files |
| `cii.contracts.export --check` | `schemas/contracts.json` matches |
| `uv lock --check` | unchanged |

About the one failure:

* It fails identically on the untouched PR #25 head `c19cae6`.
* The test uses the real clock, and `MaintenanceScheduler` enqueues nothing before 07:00 ET. The run
  was at 04:18 ET; with a fixed clock after 07:00 ET it passes.
* It is unrelated to this change and is left for a separate fix.

No test was deleted, skipped or weakened. The only replaced test asserted the
`NotImplementedInPhaseError` that D-7 removes; its successor asserts the implemented behaviour.

## 9. Implementation decisions for owner confirmation

None of these changes an approved decision. Each is a choice the sealed text leaves open.

| ID | Decision | Why |
|---|---|---|
| BD-01 | Two implementation guards not named by the sealed policy: `max_entries` = 5,000,000, checked before `zipfile` indexes, and `sic_scan_bytes` = 8 KiB | Bound memory and decompression; an undecided scan always falls back to a full parse |
| BD-02 | The extract's provenance keeps the ZIP's URL, time, status, ETag and Last-Modified, with content type `application/json` (the member), not `application/zip` | The artifact's MIME type is derived from the provenance content type |
| BD-03 | SIC 2833–2836 filers are parsed for reporting and listed as `census_only_hard_excluded_sic` rows, never stored | G §4.1 says they are not stored; listing them makes each exclusion auditable |
| BD-04 | Run status `partial` whenever an invalid record, an unexpected or unsafe entry, or a failed candidate exists | A completeness claim needs every record readable |
| BD-05 | The discovery-triggered availability refresh uses `download_test = False` | ADR-0006 step 8 does not fix it; it keeps follow-up load to 2 requests per issuer |
| BD-06 | `legal_domicile_class` is an export-only label; `issuer.us_domiciled` keeps the D-08 rule | Distinguishes non-US codes without contradicting D-08 |
| BD-07 | The bulk dry run downloads and reads but stores nothing; `census-file` never persists a local ZIP | No invented HTTP provenance enters the registry |
| BD-08 | The ZIP is not kept after the run (ADR-0006 step 1.1); per-candidate extracts preserve the inputs | Keeping the whole archive would need an owner decision on storage |

## 10. Known limitations

* SIC is a discovery index, not a taxonomy. A chemical issuer with another primary SIC is found
  only as a known issuer, a nomination or a supplemental SIC; none is approved (D-06). Item 1
  review is not yet used by the rules (keyword scope is the conformed name until Item 1 excerpts
  exist), so borderline issuers stay `review_required`.
* `us_domiciled` is NULL for non-US codes until the SEC foreign location codes are seeded (an owner
  action).
* Reporting status uses the `recent` block; issuers with older filings only in page files may read
  `unknown`. The availability refresh fetches pages through the API when needed.
* The census is up to one nightly SEC publication stale.
* CSV values are written verbatim (no spreadsheet-formula escaping) to keep SEC names exact.

## 11. Outstanding owner decisions

1. **A-5:** authorize SEC egress for the bulk census run.
2. **D-32:** the monitored contact address for the User-Agent.
3. **D-06:** supplemental SICs (candidates `3080, 3081, 3086, 3089, 5160`); none are applied.
4. **D-02/D-04/D-05/D-07:** the provisional SIC defaults and the auto-approval rule (rules file
   `1.1.0-proposed`).
5. **D-08 follow-up:** seed the SEC foreign location codes, so that `us_domiciled` can be `false`.
6. **BD-01 … BD-08** above.
7. **PD-11:** where the census and the preflight run at $0 (Render has no free worker).

## 12. Next live refresh: exact steps

`docs/runbooks/SEC_BULK_CENSUS.md`. In short:

1. Owner approves A-5 and D-32.
2. Export the four `CII_SEC_*` variables and `CII_WORK_DIR`.
3. Run `python -m cii.cli.discovery bulk-census --dry-run --out DIR` and check that every identity
   in the report holds and that `entry_naming_a24 = verified`.
4. Configure a migrated database and the `local` object store.
5. Run `python -m cii.cli.discovery bulk-census --preflight --out DIR`.
6. Archive the outputs outside git and record the run id, archive SHA-256 and
   `master_cik_set_sha256`.
