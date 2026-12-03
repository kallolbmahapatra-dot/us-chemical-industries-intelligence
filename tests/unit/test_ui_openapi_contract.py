"""docs/api/cii-api-v1.yaml is generated from the route table and models; these tests fail if it drifts, and prove
that what the mock backend (and so the UI) sends and expects satisfies the documented JSON Schemas."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from api_contract.models import (
    ComparisonRequest,
    FilingFilters,
    IssuerFilters,
    ResearchRequest,
    SeriesRequest,
)
from api_contract.openapi import build_document
from api_contract.routes import API_VERSION, BASE_PATH, OPERATIONS
from app.api.client import VisitorSession
from tests.ui_support import REPO_ROOT, make_client

YAML_PATH = REPO_ROOT / "docs" / "api" / "cii-api-v1.yaml"


@pytest.fixture(scope="module")
def doc() -> dict:
    return yaml.safe_load(YAML_PATH.read_text(encoding="utf-8"))


def test_committed_yaml_matches_the_generator(doc):
    import importlib.util

    spec = importlib.util.spec_from_file_location("export_openapi", Path(REPO_ROOT / "tools" / "export_openapi.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    assert YAML_PATH.read_text(encoding="utf-8") == module.render(), "run: python tools/export_openapi.py"
    assert doc == json.loads(json.dumps(build_document()))


def test_document_is_a_valid_openapi_31_structure(doc):
    assert doc["openapi"].startswith("3.1") and doc["info"]["version"] == API_VERSION == "1.4.0" and doc["servers"][0]["url"] == BASE_PATH
    seen_ids = set()
    for item in doc["paths"].values():
        for method, op in item.items():
            assert method in ("get", "post") and op["operationId"] not in seen_ids
            seen_ids.add(op["operationId"])
            assert op["summary"] and op["description"] and op["responses"]
            for p in op.get("parameters", []):
                if "$ref" not in p:
                    assert p["in"] in ("path", "query", "header") and (p["in"] != "path" or p["required"])
            for code, resp in op["responses"].items():
                assert code.isdigit() and resp["description"]
    assert seen_ids == {op.operation_id for op in OPERATIONS}
    # every $ref resolves
    schemas = doc["components"]["schemas"]

    def refs(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "$ref":
                    yield v
                else:
                    yield from refs(v)
        elif isinstance(node, list):
            for v in node:
                yield from refs(v)

    for ref in refs(doc):
        kind, name = ref.split("/")[-2:]
        assert (schemas if kind == "schemas" else doc["components"]["parameters"]).get(name) is not None, ref


def test_every_schema_is_valid_json_schema_2020_12(doc):
    for schema in doc["components"]["schemas"].values():
        jsonschema.Draft202012Validator.check_schema(schema)


def test_no_secret_or_provider_detail_appears_in_the_contract(doc):
    text = YAML_PATH.read_text(encoding="utf-8").lower()
    for forbidden in ("api_key", "apikey", "password", "secret_key", "103.42.50", ":1034", ":1035", "qdrant.io", "supabase.co", "ca_bundle", "connection_string"):
        assert forbidden not in text, forbidden


def _validator(doc, name):
    root = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$ref": f"#/components/schemas/{name}", "components": doc["components"]}
    return jsonschema.Draft202012Validator(root)


def _dump(model) -> dict:
    return json.loads(model.model_dump_json())


def test_mock_responses_satisfy_the_documented_response_schemas(doc):
    client, mock, _ = make_client(progress_polls=0)
    visitor = VisitorSession()
    client.accept_advisory(visitor, client.get_advisory().data.version)
    from api_contract.routes import BY_ID

    def call(op_id, **kw):
        return mock.execute(BY_ID[op_id], **kw)

    responses = {
        "getHealth": call("getHealth"), "getCapabilities": call("getCapabilities"), "getSystemStatus": call("getSystemStatus"),
        "getDashboard": call("getDashboard"), "getAdvisory": call("getAdvisory"), "listIssuers": call("listIssuers", query=IssuerFilters()),
        "getCatalogueFacets": call("getCatalogueFacets"), "getIssuer": call("getIssuer", path_params={"cik": "0099000101"}),
        "listFilings": call("listFilings", query=FilingFilters(limit=20)), "listMetrics": call("listMetrics"),
        "compareIssuers": call("compareIssuers", body=ComparisonRequest(ciks=["0099000101", "0099000116"], metric_ids=["revenue", "total_debt_v1"])),
        "getFinancialSeries": call("getFinancialSeries", body=SeriesRequest(cik="0099000114", metric_ids=["total_debt_v1", "revenue"])),
    }
    tenk = client.list_filings(FilingFilters(cik=["0099000101"], form=["10-K"])).data.items[0]
    responses["getFiling"] = call("getFiling", path_params={"cik": "0099000101", "accession": tenk.accession})
    responses["getSectionExcerpt"] = call("getSectionExcerpt", path_params={"cik": "0099000101", "accession": tenk.accession, "section_id": "item_1a"})
    run = client.run_research(visitor, ResearchRequest(question="margins", selected_ciks=["0099000101"]), sleep=lambda s: None)
    responses["getResearchQuery"] = call("getResearchQuery", path_params={"query_id": run.state.query_id}, session_id=visitor.session_id)
    responses["listTraces"] = call("listTraces", session_id=visitor.session_id)
    responses["getTrace"] = call("getTrace", path_params={"query_id": run.state.query_id}, session_id=visitor.session_id)
    accepted = mock.execute(BY_ID["submitResearchQuery"], body=ResearchRequest(question="x", selected_ciks=["0099000101"]), session_id=visitor.session_id)
    responses["submitResearchQuery"] = accepted
    sess = mock.execute(BY_ID["createSession"], body=__import__("api_contract.models", fromlist=["x"]).SessionCreateRequest())
    responses["createSession"] = sess
    responses["acceptAdvisory"] = mock.execute(
        BY_ID["acceptAdvisory"], session_id=sess.data.session_id,
        body=__import__("api_contract.models", fromlist=["x"]).AdvisoryAcceptanceRequest(advisory_version=sess.data.advisory_version, accepted=True),
    )
    assert set(responses) == {op.operation_id for op in OPERATIONS}, "every operation is conformance-checked"
    for op in OPERATIONS:
        errors = list(_validator(doc, op.response.__name__).iter_errors(_dump(responses[op.operation_id])))
        assert not errors, (op.operation_id, [e.message for e in errors[:3]])


def test_requests_the_ui_builds_satisfy_the_documented_request_schemas(doc):
    from datetime import date

    from api_contract.models import ResearchFilters

    req = ResearchRequest(
        question="q", selected_ciks=["0099000101"], scope="industry",
        filters=ResearchFilters(filed_from=date(2026, 1, 1), fiscal_years=[2025], forms=["10-K"]), mode="standard",
    )
    assert not list(_validator(doc, "ResearchRequest").iter_errors(_dump(req)))
    cmp_ = ComparisonRequest(ciks=["0099000101", "0099000102"], metric_ids=["revenue"])
    assert not list(_validator(doc, "ComparisonRequest").iter_errors(_dump(cmp_)))
    assert not list(_validator(doc, "SeriesRequest").iter_errors(_dump(SeriesRequest(cik="0099000101", metric_ids=["revenue"]))))


def test_the_schema_rejects_what_the_ui_models_reject(doc):
    bad = {"question": "", "selected_ciks": ["12"], "scope": "everything"}
    assert list(_validator(doc, "ResearchRequest").iter_errors(bad))
    with pytest.raises(ValueError):
        ResearchRequest(question="", selected_ciks=["12"])


def test_documented_query_parameters_match_the_model_fields(doc):
    params = {p["name"] for p in doc["paths"]["/issuers"]["get"]["parameters"] if "name" in p}
    assert params == set(IssuerFilters.model_fields)
    arr = next(p for p in doc["paths"]["/issuers"]["get"]["parameters"] if p.get("name") == "classification")
    assert arr["explode"] is True and arr["style"] == "form"
    assert {p["name"] for p in doc["paths"]["/filings"]["get"]["parameters"] if "name" in p} == set(FilingFilters.model_fields)


def test_session_header_is_declared_exactly_on_session_operations(doc):
    flagged = {
        op["operationId"]
        for item in doc["paths"].values()
        for op in item.values()
        if any(p.get("$ref") == "#/components/parameters/SessionHeader" for p in op.get("parameters", []))
    }
    assert flagged == {op.operation_id for op in OPERATIONS if op.needs_session}


def test_no_path_query_or_url_carries_the_session_token(doc):
    """ADR-0018: the bearer session token travels only in the X-CII-Session header."""
    for path, item in doc["paths"].items():
        assert "session_id" not in path and "{session" not in path, path
        for op in item.values():
            for param in op.get("parameters", []):
                if "$ref" in param:
                    continue
                assert param["in"] in ("path", "query"), param
                assert "session" not in param["name"].lower(), (path, param["name"])
    accept = doc["paths"]["/sessions/current/advisory-acceptance"]["post"]
    assert {"$ref": "#/components/parameters/SessionHeader"} in accept["parameters"]

