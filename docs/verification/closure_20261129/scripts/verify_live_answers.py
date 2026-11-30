"""Join each deployed-UI answer to its production run record (read-only SQL) and verify citations against sec.gov.

python live_verify.py OUT.json results1.json [results2.json ...]
Reads: Supabase management API read-only endpoint (role supabase_read_only_user, transaction_read_only=on).
       sec.gov documents and data.sec.gov Company Facts (generic User-Agent).
Writes: OUT.json only.
"""
import json, re, subprocess, sys, time, os
import httpx
from lxml import html

UA = "CII capstone verification admin@example.com"
SEC = httpx.Client(timeout=90, headers={"User-Agent": UA}, follow_redirects=False)
REF = os.environ["CII_SUPABASE_PROJECT_REF"]  # the production project reference (not committed)
SEC_URL = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/(\d+)/(\d{18})/[^/#]+")

def sql(q):
    r = subprocess.run(["curl", "-sS", "-m", "90", "-X", "POST", "-H", "Content-Type: application/json", "--data-binary", "@-",
                        f"https://api.supabase.com/v1/projects/{REF}/database/query/read-only"],
                       input=json.dumps({"query": q}), capture_output=True, text=True)
    out = json.loads(r.stdout)
    if isinstance(out, dict) and "message" in out:
        raise RuntimeError(out["message"])
    return out

_doc = {}
def doc_text(url):
    url = url.split("#")[0]
    if url not in _doc:
        resp = SEC.get(url); resp.raise_for_status(); time.sleep(0.25)
        d = html.fromstring(resp.content)
        for n in d.xpath("//script|//style"): n.getparent().remove(n)
        _doc[url] = d.text_content().replace("\xa0", " ")
    return _doc[url]
nows = lambda s: re.sub(r"\s+", "", s or "")

_listed = {}
def listed(cik, acc):
    u = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm"
    if u not in _listed:
        _listed[u] = SEC.get(u).status_code == 200; time.sleep(0.25)
    return _listed[u]

def uuid_list(ids):
    return ",".join(f"'{i}'" for i in ids) or "NULL"

def main():
    out_path, *inputs = sys.argv[1:]
    rows = []
    for p in inputs:
        rows += json.load(open(p))
    records = []
    for r in rows:
        rec = {k: r.get(k) for k in ("id", "category", "scope", "companies", "question", "submitted_utc", "trace_id", "answer_wait_s", "completed", "error")}
        rid = r.get("trace_id")
        t = r.get("main_text") or ""
        i = t.find(r["question"])
        rec["ui_answer_text"] = t[i:] if i >= 0 else t
        if not rid:
            records.append(rec); continue
        run = sql(f"select query_run_id, status, policy_decision, intent, plan_source, prompt_strategy, model_id, index_id, scope_issuer_ids, filters, plan, warnings, critic_report, token_usage, latency_ms, step_count, tool_call_count, error, answer_markdown, created_at, completed_at from cii.query_run where query_run_id='{rid}'")[0]
        steps = sql(f"select step_no, node, status, duration_ms, llm_calls, tool_calls, error_code from cii.query_step where query_run_id='{rid}' order by step_no")
        ev = sql(f"select e.evidence_label, e.evidence_kind, e.is_cited, e.citation_no, e.validation_status, e.validation_errors, e.accession_number, e.form, e.filing_date, e.report_period_end, e.section_code, e.sec_document_url, e.quote_excerpt, e.retrieval_scores, e.index_id, e.calc_id, e.fact_id, i.cik, i.current_name from cii.answer_evidence e left join cii.issuer i on i.issuer_id=e.issuer_id where e.query_run_id='{rid}' order by e.evidence_label")
        scope = sql(f"select cik, current_name from cii.issuer where issuer_id in ({uuid_list(run['scope_issuer_ids'] or [])})") if run["scope_issuer_ids"] else []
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
                    c["excerpt_verbatim_in_sec_document"] = bool(e["quote_excerpt"]) and nows(e["quote_excerpt"]) in nows(doc_text(e["sec_document_url"]))
                except Exception as exc:
                    c["fetch_error"] = repr(exc)
            if e["calc_id"]:
                calc = sql(f"select c.metric_id, c.period_label, c.period_start, c.period_end, c.value, c.unit, c.status, c.warnings, (select json_agg(json_build_object('role', ci.role, 'tag', f.tag, 'value', f.value_numeric, 'unit', f.unit, 'start', f.period_start, 'end', f.period_end, 'accession', f.accession_number, 'form', f.form)) from cii.calculation_input ci join cii.financial_fact f on f.fact_id=ci.fact_id where ci.calc_id=c.calc_id) inputs from cii.calculation_result c where c.calc_id='{e['calc_id']}'")
                c["calculation"] = calc[0] if calc else None
            checked.append(c)
        rec["evidence"] = checked
        cited = [c for c in checked if c["is_cited"]]
        chunks = [c for c in cited if c["evidence_kind"] == "chunk"]
        rec["summary"] = {
            "status": run["status"], "model_id": run["model_id"], "index_id": run["index_id"],
            "scope_size": len(scope), "scope": [s["current_name"] for s in scope],
            "cited": len(cited), "cited_chunks": len(chunks),
            "cited_chunks_verbatim": sum(1 for c in chunks if c.get("excerpt_verbatim_in_sec_document")),
            "cited_issuer_in_scope": sum(1 for c in cited if c["issuer_in_scope"]),
            "cited_url_ok": sum(1 for c in chunks if c.get("url_under_cited_accession") and (c.get("url_in_issuer_directory") or c.get("accession_listed_in_issuer_directory"))),
            "cited_issuers": sorted({c["current_name"] for c in cited if c["current_name"]}),
            "nodes": [f"{s['node']}:{s['status']}:llm{s['llm_calls']}" for s in steps],
            "retrieval_tool_calls": [tc for s in steps for tc in (s["tool_calls"] or [])],
        }
        records.append(rec)
        print(rec["id"], json.dumps(rec["summary"])[:400], flush=True)
    json.dump(records, open(out_path, "w"), indent=1, default=str)

main()
