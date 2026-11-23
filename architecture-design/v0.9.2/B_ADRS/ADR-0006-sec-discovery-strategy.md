# ADR-0006: SEC Discovery Strategy — Bulk Submissions ZIP for Census, Submissions API for Refresh

**Status:** Proposed (2026-11-23) · **Relates to:** ADR-0003 (baseline), master prompt §4, §6 · **Decisions:** D-06, D-32

## Context

The issuer universe must be discovered from SEC data, reproducibly, without a hard-coded ticker list, using CIK as identity and SIC as a discovery signal. SEC publishes a nightly `submissions.zip` containing the submissions JSON of all filers and a per-CIK submissions API **[C]**. The SEC "company search by SIC" pages are HTML screens, not documented APIs. EDGAR full-text search is not a data API for this purpose. The fair-access limit is 10 requests/second for all machines combined **[C]**.

## Decision

1. **Full discovery run** (weekly by default, and on demand):
   1. Stream-download `https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip` to a staging file (one SEC request), recording URL, HTTP metadata and SHA-256 in `discovery_run.source_metadata`. The ZIP is **not** registered as an artifact and is deleted after the run.
   2. Iterate only main entries matching `^CIK[0-9]{10}\.json$` (entry naming observed, not documented — **[A-24]**, verified on the first run), with ZIP safety limits (G §3.6).
   3. Take the CIK from the entry name. Known issuers and nominated CIKs are always JSON-parsed. For all other entries, a cheap scan extracts the value of the `"sic"` key from the raw bytes; the entry is parsed only if that value satisfies the SIC part of the predicate; if the scan finds no `"sic"` key, the entry is fully parsed (the optimisation never decides eligibility on its own).
   4. **Candidate predicate** = `sic` within `[2800, 2899]` and not in `{2833, 2834, 2835, 2836}` **OR** CIK already in `cii.issuer` (to detect SIC changes out of scope) **OR** CIK in the reviewer nomination list **OR** `sic` in `supplemental_sics` (empty by default, D-06).
   5. For each candidate store the raw entry as a `bulk_candidate_extract` original artifact (`register_original_bytes`, provenance = the ZIP's HTTP metadata, gzip) — this makes every discovery run reproducible from stored inputs; the list of candidate artifact IDs is stored as a `candidate_manifest` derived artifact.
   6. Upsert issuer identity and append observations (names, tickers/exchanges, SIC) — G §4.
   7. Run eligibility rules (ADR-0007), mark issuers absent from the run as `missing_from_latest_run` (never delete), write `discovery_run.counts`.
   8. Enqueue `availability_refresh` jobs for new or changed research-eligible issuers.
2. **Single-issuer refresh** (nightly availability, user-triggered refresh, nomination) uses `https://data.sec.gov/submissions/CIK##########.json` and, where the corpus window needs older filings, the pages listed in `filings.files` **[C]**.
3. **Reviewer nominations by CIK** (`data/manifests/catalogue/nominations.csv`: `cik, rationale, reviewer, date`) let reviewers add a chemical issuer whose SIC is outside the family. Nominations are data with an audit trail — not code, and not tickers.
4. **Ticker/exchange mapping** comes from the submissions `tickers` and `exchanges` arrays. `company_tickers_exchange.json` is an optional cross-check only, because SEC does not guarantee its accuracy **[C]**.
5. Discovery runs are versioned by `rules_version` and `discovery_config` (SIC range, exclusions, supplemental SICs, nominations file hash).

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Hard-coded ticker list | Forbidden by scope; brittle. |
| Calling the submissions API for every CIK in `cik-lookup-data.txt` | One request per CIK in a file SEC describes as a 13 MB list of all CIKs including funds and individuals **[C]** — orders of magnitude more requests than the single bulk download, against SEC's "download only what you need" guidance **[C]**. |
| Scraping EDGAR company-search-by-SIC HTML pages | Not a documented API; fragile; paging; still rate-limited. |
| EDGAR full-text search | Indexes document text, not issuer metadata; not suitable for a census. |
| `companyfacts.zip` for discovery | Contains XBRL facts, not SIC or identity; not needed for discovery. |

## Consequences

* Positive: one SEC request yields a complete, reproducible census; candidate inputs are archived.
* Positive: SIC changes into and out of scope are detected because known CIKs are always re-evaluated.
* Negative: the bulk ZIP is large (size measured at M1, not assumed) and nightly — up to ~24 h stale; single-issuer API refresh covers freshness needs.
* Negative: SIC-misassigned chemical companies outside the family are found only through nominations or supplemental SICs.

## Baseline impact

Implements ADR-0003 and Spec §4 steps 1–9. No scope change.

## Verification

* M2 gate: two consecutive discovery runs over the same stored ZIP produce identical candidate sets and identical issuer/observation tables (idempotence test).
* Unit tests: candidate predicate truth table (in range, excluded codes, known CIK, nomination, supplemental).
* Security tests: ZIP entry-name validation, uncompressed-size and ratio limits.
