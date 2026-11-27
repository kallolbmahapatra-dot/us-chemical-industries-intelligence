# Runbook: SEC bulk census of the chemical issuer universe

**Applies to:** `python -m cii.cli.discovery` (ADR-0006, D-7). **Status:** implemented and tested
offline; **no live run has been made**. A live run needs the owner decisions below.

The census downloads one file from SEC,
`https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip`, through the gated SEC
client. It then applies the G §3.6 ZIP controls and the G §4.1 candidate predicate:

* SIC 2800–2899 minus 2833–2836;
* every known issuer;
* every nominated issuer;
* the supplemental SICs, of which none are approved (D-06).

The CII eligibility rules then classify every candidate, and the run writes eight catalogue
outputs. It makes one SEC request. The ZIP is deleted when the run ends.

## 1. Preconditions (owner)

| # | Precondition | Where it is decided | Status on 2026-11-27 |
|---|---|---|---|
| 1 | SEC egress authorized for this operator run | A-5, ADR-0017 | **open**: not authorized |
| 2 | A real, monitored contact address for the User-Agent | D-32 | the `.env.example` value is a placeholder |
| 3 | For a stored run: a migrated PostgreSQL and artifact storage | local or Supabase; the `local` object store is free | operator choice |
| 4 | A machine with about 2 GB RAM free and disk for the ZIP (the size is recorded by the run, not assumed) | operator | see §6 |

Do not set `CII_SEC_EGRESS_AUTHORIZED=true` until 1 and 2 are approved. The CLI refuses
(exit 3) before it composes anything or sends any request when egress is not authorized.

## 2. Configuration

```bash
export CII_SEC_USER_AGENT_ORG="Chemical Industries Intelligence (CII)"
export CII_SEC_USER_AGENT_EMAIL="<the monitored mailbox approved under D-32>"
export CII_SEC_EGRESS_AUTHORIZED=true
export CII_SEC_REQUESTS_PER_SECOND=5
export CII_WORK_DIR="$HOME/cii-work"
```

* `CII_SEC_REQUESTS_PER_SECOND=5` is the default. The start-up ceiling is 9; SEC's limit is 10.
* `CII_WORK_DIR` holds the ZIP staging directory `sec-bulk/`. The directory is emptied after every
  run.

For a **stored** run, add the following (see `docs/runbooks/LOCAL_DEVELOPMENT.md` for a local
database):

```bash
export CII_DATABASE_URL="<cii_worker connection to the migrated database>"
export CII_OBJECT_STORE_PROVIDER=local
export CII_OBJECT_STORE_LOCAL_ROOT="$HOME/cii-artifacts"
```

## 3. First run: a dry run (stores nothing)

```bash
python -m cii.cli.discovery bulk-census --dry-run --out "$HOME/cii-census/$(date -u +%Y%m%dT%H%M%SZ)-dry"
```

* One SEC request; nothing is written to the database or to artifact storage.
* Decisions are rule previews: `decision_source = rules_preview`.
* Outputs are labelled `real_sec_data`.
* Check `SEC_CHEMICAL_UNIVERSE_VERIFICATION_REPORT.md`:
  * §1 holds the archive SHA-256, size and Last-Modified;
  * §3 holds the accounting;
  * §4 lists the identities, which must all read `True`;
  * `entry_naming_a24` must be `verified`. Assumption A-24 is checked on this first run. If the
    archive has no `CIK##########.json` entries, the run is refused with `bulk_zip_entry_naming`
    instead of guessing.

## 4. Stored run with the availability preflight

```bash
python -m cii.cli.discovery bulk-census --preflight --out "$HOME/cii-census/$(date -u +%Y%m%dT%H%M%SZ)"
```

* **Catalogue writes.** Each candidate's exact ZIP entry is stored as a `bulk_candidate_extract`
  original. Then the run writes the issuer identity, observations (`source =
  bulk_submissions_zip`) and append-only eligibility decisions. Known issuers absent from the
  archive become `missing_from_latest_run` and are never deleted.
* **Run record and manifest.** `discovery_run` keeps the provenance, counts and reconciliation.
  The run also stores a `candidate_manifest` artifact.
* **Preflight requests.** `--preflight` evaluates every catalogued core, adjacent and
  review-required candidate with `download_test = False`. Each evaluation reads the filing registry
  filled from the census and makes one Company Facts request. No document is downloaded. At 5
  requests per second, N issuers take about N/5 seconds.
* **Follow-up job.** When the run goes through the worker instead (a `discovery_run` job with
  `source_kind = bulk_submissions_zip`), the handler queues one `availability_refresh` job for the
  new or changed research-eligible issuers (ADR-0006 step 8).

## 5. Outputs

All eight files come from one dataset, and the manifest proves they agree:

| File | Content |
|---|---|
| `sec_chemical_issuer_master.csv` / `.json` | every candidate plus the listed SIC 2833–2836 filers (`census_only_hard_excluded_sic`, never stored) |
| `sec_chemical_sic_reconciliation.csv` | per SIC: archive records, master rows, tiers, and `reconciles` |
| `sec_chemical_review_required.csv` | review queue rows (`review_required`, `spot_check`) |
| `sec_chemical_excluded.csv` | rows with tier `excluded` |
| `sec_chemical_discovery_summary.json` | provenance, accounting, counts, transitions, limitations |
| `sec_chemical_discovery_manifest.json` | SHA-256, size and row count per file; read-back checks; `all_checks_hold` |
| `SEC_CHEMICAL_UNIVERSE_VERIFICATION_REPORT.md` | the human-readable report |

**Where to keep them.** A live catalogue is a generated artifact: keep it in the operator's
evidence store, not in git. Record the run id, the archive SHA-256 and the manifest's
`master_cik_set_sha256` in the evidence log.

## 6. Capacity (measured on synthetic archives, not on the SEC archive)

* About 16,000 records per second.
* Peak memory about 1.4 KB per ZIP entry, plus about 130 MB baseline. The measurement was 540 MB
  at 300,000 synthetic entries; the dominant cost is the `zipfile` central-directory index.
* Size the machine from the real entry count, which the dry run records in
  `archive_declared_entries`.
* The free 512 MB web instance is not suitable. Render has no free worker (PD-11).

## 7. Failure handling

| Symptom | Meaning | Action |
|---|---|---|
| exit 3, `SEC egress is not authorized` | gate closed | owner decision A-5 |
| exit 4 | incomplete configuration (for example the User-Agent) | fix the environment |
| exit 3, `SEC_HTTP_403` | SEC refused the request; the breaker is open for 10 minutes | check the User-Agent and contact; do not retry in a loop |
| exit 3, `SEC_HTTP_429` / `SEC_CIRCUIT_OPEN` / `SEC_HTTP_5XX` | transient | retry later (a worker job is retried by the queue) |
| exit 3, `SEC_TOO_LARGE` | the archive is above 5 GiB, or its entries above the 20 GiB uncompressed cap or the entry-count guard | owner review of `config/sec_access_policy` before raising a limit |
| status `partial` | invalid records, unexpected entries, a failed candidate or a broken identity | read `invalid_reasons`, `unexpected_samples` and the manifest's `invalid_records` |

Every failure is recorded as a `discovery_run` row with `status = failed` and an `error` of codes
and slugs only.

## 8. Offline replay (no SEC, nothing stored)

```bash
python -m cii.cli.discovery census-file ARCHIVE.zip --out OUT --label local_file_unverified
python tools/synthetic_bulk_census.py OUT   # synthetic demonstration archive
```

A local file has no CII-observed HTTP provenance and is labelled accordingly. The command never
substitutes for a live run.
