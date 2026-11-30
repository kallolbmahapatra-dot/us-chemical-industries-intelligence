# CII corpus coverage: local census run with this branch (2026-11-28)

Generated 2026-11-28T09:38:49+00:00; serving index `c2_v1_e2`. Read-only SELECTs over the catalogue database; nothing is estimated.

## Company funnel

| Step | Companies | Rule |
|---|---:|---|
| Discovered | 1056 | issuers in the catalogue (SEC SIC 2800-2899 census or seed) |
| Active operating | 123 | SEC-active periodic filer, entity type operating |
| Core or adjacent, active | 68 | eligibility classification |
| **Eligible** | **64** | core/adjacent, active, availability tier A or B |
| Eligible, US-domiciled | 50 | incorporated in a US state or DC |
| **Ingested** | **64** | eligible, at least one filing parsed |
| **Searchable** | **64** | eligible, at least one filing in the serving index |
| Distinct eligible companies | 60 | co-registrants and evidenced subsidiaries counted once |

Eligible by classification: {'core': 52, 'adjacent': 12}; by tier: {'A': 57, 'B': 7}; by domicile: {'us': 50, 'foreign': 5, 'undetermined': 9}.

### Same company, counted once

| CIK | Issuer | Same company as | Basis | Evidence |
|---|---|---|---|---|
| 0001089748 | HUNTSMAN INTERNATIONAL LLC | Huntsman CORP | co_registrant | files the same 10-K (0001437749-26-004524, filed 2026-02-18) |
| 0000029915 | DOW CHEMICAL CO /DE/ | DOW INC. | co_registrant | files the same 10-K (0001751788-26-000018, filed 2026-02-03) |
| 0000100790 | UNION CARBIDE CORP /NEW/ | DOW CHEMICAL CO /DE/ | subsidiary_of | "Union Carbide Corporation is a chemicals and polymers company that has been a wholly owned subsidiary of The Dow Chemical Company ("TDCC") since 2001." (https://www.sec.gov/Archives/edgar/data/100790/000002991526000004/ucc-20251231.htm) |
| 0001604665 | Westlake Chemical Partners LP | WESTLAKE CORP | controlled_by | "As of December 31, 2025, Westlake held a 77.2% limited partner interest in OpCo and held a 40.1% limited partner interest in us (consisting of 14,122,230 common units), our general partner interest and our incentive distribution rights." (https://www.sec.gov/Archives/edgar/data/1604665/000160466526000010/wlkp-20251231.htm) |

## Census

Issuers discovered: 1056. By SEC reporting status: {'deregistered': 407, 'never_periodic': 308, 'inactive': 200, 'active': 141}. By entity type: {'operating': 674, 'other': 382}.

Active operating issuers by classification: {'core': 56, 'review_required': 41, 'excluded': 14, 'adjacent': 12}; by domicile: {'us': 104, 'undetermined': 11, 'foreign': 8}.

## Filings

Tracked filings (all issuers): 60503; of eligible issuers: 12861 ({'8-K': 9262, '10-Q': 2546, '10-K': 879, 'NT': 130, 'DELIST': 31, 'DEREG': 8, '20-F': 5}). Ingested (parsed) filings of eligible issuers: 62. Serving-index state of those ingested filings: {'complete': 62}.

| Form | Ingested filings | Issuers | Earliest period end | Latest period end | Period-end years |
|---|---:|---:|---|---|---|
| 10-K | 62 | 62 | 2025-10-31 | 2026-09-30 | {'2025': 56, '2026': 6} |

## Exclusions

* Not SEC-active: {'deregistered': 407, 'never_periodic': 308, 'inactive': 200}
* Active but not an operating entity: 18
* Active operating, classified excluded: {'manual_review': 14}
* Active operating, awaiting classification review: 41
* Core/adjacent and active but not tier A/B: {'C': 4}

## Failures

* Filings of eligible issuers with an error code: none
* Quarantined filings: 0
* Availability failure reasons (core/adjacent issuers): {'CORE_CONCEPT_MISSING': 8, 'NO_PERIODIC_IN_WINDOW': 4, 'QUARTERLY_OVERDUE': 4, 'NT_EXTENSION_NOT_APPLIED': 3, 'PERIOD_INCONSISTENT': 3, 'ANNUAL_OVERDUE': 1}

## Companies (SEC-active; core, adjacent and review-required)

| CIK | Company | Tickers | SIC | Classification | Basis | Tier | Domicile | Eligible | Latest 10-K | Ingested | Indexed | Searchable |
|---|---|---|---|---|---|---|---|---|---|---:|---:|---|
| 0001673985 | AdvanSix Inc. | ASIX | 2821 | core | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |
| 0000738214 | AEMETIS, INC | AMTX | 2860 | core | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |
| 0000002969 | Air Products & Chemicals, Inc. | APD | 2810 | adjacent | manual | A | us | yes | 2026-11-19 | 1 | 1 | yes |
| 0000915913 | ALBEMARLE CORP | ALB, ALB-PA | 2821 | core | manual | A | us | yes | 2026-02-11 | 1 | 1 | yes |
| 0000778164 | Alto Ingredients, Inc. | ALTO | 2860 | core | manual | A | us | yes | 2026-03-13 | 1 | 1 | yes |
| 0000005981 | AMERICAN VANGUARD CORP | AVD | 2870 | core | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |
| 0001515156 | Arq, Inc. | ARQ | 2890 | core | manual | A | undetermined | yes | 2026-03-10 | 1 | 1 | yes |
| 0000095953 | ASCENT INDUSTRIES CO. | ACNT | 2800 | core | manual | A | us | yes | 2026-03-03 | 1 | 1 | yes |
| 0001921865 | ASP Isotopes Inc. | ASPI | 2890 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-04-10 | 1 | 0 | no |
| 0001122976 | AVIENT CORP | AVNT | 2821 | core | manual | A | undetermined | yes | 2026-02-17 | 1 | 1 | yes |
| 0001616862 | Axalta Coating Systems Ltd. | AXTA | 2851 | adjacent | manual | A | foreign | yes | 2026-02-13 | 1 | 1 | yes |
| 0001718500 | Axil Brands, Inc. | AXIL | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-08-18 | 1 | 0 | no |
| 0000009326 | BALCHEM CORP | BCPC | 2800 | adjacent | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |
| 0000880242 | BIOLARGO, INC. | BLGO | 2800 | review_required | rule | REVIEW_REQUIRED | us | no | 2026-03-04 | 1 | 0 | no |
| 0000875729 | BION ENVIRONMENTAL TECHNOLOGIES INC | BNET | 2870 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-09-29 | 1 | 0 | no |
| 0001549145 | BLUE BIOFUELS, INC. | BIOF | 2860 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-19 | 1 | 0 | no |
| 0000016040 | CABOT CORP | CBT | 2890 | core | manual | A | us | yes | 2026-11-20 | 1 | 1 | yes |
| 0002020737 | Caring Brands, Inc. | CABR | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-31 | 1 | 0 | no |
| 0001644903 | cbdMD, Inc. | YCBD | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2025-12-19 | 1 | 0 | no |
| 0001306830 | Celanese Corp | CE | 2820 | core | manual | A | us | yes | 2026-02-24 | 1 | 1 | yes |
| 0001324404 | CF Industries Holdings, Inc. | CF | 2870 | core | manual | A | us | yes | 2026-02-25 | 1 | 1 | yes |
| 0001627223 | Chemours Co | CC | 2800 | core | manual | A | us | yes | 2026-02-24 | 1 | 1 | yes |
| 0000313927 | CHURCH & DWIGHT CO INC /DE/ | CHD | 2840 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-02-12 | 1 | 0 | no |
| 0000894556 | CitroTech Inc. | CITR | 2800 | core | manual | A | us | yes | 2026-03-30 | 1 | 1 | yes |
| 0000021076 | CLOROX CO /DE/ | CLX | 2842 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-08-07 | 1 | 0 | no |
| 0000021665 | COLGATE PALMOLIVE CO | CL | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-02-23 | 1 | 0 | no |
| 0001120970 | Comstock Inc. | LODE | 2860 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-24 | 1 | 0 | no |
| 0001024305 | COTY INC. | COTY | 2844 | review_required | manual | REVIEW_REQUIRED | undetermined | no | 2026-08-20 | 1 | 0 | no |
| 0001106861 | CS DIAGNOSTICS CORP. |  | 2842 | review_required | rule | REVIEW_REQUIRED | us | no | 2026-04-15 | 1 | 0 | no |
| 0001624794 | CSW INDUSTRIALS, INC. | CSW | 2891 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-05-26 | 1 | 0 | no |
| 0001425292 | CVR PARTNERS, LP | UAN | 2870 | core | manual | B | us | yes | 2026-02-18 | 1 | 1 | yes |
| 0000029915 | DOW CHEMICAL CO /DE/ |  | 2821 | core | manual | B | us | yes | 2026-02-03 | 1 | 1 | yes |
| 0001751788 | DOW INC. | DOW | 2821 | core | manual | A | us | yes | 2026-02-03 | 1 | 1 | yes |
| 0001652561 | DSwiss Inc | DQWS | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-31 | 1 | 0 | no |
| 0001666700 | DuPont de Nemours, Inc. | DD | 2821 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-02-17 | 1 | 0 | no |
| 0001600033 | e.l.f. Beauty, Inc. | ELF | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-05-21 | 1 | 0 | no |
| 0000915389 | EASTMAN CHEMICAL CO | EMN | 2821 | core | manual | A | us | yes | 2026-02-13 | 1 | 1 | yes |
| 0000031462 | ECOLAB INC. | ECL | 2840 | adjacent | manual | A | us | yes | 2026-02-23 | 1 | 1 | yes |
| 0001708035 | Ecovyst Inc. | ECVT | 2800 | core | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |
| 0001096752 | EDGEWELL PERSONAL CARE Co | EPC | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-11-13 | 1 | 0 | no |
| 0000030554 | EIDP, Inc. | CTA-PA, CTA-PB | 2820 | core | manual | B | us | yes | 2026-02-12 | 1 | 1 | yes |
| 0001590714 | Element Solutions Inc | ESI | 2890 | core | manual | A | undetermined | yes | 2026-02-18 | 1 | 1 | yes |
| 0000857949 | Enlightify Inc. |  | 2870 | core | rule | C | us | no | 2025-10-21 | 0 | 0 | no |
| 0001001250 | ESTEE LAUDER COMPANIES INC | EL | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-08-19 | 1 | 0 | no |
| 0001069394 | FLEXIBLE SOLUTIONS INTERNATIONAL INC | FSI | 2890 | core | manual | A | us | yes | 2026-04-15 | 1 | 1 | yes |
| 0000928054 | FLOTEK INDUSTRIES INC/CN/ | FTK | 2890 | core | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |
| 0000037785 | FMC CORP | FMC | 2800 | core | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |
| 0000039368 | FULLER H B CO | FUL | 2891 | core | manual | A | us | yes | 2026-01-22 | 1 | 1 | yes |
| 0001337298 | FutureFuel Corp. | FF | 2860 | core | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |
| 0001392380 | Gevo, Inc. | GEVO | 2860 | core | manual | A | us | yes | 2026-03-05 | 1 | 1 | yes |
| 0001817232 | Global Gas Corp | HGAS, HGASW | 2810 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-04-15 | 1 | 0 | no |
| 0001309402 | Green Plains Inc. | GPRE | 2860 | core | manual | A | us | yes | 2026-02-10 | 1 | 1 | yes |
| 0001572386 | GREENWAY TECHNOLOGIES, INC. & SUBSIDIARIES | GWTI | 2860 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-04-15 | 1 | 0 | no |
| 0000885462 | GULF RESOURCES, INC. | GURE | 2800 | core | manual | A | us | yes | 2026-08-17 | 1 | 1 | yes |
| 0000717605 | HEXCEL CORP /DE/ | HXL | 2821 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-02-11 | 1 | 0 | no |
| 0001371451 | HIGHWATER ETHANOL LLC |  | 2860 | core | manual | B | undetermined | yes | 2026-01-22 | 1 | 1 | yes |
| 0001307954 | Huntsman CORP | HUN | 2800 | core | manual | A | us | yes | 2026-02-18 | 1 | 1 | yes |
| 0001089748 | HUNTSMAN INTERNATIONAL LLC |  | 2800 | core | manual | B | us | yes | 2026-02-18 | 1 | 1 | yes |
| 0001653477 | Ingevity Corp | NGVT | 2800 | core | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |
| 0001054905 | INNOSPEC INC. | IOSP | 2800 | core | manual | A | us | yes | 2026-02-18 | 1 | 1 | yes |
| 0001794276 | Intelligent Hotel Group Ltd. |  | 2870 | core | rule | C | us | no | 2025-07-17 | 0 | 0 | no |
| 0000051253 | INTERNATIONAL FLAVORS & FRAGRANCES INC | IFF | 2860 | adjacent | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |
| 0000822663 | INTERPARFUMS INC | IPAR | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-10 | 1 | 0 | no |
| 0001257640 | KRONOS WORLDWIDE INC | KRO | 2810 | core | manual | A | undetermined | yes | 2026-03-09 | 1 | 1 | yes |
| 0001843724 | LanzaTech Global, Inc. | LNZA, LNZAW | 2860 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-31 | 1 | 0 | no |
| 0001084554 | LIGHTBRIDGE Corp | LTBR | 2810 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-02-26 | 1 | 0 | no |
| 0001707925 | LINDE PLC | LIN | 2810 | adjacent | manual | A | foreign | yes | 2026-02-25 | 1 | 1 | yes |
| 0001141240 | LIQUIDMETAL TECHNOLOGIES INC | LQMT | 2800 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-12 | 1 | 0 | no |
| 0001842939 | Longevity Health Holdings, Inc. | XAGE, XAGEW | 2840 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-31 | 1 | 0 | no |
| 0001504678 | Loop Industries, Inc. | LOOP | 2800 | core | manual | A | us | yes | 2026-05-27 | 1 | 1 | yes |
| 0000060714 | LSB INDUSTRIES, INC. | LXU | 2810 | core | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |
| 0001096056 | LUXFER HOLDINGS PLC | LXFR | 2810 | review_required | manual | REVIEW_REQUIRED | foreign | no | 2026-02-24 | 1 | 0 | no |
| 0001489393 | LyondellBasell Industries N.V. | LYB | 2860 | core | manual | A | foreign | yes | 2026-02-20 | 1 | 1 | yes |
| 0000891014 | MINERALS TECHNOLOGIES INC | MTX | 2810 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-02-20 | 1 | 0 | no |
| 0001285785 | MOSAIC CO | MOS | 2870 | core | manual | A | undetermined | yes | 2026-02-27 | 1 | 1 | yes |
| 0001282637 | NEWMARKET CORP | NEU | 2860 | core | manual | A | us | yes | 2026-02-12 | 1 | 1 | yes |
| 0001657045 | NEXT-ChemX Corporation. |  | 2890 | core | rule | C | us | no | 2025-04-30 | 0 | 0 | no |
| 0000072162 | NLI HOLDINGS, INC. | NL | 2810 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-09 | 1 | 0 | no |
| 0000074303 | OLIN Corp | OLN | 2800 | core | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |
| 0001609804 | Orion S.A. | OEC | 2890 | core | manual | A | undetermined | yes | 2026-02-17 | 1 | 1 | yes |
| 0001880319 | Perimeter Group Inc. | PRM | 2800 | core | manual | A | undetermined | yes | 2026-02-26 | 1 | 1 | yes |
| 0000079879 | PPG INDUSTRIES INC | PPG | 2851 | adjacent | manual | A | us | yes | 2026-02-19 | 1 | 1 | yes |
| 0000080424 | PROCTER & GAMBLE Co | PG | 2840 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-08-04 | 1 | 0 | no |
| 0001006028 | PURE BIOSCIENCE, INC. | PURE | 2890 | adjacent | manual | A | us | yes | 2026-10-29 | 1 | 1 | yes |
| 0001575858 | Purebase Corp |  | 2870 | core | rule | B | us | yes | 2026-03-18 | 1 | 1 | yes |
| 0001830033 | PureCycle Technologies, Inc. | PCT, PCTBP, PCTTU, PCTTW | 2821 | core | manual | A | undetermined | yes | 2026-02-26 | 1 | 1 | yes |
| 0000744187 | REX AMERICAN RESOURCES Corp | REX | 2860 | core | manual | A | us | yes | 2026-03-30 | 1 | 1 | yes |
| 0000084748 | ROGERS CORP | ROG | 2821 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-02-19 | 1 | 0 | no |
| 0000110621 | RPM INTERNATIONAL INC/DE/ | RPM | 2851 | adjacent | manual | A | us | yes | 2026-07-22 | 1 | 1 | yes |
| 0000825542 | SCOTTS MIRACLE-GRO CO | SMG | 2870 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-11-24 | 1 | 0 | no |
| 0001680378 | SenesTech, Inc. | SNES | 2870 | core | manual | A | us | yes | 2026-03-13 | 1 | 1 | yes |
| 0000310142 | SENSIENT TECHNOLOGIES CORP | SXT | 2860 | adjacent | manual | A | us | yes | 2026-02-13 | 1 | 1 | yes |
| 0001071840 | SolarWindow Technologies, Inc. | WNDW | 2860 | review_required | manual | REVIEW_REQUIRED | us | no | 2025-11-13 | 1 | 0 | no |
| 0000883107 | SOLESENCE, INC. | SLSN | 2844 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-31 | 1 | 0 | no |
| 0002064953 | Solstice Advanced Materials Inc. | SOLS | 2800 | core | manual | A | us | yes | 2026-02-19 | 1 | 1 | yes |
| 0002086716 | Standard Nuclear, Inc. | STDN | 2810 | review_required | manual | REVIEW_REQUIRED | us | no |  | 0 | 0 | no |
| 0000094049 | STEPAN CO | SCL | 2840 | adjacent | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |
| 0000314227 | TOMI Environmental Solutions, Inc. | TOMZ | 2860 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-31 | 1 | 0 | no |
| 0001519061 | Trinseo PLC | TSEOQ | 2821 | core | manual | A | foreign | yes | 2026-03-13 | 1 | 1 | yes |
| 0001530804 | Tronox Holdings plc | TROX | 2810 | core | manual | A | foreign | yes | 2026-02-20 | 1 | 1 | yes |
| 0000100790 | UNION CARBIDE CORP /NEW/ |  | 2860 | core | manual | A | us | yes | 2026-02-03 | 1 | 1 | yes |
| 0000101295 | UNITED GUARDIAN INC | UG | 2844 | adjacent | manual | A | us | yes | 2026-03-27 | 1 | 1 | yes |
| 0000059255 | VALHI INC /DE/ | VHI | 2810 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-10 | 1 | 0 | no |
| 0001841425 | Verde Clean Fuels, Inc. | VGAS, VGASW | 2860 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-03-27 | 1 | 0 | no |
| 0000105132 | WD 40 CO | WDFC | 2890 | review_required | manual | REVIEW_REQUIRED | us | no | 2026-10-26 | 1 | 0 | no |
| 0001604665 | Westlake Chemical Partners LP | WLKP | 2860 | core | manual | B | us | yes | 2026-03-04 | 1 | 1 | yes |
| 0001262823 | WESTLAKE CORP | WLK | 2860 | core | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |
| 0002035156 | XCF Global Capital, Inc. |  | 2860 | core | rule | C | us | no | 2025-09-15 | 0 | 0 | no |
| 0002019793 | XCF Global, Inc. | SAFX | 2860 | review_required | rule | REVIEW_REQUIRED | us | no | 2026-03-31 | 1 | 0 | no |
