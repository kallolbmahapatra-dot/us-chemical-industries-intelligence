"""The before/after evidence of the availability-only refresh (``tools/availability_refresh_evidence.py``).

``compare`` must report every write outside the declared set as an unexpected write (safety FAIL), accept the
declared writes and visitor traffic, and grade the refresh COMPLETE / PARTIAL / NONE from the eligible issuers'
newest successful checks.
"""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("availability_refresh_evidence", ROOT / "tools" / "availability_refresh_evidence.py")
assert _spec is not None and _spec.loader is not None
evidence = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evidence)


def _snapshot() -> dict[str, Any]:
    return {
        "snapshot_version": 1,
        "captured_at": "2026-12-03 08:54:40.786359",
        "schema_version": ["0018"],
        "table_counts": {
            "financial_fact": 328285, "ingestion_job": 0, "document_chunk": 5000, "dense_unit": 9000,
            "index_manifest": 2, "chunk_index_entry": 5000, "worker_heartbeat": 0,
            "availability_run": 138, "sec_request_log": 598, "source_artifact": 700, "issuer": 120,
            "query_run": 40, "query_step": 280,
        },
        "maxima": {"financial_fact.last_seen_at": "2026-11-30 00:22:25+00", "ingestion_job.created_at": None,
                   "availability_run.created_at": "2026-11-30 00:22:26+00"},
        "financial_fact": {"n": 328285, "max_last_seen": "2026-11-30 00:22:25+00", "value_digest": "f9bf"},
        "index_manifest": [{"index_id": "c2_v1_e2", "status": "active", "is_serving_active": True, "point_count": 5000}],
        "ingestion_jobs": [],
        "availability_runs_by_status": [{"run_status": "succeeded", "n": 138}],
        "eligible_issuers": [
            {"cik": "0001751788", "name": "Dow Inc.", "ok_check_time": "2026-11-30 00:20:00+00", "ok_tier": "A", "latest_status": "succeeded"},
            {"cik": "0001489393", "name": "LyondellBasell", "ok_check_time": "2026-11-30 00:21:00+00", "ok_tier": "B", "latest_status": "succeeded"},
        ],
        "source_artifacts_by_type": [],
    }


def _refreshed(pre: dict[str, Any], *, ciks: tuple[str, ...] = ("0001751788", "0001489393")) -> dict[str, Any]:
    post = copy.deepcopy(pre)
    post["captured_at"] = "2026-12-04 10:00:00.000000"
    for row in post["eligible_issuers"]:
        if row["cik"] in ciks:
            row["ok_check_time"] = "2026-12-04 09:30:00+00"
            row["ok_tier"] = "A"
    counts = post["table_counts"]
    counts["availability_run"] += len(ciks)  # declared
    counts["sec_request_log"] += 3 * len(ciks)  # declared
    counts["source_artifact"] += 2  # declared
    counts["query_run"] += 5  # visitors kept using the app
    counts["query_step"] += 35
    post["maxima"]["availability_run.created_at"] = "2026-12-04 09:30:01+00"
    return post


def test_declared_writes_and_visitor_traffic_pass_and_a_full_refresh_is_complete() -> None:
    pre = _snapshot()
    verdict = evidence.compare(pre, _refreshed(pre))
    assert verdict["safety_verdict"] == "PASS" and verdict["unexpected_writes"] == []
    assert verdict["refresh_verdict"] == "COMPLETE" and verdict["refreshed"] == 2 and verdict["overdue_after"] == 0
    assert verdict["tier_changes"] == [{"cik": "0001489393", "name": "LyondellBasell", "from": "B", "to": "A"}]
    classes = {row["table"]: row["class"] for row in verdict["tables"]}
    assert classes["availability_run"] == "declared" and classes["query_run"] == "ambient"
    assert classes["financial_fact"] == "must_not_change" and classes["worker_heartbeat"] == "must_not_change"
    assert "Safety verdict:** PASS" in evidence.render(verdict)


@pytest.mark.parametrize(
    ("mutate", "flagged"),
    [
        (lambda s: s["financial_fact"].update(value_digest="0000"), "financial_fact unchanged"),
        (lambda s: s["financial_fact"].update(max_last_seen="2026-12-04 09:30:00+00"), "financial_fact unchanged"),
        (lambda s: s.update(ingestion_jobs=[{"job_type": "filing_ingest", "status": "queued", "n": 1}]), "ingestion_job unchanged"),
        (lambda s: s["table_counts"].update(document_chunk=5001), "document_chunk: row count unchanged"),
        (lambda s: s["index_manifest"][0].update(point_count=5100), "index_manifest rows identical"),
        (lambda s: s["table_counts"].update(worker_heartbeat=1), "worker_heartbeat: row count unchanged"),
        (lambda s: s.update(schema_version=["0019"]), "schema version unchanged"),
        (lambda s: s["maxima"].update({"ingestion_job.created_at": "2026-12-04 09:00:00+00"}), "ingestion_job.created_at"),
    ],
)
def test_any_write_outside_the_declared_set_fails_safety(mutate, flagged) -> None:  # type: ignore[no-untyped-def]
    pre = _snapshot()
    post = _refreshed(pre)
    mutate(post)
    verdict = evidence.compare(pre, post)
    assert verdict["safety_verdict"] == "FAIL"
    assert any(flagged in name for name in verdict["unexpected_writes"]), verdict["unexpected_writes"]


def test_a_partial_refresh_is_reported_as_partial_with_the_issuers_left_behind(tmp_path: Path) -> None:
    pre = _snapshot()
    post = _refreshed(pre, ciks=("0001751788",))
    post["eligible_issuers"][1]["latest_status"] = "failed"
    summary = {"jobs_before": {}, "jobs_after": {},
               "issuers": [{"cik": "0001751788", "status": "succeeded"}, {"cik": "0001489393", "status": "failed"}]}
    for name, data in (("pre.json", pre), ("post.json", post), ("summary.json", summary)):
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")
    code = evidence.main(["compare", str(tmp_path / "pre.json"), str(tmp_path / "post.json"),
                          "--refresh-summary", str(tmp_path / "summary.json"),
                          "--out-json", str(tmp_path / "v.json"), "--out-md", str(tmp_path / "v.md")])
    assert code == 3
    verdict = json.loads((tmp_path / "v.json").read_text(encoding="utf-8"))
    assert verdict["safety_verdict"] == "PASS" and verdict["refresh_verdict"] == "PARTIAL"
    assert [n["cik"] for n in verdict["not_refreshed"]] == ["0001489393"]
    assert verdict["not_refreshed"][0]["latest_attempt"] == "failed"
    assert verdict["overdue_after"] == 1
    assert "Not refreshed" in (tmp_path / "v.md").read_text(encoding="utf-8")


def test_no_refresh_at_all_is_none_and_unchanged_snapshots_pass_safety() -> None:
    pre = _snapshot()
    post = copy.deepcopy(pre)
    post["captured_at"] = "2026-12-04 10:00:00.000000"
    verdict = evidence.compare(pre, post)
    assert (verdict["safety_verdict"], verdict["refresh_verdict"], verdict["overdue_after"]) == ("PASS", "NONE", 2)
