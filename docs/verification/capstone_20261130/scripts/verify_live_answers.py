"""Join each live answer to its production run record (read-only SQL) and check it against the SEC.

    python docs/verification/capstone_20261130/scripts/verify_live_answers.py --project-ref REF \
        --out OUT.json results1.json [results2.json ...]

For every answer produced by ``live_acceptance.js`` this records:

* the production run (``cii.query_run``), its steps and the issuers in its scope;
* every evidence row, with, for each cited filing-text chunk: issuer in the run's scope, SEC URL under the
  cited accession in the issuer's EDGAR directory, excerpt found verbatim (whitespace-insensitive) in the
  sec.gov document;
* for each calculation: its inputs (tag, value, period, accession) and, for each input, the value SEC Company
  Facts reports for the same concept, unit, period and accession (``companyfacts_match``).

Reads: the Supabase Management API read-only endpoint (role supabase_read_only_user, transaction_read_only = on),
sec.gov documents and data.sec.gov Company Facts (generic User-Agent). Writes OUT.json only. The project
reference is passed on the command line and is not written to the output.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from decimal import Decimal
from typing import Any

import httpx
from lxml import html

UA = "CII capstone verification admin@example.com"
SEC = httpx.Client(timeout=90, headers={"User-Agent": UA}, follow_redirects=False)
SEC_URL = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/(\d+)/(\d{18})/[^/#]+")
_UUID = re.compile(r"^[0-9a-f-]{36}$")


def make_sql(ref: str):  # type: ignore[no-untyped-def]
    url = f"https://api.supabase.com/v1/projects/{ref}/database/query/read-only"

    def sql(query: str) -> list[dict[str, Any]]:
        req = urllib.request.Request(
            url, data=json.dumps({"query": query}).encode(), method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            out = json.loads(resp.read())
        if isinstance(out, dict) and "message" in out:
            raise RuntimeError(out["message"])
        return out  # type: ignore[no-any-return]

    return sql


_doc: dict[str, str] = {}


def doc_text(url: str) -> str:
    url = url.split("#")[0]
    if url not in _doc:
        resp = SEC.get(url)
        resp.raise_for_status()
        time.sleep(0.25)
        d = html.fromstring(resp.content)
        for n in d.xpath("//script|//style"):
            n.getparent().remove(n)
        _doc[url] = d.text_content().replace("\xa0", " ")
    return _doc[url]


def nows(s: str | None) -> str:
    return re.sub(r"\s+", "", s or "")


def table_cells_in_order(excerpt: str, document: str) -> bool:
    """A table-row excerpt (``| a | b |``) is serialized by the chunker; its cells must occur in order."""
    cells = [nows(c) for c in excerpt.split("|") if nows(c)]
    if not cells:  # a one-cell row ("| text |") is checked like any other
        return False
    text, pos = nows(document), 0
    for cell in cells:
        pos = text.find(cell, pos)
        if pos < 0:
            return False
        pos += len(cell)
    return True


_listed: dict[str, bool] = {}


def listed(cik: str, acc: str) -> bool:
    u = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm"
    if u not in _listed:
        _listed[u] = SEC.get(u).status_code == 200
        time.sleep(0.25)
    return _listed[u]


_facts: dict[str, Any] = {}


def companyfacts(cik: str) -> Any:
    key = f"{int(cik):010d}"
    if key not in _facts:
        resp = SEC.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{key}.json")
        _facts[key] = resp.json() if resp.status_code == 200 else None
        time.sleep(0.25)
    return _facts[key]


def companyfacts_value(cik: str, tag: str, unit: str, start: str | None, end: str, accession: str) -> dict[str, Any]:
    """The Company Facts values for this concept, unit, period and accession (all taxonomies searched)."""
    data = companyfacts(cik)
    if data is None:
        return {"found": False, "reason": "companyfacts unavailable"}
    prefix, _, name = tag.partition(":") if ":" in tag else ("", "", tag)
    values = []
    for taxonomy, concepts in (data.get("facts") or {}).items():
        if prefix and taxonomy != prefix:
            continue
        concept = concepts.get(name)
        if not concept:
            continue
        for u, rows in (concept.get("units") or {}).items():
            if u != unit:
                continue
            for row in rows:
                if row.get("end") == end and (row.get("start") or None) == (start or None) and row.get("accn") == accession:
                    values.append(row.get("val"))
    if not values:
        return {"found": False, "reason": "no row for this concept/unit/period/accession"}
    return {"found": True, "values": sorted({str(v) for v in values})}


def uuid_list(ids: list[str]) -> str:
    return ",".join(f"'{i}'" for i in ids if _UUID.match(i)) or "NULL"


def verify(sql: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    records = []
    for r in rows:
        rec = {k: r.get(k) for k in ("id", "category", "scope", "companies", "question", "width", "submitted_utc",
                                     "trace_id", "answer_wait_s", "completed", "error")}
        rec["ui_answer_text"] = r.get("answer_text") or ""
        rid = r.get("trace_id")
        if not rid or not _UUID.match(rid):
            records.append(rec)
            continue
        run_rows = sql(
            "select query_run_id, status, policy_decision, intent, plan_source, prompt_strategy, model_id, index_id, "
            "scope_issuer_ids, filters, plan, warnings, critic_report, token_usage, latency_ms, step_count, "
            "tool_call_count, error, answer_markdown, created_at, completed_at "
            f"from cii.query_run where query_run_id='{rid}'"
        )
        if not run_rows:
            rec["run"] = None
            records.append(rec)
            continue
        run = run_rows[0]
        steps = sql(
            "select step_no, node, status, duration_ms, llm_calls, tool_calls, error_code "
            f"from cii.query_step where query_run_id='{rid}' order by step_no"
        )
        ev = sql(
            "select e.evidence_label, e.evidence_kind, e.is_cited, e.citation_no, e.validation_status, "
            "e.validation_errors, e.accession_number, e.form, e.filing_date, e.report_period_end, e.section_code, "
            "e.sec_document_url, e.quote_excerpt, e.retrieval_scores, e.index_id, e.calc_id, e.fact_id, i.cik, "
            "i.current_name from cii.answer_evidence e left join cii.issuer i on i.issuer_id=e.issuer_id "
            f"where e.query_run_id='{rid}' order by e.evidence_label"
        )
        scope_ids = run["scope_issuer_ids"] or []
        scope = sql(f"select cik, current_name from cii.issuer where issuer_id in ({uuid_list(scope_ids)})") if scope_ids else []
        scope_ciks = {s["cik"] for s in scope}
        rec.update(run=run, steps=steps, scope_issuers=scope)
        checked = []
        for e in ev:
            c = dict(e)
            c["issuer_in_scope"] = e["cik"] in scope_ciks if e["cik"] else None
            if e["evidence_kind"] == "chunk" and e["is_cited"]:
                m = SEC_URL.match(e["sec_document_url"] or "")
                c["url_in_issuer_directory"] = bool(m) and int(m.group(1)) == int(e["cik"])
                c["url_under_cited_accession"] = bool(m) and m.group(2) == (e["accession_number"] or "").replace("-", "")
                if m and not c["url_in_issuer_directory"]:
                    c["accession_listed_in_issuer_directory"] = listed(e["cik"], e["accession_number"])
                try:
                    document = doc_text(e["sec_document_url"])
                    c["excerpt_verbatim_in_sec_document"] = bool(e["quote_excerpt"]) and nows(e["quote_excerpt"]) in nows(document)
                    if not c["excerpt_verbatim_in_sec_document"] and "|" in (e["quote_excerpt"] or ""):
                        c["table_cells_in_order_in_sec_document"] = table_cells_in_order(e["quote_excerpt"], document)
                except Exception as exc:  # noqa: BLE001 - recorded, not raised
                    c["fetch_error"] = repr(exc)
            if e["calc_id"] and _UUID.match(e["calc_id"]):
                calc = sql(
                    "select c.metric_id, c.period_label, c.period_start, c.period_end, c.value, c.unit, c.status, "
                    "c.warnings, (select json_agg(json_build_object('role', ci.role, 'tag', f.tag, 'value', "
                    "f.value_numeric, 'unit', f.unit, 'start', f.period_start, 'end', f.period_end, 'accession', "
                    "f.accession_number, 'form', f.form)) from cii.calculation_input ci join cii.financial_fact f on "
                    "f.fact_id=ci.fact_id where ci.calc_id=c.calc_id) inputs from cii.calculation_result c "
                    f"where c.calc_id='{e['calc_id']}'"
                )
                calc_row = calc[0] if calc else None
                if calc_row and calc_row.get("inputs") and e["cik"]:
                    for inp in calc_row["inputs"]:
                        sec = companyfacts_value(e["cik"], inp["tag"], inp["unit"], inp["start"], inp["end"], inp["accession"])
                        inp["companyfacts"] = sec
                        inp["companyfacts_match"] = bool(sec.get("found")) and any(
                            Decimal(str(v)) == Decimal(str(inp["value"])) for v in sec.get("values", [])
                        )
                c["calculation"] = calc_row
            checked.append(c)
        rec["evidence"] = checked
        cited = [c for c in checked if c["is_cited"]]
        chunks = [c for c in cited if c["evidence_kind"] == "chunk"]
        calc_inputs = [i for c in checked if c.get("calculation") for i in (c["calculation"].get("inputs") or [])]
        rec["summary"] = {
            "status": run["status"], "model_id": run["model_id"], "index_id": run["index_id"],
            "plan_source": run["plan_source"], "latency_ms": run["latency_ms"],
            "scope_size": len(scope), "scope": [s["current_name"] for s in scope],
            "cited": len(cited), "cited_chunks": len(chunks),
            "cited_chunks_verbatim": sum(1 for c in chunks if c.get("excerpt_verbatim_in_sec_document")),
            "cited_chunks_table_cells_in_order": sum(1 for c in chunks if c.get("table_cells_in_order_in_sec_document")),
            "cited_issuer_in_scope": sum(1 for c in cited if c["issuer_in_scope"]),
            "cited_url_ok": sum(
                1 for c in chunks
                if c.get("url_under_cited_accession")
                and (c.get("url_in_issuer_directory") or c.get("accession_listed_in_issuer_directory"))
            ),
            "calc_inputs": len(calc_inputs),
            "calc_inputs_match_companyfacts": sum(1 for i in calc_inputs if i.get("companyfacts_match")),
            "cited_issuers": sorted({c["current_name"] for c in cited if c["current_name"]}),
            "nodes": [f"{s['node']}:{s['status']}:llm{s['llm_calls']}" for s in steps],
        }
        records.append(rec)
        print(rec["id"], json.dumps(rec["summary"])[:500], flush=True)
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-ref", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("inputs", nargs="+")
    args = parser.parse_args()
    rows: list[dict[str, Any]] = []
    for p in args.inputs:
        with open(p) as fh:
            rows += json.load(fh)
    records = verify(make_sql(args.project_ref), rows)
    with open(args.out, "w") as fh:
        json.dump(records, fh, indent=1, default=str)


if __name__ == "__main__":
    main()
