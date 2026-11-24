"""Demo research service: sessions, deterministic question answering and session history.

A deterministic stand-in for `cii.agents.ResearchAgent` behind `ResearchAppService` (F §2.10). It runs the
same six user-visible stages as the real graph (J §5) — scope check, planning, evidence retrieval,
calculation, writing, citation verification — over the SYNTHETIC dataset, and reports each stage as it
actually executes. There is no LLM: answers are assembled from templates and cited synthetic passages.
State lives in memory for the lifetime of this service object only (nothing is persisted).
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from cii.contracts.agent import (
    DISCLAIMER,
    INDUSTRY_SCOPE_MAX_ISSUERS,
    QUESTION_MAX_CHARS,
    SELECTION_MAX_ISSUERS,
    DataWarning,
    industry_final_k,
)
from cii.contracts.answers import AnswerEnvelope, IssuerFreshness, RefusalInfo
from cii.contracts.app_views import (
    ProgressEvent,
    ProgressStage,
    QueryFilters,
    QueryRunSummary,
    SessionState,
)
from cii.contracts.calc import CalculationResult
from cii.contracts.citations import Citation, CitationValidation
from cii.contracts.enums import (
    ChatSessionStatus,
    CitationValidationStatus,
    ErrorCode,
    EvidenceKind,
    FormFamily,
    Intent,
    PolicyDecision,
    PublishedTier,
    RunStatus,
    WarningCode,
)
from cii.contracts.errors import ToolInputError
from cii.contracts.facts import PeriodSpec
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.sec_links import is_valid_archive_url
from cii.contracts.warning_texts import warning

from .dataset import DEMO_AS_OF, DemoDataset, DemoFiling, DemoIssuer, Passage
from .metrics import METRICS, DemoCalculator
from .policy import REFUSAL_SUGGESTIONS, REFUSAL_TEMPLATES, PolicyOutcome, classify, normalize
from .services import DemoScenario

RATE_LIMIT_PER_HOUR = 20  # I §4.2 default: 20 questions / hour / session

THEME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "risk": ("risk",),
    "pfas": ("pfas", "polyfluoro"),
    "environmental": ("environment", "remediation", "contingenc"),
    "energy": ("energy", "power", "natural gas", "electricity"),
    "raw_materials": ("raw material", "feedstock", "input"),
    "feedstock": ("feedstock", "ethane", "propylene"),
    "supply_chain": ("supply", "supplier", "geopolit", "export", "sourcing"),
    "capacity": ("capacity", "plant", "clos", "idl", "expansion", "addition"),
    "restructuring": ("restructuring", "cost-reduction", "cost reduction", "closure", "savings"),
    "facilities": ("facilit", "plant", "footprint", "site", "propert"),
    "manufacturing_footprint": ("footprint", "manufacturing"),
    "demand": ("demand", "end market", "end-market", "volume", "construction", "automotive", "consumer"),
    "destocking": ("destock", "inventor", "normaliz"),
    "end_markets": ("end market", "customer", "market"),
    "capex": ("capital expenditure", "capex", "capital spending", "investment"),
    "capital_projects": ("project", "expansion"),
    "segments": ("segment",),
    "products": ("product", "manufactur", "portfolio"),
    "business": ("business", "model"),
    "business_model": ("business model",),
    "litigation": ("litigation", "lawsuit", "legal"),
    "weather": ("weather", "crop", "drought", "season"),
    "cyber": ("cyber",),
    "climate": ("climate", "carbon"),
    "customer_concentration": ("customer concentration", "largest customer", "concentration", "cyclical"),
    "process_safety": ("safety", "process-safety", "process safety", "incident"),
    "regulatory": ("regulat", "registration", "epa", "law"),
    "fx": ("foreign-exchange", "foreign exchange", "currency", "fx"),
    "strategy": ("strategy", "strategic", "change", "outlook"),
    "results": ("revenue", "sales", "margin", "results", "income"),
    "margin": ("margin", "pressure", "cost"),
}
THEME_TITLES = {
    "energy": "Energy and feedstock costs",
    "raw_materials": "Raw materials",
    "supply_chain": "Supply chain",
    "capacity": "Capacity changes",
    "restructuring": "Restructuring and cost programs",
    "demand": "End-market demand",
    "destocking": "Inventory and destocking",
    "capex": "Capital expenditure priorities",
    "environmental": "Environmental matters",
    "process_safety": "Process safety",
    "regulatory": "Regulation",
    "pfas": "PFAS",
    "weather": "Weather and crop conditions",
    "fx": "Foreign exchange",
    "climate": "Climate transition",
    "cyber": "Cybersecurity",
    "litigation": "Litigation",
    "customer_concentration": "Customer concentration",
    "products": "Products and markets",
    "facilities": "Facilities",
    "results": "Results of operations",
    "strategy": "Strategy and outlook",
}
_GENERIC_THEMES = frozenset(
    {"risk", "results", "business", "products", "margin", "end_markets", "strategy", "demand", "facilities"}
)
_STOP = set(
    [
        "the",
        "a",
        "an",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "what",
        "which",
        "does",
        "do",
        "is",
        "are",
        "was",
        "were",
        "by",
        "its",
        "it",
        "their",
        "this",
        "that",
        "from",
        "how",
        "as",
        "at",
        "be",
        "any",
        "selected",
        "issuer",
        "issuers",
        "company",
        "companies",
        "describe",
        "disclose",
        "disclosed",
        "summarize",
        "identify",
        "latest",
        "recent",
        "filings",
        "filing",
        "annual",
        "report",
        "about",
    ]
)


@dataclass
class _Run:
    summary: QueryRunSummary
    envelope: AnswerEnvelope


@dataclass
class _Session:
    state: SessionState
    runs: list[_Run] = field(default_factory=list)


@dataclass
class _Evidence:
    label: str
    passage: Passage
    score: float


class DemoResearchService:
    def __init__(self, ds: DemoDataset, scenario: DemoScenario, clock: Callable[[], datetime]) -> None:
        self._ds = ds
        self._scenario = scenario
        self._clock = clock
        self._calc = DemoCalculator(ds, clock)
        self._sessions: dict[UUID, _Session] = {}

    # ------------------------------------------------------------------ sessions (F §2.10)
    def open_session(self, user_ref: str) -> SessionState:
        now = self._clock()
        state = SessionState(
            session_id=uuid4(),
            status=ChatSessionStatus.ACTIVE,
            selected_issuer_ids=[],
            filters=QueryFilters(),
            created_at=now,
            last_active_at=now,
        )
        self._sessions[state.session_id] = _Session(state)
        return state

    def _session(self, session_id: UUID) -> _Session:
        s = self._sessions.get(session_id)
        if s is None:
            raise ToolInputError(
                ErrorCode.INPUT_INVALID_ISSUER, "This research session has expired. Start a new research session."
            )
        return s

    def get_session(self, session_id: UUID) -> SessionState:
        return self._session(session_id).state

    def update_selection(self, session_id: UUID, issuer_ids: list[UUID], filters: QueryFilters) -> SessionState:
        s = self._session(session_id)
        unique = list(dict.fromkeys(issuer_ids))
        if len(unique) > SELECTION_MAX_ISSUERS:
            raise ToolInputError(ErrorCode.INPUT_TOO_MANY_ISSUERS, f"Select at most {SELECTION_MAX_ISSUERS} companies.")
        for iid in unique:
            entry = self._ds.entries.get(iid)
            if entry is None:
                raise ToolInputError(
                    ErrorCode.INPUT_INVALID_ISSUER, "One of the selected issuers is not in the catalogue."
                )
            if not entry.selectable:
                raise ToolInputError(
                    ErrorCode.INPUT_INVALID_ISSUER,
                    f"{entry.issuer.name} cannot be selected: "
                    f"tier {entry.published_tier.value if entry.published_tier else 'unknown'}.",
                )
        s.state = s.state.model_copy(
            update={"selected_issuer_ids": unique, "filters": filters, "last_active_at": self._clock()}
        )
        return s.state

    # ------------------------------------------------------------------ history (proposed P-UI-02)
    def history(self, session_id: UUID) -> list[QueryRunSummary]:
        return [r.summary for r in reversed(self._session(session_id).runs)]

    def answer(self, session_id: UUID, query_run_id: UUID) -> AnswerEnvelope | None:
        return next(
            (r.envelope for r in self._session(session_id).runs if r.envelope.query_run_id == query_run_id), None
        )

    # ------------------------------------------------------------------ ask
    def ask(self, session_id: UUID, text: str) -> AnswerEnvelope:
        final: AnswerEnvelope | None = None
        for event in self.ask_stream(session_id, text):
            if isinstance(event, AnswerEnvelope):
                final = event
        if final is None:  # pragma: no cover - ask_stream always ends with an envelope
            raise RuntimeError("research stream ended without an answer envelope")
        return final

    def ask_stream(self, session_id: UUID, text: str) -> Iterator[ProgressEvent | AnswerEnvelope]:
        session = self._session(session_id)
        run_id = uuid4()
        t0 = time.perf_counter()

        def ev(stage: ProgressStage, state: str, detail: str | None = None) -> ProgressEvent:
            return ProgressEvent(
                stage=stage,
                state=state,  # type: ignore[arg-type]
                detail=detail,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
            )

        def skip_rest(after: ProgressStage, reason: str) -> Iterator[ProgressEvent]:
            stages = list(ProgressStage)
            for st in stages[stages.index(after) + 1 :]:
                yield ev(st, "skipped", reason)

        # 1. Checking scope (ingress + policy gate) ----------------------------------------------
        yield ev(ProgressStage.CHECKING_SCOPE, "started")
        question = normalize(text)
        selected = [self._ds.entries[i] for i in session.state.selected_issuer_ids]
        research_ready = [e for e in selected if e.chat_enabled]
        early: AnswerEnvelope | None = None
        outcome: PolicyOutcome | None = None
        if not question:
            early = self._failure(run_id, ErrorCode.INPUT_EMPTY, "Enter a question to start the research.")
        elif len(question) > QUESTION_MAX_CHARS:
            early = self._failure(
                run_id, ErrorCode.INPUT_TOO_LONG, f"Questions are limited to {QUESTION_MAX_CHARS:,} characters."
            )
        elif self._rate_limited(session):
            early = self._failure(
                run_id,
                ErrorCode.SESSION_RATE_LIMITED,
                "You have reached the limit of "
                f"{RATE_LIMIT_PER_HOUR} questions per hour for this session. Please wait "
                "and try again.",
                status=RunStatus.BUDGET_EXHAUSTED,
            )
        elif not self._chat_available():
            early = self._failure(run_id, ErrorCode.LLM_HTTP_5XX, self._unavailable_reason())
        else:
            outcome = classify(
                question, selected_names=[e.issuer.name for e in selected], n_selected=len(research_ready)
            )
            if outcome.decision not in (PolicyDecision.ALLOW,):
                early = self._refusal(run_id, outcome)
            elif outcome.intent in (
                Intent.COMPANY_FACT,
                Intent.FINANCIAL_METRIC,
                Intent.RISK_REGULATORY,
                Intent.COMPARISON,
            ) and not self._has_scope_for(outcome, selected):
                early = self._clarify(run_id, outcome, selected)
        if early is not None:
            yield ev(
                ProgressStage.CHECKING_SCOPE,
                "failed" if early.status == RunStatus.FAILED else "completed",
                _status_detail(early),
            )
            yield from skip_rest(ProgressStage.CHECKING_SCOPE, "Not needed — the run ended at the scope check.")
            self._record(session, question or text[:QUESTION_MAX_CHARS], early, [])
            yield early
            return
        if outcome is None or outcome.intent is None:  # pragma: no cover - guarded above
            raise RuntimeError("policy outcome missing after scope check")
        scope, scope_note = self._resolve_scope(outcome, selected)
        yield ev(
            ProgressStage.CHECKING_SCOPE,
            "completed",
            f"Intent: {outcome.intent.value.replace('_', ' ')} · {len(scope)} issuer(s) in scope",
        )

        # 2. Planning --------------------------------------------------------------------------
        yield ev(ProgressStage.PLANNING, "started")
        plan = self._plan(outcome, scope)
        yield ev(ProgressStage.PLANNING, "completed", "Deterministic plan: " + " → ".join(plan))

        # 3. Retrieving evidence ----------------------------------------------------------------
        warnings: list[DataWarning] = []
        evidence: list[_Evidence] = []
        if "hybrid_retrieve" in plan:
            yield ev(ProgressStage.RETRIEVING_EVIDENCE, "started")
            evidence, broadened = self._retrieve(question, outcome, scope, session.state.filters)
            if broadened:
                warnings.append(warning(WarningCode.EVIDENCE_BROADENED))
            n_filings = len({e.passage.filing.accession for e in evidence})
            yield ev(
                ProgressStage.RETRIEVING_EVIDENCE,
                "completed",
                f"{len(evidence)} passage(s) from {n_filings} filing(s) in the synthetic corpus",
            )
        elif "catalogue_lookup" in plan:
            yield ev(ProgressStage.RETRIEVING_EVIDENCE, "started")
            yield ev(ProgressStage.RETRIEVING_EVIDENCE, "completed", "Catalogue lookup over the demo catalogue")
        else:
            yield ev(ProgressStage.RETRIEVING_EVIDENCE, "skipped", "No document evidence needed")

        # 4. Calculating -----------------------------------------------------------------------
        calcs: list[CalculationResult] = []
        if "calculate_metric" in plan or "compare_metrics" in plan:
            yield ev(ProgressStage.CALCULATING, "started")
            calcs = self._calculate(outcome, scope)
            ok = sum(c.value is not None for c in calcs)
            yield ev(ProgressStage.CALCULATING, "completed", f"{ok} of {len(calcs)} calculation(s) computed")
        else:
            yield ev(ProgressStage.CALCULATING, "skipped", "No calculation in the plan")

        if not evidence and not calcs and outcome.intent not in (Intent.CATALOGUE_QUESTION, Intent.HELP):
            env = self._abstain(
                run_id,
                scope,
                "No evidence in the selected scope matched this question. Try "
                "rephrasing, widening the filing-date range, or selecting other companies.",
                warnings,
            )
            yield from skip_rest(ProgressStage.CALCULATING, "Not needed — no usable evidence")
            self._record(session, question, env, scope)
            yield env
            return

        # 5. Writing ----------------------------------------------------------------------------
        yield ev(ProgressStage.WRITING, "started")
        markdown, citations = self._write(outcome, question, scope, evidence, calcs, scope_note)
        yield ev(ProgressStage.WRITING, "completed", f"{len(citations)} citation(s) attached")

        # 6. Verifying citations ----------------------------------------------------------------
        yield ev(ProgressStage.VERIFYING_CITATIONS, "started")
        citations, n_valid = self._verify(markdown, citations, scope, evidence, calcs)
        yield ev(
            ProgressStage.VERIFYING_CITATIONS,
            "completed",
            f"{n_valid} of {len(citations)} citation(s) passed validation",
        )

        warnings.extend(self._scope_warnings(scope, selected, outcome, citations))
        for c in calcs:
            warnings.extend(c.warnings)
        if outcome.intent == Intent.COMPARISON and calcs:
            warnings.extend(self._comparison_flags(scope, outcome))
        env = AnswerEnvelope(
            query_run_id=run_id,
            status=RunStatus.COMPLETED,
            answer_markdown=markdown,
            citations=citations,
            calculations=calcs,
            warnings=_dedupe(warnings),
            freshness=self._freshness(scope),
            refusal=None,
            disclaimer=DISCLAIMER,
            trace_id=f"demo-{run_id.hex[:12]}",
        )
        self._record(session, question, env, scope)
        yield env

    # ------------------------------------------------------------------ helpers: gating
    def _chat_available(self) -> bool:
        return not (self._scenario.model_endpoint_down or self._scenario.vector_store_down)

    def _unavailable_reason(self) -> str:
        if self._scenario.model_endpoint_down:
            return "The model endpoint is unavailable (simulated demo scenario). Research chat is disabled."
        return "The evidence index is unavailable (simulated demo scenario). Research chat is disabled."

    def _rate_limited(self, session: _Session) -> bool:
        cutoff = self._clock() - timedelta(hours=1)
        return sum(1 for r in session.runs if r.summary.asked_at >= cutoff) >= RATE_LIMIT_PER_HOUR

    def _has_scope_for(self, outcome: PolicyOutcome, selected: list[CatalogueEntry]) -> bool:
        if outcome.intent == Intent.FINANCIAL_METRIC:
            return any(e.calc_enabled for e in selected)
        if outcome.intent == Intent.COMPARISON:
            return sum(e.chat_enabled or e.calc_enabled for e in selected) >= 2
        return any(e.chat_enabled for e in selected)

    def _resolve_scope(
        self, outcome: PolicyOutcome, selected: list[CatalogueEntry]
    ) -> tuple[list[DemoIssuer], str | None]:
        if outcome.intent == Intent.INDUSTRY_RESEARCH and not any(e.chat_enabled for e in selected):
            ready = [e for e in self._ds.entries.values() if e.chat_enabled]
            # D-37 does not define which 12 issuers are kept when more are research-ready; the demo orders by
            # published tier, then most recent tracked filing, then name (documented as a gap in the report).
            ready.sort(
                key=lambda e: (
                    0 if e.published_tier == PublishedTier.A else 1,
                    -(e.latest_tracked_filing_date.toordinal() if e.latest_tracked_filing_date else 0),
                    e.issuer.name,
                )
            )
            kept = ready[:INDUSTRY_SCOPE_MAX_ISSUERS]
            note = (
                f"No company was selected, so this industry question ran on {len(kept)} of {len(ready)} "
                f"research-ready issuers (cap {INDUSTRY_SCOPE_MAX_ISSUERS}; which issuers are kept is a provisional "
                "demo rule)."
            )
            return [self._ds.issuer(e.issuer.issuer_id) for e in kept], note  # type: ignore[misc]
        if outcome.intent == Intent.FINANCIAL_METRIC:
            pool = [e for e in selected if e.calc_enabled]
        elif outcome.intent in (Intent.CATALOGUE_QUESTION, Intent.HELP):
            pool = selected
        elif outcome.intent == Intent.COMPARISON and outcome.metric_ids:
            pool = [e for e in selected if e.calc_enabled]
        else:
            pool = [e for e in selected if e.chat_enabled]
        return [self._ds.issuer(e.issuer.issuer_id) for e in pool], None  # type: ignore[misc]

    def _plan(self, outcome: PolicyOutcome, scope: list[DemoIssuer]) -> list[str]:
        i = outcome.intent
        if i in (Intent.CATALOGUE_QUESTION, Intent.HELP):
            return ["catalogue_lookup"]
        if i == Intent.FINANCIAL_METRIC:
            return ["financial_fact_lookup", "calculate_metric", "hybrid_retrieve"]
        if i == Intent.COMPARISON:
            return ["compare_metrics", "hybrid_retrieve"] if outcome.metric_ids else ["hybrid_retrieve"]
        return ["hybrid_retrieve"]

    # ------------------------------------------------------------------ helpers: retrieval
    def _themes_for(self, q: str) -> set[str]:
        # Keywords are stems matched at word starts ("clos" matches "closure", not "disclosures").
        return {t for t, kws in THEME_KEYWORDS.items() if any(re.search(r"\b" + re.escape(k), q) for k in kws)}

    def _retrieve(
        self, question: str, outcome: PolicyOutcome, scope: list[DemoIssuer], filters: QueryFilters
    ) -> tuple[list[_Evidence], bool]:
        q = question.lower()
        themes = self._themes_for(q)
        if outcome.intent == Intent.FINANCIAL_METRIC or outcome.metric_ids:
            themes |= {"results"}
        if outcome.intent == Intent.RISK_REGULATORY:
            themes |= {"risk"}
        tokens = {w for w in re.findall(r"[a-z][a-z\-]{2,}", q) if w not in _STOP}

        def candidates(apply_dates: bool) -> list[_Evidence]:
            out = []
            for iss in scope:
                for p in self._ds.passages[iss.issuer_id]:
                    if not _passes(p.filing, filters, apply_dates):
                        continue
                    hits = len(themes & p.themes)
                    overlap = len(tokens & set(re.findall(r"[a-z][a-z\-]{2,}", p.text.lower())))
                    score = 3.0 * hits + overlap
                    if outcome.intent == Intent.RISK_REGULATORY and "risk" in p.themes:
                        score += 1.5
                    if score > 0:
                        out.append(_Evidence("", p, score))
            # A targeted question (e.g. PFAS, cyber) keeps only passages on that topic when any exist, rather
            # than padding the answer with unrelated disclosures.
            specific = themes - _GENERIC_THEMES
            if specific and any(specific & e.passage.themes for e in out):
                out = [e for e in out if specific & e.passage.themes]
            out.sort(key=lambda e: (-e.score, e.passage.passage_id))
            return out

        found = candidates(apply_dates=True)
        broadened = False
        has_date_filters = bool(filters.filing_date_from or filters.filing_date_to or filters.fiscal_years)
        covered = {e.passage.issuer.issuer_id for e in found}
        if has_date_filters and len(covered) < len(scope):
            found, broadened = candidates(apply_dates=False), True

        if outcome.intent == Intent.INDUSTRY_RESEARCH:
            k = industry_final_k(len(scope))
            chosen: list[_Evidence] = []
            for iss in scope:  # per_issuer_min = 1 (H §5)
                best = next((e for e in found if e.passage.issuer.issuer_id == iss.issuer_id), None)
                if best is not None:
                    chosen.append(best)
            for e in found:
                if len(chosen) >= k:
                    break
                if e not in chosen:
                    chosen.append(e)
            chosen = chosen[:k]
        else:
            per_issuer = 4 if len(scope) <= 1 else 3
            counts: dict[UUID, int] = {}
            chosen = []
            for e in found:
                iid = e.passage.issuer.issuer_id
                if counts.get(iid, 0) < per_issuer:
                    chosen.append(e)
                    counts[iid] = counts.get(iid, 0) + 1
                if len(chosen) >= 8:
                    break
            if outcome.intent == Intent.FINANCIAL_METRIC:
                chosen = [e for e in chosen if "results" in e.passage.themes][: len(scope)]
        for n, e in enumerate(chosen, start=1):
            e.label = f"E{n}"
        return chosen, broadened

    # ------------------------------------------------------------------ helpers: calculations
    def _calculate(self, outcome: PolicyOutcome, scope: list[DemoIssuer]) -> list[CalculationResult]:
        out: list[CalculationResult] = []
        for mid in outcome.metric_ids[:3]:
            basis = METRICS[mid]["basis"]
            spec = PeriodSpec(
                kind="latest_quarter" if basis == "Q" else ("latest_instant" if basis == "INSTANT" else "latest_fy")
            )
            label_fy = (
                min(i.latest_fy for i in scope) if outcome.intent == Intent.COMPARISON and basis == "FY" else None
            )
            for iss in scope:
                s = PeriodSpec(kind="fiscal_year", fiscal_year=label_fy) if label_fy else spec
                out.append(self._calc.calculate(mid, iss, s))
            if mid == "operating_margin_fy" and outcome.intent == Intent.FINANCIAL_METRIC:
                for iss in scope:  # companion: prior fiscal year (metric spec `companion.prior_period`)
                    out.append(
                        self._calc.calculate(mid, iss, PeriodSpec(kind="fiscal_year", fiscal_year=iss.latest_fy - 1))
                    )
        return out

    # ------------------------------------------------------------------ helpers: writing
    def _write(
        self,
        outcome: PolicyOutcome,
        question: str,
        scope: list[DemoIssuer],
        evidence: list[_Evidence],
        calcs: list[CalculationResult],
        scope_note: str | None,
    ) -> tuple[str, list[Citation]]:
        cites: list[Citation] = []
        by_key: dict[str, int] = {}

        def cite_passage(e: _Evidence) -> str:
            key = f"p:{e.passage.passage_id}"
            if key not in by_key:
                cites.append(self._passage_citation(len(cites) + 1, e))
                by_key[key] = len(cites)
            return f"[{by_key[key]}]"

        def cite_calc(c: CalculationResult) -> str:
            key = f"c:{c.calc_key}"
            if key not in by_key:
                cit = self._calc_citation(len(cites) + 1, c)
                if cit is None:
                    return ""
                cites.append(cit)
                by_key[key] = len(cites)
            return f"[{by_key[key]}]"

        lines: list[str] = []
        intent = outcome.intent
        if intent == Intent.HELP:
            lines += [
                "### What this workspace can do",
                "- **Company research** — ask about products, segments, facilities, strategy or risks of up to "
                f"{SELECTION_MAX_ISSUERS} selected companies; every statement cites a filing.",
                "- **Financial analysis** — deterministic calculations (margins, growth, leverage, cash flow) "
                "from reported XBRL values, with formula, inputs and trace.",
                f"- **Industry research** — themes across selected companies, or up to {INDUSTRY_SCOPE_MAX_ISSUERS}"
                " research-ready issuers when nothing is selected.",
                "- **Catalogue questions** — which issuers are available and how research-ready they are.",
                "",
                "It does not give investment advice, price targets or recommendations.",
            ]
            return "\n".join(lines), cites
        if intent == Intent.CATALOGUE_QUESTION:
            return self._write_catalogue(cites)

        if scope_note:
            lines += [f"_{scope_note}_", ""]
        if calcs:
            lines += self._write_calcs(outcome, scope, calcs, cite_calc)
        if intent == Intent.INDUSTRY_RESEARCH:
            lines += self._write_industry(question, scope, evidence, cite_passage)
        elif evidence:
            heading = "### Context from the filings" if calcs else "### Findings"
            lines += [heading]
            multi = len({e.passage.issuer.issuer_id for e in evidence}) > 1
            for iss in scope:
                items = [e for e in evidence if e.passage.issuer.issuer_id == iss.issuer_id]
                if not items:
                    continue
                if multi:
                    lines.append(f"**{_md(iss.name)}**")
                for e in items:
                    lines.append(f"- {_md(_lead(e.passage.text))} {cite_passage(e)}")
                if multi:
                    lines.append("")
            if not calcs:
                lines += ["", "### Interpretation"]
                q_themes = self._themes_for(question.lower())
                ordered = _ordered_themes(evidence)
                ordered = [t for t in ordered if t in q_themes] + [t for t in ordered if t not in q_themes]
                themes = [THEME_TITLES[t] for t in ordered if t in THEME_TITLES][:3]
                refs = "".join(sorted({cite_passage(e) for e in evidence}, key=lambda r: int(r[1:-1]))[:4])
                if themes:
                    lines.append(
                        f"The cited passages concentrate on {_join([t.lower() for t in themes])} {refs}. "
                        "This summary only restates the cited disclosures; it does not assess them."
                    )
                missing = [
                    i.name for i in scope if not any(e.passage.issuer.issuer_id == i.issuer_id for e in evidence)
                ]
                if missing:
                    lines.append(
                        f"No matching passage was found for {_join([_md(m) for m in missing])} in the selected scope."
                    )
        return "\n".join(lines).strip(), cites

    def _write_calcs(
        self,
        outcome: PolicyOutcome,
        scope: list[DemoIssuer],
        calcs: list[CalculationResult],
        cite_calc: Callable[[CalculationResult], str],
    ) -> list[str]:
        lines: list[str] = []
        names = {i.issuer_id: i.name for i in scope}
        if outcome.intent == Intent.COMPARISON and len(scope) >= 2:
            metrics = list(dict.fromkeys(c.metric_id for c in calcs))
            header = "| Metric | " + " | ".join(_md(names[i.issuer_id]) for i in scope) + " |"
            lines += ["### Comparison", header, "|---|" + "---|" * len(scope)]
            for mid in metrics:
                cells = []
                for iss in scope:
                    c = next((x for x in calcs if x.metric_id == mid and x.issuer_id == iss.issuer_id), None)
                    if c is None:
                        cells.append("—")
                    elif c.value is None:
                        cells.append(f"_{c.status.value.replace('_', ' ')}_")
                    else:
                        cells.append(f"{c.trace.display_value} ({c.period_label}) {cite_calc(c)}")
                lines.append(f"| {_md(METRICS[mid]['name'])} | " + " | ".join(cells) + " |")
            lines.append("")
            return lines
        for mid in dict.fromkeys(c.metric_id for c in calcs):
            lines.append(f"### {_md(METRICS[mid]['name'])}")
            group = [c for c in calcs if c.metric_id == mid]
            for iss in scope:
                rows = [c for c in group if c.issuer_id == iss.issuer_id]
                if not rows:
                    continue
                main = rows[0]
                if main.value is None:
                    reason = main.warnings[0].message if main.warnings else "Not computable."
                    lines.append(f"- **{_md(iss.name)}** — {main.status.value.replace('_', ' ')}: {_md(reason)}")
                    continue
                text = f"- **{_md(iss.name)}** — {main.trace.display_value} for {main.period_label} {cite_calc(main)}"
                if len(rows) > 1 and rows[1].value is not None and main.value is not None:
                    delta = (main.value - rows[1].value) * 100
                    text += (
                        f"; {rows[1].trace.display_value} in {rows[1].period_label} {cite_calc(rows[1])} "
                        f"({'+' if delta >= 0 else '−'}{abs(delta):.1f} percentage points)"
                    )
                lines.append(text)
            lines.append("")
        lines.append(
            "Values are computed deterministically from reported XBRL facts; the formula, inputs and "
            "trace are shown below the answer."
        )
        lines.append("")
        return lines

    def _write_industry(
        self,
        question: str,
        scope: list[DemoIssuer],
        evidence: list[_Evidence],
        cite_passage: Callable[[_Evidence], str],
    ) -> list[str]:
        lines = ["### Themes across the cited filings"]
        q_themes = self._themes_for(question.lower())
        groups: dict[str, list[_Evidence]] = {}
        for e in evidence:
            preferred = [t for t in _ordered_themes([e]) if t in q_themes and t in THEME_TITLES]
            fallback = [t for t in _ordered_themes([e]) if t in THEME_TITLES]
            theme = (preferred or fallback or ["results"])[0]
            groups.setdefault(theme, []).append(e)
        for theme, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"**{THEME_TITLES.get(theme, theme.title())}**")
            for e in items:
                lines.append(f"- {_md(e.passage.issuer.name)}: {_md(_lead(e.passage.text, 1))} {cite_passage(e)}")
            lines.append("")
        covered = {e.passage.issuer.issuer_id for e in evidence}
        lines += [
            "### Coverage",
            f"Evidence was drawn from {len(covered)} of {len(scope)} issuers in scope, keeping at least one "
            "passage per issuer where a match existed. Themes are grouped by the topic of each cited "
            "passage; frequency across this small sample is not an industry-wide measure.",
        ]
        return lines

    def _write_catalogue(self, cites: list[Citation]) -> tuple[str, list[Citation]]:
        entries = sorted(self._ds.entries.values(), key=lambda e: e.issuer.name)
        visible = [e for e in entries if e.classification.value in ("core", "adjacent")]
        ready = [e for e in visible if e.chat_enabled]
        lines = [
            "### Catalogue summary",
            f"The demo catalogue lists {len(visible)} core or adjacent issuers; {len(ready)} are research-ready "
            "(indexed filings and financial facts).",
            "",
            "| Issuer | Tier | Research readiness | Ref |",
            "|---|---|---|---|",
        ]
        for e in visible:
            n = len(cites) + 1
            cites.append(
                Citation(
                    citation_no=n,
                    evidence_label=f"E{n}",
                    kind=EvidenceKind.CATALOGUE,
                    issuer=e.issuer,
                    accession_number=None,
                    form=None,
                    filing_date=None,
                    report_period_end=None,
                    section_code=None,
                    section_title="Catalogue availability run",
                    sec_document_url=None,
                    sec_filing_index_url=None,
                    anchor_id=None,
                    page_hint=None,
                    chunk_id=None,
                    fact_id=None,
                    calc_id=None,
                    catalogue_checked_at=e.last_success_at or DEMO_AS_OF,
                    validation=CitationValidation(status=CitationValidationStatus.VALID, checks={}, errors=[]),
                )
            )
            tier = e.published_tier.value if e.published_tier else "—"
            lines.append(f"| {_md(e.issuer.name)} | {tier} | {e.research_readiness.replace('_', ' ')} | [{n}] |")
        lines += [
            "",
            "Open the **Company catalogue** to filter, inspect availability details and select up to "
            f"{SELECTION_MAX_ISSUERS} companies.",
        ]
        return "\n".join(lines), cites

    # ------------------------------------------------------------------ helpers: citations
    def _passage_citation(self, n: int, e: _Evidence) -> Citation:
        p, f = e.passage, e.passage.filing
        return Citation(
            citation_no=n,
            evidence_label=e.label or f"E{n}",
            kind=EvidenceKind.CHUNK,
            issuer=p.issuer.ref,
            accession_number=f.accession,
            form=f.form,
            filing_date=f.filing_date,
            report_period_end=f.report_date,
            section_code=p.section_code,
            section_title=p.section_title,
            sec_document_url=f.document_url(),
            sec_filing_index_url=f.index_url(),
            anchor_id=p.anchor_id,
            page_hint=p.page_hint,
            quote_excerpt=_quote(p.text),
            chunk_id=p.chunk_id,
            fact_id=None,
            calc_id=None,
            validation=CitationValidation(status=CitationValidationStatus.VALID, checks={}, errors=[]),
        )

    def _calc_citation(self, n: int, c: CalculationResult) -> Citation | None:
        iss = self._ds.issuer(c.issuer_id)
        if iss is None or not c.citations:
            return None
        basis = c.citations[0]
        return Citation(
            citation_no=n,
            evidence_label=f"E{n}",
            kind=EvidenceKind.CALCULATION,
            issuer=iss.ref,
            accession_number=basis.accession_number,
            form=basis.form,
            filing_date=basis.filing_date,
            report_period_end=basis.report_date,
            section_code="xbrl",
            section_title=f"{METRICS[c.metric_id]['name']} — {c.period_label}",
            sec_document_url=basis.sec_primary_document_url,
            sec_filing_index_url=basis.sec_filing_index_url,
            anchor_id=None,
            page_hint=None,
            chunk_id=None,
            fact_id=None,
            calc_id=c.calc_id,
            validation=CitationValidation(status=CitationValidationStatus.VALID, checks={}, errors=[]),
        )

    def _verify(
        self,
        markdown: str,
        cites: list[Citation],
        scope: list[DemoIssuer],
        evidence: list[_Evidence],
        calcs: list[CalculationResult],
    ) -> tuple[list[Citation], int]:
        """Deterministic critic: H §8.2 rules V1–V4a and V5 as far as the synthetic data allows."""
        used = {int(m) for m in re.findall(r"\[(\d+)\]", markdown)}
        scope_ids = {i.issuer_id for i in scope}
        passages = {e.passage.chunk_id: e.passage for e in evidence}
        filings: dict[str, DemoFiling] = {
            f.accession: f for i in self._ds.issuers for f in self._ds.filings[i.issuer_id]
        }
        out: list[Citation] = []
        n_valid = 0
        for c in cites:
            checks: dict[str, bool] = {"label_exists": c.citation_no in used or c.kind == EvidenceKind.CATALOGUE}
            errors: list[ErrorCode] = []
            if c.kind != EvidenceKind.CATALOGUE:
                checks["in_scope"] = c.issuer.issuer_id in scope_ids
                reg = filings.get(c.accession_number or "")
                checks["registry_match"] = reg is not None and reg.form == c.form and reg.filing_date == c.filing_date
                if c.sec_document_url is None:
                    errors.append(ErrorCode.CITATION_URL_UNVERIFIED)
                    checks["url_valid"] = True  # V4a: a text reference without URL stays valid
                else:
                    checks["url_valid"] = is_valid_archive_url(
                        c.sec_document_url, accession=c.accession_number, cik=c.issuer.cik
                    ) and is_valid_archive_url(c.sec_filing_index_url, accession=c.accession_number, cik=c.issuer.cik)
            if c.kind == EvidenceKind.CHUNK:
                p = passages.get(c.chunk_id) if c.chunk_id else None
                checks["text_hash"] = p is not None and hashlib.sha256(p.text.encode()).hexdigest() == p.text_sha256
                checks["quote_verbatim"] = (
                    p is not None and bool(c.quote_excerpt) and c.quote_excerpt.rstrip("…") in p.text
                )  # type: ignore[union-attr]
            if c.kind == EvidenceKind.CALCULATION:
                calc = next((x for x in calcs if x.calc_id == c.calc_id), None)
                checks["calculation_present"] = calc is not None and calc.value is not None
            failed = [k for k, v in checks.items() if not v]
            for k in failed:
                errors.append(
                    {
                        "in_scope": ErrorCode.CITATION_OUT_OF_SCOPE,
                        "registry_match": ErrorCode.CITATION_REGISTRY_MISMATCH,
                        "url_valid": ErrorCode.CITATION_URL_INVALID,
                        "text_hash": ErrorCode.CITATION_TEXT_HASH_MISMATCH,
                        "label_exists": ErrorCode.CITATION_LABEL_UNKNOWN,
                    }.get(k, ErrorCode.CITATION_MISSING)
                )
            status = CitationValidationStatus.INVALID if failed else CitationValidationStatus.VALID
            n_valid += status == CitationValidationStatus.VALID
            out.append(
                c.model_copy(update={"validation": CitationValidation(status=status, checks=checks, errors=errors)})
            )
        return out, n_valid

    # ------------------------------------------------------------------ helpers: envelopes & warnings
    def _scope_warnings(
        self, scope: list[DemoIssuer], selected: list[CatalogueEntry], outcome: PolicyOutcome, citations: list[Citation]
    ) -> list[DataWarning]:
        out: list[DataWarning] = []
        for iss in scope:
            e = self._ds.entries[iss.issuer_id]
            if e.is_stale:
                out.append(warning(WarningCode.STALE_AVAILABILITY, issuer_id=iss.issuer_id))
            if e.published_tier == PublishedTier.B:
                out.append(warning(WarningCode.PARTIAL_TIER, issuer_id=iss.issuer_id))
            if e.us_domiciled is False:
                out.append(
                    warning(
                        WarningCode.FOREIGN_DOMICILE, issuer_id=iss.issuer_id, jurisdiction=e.incorporation_jurisdiction
                    )
                )
        if outcome.intent not in (Intent.FINANCIAL_METRIC,):
            for e in selected:
                if not e.chat_enabled:
                    out.append(warning(WarningCode.NOT_INDEXED, issuer_id=e.issuer.issuer_id))
        for c in citations:
            if c.form and c.form.endswith("/A"):
                out.append(warning(WarningCode.AMENDMENT_EVIDENCE, issuer_id=c.issuer.issuer_id, form=c.form))
        return out

    def _comparison_flags(self, scope: list[DemoIssuer], outcome: PolicyOutcome) -> list[DataWarning]:
        from .dataset import fy_end

        if not any(METRICS[m]["basis"] == "FY" for m in outcome.metric_ids):
            return []
        fy = min(i.latest_fy for i in scope)
        ends = {i.name: fy_end(i, fy) for i in scope}
        if len({(d.month, d.day) for d in ends.values()}) > 1:
            return [
                warning(
                    WarningCode.NON_ALIGNED_FISCAL_PERIODS,
                    dates="; ".join(f"{n} {d.isoformat()}" for n, d in ends.items()),
                )
            ]
        return []

    def _freshness(self, scope: list[DemoIssuer]) -> list[IssuerFreshness]:
        out = []
        for iss in scope:
            e = self._ds.entries[iss.issuer_id]
            out.append(
                IssuerFreshness(
                    issuer=e.issuer,
                    latest_filing_form=e.latest_tracked_form,
                    latest_filing_date=e.latest_tracked_filing_date,
                    last_success_at=e.last_success_at,
                    is_stale=e.is_stale,
                )
            )
        return out

    def _base(
        self,
        run_id: UUID,
        status: RunStatus,
        markdown: str | None,
        refusal: RefusalInfo | None,
        warnings: list[DataWarning] | None = None,
        scope: list[DemoIssuer] | None = None,
    ) -> AnswerEnvelope:
        return AnswerEnvelope(
            query_run_id=run_id,
            status=status,
            answer_markdown=markdown,
            citations=[],
            calculations=[],
            warnings=warnings or [],
            freshness=self._freshness(scope or []),
            refusal=refusal,
            disclaimer=DISCLAIMER,
            trace_id=f"demo-{run_id.hex[:12]}",
        )

    def _failure(
        self, run_id: UUID, code: ErrorCode, message: str, status: RunStatus = RunStatus.FAILED
    ) -> AnswerEnvelope:
        return self._base(run_id, status, f"**{message}**\n\n`{code.value}`", None)

    def _refusal(self, run_id: UUID, outcome: PolicyOutcome) -> AnswerEnvelope:
        key = outcome.template_key or "out_of_domain"
        info = RefusalInfo(
            decision=outcome.decision,
            template_key=key,
            message=REFUSAL_TEMPLATES[key],
            suggestion=REFUSAL_SUGGESTIONS.get(key),
        )
        return self._base(run_id, RunStatus.REFUSED, None, info)

    def _clarify(self, run_id: UUID, outcome: PolicyOutcome, selected: list[CatalogueEntry]) -> AnswerEnvelope:
        if outcome.intent == Intent.COMPARISON:
            msg = "Select at least two research-ready companies to run a comparison."
        elif selected:
            msg = (
                "None of the selected companies is research-ready for this question. Choose a company with "
                "indexed filings (research readiness: Indexed), or ask an industry-wide question."
            )
        else:
            msg = (
                f"Select at least one research-ready company (up to {SELECTION_MAX_ISSUERS}) to ask about a "
                "specific issuer, or ask an industry-wide or catalogue question."
            )
        info = RefusalInfo(
            decision=PolicyDecision.CLARIFY,
            template_key="clarify_selection",
            message=msg,
            suggestion="Use the company picker in the context panel or the Company catalogue.",
        )
        return self._base(run_id, RunStatus.NEEDS_CLARIFICATION, None, info)

    def _abstain(
        self, run_id: UUID, scope: list[DemoIssuer], message: str, warnings: list[DataWarning]
    ) -> AnswerEnvelope:
        return self._base(
            run_id,
            RunStatus.ABSTAINED,
            f"**I could not find enough evidence to answer.** {message}",
            None,
            warnings,
            scope,
        )

    def _record(self, session: _Session, question: str, env: AnswerEnvelope, scope: list[DemoIssuer]) -> None:
        summary = QueryRunSummary(
            query_run_id=env.query_run_id,
            question=question[:QUESTION_MAX_CHARS],
            asked_at=self._clock(),
            status=env.status,
            trace_id=env.trace_id,
            scope=[i.ref for i in scope],
            citation_count=len(env.citations),
            calculation_count=len(env.calculations),
            warning_count=len(env.warnings),
        )
        session.runs.append(_Run(summary, env))
        session.state = session.state.model_copy(update={"last_active_at": self._clock()})


# ---------------------------------------------------------------------- module helpers
def _passes(f: DemoFiling, flt: QueryFilters, apply_dates: bool) -> bool:
    if not flt.include_amendments and f.is_amendment:
        return False
    if flt.form_families and f.form_family not in flt.form_families and f.form_family != FormFamily.OTHER:
        return False
    if not apply_dates:
        return True
    if flt.filing_date_from and f.filing_date < flt.filing_date_from:
        return False
    if flt.filing_date_to and f.filing_date > flt.filing_date_to:
        return False
    year = f.fiscal_year or f.filing_date.year
    return not (flt.fiscal_years and year not in flt.fiscal_years)


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]#+!|<>~$])")


def _md(text: str) -> str:
    """Escape Markdown control characters in data-derived text."""
    return _MD_SPECIAL.sub(r"\\\1", text)


def _lead(text: str, max_sentences: int = 2) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(parts[:max_sentences])


def _quote(text: str) -> str:
    t = text.strip()
    return t if len(t) <= 300 else t[:299].rsplit(" ", 1)[0] + "…"


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _ordered_themes(evidence: list[_Evidence]) -> list[str]:
    priority = [
        "pfas",
        "energy",
        "raw_materials",
        "supply_chain",
        "capacity",
        "restructuring",
        "destocking",
        "demand",
        "capex",
        "environmental",
        "process_safety",
        "regulatory",
        "weather",
        "fx",
        "climate",
        "cyber",
        "litigation",
        "customer_concentration",
        "results",
        "strategy",
        "products",
        "facilities",
    ]
    present = {t for e in evidence for t in e.passage.themes}
    return [t for t in priority if t in present]


def _status_detail(env: AnswerEnvelope) -> str:
    if env.status == RunStatus.REFUSED:
        return "Outside CII's research policy — refused"
    if env.status == RunStatus.NEEDS_CLARIFICATION:
        return "A research-ready selection is needed"
    if env.status == RunStatus.BUDGET_EXHAUSTED:
        return "Session question limit reached"
    return "Input rejected"


def _dedupe(ws: list[DataWarning]) -> list[DataWarning]:
    seen: set[tuple[str, str | None, str]] = set()
    out = []
    for w in ws:
        k = (w.code.value, str(w.issuer_id) if w.issuer_id else None, w.message)
        if k not in seen:
            seen.add(k)
            out.append(w)
    return out
