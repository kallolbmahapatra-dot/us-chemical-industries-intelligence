# SEC chemical universe verification report

**Data label: SYNTHETIC TEST DATA — every CIK, name and filing is invented. This is NOT an SEC census and proves nothing about the real SEC universe.**

> Complete set of SEC filer records discovered from the specified SEC bulk submissions snapshot, filtered and classified under the documented CII SIC and eligibility rules.
>
> This is not a list of every chemical company in the United States: SEC SIC is an initial discovery index, not a business taxonomy, and companies that do not file with SEC are absent.

Generated 2026-11-27T09:14:42.846826+00:00 by `cii.catalogue.census_export` 1.0.0.

## 1. Source snapshot provenance

| Field | Value |
|---|---|
| Acquisition | local_file |
| URL | (local file) |
| File name | synthetic_submissions.zip |
| Retrieved at |  |
| HTTP status |  |
| Last-Modified |  |
| ETag |  |
| Archive bytes | 8057 |
| Archive SHA-256 | 7043ef620f07d53581b963344fbe95ae7761e07c5b25df4ee7a098c4f77b15aa |
| ZIP entries (declared / read) | 18 / 18 |
| Entry timestamps (min .. max, as recorded in the ZIP) | 2026-11-25T03:00:00 .. 2026-11-25T03:00:00 |
| Entry naming (A-24) | verified |

## 2. Discovery run

| Field | Value |
|---|---|
| Run id | f604741c-9339-43fb-b0ce-f8380221c4f6 |
| Status | partial |
| Dry run | True |
| Persisted to the catalogue | False |
| Rules version | 1.1.0-proposed |
| Started / finished | 2026-11-27T09:14:42.832375+00:00 / 2026-11-27T09:14:42.839649+00:00 |
| Candidate manifest artifact |  |
| Candidate set SHA-256 | 216d7204086152b208d2c4313153a8d25819c85052dd13e03526fca54bf61c3e |

## 3. Archive and record accounting

| Measure | Count |
|---|---|
| ZIP entries | 18 |
| Main entries (CIK##########.json) | 15 |
| Page entries (never read) | 3 |
| Unexpected entries | 0 |
| Unsafe entry names | 0 |
| Duplicate extra main entries | 1 |
| Invalid CIK entries | 0 |
| Filer records examined | 14 |
| Valid filer records | 13 |
| Invalid filer records | 1 |
| Unique valid CIKs | 13 |
| Decided by the SIC scan | 2 |
| Decided on parsed JSON | 11 |
| Discovery candidates | 9 |
| Hard-excluded SIC filers listed | 2 |

SIC buckets of the valid records:

| Value | Count |
|---|---|
| hard_excluded | 2 |
| missing | 1 |
| outside_range | 1 |
| primary_range | 9 |

Invalid record reasons:

| Value | Count |
|---|---|
| json_invalid | 1 |

## 4. Reconciliation identities

| Identity | Left | Right | Holds |
|---|---|---|---|
| entries_total == main + page + unexpected + unsafe_name | 18 | 18 | True |
| main_entries == duplicate_extra + invalid_cik + records_examined | 15 | 15 | True |
| records_examined == valid_records + invalid_records | 14 | 14 | True |
| valid_records == sum(sic buckets) | 13 | 13 | True |
| unique_valid_ciks == valid_records | 13 | 13 | True |
| valid_records == decided_by_scan + decided_by_parse | 13 | 13 | True |
| candidates == sum(candidate buckets) | 9 | 9 | True |
| candidates == census candidates | 9 | 9 | True |
| candidates == new + changed + unchanged + failed + preview | 9 | 9 | True |
| known_issuers == known_valid + known_invalid + known_absent | 0 | 0 | True |

Export read-back checks:

| Check | Holds |
|---|---|
| master CSV and JSON list the same CIKs in the same order | True |
| master CSV has no duplicate CIK | True |
| master JSON issuer_count equals its rows | True |
| master rows equal the canonical dataset | True |
| review rows are a subset of the master | True |
| excluded rows are a subset of the master | True |
| review rows equal master rows with review_required or spot_check | True |
| excluded rows equal master rows with tier excluded | True |
| SIC reconciliation total equals master rows | True |
| every in-scope SIC reconciles with the archive | True |
| census reconciliation identities hold | True |

## 5. Counts by SIC

| SIC | Description | Bucket | Archive | Master | Core | Adjacent | Review | Excluded | Reconciles |
|---|---|---|---|---|---|---|---|---|---|
| 2800 | Chemicals & Allied Products | primary_range | 1 | 1 | 0 | 0 | 1 | 0 | yes |
| 2810 | Industrial Inorganic Chemicals | primary_range | 1 | 1 | 1 | 0 | 0 | 0 | yes |
| 2820 |  | primary_range | 0 | 0 | 0 | 0 | 0 | 0 | yes |
| 2821 | Plastic Materials, Synth Resins | primary_range | 1 | 1 | 1 | 0 | 0 | 0 | yes |
| 2833 |  | hard_excluded | 0 | 0 | 0 | 0 | 0 | 0 | yes |
| 2834 | Pharmaceutical Preparations | hard_excluded | 1 | 1 | 0 | 0 | 0 | 1 | yes |
| 2835 |  | hard_excluded | 0 | 0 | 0 | 0 | 0 | 0 | yes |
| 2836 | Biological Products (No Diagnostic Substances) | hard_excluded | 1 | 1 | 0 | 0 | 0 | 1 | yes |
| 2840 | Soap, Detergents, Cleang Preparations, Perfumes, Cosmetics | primary_range | 1 | 1 | 0 | 0 | 1 | 0 | yes |
| 2842 |  | primary_range | 0 | 0 | 0 | 0 | 0 | 0 | yes |
| 2844 | Perfumes, Cosmetics & Other Toilet | primary_range | 1 | 1 | 0 | 0 | 1 | 0 | yes |
| 2851 | Paints, Varnishes, Lacquers, Enamels & Allied Prods | primary_range | 1 | 1 | 0 | 1 | 0 | 0 | yes |
| 2860 | Industrial Organic Chemicals | primary_range | 1 | 1 | 0 | 0 | 0 | 1 | yes |
| 2870 | Agricultural Chemicals | primary_range | 1 | 1 | 1 | 0 | 0 | 0 | yes |
| 2890 |  | primary_range | 0 | 0 | 0 | 0 | 0 | 0 | yes |
| 2891 | Adhesives & Sealants | primary_range | 1 | 1 | 1 | 0 | 0 | 0 | yes |
| TOTAL |  |  | 11 | 11 | 4 | 1 | 3 | 3 | yes |

## 6. Master catalogue

Rows: 11 (discovery candidates 9, hard-excluded census rows 2, persisted 0). Review queue rows: 4. Excluded rows: 3.

By eligibility tier (all rows):

| Value | Count |
|---|---|
| adjacent | 1 |
| core | 4 |
| excluded | 3 |
| review_required | 3 |

By eligibility tier (discovery candidates only):

| Value | Count |
|---|---|
| adjacent | 1 |
| core | 4 |
| excluded | 1 |
| review_required | 3 |

By legal domicile class:

| Value | Count |
|---|---|
| code_not_in_us_reference | 1 |
| us_state_or_dc | 10 |

By SEC reporting status:

| Value | Count |
|---|---|
| active | 10 |
| never_periodic | 1 |

By exchange listing status:

| Value | Count |
|---|---|
| listed | 9 |
| not_listed | 1 |
| unknown | 1 |

By discovery reason:

| Value | Count |
|---|---|
| hard_excluded_sic | 2 |
| primary_sic_range | 9 |

## 7. Run-over-run transitions

| Value | Count |
|---|---|
| newly_eligible | 5 |
| left_eligible | 0 |
| became_excluded | 0 |
| review_required | 3 |
| reappeared | 0 |

Known issuers absent from the archive: 0; known issuers with an unreadable entry: 0.

## 8. Filing availability preflight

| Measure | Value |
|---|---|
| Assessed | 0 |
| Failed | 0 |
| Not assessed | 11 |
| With a 10-K or 10-Q filed in the trailing 365 days | 0 |

By published availability tier:

| Value | Count |
|---|---|
| (not assessed) | 0 |

## 9. Known limitations

* SIC is the discovery index: an issuer whose primary SEC SIC is outside 2800-2899 is found only as a known issuer, a reviewer nomination (G §4.1) or through supplemental SICs (none approved; D-06).
* SIC 2833-2836 filers are listed as excluded census rows and never catalogued (HR_SIC_PHARMA).
* An in-range SIC is never research-eligible by itself: auto-approval also needs an 'operating' entity type and no review keyword (ADR-0007); everything else is review_required.
* Keyword signals read the conformed name only until Item 1 excerpts are ingested; business descriptions are not used yet, so borderline issuers stay review_required.
* legal_domicile_class 'code_not_in_us_reference' marks an incorporation code outside the US seed of ref_edgar_location_code; us_domiciled stays empty (D-08) until the SEC foreign codes are loaded.
* sec_reporting_status uses the submissions 'recent' block only; issuers whose older filings sit in page files may read 'unknown'.
* The bulk ZIP is published nightly by SEC; a census is up to about a day stale.
