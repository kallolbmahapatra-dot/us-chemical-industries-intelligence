"""A second synthetic issuer for the full-application tests, derived from the first at test time.

Comparison (two or more issuers) and the D-04 research context need more than the one issuer of
``tests/e2e_offline/scenario.py``. Rather than faking the finance or catalogue layers, this module
derives a second complete issuer from the same synthetic fixtures: every occurrence of the first
issuer's CIK and accession prefix is rewritten to ``CIK2``, its name to ``NAME2``, and its Company
Facts values are scaled by ``SCALE`` so its metrics differ. Only the 10-K and 10-Q are kept, so the
second issuer has no co-registrant or agent-filed filing. Everything stays synthetic.
"""

from __future__ import annotations

import copy
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from cii.app_services.composition import Application
from cii.contracts.enums import IndexPurpose, PublishedTier, StageStatus
from cii.contracts.ids import issuer_id_for
from cii.contracts.indexing import IndexScope, IndexSpec
from cii.contracts.issuer import DiscoverySource
from tests.e2e_offline.scenario import (
    CHUNKER_ID,
    CIK,
    INDEX_ID,
    INGESTION_FIXTURES,
    TENK,
    TENQ,
    companyfacts,
)
from tests.fakes.sec import FakeSecServer, fixture_bytes, fixture_json, ok, ok_json

CIK2 = "0009990003"
ISSUER2_ID = issuer_id_for(CIK2)
NAME2 = "SYNTHETIC COATINGS INC"
TENK2 = TENK.replace(CIK, CIK2)
TENQ2 = TENQ.replace(CIK, CIK2)
SCALE = Decimal("0.5")
_SHORT1, _SHORT2 = CIK.lstrip("0"), CIK2.lstrip("0")  # archive directories use the unpadded CIK


def _rewrite_text(text: str) -> str:
    return (
        text.replace(CIK, CIK2)
        .replace(_SHORT1, _SHORT2)
        .replace("SYNTHETIC POLYMERS CORP", NAME2)
        .replace("Synthetic Polymers Corp", "Synthetic Coatings Inc")
    )


def submissions2() -> dict[str, Any]:
    doc = copy.deepcopy(fixture_json(f"submissions_CIK{CIK}.json"))
    recent = doc["filings"]["recent"]
    keep = [i for i, accession in enumerate(recent["accessionNumber"]) if accession in (TENK, TENQ)]
    doc["filings"]["recent"] = {key: [values[i] for i in keep] for key, values in recent.items()}
    doc["filings"]["files"] = []
    doc["formerNames"] = []
    doc["tickers"] = ["SYNC"]
    doc["exchanges"] = ["NYSE"]
    return json.loads(_rewrite_text(json.dumps(doc)))


def companyfacts2() -> dict[str, Any]:
    doc = companyfacts()
    for taxonomy in doc["facts"].values():
        for concept in taxonomy.values():
            for unit, facts in concept["units"].items():
                for fact in facts:
                    if unit == "USD" and isinstance(fact.get("val"), int):
                        fact["val"] = int(Decimal(fact["val"]) * SCALE)
    return json.loads(_rewrite_text(json.dumps(doc)))


def add_second_issuer(server: FakeSecServer) -> None:
    server.add(f"/submissions/CIK{CIK2}.json", ok_json(submissions2()))
    server.add(f"/api/xbrl/companyfacts/CIK{CIK2}.json", ok_json(companyfacts2()))
    for accession, document, source in (
        (TENK, "syn-20251231.htm", "synthetic_10k.htm"),
        (TENQ, "syn-20260331.htm", "synthetic_10q.htm"),
    ):
        accession2 = accession.replace(CIK, CIK2)
        directory = f"/Archives/edgar/data/{_SHORT2}/{accession2.replace('-', '')}"
        headers = fixture_bytes(f"{accession}-index-headers.html").decode("utf-8")
        server.add(f"{directory}/{accession2}-index-headers.html", ok(_rewrite_text(headers).encode("utf-8")))
        body = (INGESTION_FIXTURES / source).read_text(encoding="utf-8")
        server.add(f"{directory}/{document}", ok(_rewrite_text(body).encode("utf-8")))


def run_two_issuer_pipeline(app: Application) -> None:
    """Discovery, availability, ingestion and one serving index over both issuers' 10-Ks."""
    from cii.contracts.enums import DiscoverySourceKind

    summary = app.discovery.run_discovery(DiscoverySource(kind=DiscoverySourceKind.submissions_api))
    assert summary.counts["candidates"] == 2, summary.counts
    tenks = []
    for issuer_id, accession in ((issuer_id_for(CIK), TENK), (ISSUER2_ID, TENK2)):
        result = app.availability.evaluate(issuer_id, download_test=True)
        assert result.published_tier is PublishedTier.A, (accession, result.failure_reasons)
        tenk = app.filings.get_filing(accession)
        outcome = app.ingestion.ingest_filing(tenk.filing_id)
        assert outcome.error_code is None, (accession, outcome.error_code)
        tenks.append(tenk.filing_id)
    service = app.index_service
    assert service is not None
    service.create_index(
        IndexSpec(
            index_id=INDEX_ID,
            purpose=IndexPurpose.serving,
            chunker_id=CHUNKER_ID,
            embedding_model_id="BAAI/bge-small-en-v1.5",
            embedding_dim=384,
            embedding_canary_hash="a" * 64,
            lexical_config={"tokenizer": "word", "stemmer": "snowball_english", "k": 1.2, "b": 0.75},
        )
    )
    service.enqueue_work_items(INDEX_ID, tenks)
    built = service.build(INDEX_ID, IndexScope())
    assert built.failed == 0 and built.pending == 0
    assert service.verify(INDEX_ID).ok
    service.activate(INDEX_ID)
    for accession in (TENK, TENK2):
        assert app.filings.get_filing(accession).stage_status.index is StageStatus.succeeded


__all__ = [
    "CIK2",
    "ISSUER2_ID",
    "NAME2",
    "SCALE",
    "TENK2",
    "TENQ2",
    "add_second_issuer",
    "run_two_issuer_pipeline",
]

_ = Path  # imported for type checkers of callers that pass tmp paths
