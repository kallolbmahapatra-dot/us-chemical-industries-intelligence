"""Deterministic SYNTHETIC dataset for demo mode.

Everything in this module is fictional: issuer names, tickers, CIKs, accession numbers, filing text and
financial values. CIKs use the range 0099000101–0099000199, far above any CIK the SEC has allocated, and every
ticker ends in "-DEMO" (a suffix no US exchange symbol uses), so no identifier can match a real issuer. No value
is fetched from or derived from SEC data. The dataset exists so the research workspace can be
demonstrated and tested before the real application services (catalogue, registry, retrieval, finance,
agents) are implemented. It is built once per process from constants only — no clock, randomness or I/O.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from uuid import UUID, uuid5

from cii.contracts.app_views import (
    ArtifactView,
    AvailabilitySummary,
    EligibilitySummary,
    FilingLineageView,
    IssuerProfile,
)
from cii.contracts.enums import (
    ArtifactStatus,
    ArtifactType,
    AvailabilityReason,
    BusinessCategory,
    CompanyFactsStatus,
    ConsistencyStatus,
    DataTier,
    DecisionBasis,
    DownloadTestStatus,
    ExchangeListingStatus,
    ExpectedCoverageStatus,
    FactSourceKind,
    FactStatus,
    FormFamily,
    IndustryClassification,
    PeriodType,
    PublishedTier,
    SecReportingStatus,
    StageStatus,
)
from cii.contracts.facts import FinancialFact
from cii.contracts.filing import FilingRef
from cii.contracts.ids import NS_CII, filing_id_for, issuer_id_for
from cii.contracts.issuer import (
    CatalogueEntry,
    ConceptCoverage,
    IssuerRef,
    NameAlias,
    SicObservation,
    TickerObservation,
)

# Fixed reference clock of the synthetic catalogue (the "availability batch" time). Never datetime.now().
DEMO_AS_OF = datetime(2026, 11, 23, 14, 0, tzinfo=UTC)
DEMO_WINDOW_END = date(2026, 11, 23)
DEMO_WINDOW_START = DEMO_WINDOW_END - timedelta(days=364)  # 365 inclusive dates (conventions §4)
SYNTHETIC_CIK_RANGE = ("0099000101", "0099000199")
EMPTY_DIMS_HASH = hashlib.sha256(b"{}").hexdigest()

CORE_GROUPS = (
    "revenue",
    "cost_of_revenue",
    "operating_income",
    "net_income",
    "total_assets",
    "current_assets",
    "current_liabilities",
    "stockholders_equity",
    "operating_cash_flow",
)

PRIMARY_TAGS: dict[str, str] = {
    "revenue": "Revenues",
    "cost_of_revenue": "CostOfRevenue",
    "gross_profit": "GrossProfit",
    "operating_income": "OperatingIncomeLoss",
    "net_income": "NetIncomeLoss",
    "interest_expense": "InterestExpense",
    "d_and_a": "DepreciationDepletionAndAmortization",
    "operating_cash_flow": "NetCashProvidedByUsedInOperatingActivities",
    "capex": "PaymentsToAcquirePropertyPlantAndEquipment",
    "total_assets": "Assets",
    "current_assets": "AssetsCurrent",
    "current_liabilities": "LiabilitiesCurrent",
    "stockholders_equity": "StockholdersEquity",
    "long_term_debt_total": "LongTermDebt",
    "long_term_debt_noncurrent": "LongTermDebtNoncurrent",
    "long_term_debt_current": "LongTermDebtCurrent",
    "short_term_borrowings": "ShortTermBorrowings",
    "commercial_paper": "CommercialPaper",
}
INSTANT_GROUPS = frozenset(
    {
        "total_assets",
        "current_assets",
        "current_liabilities",
        "stockholders_equity",
        "long_term_debt_total",
        "long_term_debt_noncurrent",
        "long_term_debt_current",
        "short_term_borrowings",
        "commercial_paper",
    }
)


# ---------------------------------------------------------------------------------------------------
# Issuer definitions
# ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Fin:
    """Financial profile in USD millions for the latest fiscal year; earlier years derived."""

    rev: str
    g: str  # revenue growth latest FY vs prior FY
    g0: str  # prior FY vs FY before
    gq: str  # latest quarter vs same quarter prior year
    gm: str | None
    opm: str
    npm: str
    ocf: str
    capex: str
    da: str | None
    interest: str
    cr: str  # current ratio
    a_r: str  # total assets / revenue
    eq: str  # equity / assets (negative allowed)
    ltd: str | None = None
    ltd_nc: str | None = None
    ltd_c: str | None = None
    stb: str | None = None
    cp: str | None = None
    gp_skew: str = "1"  # reported GrossProfit multiplier (≠1 ⇒ GROSS_PROFIT_MISMATCH)


@dataclass(frozen=True)
class Risk:
    theme: str  # environmental, pfas, energy, supply_chain, regulatory, process_safety, cyber, fx, climate,
    #           customer_concentration, weather, litigation
    text: str


@dataclass(frozen=True)
class DemoIssuer:
    cik: str
    name: str
    ticker: str | None
    exchange: str | None
    classification: IndustryClassification
    category: BusinessCategory
    jurisdiction: str
    country: str
    us_domiciled: bool
    tier: PublishedTier
    data_tier: DataTier | None
    readiness: str  # indexed | facts_only | metadata_only
    fye: str  # MMDD
    latest_fy: int
    sic: str
    sic_desc: str
    filer_category: str
    products: str
    end_markets: str
    segments: tuple[str, ...]
    feedstocks: str
    facilities: str
    demand: str
    capex_note: str
    risks: tuple[Risk, ...]
    fin: Fin | None
    former_names: tuple[tuple[str, date, date], ...] = ()
    reporting: SecReportingStatus = SecReportingStatus.ACTIVE
    listing: ExchangeListingStatus = ExchangeListingStatus.LISTED
    reasons: tuple[AvailabilityReason, ...] = ()
    stale_hours: int = 3
    missing_groups: frozenset[str] = frozenset()
    restructuring: str | None = None
    capacity: str | None = None
    tag_switch_revenue_prior: bool = False
    amended_latest_10k: bool = False
    rationale: str = "Primary SIC within the chemical manufacturing range; business description confirms."

    @property
    def issuer_id(self) -> UUID:
        return issuer_id_for(self.cik)

    @property
    def ref(self) -> IssuerRef:
        return IssuerRef(issuer_id=self.issuer_id, cik=self.cik, name=self.name)

    @property
    def cik_int(self) -> int:
        return int(self.cik)


A, B, C = PublishedTier.A, PublishedTier.B, PublishedTier.C
CORE, ADJ = IndustryClassification.CORE, IndustryClassification.ADJACENT
BC = BusinessCategory

ISSUERS: tuple[DemoIssuer, ...] = (
    DemoIssuer(
        cik="0099000101",
        name="Meridian Polymers Corp.",
        ticker="MRDP-DEMO",
        exchange="NYSE",
        classification=CORE,
        category=BC.PLASTICS_RESINS_ELASTOMERS,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2821",
        sic_desc="Plastic materials, synthetic resins and nonvulcanizable elastomers",
        filer_category="Large accelerated filer",
        products="polyethylene and polypropylene resins, engineered compounds and specialty elastomers",
        end_markets="packaging, automotive, building and construction, and healthcare",
        segments=("Olefins & Polyolefins", "Engineered Materials"),
        feedstocks="ethane, propane and purchased propylene, with natural gas as the principal energy input",
        facilities="The Company operates eleven manufacturing sites, including two ethane crackers on the US "
        "Gulf Coast with combined ethylene capacity of approximately 3.1 billion pounds per year.",
        demand="Packaging demand was stable during the quarter, while automotive and construction volumes "
        "remained below prior-year levels as customers continued to reduce inventories.",
        capex_note="Capital spending priorities are maintenance and reliability, debottlenecking at the Gulf "
        "Coast crackers, and a recycled-polymer compounding line expected to start up in 2027.",
        risks=(
            Risk(
                "energy",
                "Volatility in ethane, propane and natural gas prices can compress polyolefin "
                "margins because selling prices may not adjust as quickly as feedstock costs.",
            ),
            Risk(
                "regulatory",
                "Proposed extended producer responsibility laws for plastic packaging could "
                "increase compliance costs and reduce demand for certain virgin resins.",
            ),
            Risk(
                "process_safety",
                "Operations involve flammable hydrocarbons at high temperatures and "
                "pressures; an incident could cause injuries, unplanned outages and liabilities.",
            ),
        ),
        fin=Fin(
            rev="6420.5",
            g="-0.042",
            g0="0.031",
            gq="0.018",
            gm="0.214",
            opm="0.092",
            npm="0.061",
            ocf="0.118",
            capex="0.067",
            da="0.052",
            interest="98.4",
            cr="1.62",
            a_r="1.21",
            eq="0.41",
            ltd="2150.0",
            stb="120.0",
        ),
        former_names=(("Meridian Resins Inc.", date(2004, 3, 1), date(2016, 6, 30)),),
        restructuring="On August 12, 2026 the Company announced a cost-reduction program targeting $85 "
        "million of annual savings, including the idling of one older polypropylene line.",
    ),
    DemoIssuer(
        cik="0099000102",
        name="Halvorsen Specialty Chemicals Inc.",
        ticker="HSCI-DEMO",
        exchange="NYSE",
        classification=CORE,
        category=BC.SPECIALTY_CHEMICALS,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="0930",
        latest_fy=2026,
        sic="2869",
        sic_desc="Industrial organic chemicals, not elsewhere classified",
        filer_category="Large accelerated filer",
        products="catalysts, performance additives, water-treatment chemistries and electronic-grade solvents",
        end_markets="refining, semiconductors, municipal water and industrial processing",
        segments=("Catalysts & Additives", "Water Solutions", "Electronic Materials"),
        feedstocks="rare-earth and precious-metal compounds, specialty amines and purchased solvents",
        facilities="Production is concentrated in nine plants in the United States and two in Mexico; the "
        "electronic-grade solvent facility in Arizona was expanded during fiscal 2026.",
        demand="Semiconductor-related demand improved sequentially, while refinery catalyst orders were "
        "flat; municipal water volumes grew with new long-term supply contracts.",
        capex_note="Growth capital is directed to electronic materials capacity near semiconductor fabs and "
        "to digital process-control upgrades across the plant network.",
        risks=(
            Risk(
                "supply_chain",
                "Several rare-earth inputs are sourced from a limited number of suppliers "
                "outside the United States, and export restrictions could disrupt supply.",
            ),
            Risk(
                "pfas",
                "Certain legacy water-treatment products contained per- and polyfluoroalkyl "
                "substances; the Company has discontinued them but may face remediation claims.",
            ),
            Risk(
                "customer_concentration",
                "The ten largest customers accounted for approximately 31% of fiscal 2026 net sales.",
            ),
        ),
        fin=Fin(
            rev="3185.2",
            g="0.057",
            g0="0.044",
            gq="0.064",
            gm="0.382",
            opm="0.171",
            npm="0.118",
            ocf="0.162",
            capex="0.048",
            da="0.041",
            interest="41.7",
            cr="2.05",
            a_r="1.38",
            eq="0.52",
            ltd="980.0",
            cp="75.0",
        ),
        capacity="In fiscal 2026 the Company completed a 40% capacity expansion of its electronic-grade "
        "solvent plant in Arizona.",
    ),
    DemoIssuer(
        cik="0099000103",
        name="Cobalt Ridge Coatings Co.",
        ticker="CRCX-DEMO",
        exchange="NYSE",
        classification=ADJ,
        category=BC.PAINTS_COATINGS,
        jurisdiction="Ohio",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2851",
        sic_desc="Paints, varnishes, lacquers, enamels and allied products",
        filer_category="Large accelerated filer",
        products="architectural paints, industrial wood and coil coatings, and protective marine coatings",
        end_markets="residential repaint, new construction, industrial OEMs and infrastructure",
        segments=("Architectural", "Performance Coatings"),
        feedstocks="titanium dioxide, acrylic and epoxy resins, solvents and packaging",
        facilities="The Company operates 14 coatings plants and a network of 1,100 company-operated stores "
        "in North America.",
        demand="Residential repaint demand softened in the quarter, partly offset by stronger protective "
        "coatings volumes for infrastructure projects.",
        capex_note="Capital expenditures focus on store remodels, tinting technology and an automated "
        "distribution center in the Midwest.",
        risks=(
            Risk(
                "supply_chain",
                "Titanium dioxide is purchased from a small number of producers, and supply "
                "disruptions or price increases could reduce margins.",
            ),
            Risk(
                "environmental",
                "The Company is a potentially responsible party at six sites under "
                "federal and state remediation programs.",
            ),
            Risk(
                "litigation",
                "Former subsidiaries are defendants in lawsuits alleging injury from "
                "lead-pigment paint sold decades ago.",
            ),
        ),
        fin=Fin(
            rev="2240.8",
            g="0.021",
            g0="0.065",
            gq="-0.012",
            gm="0.421",
            opm="0.128",
            npm="0.087",
            ocf="0.109",
            capex="0.031",
            da="0.029",
            interest="36.2",
            cr="1.48",
            a_r="0.94",
            eq="0.38",
            ltd="760.0",
            stb="45.0",
        ),
    ),
    DemoIssuer(
        cik="0099000104",
        name="Prairie Crest Agrosciences Inc.",
        ticker="PCAG-DEMO",
        exchange="NYSE",
        classification=CORE,
        category=BC.AGRICULTURAL_CHEMICALS,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="0831",
        latest_fy=2026,
        sic="2879",
        sic_desc="Pesticides and agricultural chemicals, not elsewhere classified",
        filer_category="Large accelerated filer",
        products="herbicides, fungicides, seed treatments and nitrogen-stabilizer products",
        end_markets="row-crop agriculture in North and South America",
        segments=("Crop Protection", "Seed & Nutrient Technologies"),
        feedstocks="active-ingredient intermediates, ammonia derivatives and formulation solvents",
        facilities="Formulation plants in Iowa, Nebraska and Brazil serve regional distribution; active "
        "ingredients are made in Louisiana and sourced from contract manufacturers.",
        demand="Channel inventories normalized after a prolonged destocking cycle, but lower crop prices "
        "led growers to reduce application rates for premium products.",
        capex_note="Investment priorities are formulation capacity in Brazil, regulatory data packages for "
        "new active ingredients, and digital agronomy tools.",
        risks=(
            Risk(
                "weather",
                "Results depend on planting and weather conditions; drought or flooding in key "
                "regions can materially reduce demand in a season.",
            ),
            Risk(
                "regulatory",
                "Re-registration reviews by the EPA and state agencies could restrict or "
                "cancel uses of key active ingredients.",
            ),
            Risk(
                "fx",
                "A significant share of sales is denominated in Brazilian reais, exposing results to "
                "currency fluctuations.",
            ),
        ),
        fin=Fin(
            rev="4870.0",
            g="-0.083",
            g0="0.112",
            gq="-0.046",
            gm="0.296",
            opm="0.104",
            npm="0.067",
            ocf="0.091",
            capex="0.052",
            da="0.047",
            interest="88.9",
            cr="1.34",
            a_r="1.45",
            eq="0.36",
            ltd="1890.0",
            stb="310.0",
        ),
        restructuring="In fiscal 2026 the Company closed a formulation site in Georgia and consolidated "
        "production into its Iowa and Nebraska plants.",
    ),
    DemoIssuer(
        cik="0099000105",
        name="Northgate Industrial Gases Corp.",
        ticker="NIGC-DEMO",
        exchange="NYSE",
        classification=ADJ,
        category=BC.INDUSTRIAL_GASES,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2813",
        sic_desc="Industrial gases",
        filer_category="Large accelerated filer",
        products="oxygen, nitrogen, argon, hydrogen and carbon dioxide supplied by pipeline, bulk and cylinder",
        end_markets="steel, refining, electronics, healthcare and food processing",
        segments=("Pipeline & On-site", "Merchant & Packaged Gases"),
        feedstocks="electricity for air separation and natural gas for hydrogen production",
        facilities="The Company operates 62 air-separation units and 1,400 miles of pipeline in the Gulf "
        "Coast and Midwest.",
        demand="On-site volumes were steady under long-term take-or-pay contracts; merchant volumes "
        "softened with lower manufacturing activity.",
        capex_note="Most capital is committed to contracted on-site projects, including a low-carbon "
        "hydrogen facility backed by a 20-year supply agreement.",
        risks=(
            Risk(
                "energy",
                "Electricity is the largest variable cost of air separation; power-price spikes "
                "may not be fully recovered through contract pass-through clauses.",
            ),
            Risk(
                "climate",
                "Carbon-pricing regulations could increase the cost of hydrogen produced from "
                "natural gas unless carbon capture is implemented.",
            ),
            Risk("process_safety", "Handling of compressed and cryogenic gases involves inherent safety risks."),
        ),
        fin=Fin(
            rev="5012.6",
            g="0.036",
            g0="0.049",
            gq="0.022",
            gm="0.447",
            opm="0.231",
            npm="0.158",
            ocf="0.298",
            capex="0.214",
            da="0.118",
            interest="112.3",
            cr="0.91",
            a_r="2.15",
            eq="0.47",
            ltd_nc="3420.0",
        ),
        capacity="A new air-separation unit in Texas began commercial operation in March 2026.",
    ),
    DemoIssuer(
        cik="0099000106",
        name="Tidewater Chlor-Alkali Holdings, Inc.",
        ticker="TCAH-DEMO",
        exchange="NYSE",
        classification=CORE,
        category=BC.INDUSTRIAL_INORGANIC,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2812",
        sic_desc="Alkalies and chlorine",
        filer_category="Accelerated filer",
        products="chlorine, caustic soda, hydrochloric acid, bleach and vinyl intermediates",
        end_markets="water treatment, pulp and paper, PVC and alumina refining",
        segments=("Chlor-Alkali", "Vinyls"),
        feedstocks="salt, electricity and ethylene",
        facilities="Membrane-cell plants in Louisiana and Texas account for approximately 85% of chlorine capacity.",
        demand="Caustic soda pricing weakened on imports, and PVC demand stayed soft with lower housing starts.",
        capex_note="The Company reduced capital spending to maintenance levels and deferred a planned "
        "vinyls expansion.",
        risks=(
            Risk(
                "energy",
                "Electricity represents a large share of production cost, and power-price "
                "volatility directly affects margins.",
            ),
            Risk(
                "environmental",
                "Historic mercury-cell operations at a closed site are subject to ongoing remediation obligations.",
            ),
            Risk(
                "process_safety",
                "Chlorine is toxic, and a release could result in significant liability and regulatory action.",
            ),
        ),
        fin=Fin(
            rev="3755.1",
            g="-0.118",
            g0="-0.036",
            gq="-0.071",
            gm="0.187",
            opm="0.071",
            npm="0.039",
            ocf="0.102",
            capex="0.081",
            da="0.066",
            interest="74.5",
            cr="1.77",
            a_r="1.33",
            eq="0.44",
            ltd="1420.0",
        ),
        restructuring="On May 4, 2026 the Company announced the permanent closure of a diaphragm-cell "
        "chlorine unit, reducing capacity by about 8%.",
    ),
    DemoIssuer(
        cik="0099000107",
        name="Ashgrove Adhesives Group, Inc.",
        ticker="AAGX-DEMO",
        exchange="NASDAQ",
        classification=ADJ,
        category=BC.ADHESIVES_SEALANTS,
        jurisdiction="Minnesota",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2891",
        sic_desc="Adhesives and sealants",
        filer_category="Accelerated filer",
        products="hot-melt and water-based adhesives, structural sealants and assembly tapes",
        end_markets="packaging, hygiene products, construction and electronics assembly",
        segments=("Engineering Adhesives", "Construction Sealants"),
        feedstocks="hydrocarbon resins, vinyl acetate, polyols and isocyanates",
        facilities="The Company has 23 manufacturing facilities, 17 of them in North America.",
        demand="Packaging and hygiene volumes grew modestly, while construction sealant demand was weaker.",
        capex_note="Capital spending is focused on productivity projects and integration of acquired plants.",
        risks=(
            Risk(
                "supply_chain",
                "Isocyanate supply depends on a few global producers; outages have caused temporary shortages.",
            ),
            Risk(
                "regulatory",
                "Debt covenants restrict additional borrowing; a deficit in stockholders' "
                "equity resulted from leveraged recapitalization.",
            ),
        ),
        fin=Fin(
            rev="1392.4",
            g="0.012",
            g0="0.027",
            gq="0.008",
            gm="0.334",
            opm="0.119",
            npm="0.041",
            ocf="0.097",
            capex="0.028",
            da="0.036",
            interest="82.6",
            cr="1.21",
            a_r="1.08",
            eq="-0.06",
            ltd="1610.0",
        ),
    ),
    DemoIssuer(
        cik="0099000108",
        name="Lumen Surfactants Inc.",
        ticker="LMSF-DEMO",
        exchange="NASDAQ",
        classification=CORE,
        category=BC.SURFACE_ACTIVE_AGENTS,
        jurisdiction="New Jersey",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2843",
        sic_desc="Surface active agents, finishing agents, sulfonated oils and assistants",
        filer_category="Accelerated filer",
        products="anionic and nonionic surfactants, emulsifiers and bio-based cleaning ingredients",
        end_markets="household cleaning, personal care, agriculture and oilfield services",
        segments=("Consumer Ingredients", "Industrial Surfactants"),
        feedstocks="palm kernel and coconut oils, ethylene oxide and alkylbenzene",
        facilities="The Company operates seven plants, including a new bio-based surfactant unit in Illinois.",
        demand="Demand from household-product customers recovered after destocking, and agricultural "
        "adjuvant sales grew.",
        capex_note="Capital is directed to bio-based surfactant capacity and ethylene oxide safety upgrades.",
        risks=(
            Risk(
                "supply_chain",
                "Tropical oil supplies are concentrated in Southeast Asia, and deforestation "
                "regulations could restrict sourcing.",
            ),
            Risk("process_safety", "Ethylene oxide is highly reactive and regulated as a hazardous air pollutant."),
        ),
        fin=Fin(
            rev="1876.3",
            g="0.048",
            g0="0.019",
            gq="0.052",
            gm="0.263",
            opm="0.108",
            npm="0.072",
            ocf="0.121",
            capex="0.044",
            da="0.039",
            interest="22.1",
            cr="1.95",
            a_r="0.98",
            eq="0.55",
            ltd="410.0",
            gp_skew="1.012",
        ),
        capacity="A 60,000-ton bio-based surfactant unit in Illinois started up in the second quarter of 2026.",
    ),
    DemoIssuer(
        cik="0099000109",
        name="Vireo Organics Corp.",
        ticker="VROC-DEMO",
        exchange="NYSE",
        classification=CORE,
        category=BC.INDUSTRIAL_ORGANIC,
        jurisdiction="Texas",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2869",
        sic_desc="Industrial organic chemicals, not elsewhere classified",
        filer_category="Accelerated filer",
        products="oxo-alcohols, acetyls, glycol ethers and plasticizers",
        end_markets="coatings, adhesives, flexible PVC and lubricants",
        segments=("Intermediates", "Solvents & Plasticizers"),
        feedstocks="propylene, synthesis gas, methanol and natural gas",
        facilities="An integrated site on the Houston Ship Channel produces most of the Company's intermediates.",
        demand="Volumes increased on restocking in coatings, but export prices remained under pressure from "
        "new Asian capacity.",
        capex_note="The Company is investing in a methanol-to-acetyls debottleneck and emissions-reduction projects.",
        risks=(
            Risk(
                "energy",
                "Natural gas and propylene costs drive a large part of production cost, and "
                "competitors with lower-cost feedstocks may gain share.",
            ),
            Risk("supply_chain", "Hurricanes and freezes on the Gulf Coast have caused extended outages."),
            Risk("cyber", "A cyber incident affecting process-control systems could interrupt production."),
        ),
        fin=Fin(
            rev="2918.7",
            g="0.074",
            g0="-0.021",
            gq="0.039",
            gm="0.241",
            opm="0.095",
            npm="0.058",
            ocf="0.113",
            capex="0.059",
            da="0.048",
            interest="51.0",
            cr="1.58",
            a_r="1.17",
            eq="0.43",
            ltd="1080.0",
        ),
        tag_switch_revenue_prior=True,
    ),
    DemoIssuer(
        cik="0099000110",
        name="Calder Bay Materials Inc.",
        ticker="CBMI-DEMO",
        exchange="NASDAQ",
        classification=CORE,
        category=BC.DIVERSIFIED_LIMITED_CHEMICAL,
        jurisdiction="Nevada",
        country="US",
        us_domiciled=True,
        tier=B,
        data_tier=DataTier.B,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2890",
        sic_desc="Miscellaneous chemical products",
        filer_category="Non-accelerated filer",
        products="water-treatment blends, de-icing chemicals and specialty silicates",
        end_markets="municipal utilities, transportation agencies and detergent manufacturers",
        segments=("Water & Road Chemicals",),
        feedstocks="sodium silicate, calcium chloride brine and purchased polymers",
        facilities="Three blending plants in Michigan, Wisconsin and Ontario.",
        demand="Seasonal de-icing orders were lower after a mild winter.",
        capex_note="Capital spending was limited to maintenance.",
        risks=(
            Risk("weather", "De-icing revenue depends heavily on winter severity in the Great Lakes region."),
            Risk(
                "customer_concentration",
                "Municipal contracts are awarded through competitive bidding and may not be renewed.",
            ),
        ),
        fin=Fin(
            rev="864.9",
            g="-0.027",
            g0="0.015",
            gq="-0.034",
            gm=None,
            opm="0.066",
            npm="0.038",
            ocf="0.072",
            capex="0.021",
            da=None,
            interest="12.4",
            cr="2.31",
            a_r="0.88",
            eq="0.58",
            ltd="135.0",
        ),
        reasons=(AvailabilityReason.CORE_CONCEPT_MISSING,),
        missing_groups=frozenset({"cost_of_revenue", "d_and_a", "gross_profit"}),
        rationale="SIC 2890 within the chemical range; manual review confirmed mixed blending operations.",
    ),
    DemoIssuer(
        cik="0099000111",
        name="Stonebridge Elastomers plc",
        ticker="SBEL-DEMO",
        exchange="NYSE",
        classification=CORE,
        category=BC.PLASTICS_RESINS_ELASTOMERS,
        jurisdiction="Ireland",
        country="IE",
        us_domiciled=False,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2822",
        sic_desc="Synthetic rubber",
        filer_category="Large accelerated filer",
        products="synthetic rubber, thermoplastic elastomers and specialty latex",
        end_markets="tires, footwear, medical devices and adhesives",
        segments=("Synthetic Rubber", "Specialty Elastomers"),
        feedstocks="butadiene, styrene and isoprene",
        facilities="Plants in Texas, Louisiana and Ohio produce most US-sold volume; the Company is "
        "incorporated in Ireland and files annual reports on Form 10-K.",
        demand="Replacement-tire demand was resilient, while original-equipment tire volumes declined.",
        capex_note="Capital priorities include a bio-isoprene pilot plant and reliability spending.",
        risks=(
            Risk(
                "energy",
                "Butadiene availability depends on cracker operating rates, which change with feedstock economics.",
            ),
            Risk("fx", "Results reported in US dollars are affected by euro and Swiss franc movements."),
        ),
        fin=Fin(
            rev="2655.0",
            g="0.029",
            g0="0.006",
            gq="0.017",
            gm="0.226",
            opm="0.088",
            npm="0.054",
            ocf="0.104",
            capex="0.046",
            da="0.051",
            interest="39.8",
            cr="1.69",
            a_r="1.12",
            eq="0.45",
            ltd="890.0",
            stb="60.0",
        ),
    ),
    DemoIssuer(
        cik="0099000112",
        name="Kestrel Fine Ingredients Inc.",
        ticker="KFII-DEMO",
        exchange="NASDAQ",
        classification=ADJ,
        category=BC.SPECIALTY_INGREDIENTS,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2860",
        sic_desc="Industrial organic chemicals",
        filer_category="Accelerated filer",
        products="flavor intermediates, fragrance molecules and natural extracts",
        end_markets="food and beverage, fine fragrance and personal care",
        segments=("Taste", "Scent"),
        feedstocks="citrus oils, vanillin precursors and terpenes",
        facilities="Five facilities in New Jersey, Florida and Georgia.",
        demand="Beverage and fragrance customers increased orders as inventories normalized.",
        capex_note="Capital spending supports natural-extraction capacity and quality-control laboratories.",
        risks=(
            Risk(
                "supply_chain", "Natural raw materials are subject to crop yields and weather in a few growing regions."
            ),
            Risk("regulatory", "Food-safety regulations require extensive documentation and product testing."),
        ),
        fin=Fin(
            rev="1120.6",
            g="0.091",
            g0="0.058",
            gq="0.071",
            gm="0.398",
            opm="0.152",
            npm="0.103",
            ocf="0.139",
            capex="0.057",
            da="0.044",
            interest="14.2",
            cr="2.44",
            a_r="1.05",
            eq="0.62",
            ltd="220.0",
        ),
        stale_hours=76,
    ),
    DemoIssuer(
        cik="0099000113",
        name="Orchard Lane Home Care Co.",
        ticker="OLHC-DEMO",
        exchange="NYSE",
        classification=ADJ,
        category=BC.SOAPS_DETERGENTS_CLEANING,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="0630",
        latest_fy=2026,
        sic="2840",
        sic_desc="Soap, detergents, cleaning preparations, perfumes, cosmetics",
        filer_category="Large accelerated filer",
        products="laundry detergents, surface cleaners and institutional sanitation products",
        end_markets="grocery and mass retail, food service and healthcare facilities",
        segments=("Consumer Home Care", "Professional Hygiene"),
        feedstocks="surfactants, enzymes, plastic resin for packaging and corrugated board",
        facilities="Eight manufacturing plants and five distribution centers in the United States.",
        demand="Retailer inventory reductions weighed on shipments, while professional hygiene demand from "
        "healthcare customers grew.",
        capex_note="Capital investment is focused on concentrated-formula lines and recycled-content packaging.",
        risks=(
            Risk(
                "customer_concentration",
                "The largest retail customer accounted for approximately 24% of fiscal 2026 net sales.",
            ),
            Risk("supply_chain", "Packaging resin and surfactant prices can rise faster than retail pricing."),
        ),
        fin=Fin(
            rev="2045.3",
            g="0.033",
            g0="0.041",
            gq="0.025",
            gm="0.447",
            opm="0.141",
            npm="0.097",
            ocf="0.133",
            capex="0.035",
            da="0.031",
            interest="27.7",
            cr="1.18",
            a_r="0.91",
            eq="0.33",
            ltd="640.0",
            cp="95.0",
        ),
    ),
    DemoIssuer(
        cik="0099000114",
        name="Brightwater Process Chemicals Inc.",
        ticker="BWPC-DEMO",
        exchange="NASDAQ",
        classification=CORE,
        category=BC.SPECIALTY_CHEMICALS,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=A,
        data_tier=DataTier.A,
        readiness="indexed",
        fye="1231",
        latest_fy=2025,
        sic="2899",
        sic_desc="Chemicals and chemical preparations, not elsewhere classified",
        filer_category="Accelerated filer",
        products="mining reagents, oilfield production chemicals and industrial biocides",
        end_markets="copper and gold mining, oil and gas production and pulp processing",
        segments=("Mining Solutions", "Energy Chemicals"),
        feedstocks="xanthates, amines, glutaraldehyde and quaternary ammonium compounds",
        facilities="Six plants in the United States and Chile, with field-service depots in major basins.",
        demand="Mining reagent volumes grew with higher copper output, while oilfield activity declined.",
        capex_note="Capital spending supports a reagent plant in Chile and field-service equipment.",
        risks=(
            Risk(
                "environmental",
                "Biocide products are subject to registration under federal pesticide "
                "law, and certain uses may be restricted.",
            ),
            Risk("fx", "Chilean operations expose results to peso movements."),
        ),
        fin=Fin(
            rev="1564.2",
            g="0.044",
            g0="0.037",
            gq="0.029",
            gm="0.312",
            opm="0.118",
            npm="0.074",
            ocf="0.117",
            capex="0.049",
            da="0.042",
            interest="25.3",
            cr="1.87",
            a_r="1.02",
            eq="0.49",
            ltd="380.0",
            stb="20.0",
        ),
        amended_latest_10k=True,
    ),
    DemoIssuer(
        cik="0099000115",
        name="Granite Peak Chemical Distribution, Inc.",
        ticker="GPCD-DEMO",
        exchange="NYSE",
        classification=ADJ,
        category=BC.CHEMICAL_DISTRIBUTION,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=B,
        data_tier=DataTier.B,
        readiness="facts_only",
        fye="1231",
        latest_fy=2025,
        sic="5160",
        sic_desc="Wholesale-chemicals and allied products",
        filer_category="Accelerated filer",
        products="distribution of commodity and specialty chemicals with blending and repackaging",
        end_markets="industrial manufacturing, water treatment and food processing",
        segments=("Industrial Distribution",),
        feedstocks="purchased chemicals from global producers",
        facilities="110 distribution sites across North America.",
        demand="Volumes declined as industrial customers reduced inventories.",
        capex_note="Capital spending supports fleet replacement and warehouse automation.",
        risks=(Risk("supply_chain", "Supplier allocation during shortages can limit product availability."),),
        fin=Fin(
            rev="3310.8",
            g="-0.061",
            g0="0.024",
            gq="-0.022",
            gm="0.118",
            opm="0.034",
            npm="0.019",
            ocf="0.041",
            capex="0.012",
            da="0.014",
            interest="38.1",
            cr="1.52",
            a_r="0.61",
            eq="0.37",
            ltd="590.0",
        ),
        reasons=(AvailabilityReason.PARSE_SMOKE_FAILED,),
        rationale="Chemical distribution with material blending operations; adjacent per rules v1.1.",
    ),
    DemoIssuer(
        cik="0099000116",
        name="Sable Creek Fertilizers Inc.",
        ticker="SCFZ-DEMO",
        exchange="NYSE American",
        classification=CORE,
        category=BC.AGRICULTURAL_CHEMICALS,
        jurisdiction="Oklahoma",
        country="US",
        us_domiciled=True,
        tier=B,
        data_tier=DataTier.B,
        readiness="metadata_only",
        fye="1231",
        latest_fy=2025,
        sic="2873",
        sic_desc="Nitrogenous fertilizers",
        filer_category="Smaller reporting company",
        products="anhydrous ammonia, urea ammonium nitrate and ammonium sulfate",
        end_markets="corn and wheat growers in the southern Plains",
        segments=("Nitrogen",),
        feedstocks="natural gas",
        facilities="One ammonia complex in Oklahoma.",
        demand="—",
        capex_note="—",
        risks=(),
        fin=None,
        reasons=(AvailabilityReason.QUARTERLY_OVERDUE, AvailabilityReason.COMPANYFACTS_ERROR),
    ),
    DemoIssuer(
        cik="0099000117",
        name="Ironwood Pigments Corp.",
        ticker="IWPG-DEMO",
        exchange="OTC",
        classification=CORE,
        category=BC.INDUSTRIAL_INORGANIC,
        jurisdiction="Pennsylvania",
        country="US",
        us_domiciled=True,
        tier=C,
        data_tier=DataTier.C,
        readiness="metadata_only",
        fye="1231",
        latest_fy=2024,
        sic="2816",
        sic_desc="Inorganic pigments",
        filer_category="Smaller reporting company",
        products="iron oxide pigments",
        end_markets="concrete and coatings",
        segments=("Pigments",),
        feedstocks="scrap iron",
        facilities="—",
        demand="—",
        capex_note="—",
        risks=(),
        fin=None,
        reasons=(AvailabilityReason.ANNUAL_OVERDUE, AvailabilityReason.COMPANYFACTS_NOT_FOUND),
    ),
    DemoIssuer(
        cik="0099000118",
        name="Delphine Resin Technologies Ltd.",
        ticker="DRTX-DEMO",
        exchange="NASDAQ",
        classification=IndustryClassification.REVIEW_REQUIRED,
        category=BC.UNKNOWN,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=PublishedTier.REVIEW_REQUIRED,
        data_tier=None,
        readiness="metadata_only",
        fye="1231",
        latest_fy=2025,
        sic="3089",
        sic_desc="Plastics products, NEC",
        filer_category="Non-accelerated filer",
        products="resin compounding and molded parts",
        end_markets="—",
        segments=(),
        feedstocks="—",
        facilities="—",
        demand="—",
        capex_note="—",
        risks=(),
        fin=None,
        reasons=(AvailabilityReason.CLASSIFICATION_REVIEW,),
    ),
    DemoIssuer(
        cik="0099000119",
        name="Westmark Plastics Holdings Corp.",
        ticker=None,
        exchange=None,
        classification=CORE,
        category=BC.PLASTICS_RESINS_ELASTOMERS,
        jurisdiction="Delaware",
        country="US",
        us_domiciled=True,
        tier=C,
        data_tier=DataTier.C,
        readiness="metadata_only",
        fye="1231",
        latest_fy=2023,
        sic="2821",
        sic_desc="Plastic materials, synthetic resins",
        filer_category="Non-accelerated filer",
        products="PVC compounds",
        end_markets="—",
        segments=(),
        feedstocks="—",
        facilities="—",
        demand="—",
        capex_note="—",
        risks=(),
        fin=None,
        reporting=SecReportingStatus.DEREGISTERED,
        listing=ExchangeListingStatus.NOT_LISTED,
        reasons=(AvailabilityReason.DEREGISTERED, AvailabilityReason.REPORTING_INACTIVE),
        former_names=(("Westmark Vinyl Corp.", date(1998, 1, 1), date(2011, 12, 31)),),
    ),
)


# ---------------------------------------------------------------------------------------------------
# Fiscal calendar helpers
# ---------------------------------------------------------------------------------------------------
def fy_end(iss: DemoIssuer, fy: int) -> date:
    """Fiscal year label FY{YYYY} = calendar year of the period end date (conventions §4)."""
    return date(fy, int(iss.fye[:2]), int(iss.fye[2:]))


def fy_start(iss: DemoIssuer, fy: int) -> date:
    return fy_end(iss, fy - 1) + timedelta(days=1)


def _month_end(y: int, m: int) -> date:
    nxt = date(y + m // 12, m % 12 + 1, 1)
    return nxt - timedelta(days=1)


def quarter_end(iss: DemoIssuer, fy: int, q: int) -> date:
    """End of fiscal quarter q (1–3) of FY{fy}; fiscal year ends are month ends."""
    s = fy_start(iss, fy)
    idx = s.month - 1 + 3 * q - 1
    return _month_end(s.year + idx // 12, idx % 12 + 1)


def quarter_start(iss: DemoIssuer, fy: int, q: int) -> date:
    return fy_start(iss, fy) if q == 1 else quarter_end(iss, fy, q - 1) + timedelta(days=1)


def _filing_lag(iss: DemoIssuer, annual: bool) -> int:
    large = iss.filer_category == "Large accelerated filer"
    if annual:
        return 52 if large else 68
    return 33 if large else 38


# ---------------------------------------------------------------------------------------------------
# Filings
# ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class DemoFiling:
    issuer: DemoIssuer
    accession: str
    form: str
    filing_date: date
    report_date: date | None
    fiscal_year: int | None
    fiscal_quarter: int | None
    doc_name: str
    archive_verified: bool = True

    @property
    def filing_id(self) -> UUID:
        return filing_id_for(self.accession)

    @property
    def form_family(self) -> FormFamily:
        base = self.form.removesuffix("/A")
        return {"10-K": FormFamily.TEN_K, "10-Q": FormFamily.TEN_Q, "8-K": FormFamily.EIGHT_K}.get(
            base, FormFamily.OTHER
        )

    @property
    def is_amendment(self) -> bool:
        return self.form.endswith("/A")

    @property
    def accession_nodash(self) -> str:
        return self.accession.replace("-", "")

    def document_url(self) -> str | None:
        if not self.archive_verified:
            return None
        return f"https://www.sec.gov/Archives/edgar/data/{self.issuer.cik_int}/{self.accession_nodash}/{self.doc_name}"

    def index_url(self) -> str | None:
        if not self.archive_verified:
            return None
        return (
            f"https://www.sec.gov/Archives/edgar/data/{self.issuer.cik_int}/"
            f"{self.accession_nodash}/{self.accession}-index.htm"
        )

    def ref(self) -> FilingRef:
        return FilingRef(
            filing_id=self.filing_id,
            accession_number=self.accession,
            form=self.form,
            filing_date=self.filing_date,
            report_date=self.report_date,
            archive_cik=self.issuer.cik if self.archive_verified else None,
            sec_primary_document_url=self.document_url(),
            sec_filing_index_url=self.index_url(),
        )


def _build_filings(iss: DemoIssuer) -> list[DemoFiling]:
    stem = (iss.ticker or iss.name.split()[0][:4]).lower()
    seq = 0
    out: list[DemoFiling] = []

    def acc(filed: date) -> str:
        nonlocal seq
        seq += 1
        return f"{iss.cik}-{filed.year % 100:02d}-{seq:06d}"

    # Annual reports: FY latest-2 .. latest.
    for fy in (iss.latest_fy - 2, iss.latest_fy - 1, iss.latest_fy):
        end = fy_end(iss, fy)
        filed = end + timedelta(days=_filing_lag(iss, annual=True))
        if filed > DEMO_WINDOW_END:
            continue
        out.append(DemoFiling(iss, acc(filed), "10-K", filed, end, fy, None, f"{stem}-{end:%Y%m%d}.htm"))
    # Quarterly reports of the latest and the following fiscal year.
    for fy in (iss.latest_fy, iss.latest_fy + 1):
        for q in (1, 2, 3):
            end = quarter_end(iss, fy, q)
            filed = end + timedelta(days=_filing_lag(iss, annual=False))
            if filed > DEMO_WINDOW_END or end < fy_end(iss, iss.latest_fy - 1):
                continue
            if AvailabilityReason.QUARTERLY_OVERDUE in iss.reasons and filed > date(2026, 6, 1):
                continue
            out.append(DemoFiling(iss, acc(filed), "10-Q", filed, end, fy, q, f"{stem}-{end:%Y%m%d}.htm"))
    # Current reports.
    if iss.readiness != "metadata_only":
        for month, day in ((2, 11), (5, 4), (8, 12)):
            filed = date(2026, month, day)
            out.append(DemoFiling(iss, acc(filed), "8-K", filed, filed, None, None, f"{stem}-8k_{filed:%Y%m%d}.htm"))
    if iss.amended_latest_10k:
        end = fy_end(iss, iss.latest_fy)
        filed = date(2026, 5, 12)
        # Filed through a filing agent whose archive path has not been verified yet (H §8.2 V4a).
        out.append(
            DemoFiling(
                iss,
                acc(filed),
                "10-K/A",
                filed,
                end,
                iss.latest_fy,
                None,
                f"{stem}-{end:%Y%m%d}a.htm",
                archive_verified=False,
            )
        )
    out.sort(key=lambda f: (f.filing_date, f.accession))
    return out


# ---------------------------------------------------------------------------------------------------
# Financial facts (synthetic)
# ---------------------------------------------------------------------------------------------------
M = Decimal(1_000_000)
TENTH = Decimal("0.1")


def usd(millions: Decimal) -> Decimal:
    """Round to $0.1 million and express in USD."""
    return (millions.quantize(TENTH) * M).quantize(Decimal(1))


@dataclass(frozen=True)
class FactKey:
    group: str
    kind: str  # "FY" | "Q" | "I"
    fy: int
    q: int | None = None  # for "Q"
    instant: date | None = None  # for "I"


@dataclass
class IssuerFacts:
    values: dict[FactKey, Decimal] = field(default_factory=dict)
    basis: dict[FactKey, DemoFiling] = field(default_factory=dict)
    tags: dict[FactKey, str] = field(default_factory=dict)
    recast: set[FactKey] = field(default_factory=set)


def _fy_values(fin: Fin, years_back: int) -> dict[str, Decimal]:
    d = Decimal
    rev = d(fin.rev)
    if years_back >= 1:
        rev = rev / (1 + d(fin.g))
    if years_back >= 2:
        rev = rev / (1 + d(fin.g0))
    shift = d("0.006") * years_back  # margins a little higher in earlier years (margin pressure theme)
    out: dict[str, Decimal] = {"revenue": rev}
    if fin.gm is not None:
        cost = rev * (1 - (d(fin.gm) + shift))
        out["cost_of_revenue"] = cost
        out["gross_profit"] = (rev - cost) * d(fin.gp_skew)
    out["operating_income"] = rev * (d(fin.opm) + shift)
    out["net_income"] = rev * (d(fin.npm) + shift * d("0.7"))
    out["operating_cash_flow"] = rev * d(fin.ocf)
    out["capex"] = rev * d(fin.capex)
    if fin.da is not None:
        out["d_and_a"] = rev * d(fin.da)
    out["interest_expense"] = d(fin.interest) * (d("0.95") ** years_back)
    return out


def _bs_values(fin: Fin, rev: Decimal, scale: Decimal) -> dict[str, Decimal]:
    d = Decimal
    assets = rev * d(fin.a_r) * scale
    ca = assets * d("0.36")
    out = {
        "total_assets": assets,
        "stockholders_equity": assets * d(fin.eq),
        "current_assets": ca,
        "current_liabilities": ca / d(fin.cr),
    }
    for group, raw in (
        ("long_term_debt_total", fin.ltd),
        ("long_term_debt_noncurrent", fin.ltd_nc),
        ("long_term_debt_current", fin.ltd_c),
        ("short_term_borrowings", fin.stb),
        ("commercial_paper", fin.cp),
    ):
        if raw is not None:
            out[group] = d(raw) * scale
    return out


def _build_facts(iss: DemoIssuer, filings: list[DemoFiling]) -> IssuerFacts:
    facts = IssuerFacts()
    if iss.fin is None:
        return facts
    fin = iss.fin
    tenks = {f.fiscal_year: f for f in filings if f.form == "10-K"}
    tenqs = {(f.fiscal_year, f.fiscal_quarter): f for f in filings if f.form == "10-Q"}
    amendment = next((f for f in filings if f.form == "10-K/A"), None)

    def put(key: FactKey, value: Decimal, basis: DemoFiling) -> None:
        if key.group in iss.missing_groups:
            return
        facts.values[key] = usd(value)
        facts.basis[key] = basis
        facts.tags[key] = PRIMARY_TAGS[key.group]

    for back in (0, 1, 2):
        fy = iss.latest_fy - back
        # Duration values for FY t and t-1 come from the FY t 10-K (comparatives); t-2 from the t-1 10-K.
        basis = tenks.get(iss.latest_fy) if back <= 1 else tenks.get(iss.latest_fy - 1)
        if basis is None:
            continue
        vals = _fy_values(fin, back)
        for group, v in vals.items():
            put(FactKey(group, "FY", fy), v, basis)
        bs = _bs_values(fin, vals["revenue"], Decimal("0.97") ** back)
        for group, v in bs.items():
            put(FactKey(group, "I", fy, instant=fy_end(iss, fy)), v, basis)
    # Latest quarter (three months) and the same quarter of the prior year, both from the latest 10-Q.
    if tenqs:
        (qfy, qq), qfiling = max(tenqs.items(), key=lambda kv: kv[1].filing_date)
        base_q = Decimal(fin.rev) / 4 * Decimal("1.01")
        put(FactKey("revenue", "Q", qfy, q=qq), base_q * (1 + Decimal(fin.gq)), qfiling)
        put(FactKey("revenue", "Q", qfy - 1, q=qq), base_q, qfiling)
        if qfiling.report_date and qfiling.report_date > fy_end(iss, iss.latest_fy):
            bs = _bs_values(fin, Decimal(fin.rev), Decimal("1.01"))
            for group, v in bs.items():
                put(FactKey(group, "I", qfy, instant=qfiling.report_date), v, qfiling)
    if iss.tag_switch_revenue_prior:
        for key in list(facts.tags):
            if key.group == "revenue" and key.kind == "FY" and key.fy == iss.latest_fy - 1:
                facts.tags[key] = "SalesRevenueNet"
    if amendment is not None:
        # The 10-K/A recast FY sales and cost of sales upward by 0.4%; the latest-annual-report basis follows
        # the amendment, so these facts cite the 10-K/A.
        for group in ("revenue", "cost_of_revenue", "gross_profit"):
            key = FactKey(group, "FY", iss.latest_fy)
            if key in facts.values:
                facts.values[key] = usd(facts.values[key] / M * Decimal("1.004"))
                facts.basis[key] = amendment
                facts.recast.add(key)
    return facts


def build_fact(iss: DemoIssuer, facts: IssuerFacts, key: FactKey) -> FinancialFact | None:
    if key not in facts.values:
        return None
    basis = facts.basis[key]
    value = facts.values[key]
    tag = facts.tags[key]
    if key.kind == "FY":
        start, end = fy_start(iss, key.fy), fy_end(iss, key.fy)
        ptype, fp = PeriodType.DURATION, "FY"
    elif key.kind == "Q":
        if key.q is None:
            raise ValueError("quarterly fact key without quarter")
        start, end = quarter_start(iss, key.fy, key.q), quarter_end(iss, key.fy, key.q)
        ptype, fp = PeriodType.DURATION, f"Q{key.q}"
    else:
        if key.instant is None:
            raise ValueError("instant fact key without date")
        start, end = None, key.instant
        ptype, fp = PeriodType.INSTANT, "FY" if key.instant == fy_end(iss, key.fy) else "Q"
    duration = (end - start).days + 1 if start else None
    fact_id = uuid5(
        NS_CII,
        "fact:"
        + "|".join([iss.cik, "us-gaap", tag, "USD", str(start or ""), str(end), basis.accession, EMPTY_DIMS_HASH]),
    )
    return FinancialFact(
        fact_id=fact_id,
        issuer_id=iss.issuer_id,
        cik=iss.cik,
        taxonomy="us-gaap",
        tag=tag,
        is_custom_taxonomy=False,
        unit="USD",
        value_numeric=value,
        decimals="-5",
        period_type=ptype,
        period_start=start,
        period_end=end,
        duration_days=duration,
        reported_fiscal_year=key.fy,
        reported_fiscal_period=fp,
        form=basis.form,
        filed_date=basis.filing_date,
        accession_number=basis.accession,
        filing_id=basis.filing_id,
        frame=None,
        dimensions={},
        dims_hash=EMPTY_DIMS_HASH,
        source_kind=FactSourceKind.COMPANYFACTS,
        source_artifact_id=uuid5(NS_CII, f"artifact:orig:demo-companyfacts:{iss.cik}"),
        extraction_version="demo-synthetic-1",
        status=FactStatus.ACTIVE,
    )


# ---------------------------------------------------------------------------------------------------
# Synthetic filing passages (evidence corpus)
# ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Passage:
    passage_id: str
    issuer: DemoIssuer
    filing: DemoFiling
    section_code: str
    section_title: str
    text: str
    themes: frozenset[str]
    anchor_id: str | None = None
    page_hint: str | None = None

    text_sha256: str = ""  # recorded at build time; the demo critic re-checks it (H §8.2 V5)

    @property
    def chunk_id(self) -> UUID:
        return uuid5(NS_CII, "chunk:demo:" + self.passage_id)


def _fmt_m(v: Decimal) -> str:
    return f"${(v / M).quantize(TENTH):,} million"


def _pct(x: Decimal) -> str:
    return f"{(x * 100).quantize(TENTH)}%"


def _build_passages(iss: DemoIssuer, filings: list[DemoFiling], facts: IssuerFacts) -> list[Passage]:
    if iss.readiness != "indexed":
        return []
    out: list[Passage] = []
    tenks = sorted((f for f in filings if f.form == "10-K"), key=lambda f: f.filing_date)
    if not tenks:
        return out
    latest, prior = tenks[-1], (tenks[-2] if len(tenks) > 1 else None)
    tenq = max((f for f in filings if f.form == "10-Q"), key=lambda f: f.filing_date, default=None)
    eightks = [f for f in filings if f.form == "8-K"]
    fy = iss.latest_fy
    pid = 0

    def add(filing: DemoFiling, code: str, title: str, text: str, themes: set[str], page: str | None) -> None:
        nonlocal pid
        pid += 1
        out.append(
            Passage(
                f"{iss.cik}-p{pid:02d}",
                iss,
                filing,
                code,
                title,
                text,
                frozenset(themes),
                anchor_id=f"{code.replace('_', '-')}",
                page_hint=page,
                text_sha256=hashlib.sha256(text.encode()).hexdigest(),
            )
        )

    seg_text = ", ".join(iss.segments[:-1]) + (" and " if len(iss.segments) > 1 else "") + iss.segments[-1]
    add(
        latest,
        "item_1",
        "Item 1. Business",
        f"{iss.name} manufactures {iss.products}. Its products serve customers in {iss.end_markets}. "
        f"The Company reports {len(iss.segments)} segment{'s' if len(iss.segments) > 1 else ''}: {seg_text}.",
        {"business", "products", "segments", "end_markets", "business_model"},
        "approx. p. 4",
    )
    add(
        latest,
        "item_1",
        "Item 1. Business — Raw Materials",
        f"Principal raw materials include {iss.feedstocks}. Raw material and energy costs can change "
        "significantly with commodity markets, and the Company may not be able to pass increases through to "
        "customers immediately.",
        {"raw_materials", "energy", "feedstock", "supply_chain", "margin"},
        "approx. p. 7",
    )
    add(
        latest,
        "item_2",
        "Item 2. Properties",
        iss.facilities,
        {"facilities", "capacity", "manufacturing_footprint"},
        "approx. p. 21",
    )
    for risk in iss.risks:
        add(latest, "item_1a", "Item 1A. Risk Factors", risk.text, {"risk", risk.theme}, "approx. p. 12")
    rev_t = facts.values.get(FactKey("revenue", "FY", fy))
    rev_p = facts.values.get(FactKey("revenue", "FY", fy - 1))
    oi_t = facts.values.get(FactKey("operating_income", "FY", fy))
    if rev_t is not None and rev_p is not None and oi_t is not None:
        change = rev_t / rev_p - 1
        direction = "an increase" if change >= 0 else "a decrease"
        add(
            latest,
            "item_7",
            "Item 7. Management's Discussion and Analysis — Results of Operations",
            f"Net sales were {_fmt_m(rev_t)} in fiscal {fy}, compared with {_fmt_m(rev_p)} in fiscal "
            f"{fy - 1}, {direction} of {_pct(abs(change))}. Operating income was {_fmt_m(oi_t)}. "
            "Margins were affected by raw material costs, pricing and product mix.",
            {"results", "revenue", "margin", "financial"},
            "approx. p. 34",
        )
    add(
        latest,
        "item_7",
        "Item 7. Management's Discussion and Analysis — Capital Resources",
        iss.capex_note,
        {"capex", "capital_projects", "liquidity"},
        "approx. p. 41",
    )
    if prior is not None:
        add(
            prior,
            "item_7",
            "Item 7. Management's Discussion and Analysis — Outlook",
            f"For fiscal {fy}, management expected end-market demand in {iss.end_markets.split(',')[0]} to "
            "remain the principal driver of volumes, with continued focus on cost discipline.",
            {"strategy", "outlook", "demand"},
            "approx. p. 33",
        )
    if tenq is not None:
        add(
            tenq,
            "part1_item2",
            "Part I, Item 2. MD&A (quarterly report)",
            iss.demand,
            {"demand", "destocking", "inventory", "end_markets", "quarter"},
            "approx. p. 25",
        )
    if iss.restructuring and eightks:
        add(
            eightks[-1],
            "item_2.05",
            "Item 2.05. Costs Associated with Exit or Disposal Activities",
            iss.restructuring,
            {"restructuring", "cost_reduction", "capacity", "closure"},
            None,
        )
    if iss.capacity and eightks:
        add(
            eightks[0],
            "item_8.01",
            "Item 8.01. Other Events",
            iss.capacity,
            {"capacity", "expansion", "capital_projects"},
            None,
        )
    return out


# ---------------------------------------------------------------------------------------------------
# Catalogue rows, profiles and lineage
# ---------------------------------------------------------------------------------------------------
def _in_window(d: date) -> bool:
    return DEMO_WINDOW_START <= d <= DEMO_WINDOW_END


def _coverage(iss: DemoIssuer, facts: IssuerFacts, filings: list[DemoFiling]) -> list[ConceptCoverage]:
    if iss.readiness == "metadata_only" or iss.fin is None:
        return []
    out = []
    for group in CORE_GROUPS:
        key = (
            FactKey(group, "I", iss.latest_fy, instant=fy_end(iss, iss.latest_fy))
            if (group in INSTANT_GROUPS)
            else FactKey(group, "FY", iss.latest_fy)
        )
        present = key in facts.values
        basis = facts.basis.get(key)
        out.append(
            ConceptCoverage(
                group=group,
                present=present,
                tag=facts.tags.get(key) if present else None,
                unit="USD" if present else None,
                period_start=None if group in INSTANT_GROUPS or not present else fy_start(iss, iss.latest_fy),
                period_end=fy_end(iss, iss.latest_fy) if present else None,
                accession_number=basis.accession if basis else None,
                note=None if present else "No reported value in Company Facts for the latest fiscal year.",
            )
        )
    return out


def _catalogue_entry(iss: DemoIssuer, filings: list[DemoFiling], facts: IssuerFacts) -> CatalogueEntry:
    tenk = [f for f in filings if f.form == "10-K" and _in_window(f.filing_date)]
    tenk_a = [f for f in filings if f.form == "10-K/A" and _in_window(f.filing_date)]
    tenq = [f for f in filings if f.form == "10-Q" and _in_window(f.filing_date)]
    eightk = [f for f in filings if f.form == "8-K" and _in_window(f.filing_date)]
    tracked = [f for f in filings if f.form in ("10-K", "10-Q", "10-K/A")]
    latest = max(tracked, key=lambda f: f.filing_date, default=None)
    coverage = _coverage(iss, facts, filings)
    ratio = (
        (Decimal(sum(c.present for c in coverage)) / Decimal(len(coverage))).quantize(Decimal("0.01"))
        if coverage
        else None
    )
    selectable = (
        iss.tier in (A, B) and iss.reporting == SecReportingStatus.ACTIVE and (iss.classification in (CORE, ADJ))
    )
    last_success = DEMO_AS_OF - timedelta(hours=iss.stale_hours)
    return CatalogueEntry(
        issuer=iss.ref,
        tickers=[iss.ticker] if iss.ticker else [],
        exchanges=[iss.exchange] if iss.exchange else [],
        classification=iss.classification,
        business_category=iss.category,
        us_domiciled=iss.us_domiciled,
        incorporation_jurisdiction=iss.jurisdiction,
        incorporation_country=iss.country,
        sec_reporting_status=iss.reporting,
        exchange_listing_status=iss.listing,
        published_tier=iss.tier,
        data_tier=iss.data_tier,
        latest_tracked_form=latest.form if latest else None,
        latest_tracked_filing_date=latest.filing_date if latest else None,
        tenk_count=len(tenk),
        tenk_amendment_count=len(tenk_a),
        tenq_count=len(tenq),
        tenq_amendment_count=0,
        eightk_selected_count=len(eightk),
        tenk_filing_dates=[f.filing_date for f in tenk],
        tenq_filing_dates=[f.filing_date for f in tenq],
        eightk_filing_dates=[f.filing_date for f in eightk],
        xbrl_coverage_ratio=ratio,
        core_concept_coverage=coverage,
        last_success_at=last_success,
        last_attempt_status="succeeded",
        is_stale=iss.stale_hours > 48,
        research_readiness=iss.readiness,  # type: ignore[arg-type]
        selectable=selectable,
        chat_enabled=selectable and iss.readiness == "indexed",
        calc_enabled=selectable and iss.readiness in ("indexed", "facts_only"),
        failure_reasons=list(iss.reasons),
    )


def _profile(iss: DemoIssuer, entry: CatalogueEntry, filings: list[DemoFiling]) -> IssuerProfile:
    first_seen = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)
    former = [
        NameAlias(
            alias_type="former_name",
            name=n,
            sec_valid_from=f,
            sec_valid_to=t,
            first_observed_at=first_seen,
            last_observed_at=DEMO_AS_OF,
        )
        for n, f, t in iss.former_names
    ]
    tickers = (
        [
            TickerObservation(
                ticker=iss.ticker,
                exchange=iss.exchange,
                source="company_tickers_exchange",
                first_observed_at=first_seen,
                last_observed_at=DEMO_AS_OF,
                is_current=True,
            )
        ]
        if iss.ticker
        else []
    )
    sics = [
        SicObservation(
            sic=iss.sic,
            sic_description=iss.sic_desc,
            source="submissions_api",
            first_observed_at=first_seen,
            last_observed_at=DEMO_AS_OF,
            is_current=True,
        )
    ]
    eligibility = EligibilitySummary(
        classification=iss.classification,
        business_category=iss.category,
        decision_basis=DecisionBasis.MANUAL if "manual" in iss.rationale.lower() else DecisionBasis.RULE,
        rules_version="eligibility_rules 1.1 (proposed)",
        rationale=iss.rationale,
        decided_by="rules-engine" if "manual" not in iss.rationale.lower() else "reviewer:demo",
        decided_at=datetime(2026, 10, 2, 9, 30, tzinfo=UTC),
        reason_codes=[f"SIC_{iss.sic}"]
        + (["CLASSIFICATION_REVIEW"] if iss.tier == PublishedTier.REVIEW_REQUIRED else []),
    )
    next_fy = iss.latest_fy + 1
    period_end = fy_end(iss, next_fy)
    lag = 60 if iss.filer_category == "Large accelerated filer" else (75 if "Accelerated" in iss.filer_category else 90)
    statutory = period_end + timedelta(days=lag)
    overdue = AvailabilityReason.ANNUAL_OVERDUE in iss.reasons
    availability = AvailabilitySummary(
        check_time=entry.last_success_at or DEMO_AS_OF,
        window_start_date=DEMO_WINDOW_START,
        window_end_date=DEMO_WINDOW_END,
        expected_coverage_status=ExpectedCoverageStatus.OVERDUE
        if (overdue or AvailabilityReason.QUARTERLY_OVERDUE in iss.reasons)
        else ExpectedCoverageStatus.CURRENT,
        expected_next_form="10-K",
        expected_period_end=period_end,
        statutory_due=statutory,
        adjusted_due=statutory,
        operational_due=statutory + timedelta(days=7),
        primary_download_status=DownloadTestStatus.OK
        if iss.readiness != "metadata_only"
        else DownloadTestStatus.NOT_TESTED,
        companyfacts_status=CompanyFactsStatus.NOT_FOUND
        if AvailabilityReason.COMPANYFACTS_NOT_FOUND in iss.reasons
        else (
            CompanyFactsStatus.ERROR
            if AvailabilityReason.COMPANYFACTS_ERROR in iss.reasons
            else (CompanyFactsStatus.OK if iss.fin else CompanyFactsStatus.NOT_TESTED)
        ),
        period_consistency_status=ConsistencyStatus.PASS if iss.fin else ConsistencyStatus.NOT_TESTED,
        unit_consistency_status=ConsistencyStatus.PASS if iss.fin else ConsistencyStatus.NOT_TESTED,
    )
    indexed = [f.ref() for f in filings if iss.readiness == "indexed" and f.form in ("10-K", "10-Q", "8-K", "10-K/A")]
    return IssuerProfile(
        entry=entry,
        former_names=former,
        ticker_observations=tickers,
        sic_observations=sics,
        filer_category=iss.filer_category,
        fiscal_year_end_mmdd=iss.fye,
        business_address_country=iss.country if iss.us_domiciled else "US",
        eligibility=eligibility,
        availability=availability,
        indexed_filings=indexed,
        indexed_document_count=len(indexed),
    )


def _digest(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _lineage(iss: DemoIssuer, filings: list[DemoFiling], passages: list[Passage]) -> list[FilingLineageView]:
    out = []
    for f in filings:
        indexed = iss.readiness == "indexed"
        parsed = iss.readiness in ("indexed", "facts_only") and AvailabilityReason.PARSE_SMOKE_FAILED not in (
            iss.reasons
        )
        n_sections = 4 + int(_digest(f.accession, "s")[:2], 16) % 18 if parsed else 0
        n_chunks = n_sections * (6 + int(_digest(f.accession, "c")[:2], 16) % 9) if parsed else 0
        primary_hash = _digest(f.accession, f.doc_name)
        artifacts = [
            ArtifactView(
                artifact_type=ArtifactType.PRIMARY_DOCUMENT,
                document_name=f.doc_name,
                sha256_prefix=primary_hash[:12],
                size_bytes=180_000 + int(primary_hash[:5], 16) % 2_400_000,
                revision=1,
                status=ArtifactStatus.VERIFIED,
            )
        ]
        if parsed:
            for atype in (ArtifactType.NORMALIZED_DOCUMENT, ArtifactType.SECTION_MANIFEST, ArtifactType.CHUNK_SET):
                h = _digest(f.accession, atype.value)
                artifacts.append(
                    ArtifactView(
                        artifact_type=atype,
                        document_name=None,
                        sha256_prefix=h[:12],
                        size_bytes=12_000 + int(h[:5], 16) % 600_000,
                        revision=1,
                        status=ArtifactStatus.STORED,
                    )
                )
        out.append(
            FilingLineageView(
                filing=f.ref(),
                issuer=iss.ref,
                form_family=f.form_family,
                is_amendment=f.is_amendment,
                fiscal_year=f.fiscal_year,
                fetch_status=StageStatus.SUCCEEDED,
                parse_status=StageStatus.SUCCEEDED
                if parsed
                else (StageStatus.FAILED if iss.readiness == "facts_only" else StageStatus.NOT_REQUESTED),
                validate_status=StageStatus.SUCCEEDED if parsed else StageStatus.NOT_REQUESTED,
                index_status=StageStatus.SUCCEEDED if indexed else StageStatus.NOT_REQUESTED,
                artifacts=artifacts,
                section_count=n_sections,
                chunk_count=n_chunks,
                in_serving_index=indexed,
            )
        )
    return out


# ---------------------------------------------------------------------------------------------------
# Assembled dataset
# ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class DemoDataset:
    issuers: tuple[DemoIssuer, ...]
    filings: dict[UUID, tuple[DemoFiling, ...]]
    facts: dict[UUID, IssuerFacts]
    passages: dict[UUID, tuple[Passage, ...]]
    entries: dict[UUID, CatalogueEntry]
    profiles: dict[UUID, IssuerProfile]
    lineage: tuple[FilingLineageView, ...]

    def issuer(self, issuer_id: UUID) -> DemoIssuer | None:
        return next((i for i in self.issuers if i.issuer_id == issuer_id), None)

    def all_passages(self) -> list[Passage]:
        return [p for i in self.issuers for p in self.passages[i.issuer_id]]


@lru_cache(maxsize=1)
def load_dataset() -> DemoDataset:
    filings: dict[UUID, tuple[DemoFiling, ...]] = {}
    facts: dict[UUID, IssuerFacts] = {}
    passages: dict[UUID, tuple[Passage, ...]] = {}
    entries: dict[UUID, CatalogueEntry] = {}
    profiles: dict[UUID, IssuerProfile] = {}
    lineage: list[FilingLineageView] = []
    for iss in ISSUERS:
        fl = _build_filings(iss)
        fa = _build_facts(iss, fl)
        pa = _build_passages(iss, fl, fa)
        en = _catalogue_entry(iss, fl, fa)
        filings[iss.issuer_id] = tuple(fl)
        facts[iss.issuer_id] = fa
        passages[iss.issuer_id] = tuple(pa)
        entries[iss.issuer_id] = en
        profiles[iss.issuer_id] = _profile(iss, en, fl)
        lineage.extend(_lineage(iss, fl, pa))
    return DemoDataset(ISSUERS, filings, facts, passages, entries, profiles, tuple(lineage))
