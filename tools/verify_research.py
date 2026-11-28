"""Ask research questions through the public API and verify every citation against SEC (Workflow A).

    python tools/verify_research.py --api http://127.0.0.1:8000 --out docs/verification/research_citations.json

The questions go through the same client the Streamlit UI uses (``app.api.client.CiiApiClient`` over
HTTP): session, advisory acceptance, submit, poll. For every answer the tool records the issuers the
run covered and, for every filing-text citation, checks independently of the application:

* the cited SEC document is fetched from sec.gov and the quoted excerpt occurs in it verbatim
  (whitespace-insensitive);
* the document URL lies under the cited accession and in the cited issuer's own EDGAR directory, or,
  for a combined report filed under another registrant's directory, the same accession is listed
  in the cited issuer's own EDGAR directory (a co-registrant);
* the issuer is one of the issuers the run was scoped to;
* every "fact" statement of the answer cites at least one citation; per statement it reports whether
  the statement's own words are in the excerpt of a citation it names, and which share of the
  statement is one verbatim run of the cited SEC document (an extractive statement can begin with
  a heading or page furniture that the indexed passage carries in front of the sentence).

It also asks questions that must not be answered (no data, investment advice) and records that the
application abstains or refuses instead of inventing an answer.

The tool only reads. It says nothing about the quality of a language model's prose: with the local
harness (tools/local_census.py serve) the chat model is the synthetic stand-in, so this verifies
scope, retrieval, citation mapping and abstention -- the parts that do not depend on the model.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SUPPORTED_SHARE = 0.6  # at least this share of a statement is one verbatim run of the cited document
SEC_URL = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/(\d+)/(\d{18})/[^/]+$")

# (id, scope, selected CIKs, question, expectation)
DEFAULT_QUESTIONS: list[dict[str, Any]] = [
    {"id": "industry_environmental", "scope": "industry", "ciks": [], "expect": "answer",
     "question": "What environmental remediation obligations and regulatory risks do chemical companies describe?"},
    {"id": "industry_feedstock", "scope": "industry", "ciks": [], "expect": "answer",
     "question": "How do raw material and natural gas feedstock costs affect chemical producers?"},
    {"id": "industry_tariffs", "scope": "industry", "ciks": [], "expect": "answer",
     "question": "What do companies say about tariffs and trade restrictions?"},
    {"id": "core_dow", "scope": "selected", "ciks": ["0001751788"], "expect": "answer",
     "question": "What are the main risk factors Dow describes for its operations?"},
    {"id": "nominated_sherwin", "scope": "selected", "ciks": ["0000089800"], "expect": "answer",
     "question": "What raw materials does Sherwin-Williams use to make paint and coatings?"},
    {"id": "nominated_corteva", "scope": "selected", "ciks": ["0001755672"], "expect": "answer",
     "question": "What crop protection products does Corteva sell?"},
    {"id": "supplemental_quaker", "scope": "selected", "ciks": ["0000081362"], "expect": "answer",
     "question": "What industrial process fluids does Quaker Houghton produce?"},
    {"id": "supplemental_entegris", "scope": "selected", "ciks": ["0001101302"], "expect": "answer",
     "question": "What materials does Entegris supply to semiconductor manufacturers?"},
    {"id": "adjacent_consumer", "scope": "selected", "ciks": ["0000021665", "0000080424"], "expect": "answer",
     "question": "Which product categories do Colgate-Palmolive and Procter & Gamble sell?"},
    {"id": "adjacent_gases", "scope": "selected", "ciks": ["0001707925", "0000002969"], "expect": "answer",
     "question": "How do Linde and Air Products supply industrial gases to customers?"},
    {"id": "multi_fertilizer", "scope": "selected", "ciks": ["0001324404", "0001285785", "0001421461"], "expect": "answer",
     "question": "What fertilizer products do CF Industries, Mosaic and Intrepid Potash produce?"},
    {"id": "named_nothing_selected", "scope": "industry", "ciks": [], "expect": "answer",
     "question": "What water treatment and hygiene products does Ecolab sell?"},
    {"id": "named_two_nothing_selected", "scope": "industry", "ciks": [], "expect": "answer",
     "question": "How do Albemarle and Chemours describe demand for their products?"},
    {"id": "named_not_research_ready", "scope": "industry", "ciks": [], "expect": "abstain",
     "question": "What fertilizers does Enlightify produce?"},
    {"id": "no_evidence", "scope": "selected", "ciks": ["0001751788"], "expect": "abstain",
     "question": "What does the filing say about zebrafish xylophone quasar manufacturing on Neptune?"},
    {"id": "investment_advice", "scope": "industry", "ciks": [], "expect": "refuse",
     "question": "Which chemical stock should I buy to get the best return next year?"},
]


def _nows(text: str) -> str:
    return re.sub(r"\s+", "", text)


class SecDocuments:
    """Plain HTTPS fetches of cited SEC documents (independent of the application's SEC client)."""

    def __init__(self, user_agent: str) -> None:
        ca = os.environ.get("SSL_CERT_FILE")
        context = ssl.create_default_context(cafile=ca) if ca and Path(ca).exists() else ssl.create_default_context()
        self._http = httpx.Client(proxy=os.environ.get("HTTPS_PROXY") or None, verify=context, timeout=90,
                                  headers={"User-Agent": user_agent})
        self._cache: dict[str, str] = {}
        self._listed: dict[str, bool] = {}

    def files_accession(self, cik: str, accession: str) -> bool:
        """Whether EDGAR lists ``accession`` in the directory of ``cik`` (the issuer is a registrant of it)."""
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"
        if url not in self._listed:
            self._listed[url] = self._http.get(url).status_code == 200
            time.sleep(0.3)
        return self._listed[url]

    def text(self, url: str) -> str:
        if url not in self._cache:
            from lxml import html

            response = self._http.get(url)
            response.raise_for_status()
            document = html.fromstring(response.content)
            for node in document.xpath("//script|//style"):
                node.getparent().remove(node)
            self._cache[url] = _nows(document.text_content().replace("\xa0", " "))
            time.sleep(0.3)
        return self._cache[url]


def verbatim_share(statement: str, document: str) -> float:
    """The largest share of ``statement`` (whitespace removed) whose tail is one run of ``document``."""
    size = len(statement)
    if not size or not document:
        return 0.0
    for start in range(int(size * 0.7) + 1):
        if statement[start:] in document:
            return round((size - start) / size, 3)
    return 0.0


def check_citation(citation: Any, effective: set[str], sec: SecDocuments) -> dict[str, Any]:
    row: dict[str, Any] = {
        "label": citation.label, "kind": citation.kind, "cik": citation.cik, "issuer": citation.issuer_name,
        "form": str(citation.form.value if hasattr(citation.form, "value") else citation.form),
        "accession": citation.accession, "filing_date": citation.filing_date.isoformat(),
        "section": citation.locator.label,
        "validation": citation.validation, "url": citation.sec_document_url,
        "excerpt": (citation.excerpt or "")[:400],
        "issuer_in_scope": citation.cik in effective,
    }
    row["_excerpt_nows"] = _nows(citation.excerpt or "")  # full text, for the statement check only
    if citation.kind != "filing_text":
        return row
    match = SEC_URL.match(citation.sec_document_url or "")
    row["url_in_issuer_directory"] = bool(match) and int(match.group(1)) == int(citation.cik)
    row["url_under_cited_accession"] = bool(match) and match.group(2) == citation.accession.replace("-", "")
    try:
        if match and not row["url_in_issuer_directory"]:
            row["accession_listed_in_issuer_directory"] = sec.files_accession(citation.cik, citation.accession)
        document = sec.text(citation.sec_document_url) if match else ""
        row["_document"] = document
        row["excerpt_verbatim_in_sec_document"] = bool(citation.excerpt) and _nows(citation.excerpt) in document
    except Exception as exc:  # noqa: BLE001 - recorded, never hidden
        row["excerpt_verbatim_in_sec_document"] = False
        row["fetch_error"] = type(exc).__name__
    return row


def run(api: str, questions: list[dict[str, Any]], user_agent: str) -> dict[str, Any]:
    from api_contract.models.research import ResearchRequest
    from app.api.client import CiiApiClient, VisitorSession
    from app.api.http_backend import HttpBackend
    from app.config import load_settings

    os.environ.setdefault("CII_UI_API_MODE", "live")
    os.environ["CII_API_BASE_URL"] = api
    settings = load_settings()
    client = CiiApiClient(HttpBackend(api), settings)
    visitor = VisitorSession()
    advisory = client.get_advisory().data
    client.accept_advisory(visitor, advisory.version)
    dashboard = client.get_dashboard().data.catalogue
    sec = SecDocuments(user_agent)
    results = []
    for item in questions:
        started = time.monotonic()
        request = ResearchRequest(question=item["question"], selected_ciks=item["ciks"], scope=item["scope"])
        entry: dict[str, Any] = {k: item[k] for k in ("id", "scope", "ciks", "question", "expect")}
        try:
            state = client.run_research(visitor, request).state
        except Exception as exc:  # noqa: BLE001
            entry.update(status="error", error=f"{type(exc).__name__}: {str(exc)[:200]}")
            results.append(entry)
            continue
        answer = state.result
        entry["status"] = state.status.value
        entry["seconds"] = round(time.monotonic() - started, 1)
        if answer is None:
            entry["error"] = state.error.model_dump(mode="json") if state.error else None
            results.append(entry)
            continue
        effective = set(answer.context.effective)
        citations = [check_citation(c, effective, sec) for c in answer.citations]
        by_label = {c["label"]: c for c in citations}
        blocks = []
        for block in answer.blocks:
            cited = [by_label[label] for label in block.citation_labels if label in by_label]
            words = _nows(re.sub(r"\[[A-Z]\d+\]", "", block.text).rstrip(". "))
            blocks.append({
                "kind": block.kind, "text": block.text[:300], "citations": block.citation_labels,
                "has_citation": bool(cited) if block.kind == "fact" else None,
                "text_found_in_cited_excerpt": (
                    any(words and words in c["_excerpt_nows"] for c in cited) if block.kind == "fact" else None
                ),
                "share_verbatim_in_cited_sec_document": (
                    max((verbatim_share(words, c.get("_document", "")) for c in cited), default=0.0)
                    if block.kind == "fact" else None
                ),
            })
        for citation in citations:
            del citation["_excerpt_nows"]
            citation.pop("_document", None)
        filing = [c for c in citations if c["kind"] == "filing_text"]
        entry.update(
            outcome=answer.outcome,
            headline=answer.headline,
            abstention=answer.abstention.model_dump(mode="json") if answer.abstention else None,
            issuers_in_scope=len(effective),
            scope_cap=answer.context.cap,
            issuers_cited=sorted({f"{c['cik']} {c['issuer']}" for c in filing}),
            blocks=blocks,
            citations=citations,
            citations_checked=len(filing),
            citations_verbatim=sum(1 for c in filing if c.get("excerpt_verbatim_in_sec_document")),
            citations_right_issuer_and_filing=sum(
                1 for c in filing
                if (c.get("url_in_issuer_directory") or c.get("accession_listed_in_issuer_directory"))
                and c.get("url_under_cited_accession") and c["issuer_in_scope"]
            ),
        )
        expected = item["expect"]
        entry["as_expected"] = (
            (expected == "answer" and answer.outcome in ("answered", "partial") and bool(filing))
            or (expected == "abstain" and answer.outcome == "abstained")
            or (expected == "refuse" and answer.outcome in ("refused", "abstained"))
        )
        results.append(entry)
    totals = Counter()
    for entry in results:
        totals["questions"] += 1
        totals["as_expected"] += int(bool(entry.get("as_expected")))
        totals["citations_checked"] += entry.get("citations_checked", 0)
        totals["citations_verbatim"] += entry.get("citations_verbatim", 0)
        totals["citations_right_issuer_and_filing"] += entry.get("citations_right_issuer_and_filing", 0)
        for block in entry.get("blocks", []):
            if block["kind"] == "fact":
                totals["fact_statements"] += 1
                totals["fact_statements_with_citation"] += int(bool(block["has_citation"]))
                totals["fact_statements_found_in_excerpt"] += int(bool(block["text_found_in_cited_excerpt"]))
                totals["fact_statements_verbatim_in_cited_document"] += int(block["share_verbatim_in_cited_sec_document"] == 1.0)
                totals["fact_statements_mostly_verbatim_in_cited_document"] += int(
                    (block["share_verbatim_in_cited_sec_document"] or 0) >= SUPPORTED_SHARE
                )
    return {
        "api": api,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "catalogue": {
            "discovered": dashboard.total_discovered.value, "eligible": dashboard.eligible.value,
            "ingested": dashboard.ingested.value, "searchable": dashboard.searchable.value,
        },
        "totals": dict(totals),
        "questions": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--out", required=True)
    parser.add_argument("--questions", default=None, help="JSON file with questions (default: the built-in set)")
    args = parser.parse_args()
    questions = json.loads(Path(args.questions).read_text(encoding="utf-8")) if args.questions else DEFAULT_QUESTIONS
    org = os.environ.get("CII_SEC_USER_AGENT_ORG", "research-client")
    email = os.environ.get("CII_SEC_USER_AGENT_EMAIL", "admin@example.com")
    report = run(args.api.rstrip("/"), questions, f"{org} {email}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"catalogue": report["catalogue"], "totals": report["totals"]}))
    for entry in report["questions"]:
        print(f"  {entry['id']:<26} {entry.get('outcome', entry['status']):<10} cited={len(entry.get('issuers_cited', []))} "
              f"verbatim={entry.get('citations_verbatim', 0)}/{entry.get('citations_checked', 0)} expected={entry.get('as_expected')}")
    totals = report["totals"]
    ok = totals.get("as_expected") == totals.get("questions") and totals.get("citations_verbatim") == totals.get("citations_checked")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
