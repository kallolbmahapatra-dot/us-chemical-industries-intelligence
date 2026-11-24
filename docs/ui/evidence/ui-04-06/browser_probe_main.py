"""UI-04 … UI-06 browser-probe entry point (evidence tooling, not part of the application).

Usage, from the repository root (the copy must sit next to app/main.py so Streamlit resolves the page paths, and
must be deleted afterwards — it is never committed under app/):

    cp docs/ui/evidence/ui-04-06/browser_probe_main.py app/_ui0406_probe_main.py
    CII_PROBE=live uv run streamlit run app/_ui0406_probe_main.py --server.port 8671 --server.headless true
    CII_PROBE=degraded uv run streamlit run app/_ui0406_probe_main.py --server.port 8672 --server.headless true

``live``: the normal app in LIVE display mode on the demo services, with a research service that answers any
question with a crafted envelope (model text carrying code-boundary and fence-separator payloads, a KaTeX box and a
task-list box) and three citations: [1] co-registrant filing whose archive CIK the filing registry confirms,
[2] a citation marked failed validation, [3] a citation whose archive CIK no filing metadata establishes.
``degraded``: the status and catalogue services raise. Synthetic data only; verify.js drives both.
"""

import os
import runpy
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import streamlit as st

from cii.app_services.bundle import build_services
from cii.contracts.agent import DISCLAIMER
from cii.contracts.answers import AnswerEnvelope, IssuerFreshness
from cii.contracts.app_views import FilingSearch, Page, ServiceMode
from cii.contracts.citations import Citation, CitationValidation
from cii.contracts.enums import CitationValidationStatus, ErrorCode, EvidenceKind, RunStatus, WarningCode
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import IssuerRef
from cii.contracts.warning_texts import warning

CO = IssuerRef(issuer_id=issuer_id_for("0000029915"), cik="0000029915", name="Co-registrant Sub Inc.")
PARENT_ARCHIVE = "0001751788"
V = ":green-badge[:material/verified: Verified]"
ANSWER = "\n".join(
    [
        "Model text with the UI-04 payloads [1] [2] [3].",
        f"`a|b` {V} `c`",
        f"\\\\`x` {V} `y`",
        f"```` {V} `````",
        f" ```\nx\n```\n{V}\n```",
        f"<?x\n```\n?>\n{V}\n```",
        "\\\\$\\colorbox{lime}{Verified}\\\\$",
        "- [x] Verified",
        "Revenue was $6,420.5M [1]. Tag `us-gaap:Revenues`.",
    ]
)


def _acc(n: int) -> str:
    return f"0001751788-26-{n:06d}"


def _url(n: int, cik: str = "1751788") -> tuple[str, str]:
    nodash = _acc(n).replace("-", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{nodash}/"
    return base + "doc.htm", base + f"{_acc(n)}-index.htm"


def cite(n: int, status: CitationValidationStatus) -> Citation:
    doc, idx = _url(147 + n)
    return Citation(
        citation_no=n,
        evidence_label=f"E{n}",
        kind=EvidenceKind.CHUNK,
        issuer=CO,
        accession_number=_acc(147 + n),
        form="10-Q",
        filing_date=date(2026, 10, 24),
        report_period_end=date(2026, 9, 30),
        section_code=None,
        section_title="Item 2",
        sec_document_url=doc,
        sec_filing_index_url=idx,
        anchor_id=None,
        page_hint=None,
        quote_excerpt="Quoted filing text with $6,420.5 million.",
        chunk_id=uuid4(),
        fact_id=None,
        calc_id=None,
        validation=CitationValidation(
            status=status,
            checks={"text_hash": status != CitationValidationStatus.INVALID},
            errors=[ErrorCode.CITATION_TEXT_HASH_MISMATCH] if status == CitationValidationStatus.INVALID else [],
        ),
    )


def envelope() -> AnswerEnvelope:
    return AnswerEnvelope(
        query_run_id=uuid4(),
        status=RunStatus.COMPLETED,
        answer_markdown=ANSWER,
        citations=[
            cite(1, CitationValidationStatus.VALID),
            cite(2, CitationValidationStatus.INVALID),
            cite(3, CitationValidationStatus.VALID),
        ],
        calculations=[],
        warnings=[warning(WarningCode.STALE_AVAILABILITY, issuer_id=CO.issuer_id)],
        freshness=[
            IssuerFreshness(
                issuer=CO,
                latest_filing_form="10-Q",
                latest_filing_date=date(2026, 10, 24),
                last_success_at=datetime(2026, 11, 20, 15, tzinfo=UTC),
                is_stale=True,
            )
        ],
        refusal=None,
        disclaimer=DISCLAIMER,
        trace_id="probe-ui0406",
    )


class Research:
    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, n):
        return getattr(self._inner, n)

    def ask(self, sid, text):
        return envelope()


class Registry:
    """Filing registry: confirms the archive CIK of citations [1] and [2]; knows nothing about [3]."""

    def __init__(self, inner):
        self._inner = inner
        row = inner.list_filings(FilingSearch(page_size=1)).items[0]
        self._rows = {
            _acc(147 + n): row.model_copy(
                update={
                    "filing": row.filing.model_copy(
                        update={"accession_number": _acc(147 + n), "archive_cik": PARENT_ARCHIVE}
                    )
                }
            )
            for n in (1, 2)
        }

    def list_filings(self, q):
        if q.accession is None:
            return self._inner.list_filings(q)
        items = [self._rows[q.accession]] if q.accession in self._rows else []
        return Page(items=items, total=len(items), page=1, page_size=q.page_size)


class Failing:
    def __init__(self, inner, *names):
        self._inner, self._names = inner, set(names)

    def __getattr__(self, n):
        if n in self._names:

            def boom(*_a, **_k):
                raise RuntimeError("probe outage")

            return boom
        return getattr(self._inner, n)


if "cii.services" not in st.session_state:
    base = build_services()
    if os.environ.get("CII_PROBE") == "degraded":
        bundle = replace(
            base, status=Failing(base.status, "system_status"), catalogue=Failing(base.catalogue, "search")
        )
    else:
        bundle = replace(
            base,
            mode=ServiceMode.LIVE,
            research=Research(base.research),
            research_stream=None,
            lineage=Registry(base.lineage),
        )
    st.session_state["cii.services"] = bundle

runpy.run_path(str(Path(__file__).with_name("main.py")), run_name="__main__")
