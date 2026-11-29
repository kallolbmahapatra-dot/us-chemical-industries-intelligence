"""The local census harness (tools/local_census.py): its stand-ins behave like the doubles they replace.

The harness is the evidence path for the coverage reports and the local end-to-end workflows, so the
two pieces of logic it adds are pinned here: the indexed Qdrant stand-in must rank exactly like the
test double whose API it serves, and the SEC transport must replay the census ZIP and simulate an
archive outage without touching any other request. Nothing leaves the process.
"""

from __future__ import annotations

import importlib.util
import json
import math
import random
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from cii.cli import bootstrap
from tests.fakes.qdrant_search import BASE_URL, FakeQdrantServer
from tests.helpers import REPO_ROOT

_SPEC = importlib.util.spec_from_file_location("local_census", REPO_ROOT / "tools" / "local_census.py")
assert _SPEC is not None and _SPEC.loader is not None
local_census = importlib.util.module_from_spec(_SPEC)
sys.modules.setdefault("local_census", local_census)
_SPEC.loader.exec_module(local_census)

WORDS = [
    "chlorine", "caustic", "soda", "ethylene", "polyethylene", "titanium", "dioxide", "pigment", "fertilizer",
    "ammonia", "nitrogen", "potash", "coatings", "resin", "epoxy", "solvent", "surfactant", "lithium", "bromine",
    "helium", "hydrogen", "tariff", "remediation", "emissions", "permit",
]


def _vector(rng: random.Random, size: int) -> list[float]:
    values = [rng.uniform(-1, 1) for _ in range(size)]
    norm = math.sqrt(sum(v * v for v in values))
    return [v / norm for v in values]


def _fill(server: FakeQdrantServer, *, multivector: bool, points: int = 60, size: int = 16) -> None:
    rng = random.Random(7)
    server.create_raw_collection("c", multivector=multivector, size=size)
    for n in range(points):
        text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(5, 40)))
        payload = {"lexical_text": text, "issuer_id": f"issuer-{n % 6}", "fiscal_year": 2024 + n % 3, "doc_status": "active"}
        rows = [_vector(rng, size) for _ in range(rng.randint(1, 3))]
        server.put_raw_point("c", f"{n:04d}", payload, rows if multivector else rows[0])


def _query(server: FakeQdrantServer, body: dict[str, Any]) -> list[tuple[str, float]]:
    request = httpx.Request("POST", f"{BASE_URL}/collections/c/points/query", content=json.dumps(body).encode())
    response = server.handler(request)
    assert response.status_code == 200, response.text
    return [(p["id"], p["score"]) for p in response.json()["result"]["points"]]


def _same(left: list[tuple[str, float]], right: list[tuple[str, float]]) -> None:
    assert [p for p, _ in left] == [p for p, _ in right]
    for (_, a), (_, b) in zip(left, right, strict=True):
        assert a == pytest.approx(b, rel=1e-5, abs=1e-6)


@pytest.mark.parametrize("multivector", [False, True])
def test_the_indexed_stand_in_ranks_exactly_like_the_test_double(multivector: bool) -> None:
    pytest.importorskip("numpy")
    reference, fast = FakeQdrantServer(), local_census.LocalQdrant()
    for server in (reference, fast):
        _fill(server, multivector=multivector)
    rng = random.Random(11)
    filters = [
        None,
        {"must": [{"key": "issuer_id", "match": {"any": ["issuer-1", "issuer-4"]}}]},
        {"must": [{"key": "fiscal_year", "range": {"gte": 2025}}, {"key": "doc_status", "match": {"value": "active"}}]},
        {"must": [{"key": "issuer_id", "match": {"value": "nobody"}}]},  # nothing matches
    ]
    for query_filter in filters:
        dense = [_vector(rng, 16) for _ in range(2)] if multivector else _vector(rng, 16)
        body = {"query": dense, "using": "dense", "limit": 15, "filter": query_filter}
        _same(_query(fast, body), _query(reference, body))
        for text in ("titanium dioxide pigment", "ammonia nitrogen fertilizers", "nothing-in-the-corpus"):
            lexical = {
                "query": {"text": {"query": text, "scoring": {"bm25": {"k": 1.2, "b": 0.75}}}},
                "using": "lexical_text", "limit": 15, "filter": query_filter,
            }
            _same(_query(fast, lexical), _query(reference, lexical))


def test_the_stand_in_sees_points_added_after_a_query_and_keeps_no_requests() -> None:
    pytest.importorskip("numpy")
    fast = local_census.LocalQdrant()
    _fill(fast, multivector=False, points=5)
    lexical = {"query": {"text": {"query": "zeolite", "scoring": {"bm25": {"k": 1.2, "b": 0.75}}}}, "using": "lexical_text", "limit": 5}
    assert _query(fast, lexical) == []
    fast.put_raw_point("c", "9999", {"lexical_text": "zeolite catalyst"}, [1.0] + [0.0] * 15)
    assert [p for p, _ in _query(fast, lexical)] == ["9999"]  # the cached index follows the collection
    assert fast.requests == []  # a census-sized build must not retain every request body


def test_the_stand_in_survives_a_save_and_load(tmp_path: Path) -> None:
    pytest.importorskip("numpy")
    built = local_census.LocalQdrant()
    _fill(built, multivector=True, points=12)
    built.save(tmp_path / "store.pickle")
    loaded = local_census.LocalQdrant()
    assert loaded.load(tmp_path / "store.pickle") and not loaded.load(tmp_path / "missing.pickle")
    body = {"query": [[1.0] + [0.0] * 15], "using": "dense", "limit": 12}
    _same(_query(loaded, body), _query(built, body))


def test_the_sec_transport_replays_the_census_zip_and_simulates_an_archive_outage(tmp_path: Path) -> None:
    census = tmp_path / "submissions.zip"
    census.write_bytes(b"PK" + b"\x00" * 4096)
    transport = local_census.SecTransport(census, archive_outage=True)
    try:
        replayed = transport.handle_request(httpx.Request("GET", f"https://www.sec.gov{local_census.BULK_PATH}"))
        assert replayed.status_code == 200 and replayed.headers["content-type"] == "application/zip"
        assert replayed.read() == census.read_bytes()
        outage = transport.handle_request(
            httpx.Request("GET", "https://www.sec.gov/Archives/edgar/data/1026655/000102665526000009/cmt-20251231.htm")
        )
        assert outage.status_code == 503  # the application's SEC client sees a retryable failure
    finally:
        transport.close()


def test_the_harness_refuses_a_remote_database_and_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CII_LOCAL_DB_ADMIN_URL", "postgresql://postgres@db.example.com:5432/postgres")
    with pytest.raises(SystemExit):
        local_census._admin_url()
    monkeypatch.setenv("CII_LOCAL_DB_ADMIN_URL", "postgresql://postgres@127.0.0.1:5432/postgres")
    monkeypatch.setenv("CII_ENVIRONMENT", "production")
    with pytest.raises(SystemExit):
        local_census._admin_url()
    monkeypatch.setenv("CII_ENVIRONMENT", "local")
    assert local_census._admin_url().host == "127.0.0.1"


def test_the_harness_runs_with_the_production_planner_settings() -> None:
    env = local_census.settings_env(Path("/tmp/work"))
    deploy = (REPO_ROOT / "deploy" / "render.yaml").read_text(encoding="utf-8")
    assert env["CII_DENSE_UNIT_TOKEN_BUDGET"] == "480" and 'value: "480"' in deploy
    assert env["CII_DENSE_LAYOUT"] == "multivector_maxsim" and "value: multivector_maxsim" in deploy
    assert env["CII_BGE_TOKENIZER_SHA256"] in deploy  # the same pinned tokenizer as production
    assert env["CII_ENVIRONMENT"] == "local"


def test_review_decisions_can_be_imported_without_a_discovery_run(tmp_path: Path) -> None:
    """``import_classification_reviews``: only catalogued issuers are imported, and it is idempotent."""
    from cii.app_services.composition import build_application
    from tests.e2e_offline import scenario

    providers = scenario.providers(tmp_path, candidate_ciks=(scenario.CIK,))
    app = build_application(scenario.settings(tmp_path / "work"), overrides=providers.overrides(None))
    try:
        scenario.run_pipeline(app)
        before = len(app.catalogue_repo.list_decisions(scenario.ISSUER_ID))
        report = bootstrap.import_classification_reviews(app)  # no committed row is for the synthetic issuer
        assert report.errors == []
        assert len(app.catalogue_repo.list_decisions(scenario.ISSUER_ID)) == before
    finally:
        app.close()
