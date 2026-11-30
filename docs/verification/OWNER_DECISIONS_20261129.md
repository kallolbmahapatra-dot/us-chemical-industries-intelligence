# CII PR #31: owner decisions of 2026-11-29

> **Addendum 2026-11-30.** The owner approved all six recommendations of §4 as recommended
> (`docs/decisions/ADR-0019-owner-authorization-capstone-launch-20261130.md` §1). No classification or category
> changed. The status labels below were updated on 2026-11-30 and marked as such; the 2026-11-29 review text is
> otherwise unchanged.

This file records the owner's decisions on the open items of the final corrections report
(`FINAL_CORRECTIONS_REPORT_20261129.md`, §14.7), what was done about each, and the individual review the owner asked
for. It does not repeat the evidence report. Machine-readable status of each corrected decision:
`classification_evidence_reconciliation_20261129.json` (`owner_decision`).

## 1. Decisions

| Company / group | Owner decision (2026-11-29) | Status |
|---|---|---|
| ASP Isotopes | Retain adjacent / industrial_gases | **Approved, retained** (§2) |
| Valhi | Restore the word "principal" if the original segment table supports it | **Verified and restored** (§3); its evidence correction is still pending (§4.6) |
| Ecolab, The Dow Chemical Company, Westlake Chemical Partners, Entegris, Qnity, Valhi | Review individually | Reviewed (§4); ~~all six pending owner approval~~ **all six approved by the owner on 2026-11-30** (ADR-0019 §1) |

No classification and no business category was changed by any of this. The review file
(`config/classification_reviews.v1.csv`) changed in one row: Valhi's rationale and evidence note.

**Closure pass (2026-11-29).** Every filing, quote and figure below was re-verified independently against the
SEC filings (`FINAL_CORRECTIONS_REPORT_20261129.md` §16.3, with a confidence rating per company). Two documentation
errors in §4.2 and an overstatement in §2 were corrected in place and are marked; the review file is unchanged.

## 2. ASP Isotopes (CIK 0001921865): approved, classification retained

The classification stays **adjacent / industrial_gases** by owner decision, on the company's current portfolio, with
the limitations the filing discloses kept on record. Nothing in the review row was changed for this decision.

Rationale on record (unchanged):

> ASP Isotopes owns Renergen (acquired January 2026), an integrated producer of liquid helium and LNG, and reports
> that commercial production of enriched isotopes began in 2025, although its risk factors say it has not yet produced
> commercial quantities of isotopes; an industrial-gas and advanced-materials business adjacent to chemicals.

What the decision rests on, and what it does not (10-K 0001193125-26-151294, filed 2026-04-10; every passage below
was verified verbatim in the independent review):

| Point | Fact from the filing |
|---|---|
| Reporting period | The 10-K reports on the fiscal year ended 2025-12-31. |
| Renergen | "On January 6, 2026, the Company completed the acquisition of Renergen" (Item 8). The acquisition is after the reported fiscal year: Renergen is **not** part of fiscal 2025 operating revenue. |
| Basis of the category | Renergen is "the first integrated producer of both liquid helium and LNG" (Item 1). Its liquid helium business is what supports the industrial-gases classification. *(Closure pass 2026-11-29: the filing is not consistent on whether liquid helium is produced yet. Item 7 says "Phase 1 of the Virginia Gas Project has commenced commercial LNG and liquid helium operations"; Item 1 says "Phase 1 has commenced commercial LNG operations" and that once the tie-in connections are complete the facility "is expected to … include liquid helium operations". The earlier wording "supports the classification today" is withdrawn; the category rests on Renergen's helium business as the filing describes it, not on demonstrated helium output.)* |
| Isotopes | Item 1 says commercial production "commenced" in 2025; Item 1A says "we have not yet produced any commercial quantities of isotopes" and that no revenue is attributable to isotopes. The filing targets the first commercial shipments for 2026. *(Closure pass: Item 1 says production began at "both" enrichment facilities; Item 1A says "we have completed the construction of one isotope enrichment facility". Item 1 dates the start to the "first quarter" in one place and the "first half" of 2025 in another.)* |
| FY2025 revenue (closure pass) | USD 23.849 million: construction services (Skyline, Hong Kong) 18.175 (76.2%) and "specialist isotopes and related services" 5.674 (23.8%), the latter being nuclear-medicine doses for PET scanning (PET Labs, East Coast Nuclear Pharmacy), not enriched isotopes. No FY2025 revenue is from industrial gases or enriched isotopes. |

The schema of the review file has no owner-approval column and none was added. The approval is recorded in the
existing free-text status field of the verification record (`classification_review_final_20261128.json`, `review`),
in the reconciliation (`owner_decision`), here and in the final corrections report (§15).

## 3. Valhi (CIK 0000059255): "principal" restored after checking the segment table

Source: the 2025 10-K, accession 0001104659-26-025847, filed 2026-03-10,
<https://www.sec.gov/Archives/edgar/data/59255/000110465926025847/vhl-20251231x10k.htm>, downloaded again for this
check. The figures below were read twice from the filing itself, not copied from the earlier report: from the
visible table of **Note 2 – Business and geographic segments**, and from the filing's tagged values (net sales by
business segment). Both agree.

Net sales, USD millions, years ended December 31:

| Segment | 2023 | 2024 | 2025 |
|---|---:|---:|---:|
| Chemicals | 1,666.5 | 1,887.1 | 1,859.4 |
| Component products | 161.3 | 145.9 | 158.3 |
| Real estate management and development | 93.9 | 71.8 | 59.3 |
| **Total net sales** (consolidated) | **1,921.7** | **2,104.8** | **2,077.0** |
| Chemicals share | 86.7% | 89.7% | 89.5% |

Arithmetic for 2025: 1,859.4 + 158.3 + 59.3 = 2,077.0, which equals consolidated net sales, so the segments
reconcile with no elimination. 1,859.4 / 2,077.0 = 89.5%. The Chemicals figure is reported by the filing, not only
implied. The earlier report's figures (2,077.0, 158.3, 59.3, about 1,859.4) are confirmed.

Is Chemicals the dominant operating business? By net sales, yes, in each of the three years. One qualification
from the same note has to be on record: by operating result it was not in 2025.

| Operating income (loss), USD millions | 2023 | 2024 | 2025 |
|---|---:|---:|---:|
| Chemicals | (41.1) | 138.5 | (24.5) |
| Component products | 25.4 | 17.0 | 22.6 |
| Real estate management and development | 49.9 | 55.2 | 65.2 |

The word "principal" is therefore restored **by net sales**, and the rationale says so.

Rationale now on record:

> Valhi is a holding company whose principal consolidated operating business, by net sales (about 90% of 2025
> consolidated net sales), is its Chemicals Segment, operated through its majority control of Kronos Worldwide, a
> leading global producer of titanium dioxide pigments; it is the parent of catalogued Kronos and is counted once with
> it.

Control of Kronos, from Note 2: "Our control of Kronos includes 50% we hold directly and 31% held directly by NL. We
own 83% of NL." Classification and category are unchanged (core / industrial_inorganic). The evidence note keeps the
verified Item 1 quote and now also cites the 2025 figures of the Note 2 table. A test
(`test_valhi_principal_rests_on_the_recorded_segment_figures`) fails if the recorded figures stop reconciling, if the
share is no longer about 90%, or if the row no longer cites them.

## 4. Individual review of the six additional evidence corrections

**Status of all six: APPROVED BY THE OWNER ON 2026-11-30, as recommended (ADR-0019 §1; updated 2026-11-30).** On 2026-11-29 they were recommendations pending approval. Nothing was approved, rejected or changed
on their strength; the only change among the six is Valhi's wording, which the owner directed (§3).

Scope of each review: the Item 1 business description, segment descriptions and segment revenue (read from the
filing's tagged values and checked against the text), ownership and the period the filing covers, and a search of
the filing for statements that qualify or contradict the rationale. The quotes themselves were verified verbatim
earlier (final corrections report §14.2). No objectively demonstrable factual error was found in any of the six.

### 4.1 Ecolab (CIK 0000031462): adjacent / soaps_detergents_cleaning

10-K 0001104659-26-018357, fiscal 2025.

* **Business substance.** A manufacturer: "We manufacture most of our products and related equipment in
  Company-operated manufacturing facilities. Some products are also produced for us by third-party contract
  manufacturers." Item 2: "Our manufacturing facilities produce chemical products and equipment for all our operating
  segments". Raw materials are inorganic and organic chemicals. Item 1A: "As a manufacturer and supplier of chemical
  products".
* **Materiality.** 2025 net sales USD 16,081.2 million: Global Water 7,982.4 (49.6%), Global Institutional &
  Specialty 6,104.6 (38.0%), Global Pest Elimination 1,246.3 (7.8%), Global Life Sciences 747.9 (4.7%). By type:
  product and equipment 12,618.5 (78.5%), service and lease 3,462.7 (21.5%). Chemical products are the principal
  business; the filing does not separate chemical products from equipment.
* **Ownership and period.** Fiscal 2025. Ovivo's electronics business, a provider of "ultrapure water technologies
  for semiconductor manufacturing", was acquired on 2025-12-16 for USD 1.6 billion, fifteen days before year end.
* **Counter-evidence.** Ecolab describes itself as a provider of "solutions and services"; about a fifth of sales is
  service and lease; Pest Elimination is a service. The category names cleaning products, while the largest segment
  is water treatment and process chemistry. None of this contradicts adjacent.
* **Assessment.** Evidence correction accurate: yes. Rationale fully supported: yes.
* **Recommendation: approve.** Keep adjacent (one of the seven classifications approved before this PR). Confidence:
  high on substance. Open question for the owner, no change proposed: whether the category label should reflect that
  water treatment, not cleaning products, is the largest segment.

### 4.2 The Dow Chemical Company (CIK 0000029915): core / plastics_resins_elastomers

Combined 10-K of Dow Inc. and The Dow Chemical Company (TDCC), accession 0001751788-26-000018, fiscal 2025.

* **Business substance.** A chemical and materials manufacturer with manufacturing sites in 29 countries: ethylene,
  propylene and polyethylene; polyurethanes and industrial intermediates; acrylic, cellulosic and silicone materials.
* **Materiality.** 2025 net sales USD 39,968 million: Packaging & Specialty Plastics 19,970 (50.0%; of which the
  Packaging and Specialty Plastics business 14,594 and Hydrocarbons & Energy 5,376), Industrial Intermediates &
  Infrastructure 11,163 (27.9%), Performance Materials & Coatings 8,134 (20.4%), Corporate 701 (1.8%). The whole
  business is chemical.
* **Ownership and period.** "Dow Inc. operates all of its businesses through TDCC, a wholly owned subsidiary"; the
  combined report is "equally applicable to both Dow Inc. and TDCC, except where otherwise noted". The two
  registrants are counted once (co-registrants of one 10-K). In 2025 Dow sold 49% of its infrastructure subsidiary,
  Diamond Infrastructure Solutions (40% on 2025-05-01 and a further 9% on 2025-08-29), and announced three European
  shutdowns: an ethylene cracker in Böhlen and chlor-alkali and vinyl assets in Schkopau, Germany, by the end of
  2027, and the basics siloxanes plant in Barry, United Kingdom, by mid-2026; none affects the classification.
  *(Corrected in the closure pass of 2026-11-29: this sentence said "sold 40%" and "two European assets"; both were
  checked against the filing's text.)*
* **Counter-evidence.** None found. The primary quote's subject, "The business", is the Packaging and Specialty
  Plastics business named in the sentence before it; that business is 36.5% of sales and its segment 50.0%.
* **Assessment.** Evidence correction accurate: yes. Rationale fully supported: yes.
* **Recommendation: approve.** Core is clear. Confidence: high. No open question.

### 4.3 Westlake Chemical Partners (CIK 0001604665): core / industrial_organic

10-K 0001604665-26-000010, fiscal 2025.

* **Business substance.** Ethylene production only: OpCo's "three ethylene production facilities", about 3.7 billion
  pounds a year, and an ethylene pipeline; "OpCo derives substantially all of its revenue from these ethylene
  production facilities."
* **Materiality.** 2025 net sales USD 1,166.7 million: 1,033.3 (88.6%) to Westlake, 133.4 (11.4%) to third parties.
  The whole business is a commodity organic chemical.
* **Ownership and period.** The partnership holds a 22.8% limited partner interest in OpCo and its general partner,
  and consolidates OpCo because it controls it. Westlake holds the other 77.2% of OpCo, 40.1% of the partnership's
  units and its general partner. Of 2025 net income of USD 298.6 million, 249.9 is attributable to Westlake's
  interest in OpCo and 48.7 to the partnership. Westlake's own 10-K says: "We consolidate Westlake Partners and
  OpCo for financial reporting purposes as we have a controlling financial interest", which is the cross-reference
  the rationale makes. The feedstock agreement with Westlake was renewed through 2027-12-31.
* **Counter-evidence.** The partnership is captive to its sponsor: Westlake buys 95% of planned production at cost
  plus a fixed margin, and the partnership's economic share of OpCo is 22.8%. This is why it is counted once with
  Westlake (approved relationship); it does not contradict the classification of the issuer.
* **Assessment.** Evidence correction accurate: yes. Rationale fully supported: yes, including the cross-reference.
* **Recommendation: approve.** Confidence: high. No open question on the evidence.

### 4.4 Entegris (CIK 0001101302): adjacent / specialty_chemicals

10-K 0001101302-26-000012, fiscal 2025.

* **Business substance.** Two segments. Materials Solutions: "chemical vapor and atomic layer deposition materials,
  chemical mechanical planarization ("CMP") slurries and pads, ion implantation specialty gases, formulated etch and
  clean materials". Advanced Purity Solutions: "filtration, purification and contamination-control solutions",
  including fluid handling products and wafer carriers.
* **Materiality.** 2025 net sales USD 3,196.6 million: Materials Solutions 1,406.7 (44.0%), Advanced Purity Solutions
  1,799.1 (56.3%), intersegment elimination (9.2). The chemical and materials segment is material but is the smaller
  of the two.
* **Ownership and period.** The electronic chemicals, QED and pipeline businesses were divested in 2023 and 2024, so
  fiscal 2025 shows the current portfolio.
* **Counter-evidence.** Most sales come from filtration, purification and handling products, which are not
  chemicals; certain products are made by contract manufacturers. This argues against core and is consistent with
  adjacent.
* **Assessment.** Evidence correction accurate: yes. Rationale fully supported: yes (it names the filtration and
  materials-handling products).
* **Recommendation: approve.** Adjacent is the right level. Confidence: high. No open question.

### 4.5 Qnity Electronics (CIK 0002058873): adjacent / specialty_chemicals

10-K 0002058873-26-000010, fiscal 2025. Nominated issuer (SEC SIC 3674).

* **Business substance.** Materials for semiconductor and electronics manufacturing: CMP pads and slurries,
  photoresists, cleaning chemistries and etchants; plating chemistries, dielectrics and laminates. About 40
  manufacturing sites. Raw materials: "intermediates, polymers, resins, metals and other specialty chemicals". Over
  90% of 2025 revenue came from consumable or unit-driven products.
* **Materiality.** 2025 net sales USD 4,754 million: Semiconductor Technologies 2,642 (55.6%), Interconnect Solutions
  2,112 (44.4%). The whole business is electronic materials; the filing does not separate chemical formulations from
  other materials such as pads and laminates.
* **Ownership and period.** Separated from DuPont on 2025-11-01. The statements for the ten months before that use
  carve-out methods and, as the filing says, "may not be indicative" of the company as a standalone business.
* **Counter-evidence.** None against a materials manufacturer. Whether an all-materials business is adjacent or core
  is a judgment; adjacent matches the treatment of Entegris.
* **Assessment.** Evidence correction accurate: yes. Rationale fully supported: yes.
* **Recommendation: approve.** Keep adjacent. Confidence: high on substance, medium on adjacent versus core. Open
  question: the first full standalone year (fiscal 2026) should be read when it is filed.

### 4.6 Valhi (CIK 0000059255): core / industrial_inorganic

10-K 0001104659-26-025847, fiscal 2025. Figures and wording: §3.

* **Business substance.** "Valhi, Inc. (NYSE: VHI) is primarily a holding company. We operate through our
  wholly-owned and majority-owned subsidiaries". The chemical business is Kronos's titanium dioxide pigments.
* **Materiality.** Chemicals is 89.5% of 2025 consolidated net sales (§3).
* **Ownership and period.** Kronos is controlled 50% directly and 31% through NL (83% owned) and is consolidated.
  Kronos files its own 10-K and is catalogued separately; the two are counted once (approved relationship). A
  subsidiary of Contran held about 91% of Valhi at 2025-12-31.
* **Counter-evidence.** (a) The Chemicals Segment had an operating loss of USD 24.5 million in 2025 (and 41.1 in
  2023), while real estate earned 65.2; "principal" holds by net sales, not by profit. (b) Valhi has no chemical
  operation outside its subsidiaries, and the eligibility rules exclude "holding companies without a chemical
  operation of their own". Valhi consolidates the chemical business it controls, which is the reading behind core.
* **Assessment.** Evidence correction accurate: yes. Rationale fully supported: yes, with the quantitative basis
  added on the owner's direction.
* **Recommendation: approve.** Confidence: high on the figures, medium on the holding-company reading. Open question:
  confirm that a holding company is core on the strength of a consolidated, separately catalogued subsidiary. The
  answer does not change the count of distinct companies, because Valhi and Kronos are one.

## 5. What remains pending (updated 2026-11-30: nothing)

| Company | Recommendation | Owner approval |
|---|---|---|
| Ecolab | Approve | **Approved 2026-11-30** (largest segment Global Water; adjacent and the category label approved nevertheless) |
| The Dow Chemical Company | Approve | **Approved 2026-11-30** |
| Westlake Chemical Partners | Approve | **Approved 2026-11-30** |
| Entegris | Approve | **Approved 2026-11-30** |
| Qnity | Approve | **Approved 2026-11-30** |
| Valhi | Approve (wording already restored as directed) | **Approved 2026-11-30** (about 89.5% of 2025 net sales; holding company; principal by sales, not operating result) |

Not done, by instruction: no classification or category change, no merge, no deployment, no production access, no
migration applied anywhere but disposable test databases.
