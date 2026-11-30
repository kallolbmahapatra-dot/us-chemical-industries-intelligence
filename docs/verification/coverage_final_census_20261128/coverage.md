# CII corpus coverage: final local census run, rules v1.2 (2026-11-28)

Generated 2026-11-28T11:47:33+00:00; serving index `c2_v1_e2`. Read-only SELECTs over the catalogue database; nothing is estimated.

## Company funnel

| Step | Companies | Rule |
|---|---:|---|
| Discovered | 1355 | issuers in the catalogue (SEC census of the discovery SICs, nominations or seed) |
| Active operating | 155 | SEC-active periodic filer, entity type operating |
| Core or adjacent, active | 108 | eligibility classification |
| **Eligible** | **107** | core/adjacent, active, availability tier A or B |
| Eligible, US-domiciled | 90 | incorporated in a US state or DC |
| **Ingested** | **107** | eligible, at least one filing parsed |
| **Searchable** | **107** | eligible, at least one filing in the serving index |
| **Distinct eligible companies** | **101** | co-registrants and evidenced subsidiaries counted once |
| Distinct companies, ingested | 101 | of the distinct eligible companies |
| Distinct companies, searchable | 101 | of the distinct eligible companies |

Eligible issuers by classification: {'core': 57, 'adjacent': 50}; distinct companies by classification: {'core': 51, 'adjacent': 50}; by tier: {'A': 99, 'B': 8}; by domicile: {'us': 90, 'undetermined': 11, 'foreign': 6}; by discovery source: {'sic_2800_2899': 86, 'nominated': 16, 'supplemental_sic': 5}.

| Classification / business category | Eligible issuers |
|---|---:|
| core / specialty_chemicals | 20 |
| core / industrial_organic | 10 |
| core / agricultural_chemicals | 9 |
| core / industrial_inorganic | 9 |
| adjacent / personal_care_consumer | 8 |
| core / plastics_resins_elastomers | 8 |
| adjacent / soaps_detergents_cleaning | 6 |
| adjacent / specialty_chemicals | 6 |
| adjacent / plastics_resins_elastomers | 5 |
| adjacent / specialty_ingredients | 5 |
| adjacent / paints_coatings | 4 |
| adjacent / agricultural_chemicals | 3 |
| adjacent / industrial_gases | 3 |
| adjacent / industrial_inorganic | 3 |
| adjacent / plastics_conversion | 3 |
| adjacent / chemical_distribution | 2 |
| adjacent / adhesives_sealants | 1 |
| adjacent / surface_active_agents | 1 |
| core / adhesives_sealants | 1 |

### Same company, counted once

| CIK | Issuer | Same company as | Basis | Evidence |
|---|---|---|---|---|
| 0001089748 | HUNTSMAN INTERNATIONAL LLC | Huntsman CORP | co_registrant | files the same 10-K (0001437749-26-004524, filed 2026-02-18) |
| 0000030554 | EIDP, Inc. | Corteva, Inc. | co_registrant | files the same 10-K (0001755672-26-000004, filed 2026-02-12) |
| 0000029915 | DOW CHEMICAL CO /DE/ | DOW INC. | co_registrant | files the same 10-K (0001751788-26-000018, filed 2026-02-03) |
| 0000100790 | UNION CARBIDE CORP /NEW/ | DOW CHEMICAL CO /DE/ | subsidiary_of | "Union Carbide Corporation is a chemicals and polymers company that has been a wholly owned subsidiary of The Dow Chemical Company ("TDCC") since 2001." (https://www.sec.gov/Archives/edgar/data/100790/000002991526000004/ucc-20251231.htm) |
| 0001604665 | Westlake Chemical Partners LP | WESTLAKE CORP | controlled_by | "As of December 31, 2025, Westlake held a 77.2% limited partner interest in OpCo and held a 40.1% limited partner interest in us (consisting of 14,122,230 common units), our general partner interest and our incentive distribution rights." (https://www.sec.gov/Archives/edgar/data/1604665/000160466526000010/wlkp-20251231.htm) |
| 0001257640 | KRONOS WORLDWIDE INC | VALHI INC /DE/ | subsidiary_of | "Valhi, Inc. (NYSE: VHI) is primarily a holding company. We operate through our wholly-owned and majority-owned subsidiaries, including NL Industries, Inc., Kronos Worldwide, Inc., CompX International Inc., Basic Management, Inc. and The LandWell Company." (https://www.sec.gov/Archives/edgar/data/59255/000110465926025847/vhl-20251231x10k.htm) |

## Census

Issuers discovered: 1355. By SEC reporting status: {'deregistered': 529, 'never_periodic': 372, 'inactive': 279, 'active': 175}. By entity type: {'operating': 905, 'other': 450}.

Active operating issuers by classification: {'core': 58, 'adjacent': 50, 'excluded': 46, 'review_required': 1}; by domicile: {'us': 134, 'undetermined': 13, 'foreign': 8}.

## Filings

Tracked filings (all issuers): 78688; of eligible issuers: 20613 ({'8-K': 14805, '10-Q': 4109, '10-K': 1426, 'NT': 190, 'DELIST': 54, 'DEREG': 17, '20-F': 12}). Ingested (parsed) filings of eligible issuers: 106. Serving-index state of those ingested filings: {'complete': 106}.

| Form | Ingested filings | Issuers | Earliest period end | Latest period end | Period-end years |
|---|---:|---:|---|---|---|
| 10-K | 104 | 104 | 2025-10-31 | 2026-09-30 | {'2025': 82, '2026': 22} |
| 10-Q | 2 | 1 | 2026-06-30 | 2026-09-30 | {'2026': 2} |

## Exclusions

* Not SEC-active: {'deregistered': 529, 'never_periodic': 372, 'inactive': 279}
* Active but not an operating entity: 20
* Active operating, classified excluded: {'manual_review': 46}
* Active operating, awaiting classification review: 1
* Core/adjacent and active but not tier A/B: {'C': 1}

## Failures

* Filings of eligible issuers with an error code: none
* Quarantined filings: 0
* Availability failure reasons (core/adjacent issuers): {'CORE_CONCEPT_MISSING': 7, 'NO_PERIODIC_IN_WINDOW': 1, 'QUARTERLY_OVERDUE': 2, 'NT_EXTENSION_NOT_APPLIED': 2, 'PERIOD_INCONSISTENT': 3}

## Companies (SEC-active; core, adjacent and review-required)

| CIK | Company | Tickers | SIC | Found by | Classification | Category | Basis | Tier | Domicile | Eligible | Latest 10-K | Ingested | Indexed | Searchable | Same company as |
|---|---|---|---|---|---|---|---|---|---|---|---|---:|---:|---|---|
| 0001673985 | AdvanSix Inc. | ASIX | 2821 | sic_2800_2899 | core | plastics_resins_elastomers | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |  |
| 0000738214 | AEMETIS, INC | AMTX | 2860 | sic_2800_2899 | core | industrial_organic | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |  |
| 0000002969 | Air Products & Chemicals, Inc. | APD | 2810 | sic_2800_2899 | adjacent | industrial_gases | manual | A | us | yes | 2026-11-19 | 1 | 1 | yes |  |
| 0000915913 | ALBEMARLE CORP | ALB, ALB-PA | 2821 | sic_2800_2899 | core | industrial_inorganic | manual | A | us | yes | 2026-02-11 | 1 | 1 | yes |  |
| 0000778164 | Alto Ingredients, Inc. | ALTO | 2860 | sic_2800_2899 | core | industrial_organic | manual | A | us | yes | 2026-03-13 | 1 | 1 | yes |  |
| 0000005981 | AMERICAN VANGUARD CORP | AVD | 2870 | sic_2800_2899 | core | agricultural_chemicals | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |  |
| 0001515156 | Arq, Inc. | ARQ | 2890 | sic_2800_2899 | core | specialty_chemicals | manual | A | undetermined | yes | 2026-03-10 | 1 | 1 | yes |  |
| 0000095953 | ASCENT INDUSTRIES CO. | ACNT | 2800 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-03-03 | 1 | 1 | yes |  |
| 0001674862 | ASHLAND INC. | ASH | 5160 | supplemental_sic | core | specialty_chemicals | manual | A | us | yes | 2026-11-20 | 1 | 1 | yes |  |
| 0001921865 | ASP Isotopes Inc. | ASPI | 2890 | sic_2800_2899 | adjacent | industrial_gases | manual | A | us | yes | 2026-04-10 | 1 | 1 | yes |  |
| 0001145986 | ASPEN AEROGELS INC | ASPN | 5030 | nominated | adjacent | specialty_chemicals | manual | A | us | yes | 2026-03-13 | 1 | 1 | yes |  |
| 0001122976 | AVIENT CORP | AVNT | 2821 | sic_2800_2899 | core | specialty_chemicals | manual | A | undetermined | yes | 2026-02-17 | 1 | 1 | yes |  |
| 0001616862 | Axalta Coating Systems Ltd. | AXTA | 2851 | sic_2800_2899 | adjacent | paints_coatings | manual | A | foreign | yes | 2026-02-13 | 1 | 1 | yes |  |
| 0000009326 | BALCHEM CORP | BCPC | 2800 | sic_2800_2899 | adjacent | specialty_ingredients | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |  |
| 0000880242 | BIOLARGO, INC. | BLGO | 2800 | sic_2800_2899 | adjacent | soaps_detergents_cleaning | manual | A | us | yes | 2026-03-04 | 1 | 1 | yes |  |
| 0000016040 | CABOT CORP | CBT | 2890 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-11-20 | 1 | 1 | yes |  |
| 0002013745 | Calumet, Inc. /DE | CLMT | 2911 | nominated | adjacent | specialty_chemicals | manual | A | undetermined | yes | 2026-02-27 | 1 | 1 | yes |  |
| 0001306830 | Celanese Corp | CE | 2820 | sic_2800_2899 | core | plastics_resins_elastomers | manual | A | us | yes | 2026-02-24 | 1 | 1 | yes |  |
| 0001324404 | CF Industries Holdings, Inc. | CF | 2870 | sic_2800_2899 | core | agricultural_chemicals | manual | A | us | yes | 2026-02-25 | 1 | 1 | yes |  |
| 0001627223 | Chemours Co | CC | 2800 | sic_2800_2899 | core | industrial_inorganic | manual | A | us | yes | 2026-02-24 | 1 | 1 | yes |  |
| 0000313927 | CHURCH & DWIGHT CO INC /DE/ | CHD | 2840 | sic_2800_2899 | adjacent | soaps_detergents_cleaning | manual | A | us | yes | 2026-02-12 | 1 | 1 | yes |  |
| 0000894556 | CitroTech Inc. | CITR | 2800 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-03-30 | 1 | 1 | yes |  |
| 0000021076 | CLOROX CO /DE/ | CLX | 2842 | sic_2800_2899 | adjacent | soaps_detergents_cleaning | manual | B | us | yes | 2026-08-07 | 1 | 1 | yes |  |
| 0000021665 | COLGATE PALMOLIVE CO | CL | 2844 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | us | yes | 2026-02-23 | 1 | 1 | yes |  |
| 0001227654 | COMPASS MINERALS INTERNATIONAL INC | CMP | 1400 | nominated | adjacent | agricultural_chemicals | manual | A | us | yes | 2026-11-25 | 1 | 1 | yes |  |
| 0001026655 | CORE MOLDING TECHNOLOGIES INC | CMT | 3089 | supplemental_sic | adjacent | plastics_conversion | manual | A | us | yes | 2026-03-10 | 1 | 1 | yes |  |
| 0001755672 | Corteva, Inc. | CTVA | 0100 | nominated | core | agricultural_chemicals | manual | A | us | yes | 2026-02-12 | 1 | 1 | yes |  |
| 0001024305 | COTY INC. | COTY | 2844 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | undetermined | yes | 2026-08-20 | 1 | 1 | yes |  |
| 0001106861 | CS DIAGNOSTICS CORP. |  | 2842 | sic_2800_2899 | review_required | soaps_detergents_cleaning | rule | REVIEW_REQUIRED | us | no | 2026-04-15 | 1 | 0 | no |  |
| 0001624794 | CSW INDUSTRIALS, INC. | CSW | 2891 | sic_2800_2899 | adjacent | adhesives_sealants | manual | A | us | yes | 2026-05-26 | 1 | 1 | yes |  |
| 0001425292 | CVR PARTNERS, LP | UAN | 2870 | sic_2800_2899 | core | agricultural_chemicals | manual | B | us | yes | 2026-02-18 | 1 | 1 | yes |  |
| 0000029915 | DOW CHEMICAL CO /DE/ |  | 2821 | sic_2800_2899 | core | plastics_resins_elastomers | manual | B | us | yes | 2026-02-03 | 3 | 3 | yes | DOW INC. |
| 0001751788 | DOW INC. | DOW | 2821 | sic_2800_2899 | core | plastics_resins_elastomers | manual | A | us | yes | 2026-02-03 | 3 | 3 | yes |  |
| 0001666700 | DuPont de Nemours, Inc. | DD | 2821 | sic_2800_2899 | adjacent | plastics_resins_elastomers | manual | A | us | yes | 2026-02-17 | 1 | 1 | yes |  |
| 0001600033 | e.l.f. Beauty, Inc. | ELF | 2844 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | us | yes | 2026-05-21 | 1 | 1 | yes |  |
| 0000915389 | EASTMAN CHEMICAL CO | EMN | 2821 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-02-13 | 1 | 1 | yes |  |
| 0000031462 | ECOLAB INC. | ECL | 2840 | sic_2800_2899 | adjacent | soaps_detergents_cleaning | manual | A | us | yes | 2026-02-23 | 1 | 1 | yes |  |
| 0001708035 | Ecovyst Inc. | ECVT | 2800 | sic_2800_2899 | core | industrial_inorganic | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |  |
| 0001096752 | EDGEWELL PERSONAL CARE Co | EPC | 2844 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | us | yes | 2026-11-13 | 1 | 1 | yes |  |
| 0000030554 | EIDP, Inc. | CTA-PA, CTA-PB | 2820 | sic_2800_2899 | core | agricultural_chemicals | manual | B | us | yes | 2026-02-12 | 1 | 1 | yes | Corteva, Inc. |
| 0001590714 | Element Solutions Inc | ESI | 2890 | sic_2800_2899 | core | specialty_chemicals | manual | A | undetermined | yes | 2026-02-18 | 1 | 1 | yes |  |
| 0000857949 | Enlightify Inc. |  | 2870 | sic_2800_2899 | core | agricultural_chemicals | manual | C | us | no | 2025-10-21 | 0 | 0 | no |  |
| 0001101302 | ENTEGRIS INC | ENTG | 3089 | supplemental_sic | adjacent | specialty_chemicals | manual | A | us | yes | 2026-02-11 | 1 | 1 | yes |  |
| 0001001250 | ESTEE LAUDER COMPANIES INC | EL | 2844 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | us | yes | 2026-08-19 | 1 | 1 | yes |  |
| 0001069394 | FLEXIBLE SOLUTIONS INTERNATIONAL INC | FSI | 2890 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-04-15 | 1 | 1 | yes |  |
| 0000928054 | FLOTEK INDUSTRIES INC/CN/ | FTK | 2890 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |  |
| 0000037785 | FMC CORP | FMC | 2800 | sic_2800_2899 | core | agricultural_chemicals | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |  |
| 0000039368 | FULLER H B CO | FUL | 2891 | sic_2800_2899 | core | adhesives_sealants | manual | A | us | yes | 2026-01-22 | 1 | 1 | yes |  |
| 0001337298 | FutureFuel Corp. | FF | 2860 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |  |
| 0001392380 | Gevo, Inc. | GEVO | 2860 | sic_2800_2899 | core | industrial_organic | manual | A | us | yes | 2026-03-05 | 1 | 1 | yes |  |
| 0001309402 | Green Plains Inc. | GPRE | 2860 | sic_2800_2899 | core | industrial_organic | manual | A | us | yes | 2026-02-10 | 1 | 1 | yes |  |
| 0000885462 | GULF RESOURCES, INC. | GURE | 2800 | sic_2800_2899 | core | industrial_inorganic | manual | A | us | yes | 2026-08-17 | 1 | 1 | yes |  |
| 0000046250 | HAWKINS INC | HWKN | 5160 | supplemental_sic | adjacent | chemical_distribution | manual | A | us | yes | 2026-05-13 | 1 | 1 | yes |  |
| 0000717605 | HEXCEL CORP /DE/ | HXL | 2821 | sic_2800_2899 | adjacent | plastics_resins_elastomers | manual | A | us | yes | 2026-02-11 | 1 | 1 | yes |  |
| 0001371451 | HIGHWATER ETHANOL LLC |  | 2860 | sic_2800_2899 | core | industrial_organic | manual | B | undetermined | yes | 2026-01-22 | 1 | 1 | yes |  |
| 0000925528 | HUDSON TECHNOLOGIES INC /NY | HDSN | 5080 | nominated | adjacent | chemical_distribution | manual | A | us | yes | 2026-03-16 | 1 | 1 | yes |  |
| 0001307954 | Huntsman CORP | HUN | 2800 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-02-18 | 1 | 1 | yes |  |
| 0001089748 | HUNTSMAN INTERNATIONAL LLC |  | 2800 | sic_2800_2899 | core | industrial_organic | manual | B | us | yes | 2026-02-18 | 1 | 1 | yes | Huntsman CORP |
| 0001653477 | Ingevity Corp | NGVT | 2800 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0001054905 | INNOSPEC INC. | IOSP | 2800 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-02-18 | 1 | 1 | yes |  |
| 0000051253 | INTERNATIONAL FLAVORS & FRAGRANCES INC | IFF | 2860 | sic_2800_2899 | adjacent | specialty_ingredients | manual | A | us | yes | 2026-02-27 | 1 | 1 | yes |  |
| 0000822663 | INTERPARFUMS INC | IPAR | 2844 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | us | yes | 2026-03-10 | 1 | 1 | yes |  |
| 0001421461 | Intrepid Potash, Inc. | IPI | 1400 | nominated | core | agricultural_chemicals | manual | A | us | yes | 2026-03-05 | 1 | 1 | yes |  |
| 0001315257 | Koppers Holdings Inc. | KOP | 2400 | nominated | core | specialty_chemicals | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0001257640 | KRONOS WORLDWIDE INC | KRO | 2810 | sic_2800_2899 | core | industrial_inorganic | manual | A | undetermined | yes | 2026-03-09 | 1 | 1 | yes | VALHI INC /DE/ |
| 0001707925 | LINDE PLC | LIN | 2810 | sic_2800_2899 | adjacent | industrial_gases | manual | A | foreign | yes | 2026-02-25 | 1 | 1 | yes |  |
| 0001842939 | Longevity Health Holdings, Inc. | XAGE, XAGEW | 2840 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | us | yes | 2026-03-31 | 1 | 1 | yes |  |
| 0001504678 | Loop Industries, Inc. | LOOP | 2800 | sic_2800_2899 | core | plastics_resins_elastomers | manual | A | us | yes | 2026-05-27 | 1 | 1 | yes |  |
| 0000060714 | LSB INDUSTRIES, INC. | LXU | 2810 | sic_2800_2899 | core | industrial_inorganic | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0001096056 | LUXFER HOLDINGS PLC | LXFR | 2810 | sic_2800_2899 | adjacent | industrial_inorganic | manual | A | foreign | yes | 2026-02-24 | 1 | 1 | yes |  |
| 0001489393 | LyondellBasell Industries N.V. | LYB | 2860 | sic_2800_2899 | core | industrial_organic | manual | A | foreign | yes | 2026-02-20 | 1 | 1 | yes |  |
| 0000041719 | Magnera Corp | MAGN | 2621 | nominated | adjacent | plastics_conversion | manual | A | us | yes | 2026-11-25 | 1 | 1 | yes |  |
| 0001000623 | Mativ Holdings, Inc. | MATV | 2621 | nominated | adjacent | plastics_conversion | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0000891014 | MINERALS TECHNOLOGIES INC | MTX | 2810 | sic_2800_2899 | adjacent | industrial_inorganic | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |  |
| 0001285785 | MOSAIC CO | MOS | 2870 | sic_2800_2899 | core | agricultural_chemicals | manual | A | undetermined | yes | 2026-02-27 | 1 | 1 | yes |  |
| 0001282637 | NEWMARKET CORP | NEU | 2860 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-02-12 | 1 | 1 | yes |  |
| 0000875582 | NORTHERN TECHNOLOGIES INTERNATIONAL CORP | NTIC | 3470 | nominated | adjacent | specialty_chemicals | manual | A | us | yes | 2026-11-19 | 1 | 1 | yes |  |
| 0000074303 | OLIN Corp | OLN | 2800 | sic_2800_2899 | core | industrial_inorganic | manual | A | us | yes | 2026-02-20 | 1 | 1 | yes |  |
| 0001609804 | Orion S.A. | OEC | 2890 | sic_2800_2899 | core | specialty_chemicals | manual | A | undetermined | yes | 2026-02-17 | 1 | 1 | yes |  |
| 0000076267 | PARK AEROSPACE CORP | PKE | 3728 | nominated | adjacent | plastics_resins_elastomers | manual | A | us | yes | 2026-05-29 | 1 | 1 | yes |  |
| 0001880319 | Perimeter Group Inc. | PRM | 2800 | sic_2800_2899 | core | specialty_chemicals | manual | A | undetermined | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0000079879 | PPG INDUSTRIES INC | PPG | 2851 | sic_2800_2899 | adjacent | paints_coatings | manual | A | us | yes | 2026-02-19 | 1 | 1 | yes |  |
| 0000080424 | PROCTER & GAMBLE Co | PG | 2840 | sic_2800_2899 | adjacent | soaps_detergents_cleaning | manual | A | us | yes | 2026-08-04 | 1 | 1 | yes |  |
| 0001006028 | PURE BIOSCIENCE, INC. | PURE | 2890 | sic_2800_2899 | adjacent | soaps_detergents_cleaning | manual | A | us | yes | 2026-10-29 | 1 | 1 | yes |  |
| 0001575858 | Purebase Corp |  | 2870 | sic_2800_2899 | adjacent | agricultural_chemicals | manual | B | us | yes | 2026-03-18 | 1 | 1 | yes |  |
| 0001830033 | PureCycle Technologies, Inc. | PCT, PCTBP, PCTTU, PCTTW | 2821 | sic_2800_2899 | core | plastics_resins_elastomers | manual | A | undetermined | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0002058873 | Qnity Electronics, Inc. | Q | 3674 | nominated | adjacent | specialty_chemicals | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0000081362 | QUAKER CHEMICAL CORP | KWR | 2990 | supplemental_sic | core | specialty_chemicals | manual | A | us | yes | 2026-02-23 | 1 | 1 | yes |  |
| 0001597672 | RAYONIER ADVANCED MATERIALS INC. | RYAM | 2611 | nominated | adjacent | specialty_ingredients | manual | A | us | yes | 2026-03-05 | 1 | 1 | yes |  |
| 0000744187 | REX AMERICAN RESOURCES Corp | REX | 2860 | sic_2800_2899 | core | industrial_organic | manual | A | us | yes | 2026-03-30 | 1 | 1 | yes |  |
| 0000084748 | ROGERS CORP | ROG | 2821 | sic_2800_2899 | adjacent | plastics_resins_elastomers | manual | A | us | yes | 2026-02-19 | 1 | 1 | yes |  |
| 0000110621 | RPM INTERNATIONAL INC/DE/ | RPM | 2851 | sic_2800_2899 | adjacent | paints_coatings | manual | A | us | yes | 2026-07-22 | 1 | 1 | yes |  |
| 0000825542 | SCOTTS MIRACLE-GRO CO | SMG | 2870 | sic_2800_2899 | adjacent | agricultural_chemicals | manual | A | us | yes | 2026-11-24 | 1 | 1 | yes |  |
| 0001680378 | SenesTech, Inc. | SNES | 2870 | sic_2800_2899 | core | agricultural_chemicals | manual | A | us | yes | 2026-03-13 | 1 | 1 | yes |  |
| 0000310142 | SENSIENT TECHNOLOGIES CORP | SXT | 2860 | sic_2800_2899 | adjacent | specialty_ingredients | manual | A | us | yes | 2026-02-13 | 1 | 1 | yes |  |
| 0000089800 | SHERWIN WILLIAMS CO | SHW | 5200 | nominated | adjacent | paints_coatings | manual | A | us | yes | 2026-02-19 | 1 | 1 | yes |  |
| 0000883107 | SOLESENCE, INC. | SLSN | 2844 | sic_2800_2899 | adjacent | personal_care_consumer | manual | A | us | yes | 2026-03-31 | 1 | 1 | yes |  |
| 0002064953 | Solstice Advanced Materials Inc. | SOLS | 2800 | sic_2800_2899 | core | specialty_chemicals | manual | A | us | yes | 2026-02-19 | 1 | 1 | yes |  |
| 0000094049 | STEPAN CO | SCL | 2840 | sic_2800_2899 | adjacent | surface_active_agents | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |  |
| 0000844965 | TETRA TECHNOLOGIES INC | TTI | 1311 | nominated | adjacent | industrial_inorganic | manual | A | us | yes | 2026-02-25 | 1 | 1 | yes |  |
| 0001519061 | Trinseo PLC | TSEOQ | 2821 | sic_2800_2899 | core | plastics_resins_elastomers | manual | A | foreign | yes | 2026-03-13 | 1 | 1 | yes |  |
| 0001530804 | Tronox Holdings plc | TROX | 2810 | sic_2800_2899 | core | industrial_inorganic | manual | A | foreign | yes | 2026-02-20 | 1 | 1 | yes |  |
| 0000100726 | UNIFI INC | UFI | 2200 | nominated | adjacent | plastics_resins_elastomers | manual | A | us | yes | 2026-08-26 | 1 | 1 | yes |  |
| 0000100790 | UNION CARBIDE CORP /NEW/ |  | 2860 | sic_2800_2899 | core | industrial_organic | manual | A | us | yes | 2026-02-03 | 1 | 1 | yes | DOW INC. |
| 0000101295 | UNITED GUARDIAN INC | UG | 2844 | sic_2800_2899 | adjacent | specialty_ingredients | manual | A | us | yes | 2026-03-27 | 1 | 1 | yes |  |
| 0000059255 | VALHI INC /DE/ | VHI | 2810 | sic_2800_2899 | core | industrial_inorganic | manual | A | us | yes | 2026-03-10 | 1 | 1 | yes |  |
| 0000105132 | WD 40 CO | WDFC | 2890 | sic_2800_2899 | adjacent | specialty_chemicals | manual | A | us | yes | 2026-10-26 | 1 | 1 | yes |  |
| 0001604665 | Westlake Chemical Partners LP | WLKP | 2860 | sic_2800_2899 | core | industrial_organic | manual | B | us | yes | 2026-03-04 | 1 | 1 | yes | WESTLAKE CORP |
| 0001262823 | WESTLAKE CORP | WLK | 2860 | sic_2800_2899 | core | plastics_resins_elastomers | manual | A | us | yes | 2026-02-26 | 1 | 1 | yes |  |
