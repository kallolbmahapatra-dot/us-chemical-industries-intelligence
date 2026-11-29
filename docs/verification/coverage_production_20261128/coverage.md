# CII corpus coverage (production, read-only snapshot)

Generated 2026-11-28T09:39:14+00:00; serving index `c2_v1_e1`. Read-only SELECTs over the catalogue database; nothing is estimated.

## Company funnel

| Step | Companies | Rule |
|---|---:|---|
| Discovered | 18 | issuers in the catalogue (SEC SIC 2800-2899 census or seed) |
| Active operating | 18 | SEC-active periodic filer, entity type operating |
| Core or adjacent, active | 18 | eligibility classification |
| **Eligible** | **18** | core/adjacent, active, availability tier A or B |
| Eligible, US-domiciled | 18 | incorporated in a US state or DC |
| **Ingested** | **18** | eligible, at least one filing parsed |
| **Searchable** | **18** | eligible, at least one filing in the serving index |
| Distinct eligible companies | 18 | co-registrants and evidenced subsidiaries counted once |

Eligible by classification: {'core': 14, 'adjacent': 4}; by tier: {'A': 18}; by domicile: {'us': 18}.

## Census

Issuers discovered: 18. By SEC reporting status: {'active': 18}. By entity type: {'operating': 18}.

Active operating issuers by classification: {'core': 14, 'adjacent': 4}; by domicile: {'us': 18}.

## Filings

Tracked filings (all issuers): 3293; of eligible issuers: 3293 ({'8-K': 2488, '10-Q': 590, '10-K': 195, 'DELIST': 18, 'NT': 2}). Ingested (parsed) filings of eligible issuers: 18. Serving-index state of those ingested filings: {'partial': 4, 'complete': 14}.

| Form | Ingested filings | Issuers | Earliest period end | Latest period end | Period-end years |
|---|---:|---:|---|---|---|
| 10-K | 18 | 18 | 2025-12-31 | 2026-09-30 | {'2025': 15, '2026': 3} |

## Exclusions

* Not SEC-active: {}
* Active but not an operating entity: 0
* Active operating, classified excluded: {}
* Active operating, awaiting classification review: 0
* Core/adjacent and active but not tier A/B: {}

## Failures

* Filings of eligible issuers with an error code: none
* Quarantined filings: 0
* Availability failure reasons (core/adjacent issuers): none

## Companies (SEC-active; core, adjacent and review-required)

| CIK | Company | Tickers | SIC | Classification | Basis | Tier | Domicile | Eligible | Latest 10-K | Ingested | Indexed | Searchable |
|---|---|---|---|---|---|---|---|---|---|---:|---:|---|
| 0000002969 | Air Products & Chemicals, Inc. | APD | 2810 | core | rule | A | us | yes | 2026-11-19 | 1 | 1 | yes |
| 0000915913 | ALBEMARLE CORP | ALB, ALB-PA | 2821 | core | rule | A | us | yes | 2026-02-11 | 1 | 1 | yes |
| 0000016040 | CABOT CORP | CBT | 2890 | core | rule | A | us | yes | 2026-11-20 | 1 | 1 | yes |
| 0001306830 | Celanese Corp | CE | 2820 | core | rule | A | us | yes | 2026-02-24 | 1 | 1 | yes |
| 0001324404 | CF Industries Holdings, Inc. | CF | 2870 | core | rule | A | us | yes | 2026-02-25 | 1 | 1 | yes |
| 0001627223 | Chemours Co | CC | 2800 | core | manual | A | us | yes | 2026-02-24 | 1 | 1 | yes |
| 0001751788 | DOW INC. | DOW | 2821 | core | rule | A | us | yes | 2026-02-03 | 1 | 1 | yes |
| 0001666700 | DuPont de Nemours, Inc. | DD | 2821 | core | rule | A | us | yes | 2026-02-17 | 1 | 1 | yes |
| 0000915389 | EASTMAN CHEMICAL CO | EMN | 2821 | core | rule | A | us | yes | 2026-02-13 | 1 | 1 | yes |
| 0000031462 | ECOLAB INC. | ECL | 2840 | adjacent | manual | A | us | yes | 2026-02-23 | 1 | 1 | yes |
| 0000037785 | FMC CORP | FMC | 2800 | core | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |
| 0001307954 | Huntsman CORP | HUN | 2800 | core | manual | A | us | yes | 2026-02-18 | 1 | 1 | yes |
| 0000051253 | INTERNATIONAL FLAVORS & FRAGRANCES INC | IFF | 2860 | adjacent | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |
| 0001282637 | NEWMARKET CORP | NEU | 2860 | core | rule | A | us | yes | 2026-02-12 | 1 | 1 | yes |
| 0000074303 | OLIN Corp | OLN | 2800 | core | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |
| 0000110621 | RPM INTERNATIONAL INC/DE/ | RPM | 2851 | adjacent | rule | A | us | yes | 2026-07-22 | 1 | 1 | yes |
| 0000094049 | STEPAN CO | SCL | 2840 | adjacent | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |
| 0001262823 | WESTLAKE CORP | WLK | 2860 | core | rule | A | us | yes | 2026-02-26 | 1 | 1 | yes |
