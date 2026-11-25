"""Deterministic SYNTHETIC fixtures for the mock API backend.

Everything here is fictional: company names, tickers, CIKs, accession numbers, document text, hashes and every
financial value. CIKs use 0099000101-0099000199 (above any CIK the SEC has allocated), tickers end in ``-DEMO``,
and demo filings carry **no SEC URL** (the API field is null), so nothing can be mistaken for, or link to, a real
issuer or filing. No value is fetched from or derived from SEC data.

This module stands in for the backend's catalogue, registry and deterministic finance engine. It is the *mock's*
arithmetic, not the UI's: pages never import it. Built once per process from constants only (no clock, no
randomness, no I/O); pseudo-random variation comes from SHA-256 of stable keys so output is reproducible.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import cache, lru_cache

from api_contract.models import (
    AvailabilityTier,
    Classification,
    DataWarning,
    Domicile,
    FormCode,
    IssuerSummary,
    LatestFiling,
    PeriodRef,
    Readiness,
    TickerAlias,
)

REFERENCE_DATE = date(2026, 11, 25)  # the fixture "today"
REFERENCE_TS = datetime(2026, 11, 25, 6, 0, tzinfo=UTC)
DEMO_NOTICE = "Synthetic demonstration data — not from SEC filings. Company names and figures are fictional."
CIK_BASE = 99_000_100


@dataclass(frozen=True)
class Seed:
    idx: int
    name: str
    ticker: str
    exchange: str
    sic: str
    sic_desc: str
    category: str
    classification: Classification
    tier: AvailabilityTier
    readiness: Readiness
    jurisdiction: str
    us: bool
    fye_month: int
    rev_m: int  # revenue of the latest fiscal year, USD millions
    gm: int  # gross margin, basis points
    om: int  # operating margin, basis points
    currency: str = "USD"

    @property
    def cik(self) -> str:
        return f"{CIK_BASE + self.idx:010d}"


A, B, C = AvailabilityTier.A, AvailabilityTier.B, AvailabilityTier.C
CORE, ADJ, REV = Classification.CORE, Classification.ADJACENT, Classification.REVIEW_REQUIRED
IDX, FACTS, META, NONE = Readiness.INDEXED, Readiness.FACTS_ONLY, Readiness.METADATA_ONLY, Readiness.NOT_AVAILABLE

SEEDS: tuple[Seed, ...] = (
    Seed(1, "Meridian Polymer Holdings (Demo)", "MRDP-DEMO", "NYSE", "2821", "Plastic Materials, Synthetic Resins", "Plastics & resins", CORE, A, IDX, "Delaware", True, 12, 6420, 2840, 1130),
    Seed(2, "Halcyon Specialty Chemicals (Demo)", "HLCN-DEMO", "NYSE", "2890", "Miscellaneous Chemical Products", "Specialty chemicals", CORE, A, IDX, "Delaware", True, 12, 3180, 3350, 1420),
    Seed(3, "Northgate Industrial Gases (Demo)", "NGIG-DEMO", "NYSE", "2810", "Industrial Inorganic Chemicals", "Industrial gases", ADJ, A, IDX, "Pennsylvania", True, 12, 9870, 4450, 2210),
    Seed(4, "Cobalt Ridge Coatings (Demo)", "CBRC-DEMO", "NASDAQ", "2851", "Paints, Varnishes, Lacquers", "Paints & coatings", ADJ, A, IDX, "Ohio", True, 12, 4510, 3880, 1590),
    Seed(5, "Tidewater Agricultural Sciences (Demo)", "TDAS-DEMO", "NYSE", "2870", "Agricultural Chemicals", "Agricultural chemicals", CORE, A, IDX, "Delaware", True, 12, 2740, 3120, 1180),
    Seed(6, "Ardent Surfactants Corp (Demo)", "ARSF-DEMO", "NASDAQ", "2843", "Surface Active Agents", "Surface-active agents", ADJ, A, IDX, "Texas", True, 12, 1260, 2960, 940),
    Seed(7, "Lumen Basic Chemicals (Demo)", "LMBC-DEMO", "NYSE", "2810", "Industrial Inorganic Chemicals", "Inorganic chemicals", CORE, A, IDX, "Delaware", True, 12, 7920, 2210, 1070),
    Seed(8, "Ironwood Organic Intermediates (Demo)", "IWOI-DEMO", "NYSE", "2860", "Industrial Organic Chemicals", "Organic chemicals", CORE, A, IDX, "Delaware", True, 12, 5360, 2480, 1260),
    Seed(9, "Pinnacle Cleaning Brands (Demo)", "PNCB-DEMO", "NYSE", "2840", "Soap, Detergents, Cleaning Preparations", "Soaps & detergents", ADJ, A, IDX, "Ohio", True, 6, 6180, 4720, 2040),
    Seed(10, "Saffron Flavors & Fragrances (Demo)", "SFFF-DEMO", "NYSE", "2860", "Industrial Organic Chemicals", "Specialty ingredients", ADJ, A, IDX, "New York", True, 12, 2210, 3910, 1730),
    Seed(11, "Quarry Hill Minerals Chemical (Demo)", "QHMC-DEMO", "NYSE", "2810", "Industrial Inorganic Chemicals", "Inorganic chemicals", CORE, A, IDX, "Georgia", True, 9, 1840, 2330, 980),
    Seed(12, "Westbrook Resins & Adhesives (Demo)", "WBRA-DEMO", "NASDAQ", "2891", "Adhesives & Sealants", "Adhesives & sealants", CORE, A, IDX, "Delaware", True, 12, 1530, 3640, 1450),
    Seed(13, "Oriel Fertilizer Partners (Demo)", "ORFP-DEMO", "NYSE", "2870", "Agricultural Chemicals", "Agricultural chemicals", CORE, A, IDX, "Delaware", True, 12, 3390, 2870, 1760),
    Seed(14, "Basalt Advanced Materials (Demo)", "BSAM-DEMO", "NASDAQ", "2890", "Miscellaneous Chemical Products", "Specialty chemicals", CORE, A, IDX, "Nevada", True, 12, 870, 3470, 1210),
    Seed(15, "Evergreen Coatings International (Demo)", "EGCI-DEMO", "NYSE", "2851", "Paints, Varnishes, Lacquers", "Paints & coatings", ADJ, A, IDX, "Ireland", False, 12, 4960, 3730, 1560),
    Seed(16, "Delft Harbour Chemicals (Demo)", "DHCH-DEMO", "NYSE", "2860", "Industrial Organic Chemicals", "Organic chemicals", CORE, A, IDX, "Netherlands", False, 12, 5240, 2690, 1190, "EUR"),
    Seed(17, "Maple & Vine Industrial Chemicals (Demo)", "MVIC-DEMO", "NYSE", "2800", "Chemicals & Allied Products", "Diversified chemicals", CORE, A, IDX, "Delaware", True, 12, 4120, 3060, 1380),
    Seed(18, "Kestrel Polymer Additives (Demo)", "KSPA-DEMO", "NASDAQ", "2821", "Plastic Materials, Synthetic Resins", "Plastics & resins", CORE, A, IDX, "Michigan", True, 12, 980, 3260, 1340),
    Seed(19, "Granite Peak Chemical (Demo)", "GPKC-DEMO", "NYSE", "2810", "Industrial Inorganic Chemicals", "Inorganic chemicals", CORE, B, FACTS, "Delaware", True, 12, 1120, 2540, 870),
    Seed(20, "Seabrook Solvents (Demo)", "SBRS-DEMO", "NASDAQ", "2860", "Industrial Organic Chemicals", "Organic chemicals", CORE, B, FACTS, "Louisiana", True, 12, 640, 2280, 760),
    Seed(21, "Lakeshore Pigments (Demo)", "LKPG-DEMO", "NYSE", "2851", "Paints, Varnishes, Lacquers", "Paints & coatings", ADJ, B, FACTS, "Illinois", True, 12, 530, 3150, 1020),
    Seed(22, "Redwood Specialty Materials (Demo)", "RWSM-DEMO", "NASDAQ", "2890", "Miscellaneous Chemical Products", "Specialty chemicals", CORE, B, META, "California", True, 12, 410, 3390, 1130),
    Seed(23, "Copperfield Industrial Chemicals (Demo)", "CPIC-DEMO", "NYSE", "2800", "Chemicals & Allied Products", "Diversified chemicals", CORE, B, FACTS, "Delaware", True, 12, 2230, 2610, 940),
    Seed(24, "Alder Process Chemicals (Demo)", "ALPC-DEMO", "NASDAQ", "2860", "Industrial Organic Chemicals", "Organic chemicals", CORE, B, META, "Texas", True, 12, 350, 2470, 690),
    Seed(25, "Zenith Catalyst Systems (Demo)", "ZNCS-DEMO", "NASDAQ", "2890", "Miscellaneous Chemical Products", "Specialty chemicals", CORE, C, NONE, "Delaware", True, 12, 190, 2920, 540),
    Seed(26, "Orion Industrial Coatings (Demo)", "ORIC-DEMO", "NYSE", "2851", "Paints, Varnishes, Lacquers", "Paints & coatings", ADJ, C, NONE, "Colorado", True, 12, 120, 3010, 480),
    Seed(27, "Vantage Specialty Blends (Demo)", "VSBL-DEMO", "NASDAQ", "2890", "Miscellaneous Chemical Products", "Specialty chemicals", REV, B, FACTS, "Delaware", True, 12, 310, 3560, 910),
    Seed(28, "Harbor Light Chemical Trading (Demo)", "HLCT-DEMO", "NYSE", "2860", "Industrial Organic Chemicals", "Trading & distribution", REV, B, META, "Bermuda", False, 12, 760, 1870, 520),
)
BY_CIK: dict[str, Seed] = {s.cik: s for s in SEEDS}

FORMER_NAMES = {2: ("Halcyon Industrial Products (Demo)", date(2014, 3, 1), date(2019, 6, 30))}


def digest(*parts: object) -> int:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big")


def unit_float(*parts: object) -> Decimal:
    """Deterministic value in [0, 1)."""
    return Decimal(digest(*parts) % 10_000) / Decimal(10_000)


def q(value: Decimal, places: str = "0.01") -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


# ----------------------------------------------------------------------------------------------- filings
def latest_fiscal_year(seed: Seed) -> int:
    """Latest fiscal year whose 10-K is filed by the fixture date. FY label = calendar year the FY ends in."""
    return {12: 2025, 6: 2026, 9: 2026}[seed.fye_month]


def fy_end(seed: Seed, fiscal_year: int) -> date:
    month = seed.fye_month
    day = {12: 31, 6: 30, 9: 30}[month]
    return date(fiscal_year, month, day)


def _accession(seed: Seed, yy: int, n: int) -> str:
    return f"{seed.cik}-{yy:02d}-{n:06d}"


@dataclass(frozen=True)
class FilingRecord:
    seed: Seed
    accession: str
    form: FormCode
    filing_date: date
    period: date | None
    primary_document: str
    items: tuple[str, ...] = ()
    fiscal_year: int | None = None
    fiscal_period: str | None = None


@lru_cache(maxsize=1)
def all_filings() -> tuple[FilingRecord, ...]:
    out: list[FilingRecord] = []
    for s in SEEDS:
        if s.tier == AvailabilityTier.C:
            continue
        n = 1
        latest = latest_fiscal_year(s)
        for fy in (latest - 2, latest - 1, latest):
            end = fy_end(s, fy)
            filed = end + timedelta(days=52 + digest(s.cik, fy) % 14)
            if filed > REFERENCE_DATE:
                continue
            out.append(FilingRecord(s, _accession(s, filed.year % 100, n), FormCode.F_10K, filed, end,
                                    f"demo-{s.ticker.split('-')[0].lower()}-{fy}-10k.htm", (), fy, "FY"))
            n += 1
            for qn in (1, 2, 3):
                qend = _quarter_end(s, fy, qn)
                qfiled = qend + timedelta(days=36 + digest(s.cik, fy, qn) % 8)
                if qfiled > REFERENCE_DATE:
                    continue
                out.append(FilingRecord(s, _accession(s, qfiled.year % 100, n), FormCode.F_10Q, qfiled, qend,
                                        f"demo-{s.ticker.split('-')[0].lower()}-{fy}-q{qn}.htm", (), fy, f"Q{qn}"))
                n += 1
        # a current-year 10-Q set for issuers whose latest FY just closed
        # earnings 8-Ks
        for k in range(2):
            d = REFERENCE_DATE - timedelta(days=20 + 75 * k + digest(s.cik, "8k", k) % 25)
            out.append(FilingRecord(s, _accession(s, d.year % 100, n), FormCode.F_8K, d, None,
                                    f"demo-{s.ticker.split('-')[0].lower()}-8k-{k + 1}.htm", ("2.02", "9.01"), None, None))
            n += 1
    return tuple(sorted(out, key=lambda f: (f.filing_date, f.accession), reverse=True))


def _quarter_end(seed: Seed, fiscal_year: int, qn: int) -> date:
    end = fy_end(seed, fiscal_year)
    months_back = 3 * (4 - qn)
    y, m = end.year, end.month - months_back
    while m <= 0:
        m += 12
        y -= 1
    day = {3: 31, 6: 30, 9: 30, 12: 31}.get(m, 28)
    return date(y, m, day)


def filings_for(cik: str) -> list[FilingRecord]:
    return [f for f in all_filings() if f.seed.cik == cik]


def filing_by_accession(cik: str, accession: str) -> FilingRecord | None:
    return next((f for f in all_filings() if f.seed.cik == cik and f.accession == accession), None)


def artifact_sha(accession: str, document: str) -> str:
    return hashlib.sha256(f"cii-demo-artifact|{accession}|{document}".encode()).hexdigest()


def processing_state(rec: FilingRecord) -> str:
    seed = rec.seed
    if seed.readiness == Readiness.INDEXED:
        if rec.filing_date > REFERENCE_DATE - timedelta(days=9):
            return "in_progress"
        return "complete"
    if seed.readiness == Readiness.FACTS_ONLY:
        return "partial"
    return "not_started"


# ----------------------------------------------------------------------------------------------- issuers
def research_ready(seed: Seed) -> bool:
    return seed.tier == AvailabilityTier.A and seed.readiness == Readiness.INDEXED and seed.classification != REV


def issuer_summary(seed: Seed) -> IssuerSummary:
    recs = filings_for(seed.cik)
    latest = recs[0] if recs else None
    periodic = [r for r in recs if r.form in (FormCode.F_10K, FormCode.F_10Q)]
    cutoff = REFERENCE_DATE - timedelta(days=365)
    counts: dict[str, int] = {}
    for r in recs:
        if r.filing_date >= cutoff:
            counts[r.form.value] = counts.get(r.form.value, 0) + 1
    warnings: list[DataWarning] = []
    if not seed.us:
        warnings.append(DataWarning(code="FOREIGN_DOMICILE", severity="info", cik=seed.cik,
                                 message=f"Incorporated outside the US ({seed.jurisdiction}); listed on a US exchange."))
    if seed.tier == AvailabilityTier.B:
        warnings.append(DataWarning(code="PARTIAL_TIER", cik=seed.cik,
                                 message="Partial data (Tier B): some forms, periods or financial concepts are missing."))
    if seed.readiness != Readiness.INDEXED:
        warnings.append(DataWarning(code="NOT_INDEXED", cik=seed.cik,
                                 message="Filings for this issuer are not yet indexed for research."))
    checked = None if seed.tier == AvailabilityTier.C and seed.idx == 26 else REFERENCE_TS - timedelta(
        hours=2 + digest(seed.cik, "chk") % 30
    )
    return IssuerSummary(
        cik=seed.cik,
        name=seed.name,
        tickers=[TickerAlias(ticker=seed.ticker, exchange=seed.exchange, observed_from=date(2016, 1, 4))],
        business_category=seed.category,
        sic=seed.sic,
        sic_description=seed.sic_desc,
        domicile=Domicile(
            us_domiciled=seed.us,
            jurisdiction=seed.jurisdiction,
            label=(f"{seed.jurisdiction}, US" if seed.us else f"Incorporated in {seed.jurisdiction} · US-listed"),
        ),
        classification=seed.classification,
        availability_tier=seed.tier,
        readiness=seed.readiness,
        research_ready=research_ready(seed),
        last_availability_check_at=checked,
        latest_filing=LatestFiling(form=latest.form, filing_date=latest.filing_date, accession=latest.accession)
        if latest else None,
        latest_qualifying_filing_date=periodic[0].filing_date if periodic else None,
        filing_counts_365d=counts,
        warnings=warnings,
    )


@lru_cache(maxsize=1)
def all_issuer_summaries() -> tuple[IssuerSummary, ...]:
    return tuple(sorted((issuer_summary(s) for s in SEEDS), key=lambda i: i.name.lower()))


# ----------------------------------------------------------------------------------------------- finance
# The figures below are the MOCK's stand-in for the backend's deterministic engine.
@dataclass(frozen=True)
class FinancialYear:
    fiscal_year: int
    period_end: date
    revenue: Decimal  # all USD (or reporting currency), whole units
    gross_profit: Decimal
    operating_income: Decimal
    net_income: Decimal
    total_assets: Decimal
    total_debt: Decimal | None
    cash: Decimal
    equity: Decimal
    current_assets: Decimal
    current_liabilities: Decimal
    operating_cash_flow: Decimal
    capex: Decimal
    interest_expense: Decimal


def _growth(seed: Seed, fy: int) -> Decimal:
    return Decimal("-0.07") + unit_float(seed.cik, "g", fy) * Decimal("0.22")


@cache
def financial_year(cik: str, fiscal_year: int) -> FinancialYear:
    seed = BY_CIK[cik]
    latest = latest_fiscal_year(seed)
    revenue = Decimal(seed.rev_m) * Decimal(1_000_000)
    for fy in range(latest, fiscal_year, -1):  # walk back through growth
        revenue = revenue / (Decimal(1) + _growth(seed, fy))
    for fy in range(latest + 1, fiscal_year + 1):
        revenue = revenue * (Decimal(1) + _growth(seed, fy))
    revenue = q(revenue, "1")
    wobble = (unit_float(seed.cik, "m", fiscal_year) - Decimal("0.5")) * Decimal("0.02")
    gm = Decimal(seed.gm) / 10_000 + wobble
    om = Decimal(seed.om) / 10_000 + wobble / 2
    gross = q(revenue * gm, "1")
    operating = q(revenue * om, "1")
    interest = q(revenue * Decimal("0.014"), "1")
    net = q((operating - interest) * Decimal("0.77"), "1")
    assets = q(revenue * (Decimal("1.25") + unit_float(seed.cik, "a") * Decimal("0.5")), "1")
    debt: Decimal | None = q(revenue * (Decimal("0.35") + unit_float(seed.cik, "d") * Decimal("0.3")), "1")
    if seed.idx == 14 and fiscal_year == latest:
        debt = None  # a concept the issuer does not report separately (exercises "not computable")
    cash = q(revenue * (Decimal("0.05") + unit_float(seed.cik, "c") * Decimal("0.06")), "1")
    equity = q(assets * Decimal("0.42"), "1")
    cur_assets = q(revenue * Decimal("0.38"), "1")
    cur_liab = q(revenue * (Decimal("0.2") + unit_float(seed.cik, "cl") * Decimal("0.1")), "1")
    ocf = q(net + revenue * Decimal("0.055"), "1")
    capex = q(revenue * (Decimal("0.04") + unit_float(seed.cik, "x") * Decimal("0.04")), "1")
    return FinancialYear(fiscal_year, fy_end(seed, fiscal_year), revenue, gross, operating, net, assets, debt,
                         cash, equity, cur_assets, cur_liab, ocf, capex, interest)


def period_ref(seed: Seed, fiscal_year: int, quarter: int | None = None) -> PeriodRef:
    if quarter is None:
        end = fy_end(seed, fiscal_year)
        start = date(end.year - 1, end.month, end.day) + timedelta(days=1)
        return PeriodRef(start=start, end=end, fiscal_year=fiscal_year, fiscal_period="FY", label=f"FY{fiscal_year}")
    end = _quarter_end(seed, fiscal_year, quarter)
    start = end - timedelta(days=91)
    return PeriodRef(start=start, end=end, fiscal_year=fiscal_year, fiscal_period=f"Q{quarter}",  # type: ignore[arg-type]
                     label=f"Q{quarter} FY{fiscal_year}")


def default_label_for(seed: Seed) -> str:
    return f"FY{latest_fiscal_year(seed)}"
