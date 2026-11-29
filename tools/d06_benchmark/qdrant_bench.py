"""Capacity and latency of the candidate physical layouts on a LOCAL Qdrant 1.20.2 (loopback only).

Collections are named ``d06bench_*``; production names are refused. Request bodies mirror
``cii/platform/vectorstore/qdrant_search.py`` (named dense vector ``dense``, cosine, ``on_disk``
false, ``multivector_config.comparator = max_sim`` for the multivector layout, the ten keyword /
integer / bool payload indexes plus the BM25 full-text index on ``lexical_text`` with the exact
``TEXT_INDEX_SCHEMA``; the lexical query body is the adapter's ``text`` + ``bm25`` query).

IMPORTANT: dense vectors here are deterministic PLACEHOLDERS (seeded random unit vectors), because
the pinned model weights could not be obtained in this environment (the Hugging Face CDN host is
refused by the egress policy). They are valid for storage size, point/vector counts and query cost
only. No retrieval-quality number in this benchmark is computed from them.

Layouts:
  A  multivector_maxsim: one point per canonical chunk, one row per dense unit, full payload.
  B  per-unit points: one point per dense unit (single vector) with a minimal filter payload;
     chunk text/lexical stay on chunk-level points (measured as A's payload share).
Usage: ``python qdrant_bench.py <budget>``. Writes ``capacity_<budget>.json``."""

from __future__ import annotations

import contextlib
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

import numpy as np
from common import CACHE, EVIDENCE, QDRANT_URL, write_json

from cii.contracts.ids import issuer_id_for, sha256_hex
from cii.platform.vectorstore.qdrant_search import TEXT_INDEX_SCHEMA

DIM = 384
STORAGE = Path(os.environ.get("D06_QDRANT_STORAGE", str(CACHE / "qdrant_storage")))
INDEXES = [
    ("issuer_ids", "keyword"), ("form_family", "keyword"), ("is_amendment", "bool"),
    ("filing_date_int", "integer"), ("report_period_end_int", "integer"), ("fiscal_year", "integer"),
    ("section_code", "keyword"), ("content_type", "keyword"), ("accession_number", "keyword"),
    ("doc_status", "keyword"),
]


def call(method: str, path: str, body: dict | None = None) -> dict:
    assert QDRANT_URL.startswith("http://127.0.0.1"), "local Qdrant only"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        QDRANT_URL + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback, no proxy
    with opener.open(request, timeout=600) as response:
        return json.loads(response.read())


def guard(name: str) -> str:
    if not name.startswith("d06bench_") or "prod" in name:
        raise SystemExit(f"refusing collection name {name!r}")
    return name


def placeholder(seed_text: str, rows: int) -> list[list[float]]:
    rng = np.random.default_rng(int(sha256_hex(seed_text)[:16], 16))
    matrix = rng.standard_normal((rows, DIM)).astype(np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix.tolist()


def payload(chunk: dict) -> dict:
    cik = chunk["cik"]
    acc = chunk["accession"]
    return {
        "payload_schema_version": "payload.v1",
        "chunk_id": chunk["chunk_id"],
        "filing_id": str(uuid.uuid5(uuid.NAMESPACE_URL, acc)),
        "normalized_artifact_id": str(uuid.uuid5(uuid.NAMESPACE_URL, "n" + acc)),
        "issuer_ids": [str(issuer_id_for(cik))],
        "ciks": [cik],
        "issuer_names": [chunk["issuer"]],
        "archive_cik": cik,
        "accession_number": acc,
        "form": "10-K",
        "form_family": "10-K",
        "is_amendment": False,
        "filing_date_int": int(chunk["filing_date"].replace("-", "")),
        "report_period_end_int": int(chunk["report_date"].replace("-", "")),
        "fiscal_year": int(chunk["report_date"][:4]),
        "section_code": chunk["section_code"],
        "content_type": chunk["content_type"],
        "chunker_id": "c2_section_recursive_v1",
        "locator": {
            "section_code": chunk["section_code"], "section_title": chunk["section_title"],
            "heading_path": [], "anchor_id": None, "page_hint": None, "table_index": None,
            "char_start": chunk["char_start"], "char_end": chunk["char_end"], "crosses_section": False,
        },
        "text": chunk["text"],
        "text_sha256": chunk["text_sha256"],
        "lexical_text": chunk["embed_text"],
        "embed_text_sha256": sha256_hex(chunk["embed_text"]),
        "sec_document_url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/doc.htm",
        "sec_filing_index_url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm",
        "doc_status": "active",
    }


def create(name: str, *, multivector: bool, lexical: bool) -> None:
    guard(name)
    with contextlib.suppress(Exception):  # a missing local benchmark collection is fine
        call("DELETE", f"/collections/{name}")
    vector = {"size": DIM, "distance": "Cosine", "on_disk": False}
    if multivector:
        vector["multivector_config"] = {"comparator": "max_sim"}
    call("PUT", f"/collections/{name}", {"vectors": {"dense": vector}})
    for field, kind in INDEXES:
        call("PUT", f"/collections/{name}/index?wait=true", {"field_name": field, "field_schema": kind})
    if lexical:
        call("PUT", f"/collections/{name}/index?wait=true", {"field_name": "lexical_text", "field_schema": TEXT_INDEX_SCHEMA})


def upsert(name: str, points: list[dict]) -> None:
    for start in range(0, len(points), 128):
        call("PUT", f"/collections/{guard(name)}/points?wait=true", {"points": points[start : start + 128]})


def dir_bytes(name: str) -> dict:
    """Apparent size (includes Qdrant's preallocated sparse files) and allocated blocks."""
    path = STORAGE / "collections" / name
    apparent = subprocess.run(["du", "-sb", str(path)], capture_output=True, text=True, check=True).stdout
    allocated = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True, check=True).stdout
    return {"apparent": int(apparent.split()[0]), "allocated": int(allocated.split()[0]) * 1024}


def qdrant_rss_kb() -> int | None:
    out = subprocess.run(["pgrep", "-f", "qdrant_bin/qdrant"], capture_output=True, text=True, check=False).stdout.split()
    if not out:
        return None
    for line in Path(f"/proc/{out[0]}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return None


def wait_green(name: str) -> dict:
    for _ in range(600):
        info = call("GET", f"/collections/{name}")["result"]
        if info.get("status") == "green" and info.get("optimizer_status") == "ok":
            return info
        time.sleep(1)
    return info


def latency(fn, n: int = 60) -> dict:
    samples = []
    for i in range(n):
        started = time.perf_counter()
        fn(i)
        samples.append((time.perf_counter() - started) * 1000)
    samples.sort()
    return {"p50_ms": round(statistics.median(samples), 2), "p95_ms": round(samples[int(0.95 * (n - 1))], 2), "n": n}


def main() -> None:
    budget = sys.argv[1] if len(sys.argv) > 1 else "480"
    chunks = {json.loads(l)["chunk_id"]: json.loads(l) for l in (CACHE / "chunks.jsonl").open(encoding="utf-8")}
    plans = [json.loads(l) for l in (CACHE / f"plans_{budget}.jsonl").open(encoding="utf-8")]
    planned = [p for p in plans if p["status"] == "planned"]
    issuers = sorted({c["cik"] for c in chunks.values()})
    result: dict = {"budget": int(budget), "chunks": len(planned), "dense_units": sum(len(p["units"]) for p in planned),
                    "filings": len({c["accession"] for c in chunks.values()}), "vectors": "placeholder (storage/latency only)"}
    rss0 = qdrant_rss_kb()
    # --- layout A -------------------------------------------------------------------------
    name_a = f"d06bench_a_mv_{budget}"
    create(name_a, multivector=True, lexical=True)
    started = time.monotonic()
    points, payload_bytes = [], 0
    for p in planned:
        body = payload(chunks[p["chunk_id"]])
        payload_bytes += len(json.dumps(body, ensure_ascii=False).encode())
        points.append({"id": p["chunk_id"], "vector": {"dense": placeholder(p["chunk_id"], len(p["units"]))}, "payload": body})
    upsert(name_a, points)
    info_a = wait_green(name_a)
    result["layout_a_multivector_maxsim"] = {
        "points": info_a.get("points_count"),
        "vector_rows": result["dense_units"],
        "raw_vector_bytes": result["dense_units"] * DIM * 4,
        "payload_json_bytes": payload_bytes,
        "disk_bytes": dir_bytes(name_a),
        "upsert_seconds": round(time.monotonic() - started, 1),
        "segments": info_a.get("segments_count"),
    }
    rss_a = qdrant_rss_kb()
    one = [str(issuer_id_for(issuers[0]))]
    twelve = [str(issuer_id_for(c)) for c in issuers[:12]]
    q = placeholder("query", 1)[0]

    def filt(ids):
        return {"must": [{"key": "issuer_ids", "match": {"any": ids}}, {"key": "doc_status", "match": {"value": "active"}}]}

    result["layout_a_multivector_maxsim"]["dense_query_1_issuer_k40"] = latency(
        lambda i: call("POST", f"/collections/{name_a}/points/query", {"query": [q], "using": "dense", "filter": filt(one), "limit": 40, "with_payload": True}))
    result["layout_a_multivector_maxsim"]["dense_query_12_issuers_k40"] = latency(
        lambda i: call("POST", f"/collections/{name_a}/points/query", {"query": [q], "using": "dense", "filter": filt(twelve), "limit": 40, "with_payload": True}))
    result["layout_a_multivector_maxsim"]["dense_query_all_k100"] = latency(
        lambda i: call("POST", f"/collections/{name_a}/points/query", {"query": [q], "using": "dense", "filter": filt([str(issuer_id_for(c)) for c in issuers]), "limit": 100, "with_payload": True}))
    words = ["environmental remediation liabilities", "natural gas feedstock costs", "titanium dioxide market", "segment net sales", "climate transition risk"]
    result["lexical_bm25_query_12_issuers_k40"] = latency(
        lambda i: call("POST", f"/collections/{name_a}/points/query", {"query": {"text": {"query": words[i % 5], "scoring": {"bm25": {"k": 1.2, "b": 0.75}}}}, "using": "lexical_text", "filter": filt(twelve), "limit": 40, "with_payload": True}))
    # --- layout B -------------------------------------------------------------------------
    name_b = f"d06bench_b_units_{budget}"
    create(name_b, multivector=False, lexical=False)
    started = time.monotonic()
    points, payload_b = [], 0
    for p in planned:
        c = chunks[p["chunk_id"]]
        rows = placeholder(p["chunk_id"], len(p["units"]))
        for ordinal, row in enumerate(rows):
            body = {"chunk_id": p["chunk_id"], "issuer_ids": [str(issuer_id_for(c["cik"]))], "doc_status": "active",
                    "form_family": "10-K", "is_amendment": False, "filing_date_int": int(c["filing_date"].replace("-", "")),
                    "report_period_end_int": int(c["report_date"].replace("-", "")), "fiscal_year": int(c["report_date"][:4]),
                    "section_code": c["section_code"], "content_type": c["content_type"], "accession_number": c["accession"]}
            payload_b += len(json.dumps(body).encode())
            points.append({"id": str(uuid.uuid5(uuid.UUID(p["chunk_id"]), str(ordinal))), "vector": {"dense": row}, "payload": body})
    upsert(name_b, points)
    info_b = wait_green(name_b)
    result["layout_b_unit_points"] = {
        "points": info_b.get("points_count"),
        "payload_json_bytes_minimal": payload_b,
        "disk_bytes_unit_collection": dir_bytes(name_b),
        "upsert_seconds": round(time.monotonic() - started, 1),
        "note": "plus chunk-level text/lexical storage (as in layout A) for citation text and BM25",
    }

    def unit_query(ids, limit):
        def run(i):
            out = call("POST", f"/collections/{name_b}/points/query", {"query": q, "using": "dense", "filter": filt(ids), "limit": limit, "with_payload": ["chunk_id"]})
            return len({p["payload"]["chunk_id"] for p in out["result"]["points"]})
        return run

    distinct = [unit_query(twelve, 40)(0), unit_query(twelve, 100)(0)]
    result["layout_b_unit_points"]["dense_query_12_issuers_k40"] = latency(unit_query(twelve, 40))
    result["layout_b_unit_points"]["distinct_chunks_from_40_and_100_unit_hits_placeholder"] = distinct
    result["qdrant_rss_kb"] = {"before": rss0, "after_layout_a": rss_a, "after_both": qdrant_rss_kb()}
    disk = result["layout_a_multivector_maxsim"]["disk_bytes"]
    rss_delta_kb = (rss_a or 0) - (rss0 or 0)
    scale = 107 / result["filings"]
    result["extrapolation_107_filings"] = {
        "basis": "linear in filings from this corpus (latest 10-K per issuer); placeholder vectors",
        "points": round(result["chunks"] * scale),
        "dense_units": round(result["dense_units"] * scale),
        "raw_vector_mb": round(result["dense_units"] * scale * DIM * 4 / 1e6, 1),
        "payload_json_mb": round(payload_bytes * scale / 1e6, 1),
        "layout_a_disk_allocated_mb": round(disk["allocated"] * scale / 1e6, 1),
        "layout_a_disk_apparent_mb_upper_bound": round(disk["apparent"] * scale / 1e6, 1),
        "layout_a_rss_delta_mb": round(rss_delta_kb * scale / 1024, 1),
        "qdrant_free_tier": {"ram_gb": 1, "disk_gb": 4, "source": "qdrant.tech/pricing, documentation/cloud/create-cluster"},
    }
    write_json(EVIDENCE / f"capacity_{budget}.json", result)
    print(json.dumps(result["extrapolation_107_filings"]))
    for name in (name_a, name_b):
        call("DELETE", f"/collections/{name}")


if __name__ == "__main__":
    main()
