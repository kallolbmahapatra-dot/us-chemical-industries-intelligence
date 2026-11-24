"""Demo implementations of the catalogue, finance, lineage and status app services (synthetic data only)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from cii.contracts import CONTRACT_VERSION
from cii.contracts.app_views import (
    CatalogueSearch,
    ComponentStatus,
    DemoNotice,
    FilingLineageView,
    FilingSearch,
    IssuerProfile,
    JobRef,
    MetricSummary,
    Page,
    ServiceMode,
    SystemStatus,
)
from cii.contracts.calc import CalculationRequest, CalculationResult, ComparisonRequest, ComparisonResult
from cii.contracts.enums import ErrorCode, PublishedTier, SecReportingStatus, WarningCode
from cii.contracts.errors import CalculationError, CIIError, ToolInputError
from cii.contracts.facts import PeriodSpec
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.warning_texts import warning

from .dataset import DEMO_AS_OF, SYNTHETIC_CIK_RANGE, DemoDataset, fy_end
from .metrics import FORMULA_TEXT, METRICS, DemoCalculator

_TIER_ORDER = {PublishedTier.A: 0, PublishedTier.B: 1, PublishedTier.C: 2, PublishedTier.REVIEW_REQUIRED: 3}

DEMO_NOTICE = DemoNotice(
    mode=ServiceMode.DEMO,
    headline="Demo mode — synthetic data",
    detail="All companies, tickers, CIKs, filings, figures and answers in this workspace are fictional and "
    "generated deterministically. Tickers end in -DEMO and CIKs use an unallocated range, so these identifiers "
    "cannot match a real issuer. No SEC, database, vector-store or model calls are made, and nothing is persisted.",
    synthetic_cik_range=SYNTHETIC_CIK_RANGE,
)


@dataclass
class DemoScenario:
    """Labelled demo switches that simulate the degraded states of J §10. Off by default."""

    model_endpoint_down: bool = False
    vector_store_down: bool = False


def _paginate[T](items: list[T], page: int, page_size: int) -> Page[T]:
    start = (page - 1) * page_size
    return Page[T](items=items[start : start + page_size], total=len(items), page=page, page_size=page_size)


def matches_text(entry: CatalogueEntry, former_names: list[str], text: str) -> bool:
    """Case-insensitive match on current name, former name, ticker or CIK (J §3.1)."""
    q = text.strip().lower()
    if not q:
        return True
    if q.isdigit():
        stripped = q.lstrip("0")
        return entry.issuer.cik == q.zfill(10) or (bool(stripped) and entry.issuer.cik.lstrip("0").startswith(stripped))
    names = [entry.issuer.name.lower(), *[n.lower() for n in former_names]]
    if any(q in n for n in names):
        return True
    return any(t.lower() == q or t.lower().startswith(q) for t in entry.tickers)


class DemoCatalogueService:
    def __init__(self, ds: DemoDataset) -> None:
        self._ds = ds

    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]:
        rows: list[CatalogueEntry] = []
        for iss in self._ds.issuers:
            e = self._ds.entries[iss.issuer_id]
            if e.classification not in q.classifications:
                continue
            if q.business_categories and e.business_category not in q.business_categories:
                continue
            if e.us_domiciled is False and not q.include_foreign_domiciled:
                continue
            if e.published_tier not in q.tiers:
                continue
            if e.sec_reporting_status != SecReportingStatus.ACTIVE and not q.include_inactive:
                continue
            if q.readiness and e.research_readiness not in q.readiness:
                continue
            if q.text and not matches_text(e, [n for n, _, _ in iss.former_names], q.text):
                continue
            rows.append(e)
        rows.sort(key=lambda e: (_TIER_ORDER.get(e.published_tier or PublishedTier.C, 9), e.issuer.name))
        return _paginate(rows, q.page, q.page_size)

    def profile(self, issuer_id: UUID) -> IssuerProfile:
        prof = self._ds.profiles.get(issuer_id)
        if prof is None:
            raise ToolInputError(ErrorCode.INPUT_INVALID_ISSUER, "This issuer is not in the catalogue.")
        return prof

    def request_refresh(self, issuer_id: UUID, *, requested_by: str) -> JobRef:
        # Demo mode has no job queue; refusing is more truthful than returning a fabricated JobRef.
        raise CIIError(
            ErrorCode.TOOL_FAILED,
            "Refresh requests are unavailable in demo mode — no job queue or SEC worker is connected.",
        )


class DemoFinanceService:
    def __init__(self, ds: DemoDataset, clock: Callable[[], datetime]) -> None:
        self._ds = ds
        self._calc = DemoCalculator(ds, clock)

    def _issuer(self, issuer_id: UUID):  # type: ignore[no-untyped-def]
        iss = self._ds.issuer(issuer_id)
        if iss is None:
            raise ToolInputError(ErrorCode.INPUT_INVALID_ISSUER, "This issuer is not in the catalogue.")
        return iss

    def list_metrics(self) -> list[MetricSummary]:
        return [
            MetricSummary(
                metric_id=mid,
                name=m["name"],
                definition=m["definition"],
                formula=FORMULA_TEXT[mid],
                unit=m["output"]["unit"],
                display=m["output"]["display"],
                basis=m["basis"],
                not_equivalent_to=list(m.get("not_equivalent_to", [])),
            )
            for mid, m in METRICS.items()
        ]

    def calculate(self, req: CalculationRequest) -> CalculationResult:
        if req.metric_id not in METRICS:
            raise CalculationError(ErrorCode.CALC_UNKNOWN_METRIC, f"Unknown metric: {req.metric_id[:60]}")
        return self._calc.calculate(req.metric_id, self._issuer(req.issuer_id), req.period, req.selection_policy)

    def compare(self, req: ComparisonRequest) -> ComparisonResult:
        issuers = [self._issuer(i) for i in req.issuer_ids]
        for mid in req.metric_ids:
            if mid not in METRICS:
                raise CalculationError(ErrorCode.CALC_UNKNOWN_METRIC, f"Unknown metric: {mid[:60]}")
        cells: list[CalculationResult] = []
        notes: list[str] = []
        flags = []
        fy_metrics = [mid for mid in req.metric_ids if METRICS[mid]["basis"] == "FY"]
        label_fy: int | None = None
        if fy_metrics and req.alignment == "same_fiscal_year_label" and req.period.kind in ("latest_fy", "fiscal_year"):
            label_fy = req.period.fiscal_year or min(i.latest_fy for i in issuers)
            notes.append(
                f"Fiscal-year metrics are aligned on the label FY{label_fy} (the latest fiscal year "
                "reported by every compared issuer)."
            )
        for mid in req.metric_ids:
            for iss in issuers:
                spec = req.period
                if METRICS[mid]["basis"] == "FY" and label_fy is not None:
                    spec = PeriodSpec(kind="fiscal_year", fiscal_year=label_fy)
                cells.append(self._calc.calculate(mid, iss, spec))
        if fy_metrics:
            fy_for = {i.issuer_id: (label_fy or i.latest_fy) for i in issuers}
            ends = {i.name: fy_end(i, fy_for[i.issuer_id]) for i in issuers}
            if len({(d.month, d.day) for d in ends.values()}) > 1:
                dates = "; ".join(f"{n} {d.isoformat()}" for n, d in ends.items())
                flags.append(warning(WarningCode.NON_ALIGNED_FISCAL_PERIODS, dates=dates))
                notes.append("Fiscal years end on different dates, so annual figures cover different months.")
        if any(METRICS[m]["basis"] == "INSTANT" for m in req.metric_ids):
            inst = {c.period_label for c in cells if c.period_basis.value == "INSTANT" and c.value is not None}
            if len(inst) > 1:
                notes.append(
                    "Balance-sheet metrics use each issuer's latest balance sheet: " + ", ".join(sorted(inst)) + "."
                )
        if any(c.value is None for c in cells):
            notes.append(
                "Cells marked not computable or not meaningful are explained by their warnings; they "
                "are never estimated."
            )
        return ComparisonResult(cells=cells, alignment_notes=notes, non_comparability=flags)


class DemoLineageService:
    def __init__(self, ds: DemoDataset) -> None:
        self._ds = ds

    def list_filings(self, q: FilingSearch) -> Page[FilingLineageView]:
        rows = [
            r
            for r in self._ds.lineage
            if (not q.issuer_ids or r.issuer.issuer_id in q.issuer_ids)
            and (not q.form_families or r.form_family in q.form_families)
            and (not q.fiscal_years or (r.fiscal_year in q.fiscal_years))
            and (q.accession is None or r.filing.accession_number == q.accession)
        ]
        rows.sort(key=lambda r: (r.filing.filing_date, r.filing.accession_number), reverse=True)
        return _paginate(rows, q.page, q.page_size)


class DemoSystemStatusService:
    def __init__(self, scenario: DemoScenario) -> None:
        self._scenario = scenario

    def demo_notice(self) -> DemoNotice:
        return DEMO_NOTICE

    def system_status(self) -> SystemStatus:
        s = self._scenario

        def comp(component, label, detail, down=False):  # type: ignore[no-untyped-def]
            return ComponentStatus(
                component=component,
                label=label,
                state="unavailable" if down else "not_configured",
                detail=("Simulated outage (demo scenario). " if down else "") + detail,
                checked_at=None,
            )

        components = [
            comp(
                "database",
                "PostgreSQL catalogue & registry",
                "Not connected. Demo data comes from the built-in synthetic dataset; nothing is written.",
            ),
            comp(
                "vector_store",
                "Qdrant evidence index",
                "Not connected. Evidence is matched by deterministic keyword scoring over synthetic passages.",
                s.vector_store_down,
            ),
            comp(
                "model_endpoint",
                "Model endpoint (IIT gateway)",
                "Not connected. Answers are assembled from templates over synthetic evidence; no LLM is called.",
                s.model_endpoint_down,
            ),
            comp(
                "sec_worker",
                "SEC egress worker",
                "Not running. No request is sent to sec.gov; refresh requests are disabled.",
            ),
            comp("object_store", "Object storage", "Not connected. No artifacts are stored or read."),
        ]
        reason = None
        if s.model_endpoint_down:
            reason = (
                "The model endpoint is unavailable (simulated). Research chat is disabled; the catalogue and "
                "financial pages keep working."
            )
        elif s.vector_store_down:
            reason = (
                "The evidence index is unavailable (simulated). Research chat is disabled; financial pages "
                "keep working."
            )
        return SystemStatus(
            mode=ServiceMode.DEMO,
            components=components,
            chat_available=reason is None,
            chat_unavailable_reason=reason,
            calculations_available=True,
            catalogue_as_of=DEMO_AS_OF,
            contract_version=CONTRACT_VERSION,
        )
