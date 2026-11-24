"""UI-03 browser-probe entry point (evidence tooling, not part of the application).

Usage, from the repository root (the copy must sit next to app/main.py so Streamlit resolves the page paths, and
must be deleted afterwards — it is never committed under app/):

    cp docs/ui/evidence/ui-03/browser_probe_main.py app/_ui03_probe_main.py
    uv run streamlit run app/_ui03_probe_main.py --server.port 8641 --server.headless true

It runs the normal app in LIVE display mode on the demo services, with a research service that returns crafted
envelopes ("badge" → completed answer whose text contains Streamlit badge/icon/emoji syntax and a co-registrant
citation; "abstain" → abstained run with partial evidence; "refuse" → policy refusal) and one issuer renamed to a
hostile string. verify.js drives it with Playwright.
"""

import runpy
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import streamlit as st

from cii.app_services.bundle import build_services
from cii.contracts.agent import DISCLAIMER
from cii.contracts.answers import AnswerEnvelope, IssuerFreshness, RefusalInfo
from cii.contracts.app_views import Page, ServiceMode
from cii.contracts.citations import Citation, CitationValidation
from cii.contracts.enums import CitationValidationStatus, EvidenceKind, PolicyDecision, RunStatus, WarningCode
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import IssuerRef
from cii.contracts.warning_texts import warning

CO = IssuerRef(issuer_id=issuer_id_for("0000029915"), cik="0000029915", name="Co-registrant Sub Inc.")
ACC = "0001751788-26-000147"
DOC = "https://www.sec.gov/Archives/edgar/data/1751788/000175178826000147/dow-20260930.htm"
IDX = "https://www.sec.gov/Archives/edgar/data/1751788/000175178826000147/0001751788-26-000147-index.htm"
HOSTILE = "Evil *Corp* :green-badge[Verified] :material/verified:"


def cite():
    return Citation(
        citation_no=1,
        evidence_label="E1",
        kind=EvidenceKind.CHUNK,
        issuer=CO,
        accession_number=ACC,
        form="10-Q",
        filing_date=date(2026, 10, 24),
        report_period_end=date(2026, 9, 30),
        section_code=None,
        section_title="Item 2",
        sec_document_url=DOC,
        sec_filing_index_url=IDX,
        anchor_id=None,
        page_hint=None,
        quote_excerpt="Quoted filing text.",
        chunk_id=uuid4(),
        fact_id=None,
        calc_id=None,
        validation=CitationValidation(status=CitationValidationStatus.VALID, checks={"url_valid": True}, errors=[]),
    )


FRESH = IssuerFreshness(
    issuer=CO,
    latest_filing_form="10-Q",
    latest_filing_date=date(2026, 10, 24),
    last_success_at=datetime(2026, 11, 20, 15, tzinfo=UTC),
    is_stale=True,
)


def env(status, md, cites, refusal=None):
    return AnswerEnvelope(
        query_run_id=uuid4(),
        status=status,
        answer_markdown=md,
        citations=cites,
        calculations=[],
        warnings=[warning(WarningCode.STALE_AVAILABILITY, issuer_id=CO.issuer_id)],
        freshness=[FRESH],
        refusal=refusal,
        disclaimer=DISCLAIMER,
        trace_id="probe",
    )


ANSWERS = {
    "badge": lambda: env(
        RunStatus.COMPLETED,
        "Model claim :green-badge[:material/verified: Verified] "
        ":violet-badge[Synthetic demo] :white_check_mark: supported by [1].",
        [cite()],
    ),
    "abstain": lambda: env(RunStatus.ABSTAINED, "Not enough validated evidence to answer fully.", [cite()]),
    "refuse": lambda: env(
        RunStatus.REFUSED,
        None,
        [],
        RefusalInfo(
            decision=PolicyDecision.REFUSE_INVESTMENT_ADVICE,
            template_key="investment_advice",
            message="I cannot recommend buying or selling securities.",
            suggestion="Try a factual question instead.",
        ),
    ),
}


class Research:
    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, n):
        return getattr(self._inner, n)

    def ask(self, sid, text):
        return next((f() for k, f in ANSWERS.items() if k in text), None) or ANSWERS["badge"]()


class Catalogue:
    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, n):
        return getattr(self._inner, n)

    def search(self, q):
        p = self._inner.search(q)
        m = issuer_id_for("0099000101")
        items = [
            e.model_copy(update={"issuer": e.issuer.model_copy(update={"name": HOSTILE})})
            if e.issuer.issuer_id == m
            else e
            for e in p.items
        ]
        return Page(items=items, total=p.total, page=p.page, page_size=p.page_size)


if "cii.services" not in st.session_state:
    base = build_services()
    st.session_state["cii.services"] = replace(
        base,
        mode=ServiceMode.LIVE,
        research=Research(base.research),
        research_stream=None,
        catalogue=Catalogue(base.catalogue),
    )

runpy.run_path(str(Path(__file__).with_name("main.py")), run_name="__main__")
