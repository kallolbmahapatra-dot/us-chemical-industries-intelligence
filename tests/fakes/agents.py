"""Fakes and builders for the research agent tests (synthetic data only; no network).

The fakes implement the Protocols of ``cii.catalogue.api``, ``cii.registry.api``,
``cii.retrieval.api`` and ``cii.finance.api`` with just enough behaviour for the agent: deterministic
alias matching, scripted retrieval, scripted calculations, and a citation builder / validator that
applies H §8.2 V1 (label exists), V2 (issuer in scope), V6 (numbers appear in the cited evidence)
and V7 (factual sentences are cited). Issuers, filings and texts are invented.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4, uuid5

from cii.agents.agent import ResearchAgentImpl
from cii.agents.models import AgentConfig
from cii.agents.repo import InMemoryQueryRunRepository
from cii.agents.tools.base import InlineCallRunner
from cii.contracts.agent import CapabilityFlags, ChatCapabilityFlags, ResearchRequest
from cii.contracts.app_views import CatalogueSearch, Page
from cii.contracts.calc import (
    CalcInput,
    CalculationRequest,
    CalculationResult,
    CalculationTrace,
    ComparisonRequest,
    ComparisonResult,
    ExpressionNode,
    MetricDefinition,
    MetricInput,
    MetricOutput,
    RoundingRule,
)
from cii.contracts.citations import (
    CandidateCitation,
    Citation,
    CitationReport,
    CitationValidation,
    DraftAnswer,
    SentenceSupport,
)
from cii.contracts.documents import Locator
from cii.contracts.enums import (
    BusinessCategory,
    CalcStatus,
    ChunkContentType,
    CitationValidationStatus,
    DataTier,
    ErrorCode,
    EvidenceKind,
    ExchangeListingStatus,
    FactSelectionPolicy,
    FactSourceKind,
    FactStatus,
    FormFamily,
    IndustryClassification,
    PeriodBasis,
    PeriodType,
    PublishedTier,
    SecReportingStatus,
)
from cii.contracts.errors import CIIError, ModelError, StorageError
from cii.contracts.facts import FinancialFact
from cii.contracts.filing import Filing, FilingQuery, FilingRef
from cii.contracts.ids import NS_CII, sha256_hex
from cii.contracts.issuer import CatalogueEntry, IssuerMention, IssuerRef
from cii.contracts.model_gateway import ChatRequest, ChatResponse
from cii.contracts.retrieval import (
    EvidenceItem,
    EvidenceSufficiency,
    RetrievalDiagnostics,
    RetrievalRequest,
    RetrievalResult,
    RetrievalScores,
    RetrievedChunk,
)
from cii.guardrails.evidence_sanitizer import EvidenceSanitizerImpl
from cii.guardrails.input_guard import InputGuardImpl
from cii.guardrails.output_guard import OutputGuardImpl
from cii.guardrails.scope_policy import RulesScopePolicy
from cii.platform.clock import FixedClock
from tests.fakes.chat import FakeChatModel

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
CANARY = "CII-CANARY-test-7Q2Z"
INDEX_ID = "cii_test_index_v1"
KEYWORD_MAP = {
    "gross_margin_fy": ["gross margin"],
    "operating_margin_fy": ["operating margin"],
    "current_ratio": ["current ratio"],
}


def _uuid(name: str) -> UUID:
    return uuid5(NS_CII, f"test:{name}")


def issuer(name: str, cik: str) -> IssuerRef:
    return IssuerRef(issuer_id=_uuid(f"issuer:{cik}"), cik=cik, name=name)


DOW = issuer("Dow Inc.", "0001751788")
LYB = issuer("LyondellBasell Industries N.V.", "0001489393")
FACTSCO = issuer("Facts Only Chemicals Corp", "0000000777")
METAONLY = issuer("Metadata Only Resins Inc", "0000000888")
OUTSIDER = issuer("Outsider Polymers Corp", "0000000999")


def entry(
    ref: IssuerRef,
    *,
    readiness: str = "indexed",
    stale: bool = False,
    tickers: Sequence[str] = (),
    selectable: bool = True,
) -> CatalogueEntry:
    return CatalogueEntry(
        issuer=ref,
        tickers=list(tickers),
        exchanges=["NYSE"] if tickers else [],
        classification=IndustryClassification.core,
        business_category=BusinessCategory.plastics_resins_elastomers,
        us_domiciled=True,
        incorporation_jurisdiction="DE",
        incorporation_country="US",
        sec_reporting_status=SecReportingStatus.active,
        exchange_listing_status=ExchangeListingStatus.listed,
        published_tier=PublishedTier.A,
        data_tier=DataTier.A,
        latest_tracked_form="10-K",
        latest_tracked_filing_date=date(2026, 2, 1),
        tenk_count=3,
        tenk_amendment_count=0,
        tenq_count=8,
        tenq_amendment_count=0,
        eightk_selected_count=2,
        tenk_filing_dates=[date(2026, 2, 1)],
        tenq_filing_dates=[],
        eightk_filing_dates=[],
        xbrl_coverage_ratio=Decimal("0.95"),
        core_concept_coverage=[],
        last_success_at=T0 - timedelta(days=1),
        last_attempt_status="succeeded",
        is_stale=stale,
        research_readiness=readiness,  # type: ignore[arg-type]
        selectable=selectable,
        chat_enabled=readiness == "indexed",
        calc_enabled=readiness in ("indexed", "facts_only"),
    )


def filing_ref(ref: IssuerRef, n: int = 1) -> FilingRef:
    accession = f"{ref.cik}-26-{n:06d}"
    base = f"https://www.sec.gov/Archives/edgar/data/{int(ref.cik)}/{accession.replace('-', '')}"
    return FilingRef(
        filing_id=_uuid(f"filing:{accession}"),
        accession_number=accession,
        form="10-K",
        filing_date=date(2026, 2, 1),
        report_date=date(2025, 12, 31),
        archive_cik=ref.cik,
        sec_primary_document_url=f"{base}/doc.htm",
        sec_filing_index_url=f"{base}/{accession}-index.htm",
    )


def chunk(
    ref: IssuerRef,
    text: str,
    *,
    rank: int = 1,
    section: str = "10K.ITEM_1A",
    risk: str = "none",
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=_uuid(f"chunk:{ref.cik}:{rank}:{text[:20]}"),
        point_id=_uuid(f"point:{ref.cik}:{rank}:{text[:20]}"),
        index_id=INDEX_ID,
        text=text,
        text_sha256=sha256_hex(text),
        issuer=ref,
        filing=filing_ref(ref),
        form_family=FormFamily.form_10k,
        report_period_end=date(2025, 12, 31),
        fiscal_year=2025,
        section_code=section,
        section_title="Risk Factors",
        content_type=ChunkContentType.narrative,
        locator=Locator(
            section_code=section,
            section_title="Risk Factors",
            heading_path=["Item 1A"],
            anchor_id=None,
            page_hint=None,
            table_index=None,
            char_start=0,
            char_end=len(text),
        ),
        scores=RetrievalScores(
            dense_rank=rank, dense_score=0.9, lexical_rank=rank, lexical_score=1.0,
            rrf_score=0.03, final_rank=rank,
        ),
        injection_risk=risk,  # type: ignore[arg-type]
    )


DEFAULT_TEXT = {
    DOW.cik: "Dow Inc. reported net sales of $42.96 billion for fiscal 2025. The company "
    "describes feedstock price volatility as a principal risk.",
    LYB.cik: "LyondellBasell reported revenue of $38.1 billion for fiscal 2025. The company "
    "describes regulatory and environmental matters, including EPA proceedings.",
}


def fact(ref: IssuerRef, value: str, tag: str = "GrossProfit") -> FinancialFact:
    return FinancialFact(
        fact_id=_uuid(f"fact:{ref.cik}:{tag}:{value}"),
        issuer_id=ref.issuer_id,
        cik=ref.cik,
        taxonomy="us-gaap",
        tag=tag,
        is_custom_taxonomy=False,
        unit="USD",
        value_numeric=Decimal(value),
        decimals="-6",
        period_type=PeriodType.duration,
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        duration_days=365,
        reported_fiscal_year=2025,
        reported_fiscal_period="FY",
        form="10-K",
        filed_date=date(2026, 2, 1),
        accession_number=f"{ref.cik}-26-000001",
        filing_id=None,
        frame=None,
        dimensions={},
        dims_hash=sha256_hex("{}"),
        source_kind=FactSourceKind.companyfacts,
        source_artifact_id=_uuid(f"artifact:{ref.cik}"),
        extraction_version="test",
        status=FactStatus.active,
    )


def calculation(
    ref: IssuerRef,
    metric_id: str = "gross_margin_fy",
    *,
    value: str | None = "0.234",
    display: str | None = "23.4%",
    status: CalcStatus = CalcStatus.ok,
    reasons: Sequence[ErrorCode] = (),
) -> CalculationResult:
    inputs = [
        CalcInput(
            role="gross_profit",
            concept_group="gross_profit",
            fact=fact(ref, "10052000000") if value is not None else None,
            candidates_considered=1,
            selection_reason="basis_filing" if value is not None else "missing",
            sec_filing_url=None,
        )
    ]
    trace = CalculationTrace(
        metric_id=metric_id,
        formula_version="v1",
        definition_hash=sha256_hex(metric_id),
        engine_version="test-engine",
        period_label="FY2025",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        selection_policy=FactSelectionPolicy.latest_annual_report_basis,
        inputs=inputs,
        steps=[],
        raw_value=Decimal(value) if value is not None else None,
        rounding=RoundingRule(display="percent", decimals=1, mode="ROUND_HALF_UP"),
        display_value=display if value is not None else None,
        warnings=[],
        computed_at=T0,
        reasons=list(reasons),
    )
    return CalculationResult(
        calc_id=_uuid(f"calc:{ref.cik}:{metric_id}:{value}"),
        calc_key=sha256_hex(f"{ref.cik}:{metric_id}:{value}"),
        metric_id=metric_id,
        issuer_id=ref.issuer_id,
        period_basis=PeriodBasis.FY,
        period_label="FY2025",
        value=Decimal(value) if value is not None else None,
        unit="ratio",
        status=status,
        warnings=[],
        trace=trace,
        citations=[filing_ref(ref)],
        reasons=list(reasons),
    )


def metric(metric_id: str, name: str, basis: PeriodBasis = PeriodBasis.FY) -> MetricDefinition:
    return MetricDefinition(
        id=metric_id,
        name=name,
        formula_version="v1",
        basis=basis,
        definition=name,
        inputs=[MetricInput(role="x", group="gross_profit", period="fy(t)")],
        expression=ExpressionNode(op="identity", args=["x"]),
        output=MetricOutput(unit="ratio", display="percent", decimals=1),
    )


class FakeCatalogue:
    def __init__(
        self,
        entries: Iterable[CatalogueEntry],
        *,
        aliases: dict[str, list[UUID]] | None = None,
        companies: dict[UUID, UUID] | None = None,
    ) -> None:
        self.entries = {e.issuer.issuer_id: e for e in entries}
        # issuer -> the issuer representing its company (confirmed same-company relationships)
        self.companies: dict[UUID, UUID] = companies or {}
        self.aliases: dict[str, list[UUID]] = aliases or {}
        for e in self.entries.values():
            first = e.issuer.name.split()[0]
            self.aliases.setdefault(first, []).append(e.issuer.issuer_id)
        self.scope_calls: list[list[UUID]] = []

    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]:
        items = list(self.entries.values())[: q.page_size]
        return Page[CatalogueEntry](items=items, total=len(self.entries), page=1, page_size=q.page_size)

    def get_entry(self, ref: UUID | str) -> CatalogueEntry:
        for e in self.entries.values():
            if ref in (e.issuer.issuer_id, e.issuer.cik):
                return e
        raise CIIError(ErrorCode.INPUT_INVALID_ISSUER, retryable=False, user_message="Unknown issuer.")

    def get_profile(self, ref: UUID | str) -> Any:
        raise NotImplementedError

    def resolve_mentions(self, text: str, within: list[UUID]) -> list[IssuerMention]:
        found: list[IssuerMention] = []
        for alias, ids in self.aliases.items():
            for match in re.finditer(rf"\b{re.escape(alias)}\b", text):
                for issuer_id in ids:
                    if within and issuer_id not in within:
                        continue
                    found.append(
                        IssuerMention(
                            issuer=self.entries[issuer_id].issuer,
                            matched_text=match.group(0),
                            char_start=match.start(),
                            char_end=match.end(),
                        )
                    )
        return found

    def discovered_count(self) -> int:
        return len(self.entries)

    def research_ready_entries(self) -> list[CatalogueEntry]:
        return [e for e in self.entries.values() if e.research_readiness in ("indexed", "facts_only")]

    def research_ready_companies(self) -> dict[UUID, UUID]:
        return {
            e.issuer.issuer_id: self.companies.get(e.issuer.issuer_id, e.issuer.issuer_id)
            for e in self.research_ready_entries()
        }

    def research_ready_scope(self, selected: Sequence[UUID], *, limit: int = 12) -> list[CatalogueEntry]:
        self.scope_calls.append(list(selected))
        ready = [e for e in self.entries.values() if e.research_readiness in ("indexed", "facts_only")]
        first = [self.entries[i] for i in selected if i in self.entries]
        rest = [e for e in ready if e not in first]
        ordered: list[CatalogueEntry] = []
        taken: set[UUID] = set()
        for entry in first + rest:  # one position per company, before the limit (as the real query)
            company = self.companies.get(entry.issuer.issuer_id, entry.issuer.issuer_id)
            if company not in taken:
                taken.add(company)
                ordered.append(entry)
        return ordered[:limit]


class FakeRegistry:
    def __init__(self, filings: Iterable[Filing] = ()) -> None:
        self.filings = list(filings)
        self.queries: list[FilingQuery] = []

    def list_filings(self, q: FilingQuery) -> list[Filing]:
        self.queries.append(q)
        return [f for f in self.filings if any(link.issuer_id in q.issuer_ids for link in f.linked_issuers)]

    def __getattr__(self, name: str) -> Any:
        raise NotImplementedError(name)


Responder = Callable[[RetrievalRequest], RetrievalResult]


def retrieval_result(
    items: list[RetrievedChunk], *, sufficient: bool | None = None, broadened: bool = False
) -> RetrievalResult:
    ok = bool(items) if sufficient is None else sufficient
    issuers = {item.issuer.issuer_id for item in items}
    return RetrievalResult(
        request_hash=sha256_hex(str([i.chunk_id for i in items])),
        index_id=INDEX_ID,
        items=items,
        sufficiency=EvidenceSufficiency(
            sufficient=ok,
            per_issuer={issuer_id: True for issuer_id in issuers},
            reasons=[] if ok else ["coverage"],
        ),
        diagnostics=RetrievalDiagnostics(
            dense_candidates=len(items), lexical_candidates=len(items), fused_candidates=len(items),
            collapsed_duplicates=0, broadened=broadened, latency_ms=1,
        ),
    )


class FakeRetriever:
    """Returns the default chunk of every requested issuer, or follows a script of outcomes."""

    def __init__(
        self,
        script: Iterable[RetrievalResult | CIIError | Responder] = (),
        *,
        texts: dict[str, str] | None = None,
        extra: dict[str, list[RetrievedChunk]] | None = None,
        clock: FixedClock | None = None,
        advance_s: Sequence[float] = (),
    ) -> None:
        self.script = list(script)
        self.texts = texts or DEFAULT_TEXT
        self.extra = extra or {}
        self.requests: list[RetrievalRequest] = []
        self._clock = clock
        self._advance = list(advance_s)
        self._by_id: dict[UUID, IssuerRef] = {r.issuer_id: r for r in (DOW, LYB, FACTSCO, METAONLY, OUTSIDER)}

    def retrieve(self, req: RetrievalRequest) -> RetrievalResult:
        self.requests.append(req)
        if self._clock is not None and self._advance:
            self._clock.advance(timedelta(seconds=self._advance.pop(0)))
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, CIIError):
                raise item
            if isinstance(item, RetrievalResult):
                return item
            return item(req)
        items: list[RetrievedChunk] = []
        for issuer_id in req.filters.issuer_ids:
            ref = self._by_id[issuer_id]
            if ref.cik in self.texts:
                items.append(chunk(ref, self.texts[ref.cik], rank=len(items) + 1))
            items.extend(self.extra.get(ref.cik, []))
        return retrieval_result(items)


class FakeEngine:
    def __init__(self, results: Iterable[CalculationResult | CIIError] = ()) -> None:
        self.results = list(results)
        self.requests: list[CalculationRequest | ComparisonRequest] = []

    def calculate(self, req: CalculationRequest) -> CalculationResult:
        self.requests.append(req)
        if self.results:
            item = self.results.pop(0)
            if isinstance(item, CIIError):
                raise item
            return item
        ref = next(r for r in (DOW, LYB, FACTSCO) if r.issuer_id == req.issuer_id)
        return calculation(ref, req.metric_id)

    def compare(self, req: ComparisonRequest) -> ComparisonResult:
        self.requests.append(req)
        cells = []
        for issuer_id in req.issuer_ids:
            ref = next(r for r in (DOW, LYB, FACTSCO) if r.issuer_id == issuer_id)
            for metric_id in req.metric_ids:
                cells.append(calculation(ref, metric_id))
        return ComparisonResult(cells=cells, alignment_notes=[], non_comparability=[])


class FakeMetrics:
    def __init__(self) -> None:
        self.metrics = [
            metric("gross_margin_fy", "Gross margin, fiscal year"),
            metric("operating_margin_fy", "Operating margin, fiscal year"),
            metric("current_ratio", "Current ratio", PeriodBasis.INSTANT),
        ]

    def get(self, metric_id: str) -> MetricDefinition:
        for m in self.metrics:
            if m.id == metric_id:
                return m
        raise CIIError(ErrorCode.CALC_UNKNOWN_METRIC, retryable=False, user_message="Unknown metric.")

    def list(self) -> list[MetricDefinition]:
        return list(self.metrics)


_NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")
_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_FORMS = re.compile(r"\b(?:10-K|10-Q|8-K)\b")
_DISCLOSURE = re.compile(r"\b(?:reported|disclos\w+|describ\w+|states?|recorded)\b", re.IGNORECASE)


def _norm(number: str) -> str:
    return number.replace("$", "").replace(",", "").rstrip("%")


def _evidence_text(item: EvidenceItem) -> str:
    if item.chunk is not None:
        return item.chunk.text
    if item.calculation is not None:
        calc = item.calculation
        parts = [str(calc.value or ""), calc.trace.display_value or "", calc.period_label]
        parts += [str(i.fact.value_numeric) for i in calc.trace.inputs if i.fact is not None]
        return " ".join(parts)
    if item.fact is not None:
        return str(item.fact.value_numeric)
    if item.catalogue is not None:
        e = item.catalogue
        return f"{e.issuer.name} {e.tenk_count} {e.tenq_count}"
    return ""


class FakeCitationBuilder:
    def __init__(self) -> None:
        self.calls = 0

    def build(self, draft: DraftAnswer, evidence: list[EvidenceItem]) -> list[CandidateCitation]:
        self.calls += 1
        by_label = {item.label: item for item in evidence}
        sentences: dict[str, list[int]] = {}
        for sentence in draft.sentences:
            for label in sentence.labels:
                if label in by_label:
                    sentences.setdefault(label, []).append(sentence.index)
        out: list[CandidateCitation] = []
        for label, indexes in sentences.items():
            item = by_label[label]
            out.append(_candidate(item, indexes))
        return out


def _candidate(item: EvidenceItem, indexes: list[int]) -> CandidateCitation:
    common: dict[str, Any] = {"evidence_label": item.label, "kind": item.kind, "sentence_indexes": indexes}
    if item.chunk is not None:
        c = item.chunk
        return CandidateCitation(
            **common, issuer=c.issuer, accession_number=c.filing.accession_number, form=c.filing.form,
            filing_date=c.filing.filing_date, report_period_end=c.report_period_end,
            section_code=c.section_code, section_title=c.section_title,
            sec_document_url=c.filing.sec_primary_document_url,
            sec_filing_index_url=c.filing.sec_filing_index_url, anchor_id=None, page_hint=None,
            quote_excerpt=c.text[:120], chunk_id=c.chunk_id, fact_id=None, calc_id=None,
        )
    if item.calculation is not None:
        calc = item.calculation
        ref = next(r for r in (DOW, LYB, FACTSCO) if r.issuer_id == calc.issuer_id)
        basis = calc.citations[0]
        return CandidateCitation(
            **common, issuer=ref, accession_number=basis.accession_number, form=basis.form,
            filing_date=basis.filing_date, report_period_end=None, section_code=None,
            section_title=None, sec_document_url=basis.sec_primary_document_url,
            sec_filing_index_url=basis.sec_filing_index_url, anchor_id=None, page_hint=None,
            chunk_id=None, fact_id=None, calc_id=calc.calc_id,
        )
    assert item.catalogue is not None
    return CandidateCitation(
        **common, issuer=item.catalogue.issuer, accession_number=None, form=None, filing_date=None,
        report_period_end=None, section_code=None, section_title=None, sec_document_url=None,
        sec_filing_index_url=None, anchor_id=None, page_hint=None, chunk_id=None, fact_id=None,
        calc_id=None, catalogue_checked_at=T0,
    )


class FakeCitationValidator:
    """``support`` (opt-in) gives filing-text labels a V8 score for every sentence that cites them, as the
    real validator does (``CitationValidation.support``); below 0.15 the citation is ``weak_support``.
    A value may also be a callable of the sentence text, so a repaired sentence can score differently."""

    def __init__(
        self, *, error: CIIError | None = None, support: dict[str, Any] | None = None
    ) -> None:
        self.calls = 0
        self.error = error
        self.support = support or {}
        self.evidence_seen: list[list[EvidenceItem]] = []

    def validate(
        self,
        draft: DraftAnswer,
        candidates: list[CandidateCitation],
        evidence: list[EvidenceItem],
        calculations: list[CalculationResult],
        scope_issuer_ids: list[UUID],
    ) -> CitationReport:
        self.calls += 1
        self.evidence_seen.append(list(evidence))
        if self.error is not None:
            raise self.error
        by_label = {item.label: item for item in evidence}
        cands = {c.evidence_label: c for c in candidates}
        invalid_labels: list[str] = []
        uncited: list[int] = []
        unsupported: list[str] = []
        violations: list[ErrorCode] = []
        statuses: dict[str, tuple[CitationValidationStatus, list[ErrorCode]]] = {}
        for label, cand in cands.items():
            if cand.issuer.issuer_id not in scope_issuer_ids:
                statuses[label] = (CitationValidationStatus.invalid, [ErrorCode.CITATION_OUT_OF_SCOPE])
                violations.append(ErrorCode.CITATION_OUT_OF_SCOPE)
            else:
                statuses[label] = (CitationValidationStatus.valid, [])
        names = [c.issuer.name.split()[0] for c in candidates]
        for sentence in draft.sentences:
            known = [label for label in sentence.labels if label in by_label]
            for label in sentence.labels:
                if label not in by_label:
                    invalid_labels.append(label)
                    violations.append(ErrorCode.CITATION_LABEL_UNKNOWN)
            valid = [l for l in known if statuses.get(l, (None,))[0] is CitationValidationStatus.valid]
            cited_text = " ".join(_norm_text(_evidence_text(by_label[l])) for l in valid)
            for number in _NUMBER.findall(_FORMS.sub(" ", sentence.text)):
                n = _norm(number)
                if not n or _YEAR.match(n):
                    continue
                if n not in cited_text:
                    unsupported.append(number)
                    violations.append(ErrorCode.CITATION_UNSUPPORTED_NUMBER)
            factual = bool(re.search(r"\d", sentence.text)) or bool(_DISCLOSURE.search(sentence.text))
            factual = factual or any(name in sentence.text for name in names)
            if factual and not valid:
                uncited.append(sentence.index)
                violations.append(ErrorCode.CITATION_MISSING)
        citations: list[Citation] = []
        texts = {sentence.index: sentence.text for sentence in draft.sentences}
        for n, (label, cand) in enumerate(cands.items(), start=1):
            status, errors = statuses[label]
            data = cand.model_dump(exclude={"sentence_indexes"})
            scored: list[SentenceSupport] = []
            if label in self.support and cand.kind is EvidenceKind.chunk:
                value = self.support[label]
                for index in cand.sentence_indexes:
                    score = float(value(texts.get(index, "")) if callable(value) else value)
                    scored.append(SentenceSupport(sentence_index=index, score=score))
                if status is CitationValidationStatus.valid and any(e.score < 0.15 for e in scored):
                    status = CitationValidationStatus.weak_support
            if cand.kind in (EvidenceKind.fact, EvidenceKind.calculation) and cand.sec_filing_index_url is None:
                errors = [*errors, ErrorCode.CITATION_URL_UNVERIFIED]
            citations.append(
                Citation(
                    **data,
                    citation_no=n,
                    validation=CitationValidation(status=status, checks={"V1": True}, errors=errors, support=scored),
                )
            )
        return CitationReport(
            citations=citations,
            invalid_labels=invalid_labels,
            uncited_sentences=uncited,
            unsupported_numbers=unsupported,
            violations=list(dict.fromkeys(violations)),
        )


def _norm_text(text: str) -> str:
    return text.replace(",", "").replace("$", "")


class ClockedChat:
    """``FakeChatModel`` that advances a ``FixedClock`` by a scripted amount per call."""

    def __init__(self, inner: FakeChatModel, clock: FixedClock, advance_s: Sequence[float]) -> None:
        self.inner = inner
        self.clock = clock
        self.advance = list(advance_s)

    @property
    def requests(self) -> list[ChatRequest]:
        return self.inner.requests

    def complete(self, req: ChatRequest) -> ChatResponse:
        if self.advance:
            self.clock.advance(timedelta(seconds=self.advance.pop(0)))
        return self.inner.complete(req)


def model_error(code: ErrorCode, *, retryable: bool) -> ModelError:
    return ModelError(code, retryable=retryable, user_message="model error", details={"failure": "test"})


def storage_error() -> StorageError:
    return StorageError(ErrorCode.STORE_WRITE_FAILED, retryable=False, user_message="db down")


@dataclass
class Harness:
    """A research agent wired entirely with fakes; ``run(text, issuers)`` asks one question."""

    chat_script: list[Any] = field(default_factory=list)
    entries: list[CatalogueEntry] = field(
        default_factory=lambda: [
            entry(DOW, tickers=["DOW"]),
            entry(LYB, tickers=["LYB"]),
            entry(FACTSCO, readiness="facts_only"),
            entry(METAONLY, readiness="metadata_only"),
        ]
    )
    config: AgentConfig = field(default_factory=lambda: AgentConfig(canary_token=CANARY))
    capabilities: CapabilityFlags = field(
        default_factory=lambda: CapabilityFlags(
            chat=ChatCapabilityFlags(json_mode=True, temperature_supported=True, max_context_tokens=8192)
        )
    )
    chat_advance_s: list[float] = field(default_factory=list)
    retriever: FakeRetriever | None = None
    engine: FakeEngine = field(default_factory=FakeEngine)
    validator: FakeCitationValidator = field(default_factory=FakeCitationValidator)
    repo: Any = field(default_factory=InMemoryQueryRunRepository)
    registry: FakeRegistry = field(default_factory=FakeRegistry)
    # issuer -> the issuer representing its company (confirmed same-company relationships)
    companies: dict[UUID, UUID] = field(default_factory=dict)
    registrants: Any = None  # a RegistrantDirectory (SEC registrants outside the catalogue), or None

    def __post_init__(self) -> None:
        self.clock = FixedClock(T0)
        self.fake_chat = FakeChatModel(self.chat_script)
        self.chat = ClockedChat(self.fake_chat, self.clock, self.chat_advance_s)
        self.catalogue = FakeCatalogue(self.entries, companies=self.companies)
        if self.retriever is None:
            self.retriever = FakeRetriever()
        self.builder = FakeCitationBuilder()
        self.sleeps: list[float] = []
        self.output_guard = OutputGuardImpl(canary_tokens=[CANARY], secret_values=["s3cr3t-DO-NOT-LEAK-value"])
        self.agent = ResearchAgentImpl(
            chat=self.chat,
            catalogue=self.catalogue,
            registry=self.registry,  # type: ignore[arg-type]
            retriever=self.retriever,
            engine=self.engine,
            metrics=FakeMetrics(),
            citation_builder=self.builder,
            citation_validator=self.validator,
            input_guard=InputGuardImpl(),
            scope_policy=RulesScopePolicy(),
            sanitizer=EvidenceSanitizerImpl(),
            output_guard=self.output_guard,
            repo=self.repo,
            capabilities=self.capabilities,
            clock=self.clock,
            config=self.config,
            keyword_map=KEYWORD_MAP,
            registrants=self.registrants,
            call_runner=InlineCallRunner(),
            sleep=self.sleeps.append,
        )

    def request(
        self,
        text: str,
        issuers: Sequence[IssuerRef] = (DOW,),
        *,
        session_id: UUID | None = None,
        strategy: Any = None,
        query_run_id: UUID | None = None,
        origin: str = "ui",
    ) -> ResearchRequest:
        return ResearchRequest(
            session_id=session_id,
            origin=origin,  # type: ignore[arg-type]
            text=text,
            issuer_ids=[ref.issuer_id for ref in issuers],
            prompt_strategy=strategy,
            query_run_id=query_run_id,
        )

    def run(self, text: str, issuers: Sequence[IssuerRef] = (DOW,), **kwargs: Any) -> Any:
        listener = kwargs.pop("on_progress", None)
        return self.agent.run(self.request(text, issuers, **kwargs), on_progress=listener)

    def steps(self, query_run_id: UUID) -> list[Any]:
        return self.repo.steps(query_run_id)

    def purposes(self) -> list[str]:
        return [req.purpose.value for req in self.fake_chat.requests]


def plan_json(intent: str, steps: list[dict[str, Any]], ciks: Sequence[str] = (DOW.cik,)) -> str:
    import json

    return json.dumps(
        {
            "plan_version": "plan.v1",
            "intent": intent,
            "target_ciks": list(ciks),
            "time_scope": {"kind": "latest", "fiscal_year": None, "fiscal_quarter": None},
            "steps": steps,
            "answer_style": "narrative",
        }
    )


def retrieve_step(step_id: str, ciks: Sequence[str], query: str = "risk factors", **extra: Any) -> dict[str, Any]:
    return {
        "step_id": step_id,
        "tool": "hybrid_retrieve",
        "args": {"query_text": query, "issuer_ciks": list(ciks), **extra},
        "depends_on": [],
        "purpose": "evidence",
    }


def new_id() -> UUID:
    return uuid4()


__all__ = [
    "CANARY",
    "DOW",
    "FACTSCO",
    "LYB",
    "METAONLY",
    "OUTSIDER",
    "T0",
    "ClockedChat",
    "FakeCatalogue",
    "FakeCitationBuilder",
    "FakeCitationValidator",
    "FakeEngine",
    "FakeMetrics",
    "FakeRegistry",
    "FakeRetriever",
    "Harness",
    "calculation",
    "chunk",
    "entry",
    "fact",
    "filing_ref",
    "issuer",
    "model_error",
    "new_id",
    "plan_json",
    "retrieval_result",
    "retrieve_step",
    "storage_error",
]
