from __future__ import annotations

import json
import unittest
from typing import Self
from unittest.mock import patch

from cii.config import Settings
from cii.preflight import (
    _MAX_PREFLIGHT_RESPONSE_BYTES,
    _http_json,
    _NoRedirectHandler,
    check_iit_chat,
    check_qdrant,
    check_sec,
    run_preflight,
)


class FakeResponse:
    def __init__(self, payload: bytes, status: int = 200) -> None:
        self.payload = payload
        self.status = status

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self.payload if size < 0 else self.payload[:size]


def response(payload: object, status: int = 200) -> FakeResponse:
    return FakeResponse(json.dumps(payload).encode("utf-8"), status)


BASE_ENV = {
    "CII_SEC_USER_AGENT_ORG": "Chemical Industries Intelligence (CII)",
    "CII_SEC_USER_AGENT_EMAIL": "cii-test@example.com",
}


def valid_collection_info() -> dict:
    return {
        "status": "ok",
        "result": {
            "config": {
                "params": {
                    "vectors": {
                        "dense": {"size": 384, "distance": "Cosine"},
                    },
                },
            },
            "payload_schema": {
                "lexical_text": {
                    "data_type": "text",
                    "params": {
                        "text": {
                            "tokenizer": "word",
                            "lowercase": True,
                            "phrase_matching": True,
                            "scoring": {"type": "bm25"},
                        },
                    },
                },
                **{
                    field: {"data_type": "keyword"}
                    for field in (
                        "chunk_id",
                        "cik",
                        "accession_number",
                        "form",
                        "section",
                        "document_status",
                    )
                },
                "filing_date": {"data_type": "datetime"},
                "report_period_end": {"data_type": "datetime"},
            },
        },
    }


class PreflightTests(unittest.TestCase):
    def qdrant_settings(self) -> Settings:
        return Settings.from_env({
            **BASE_ENV,
            "CII_QDRANT_URL": "https://qdrant.example.test",
            "CII_QDRANT_API_KEY": "do-not-print-this",
            "CII_QDRANT_COLLECTION": "cii_dev_v1",
        })

    def qdrant_results(self, collection: dict) -> list:
        replies = iter([
            response({"status": "ok", "result": {"collections": []}}),
            response(collection),
        ])
        return check_qdrant(self.qdrant_settings(), opener=lambda *_a, **_k: next(replies))

    def test_iit_model_and_tls_check_uses_configured_model(self) -> None:
        env = {
            **BASE_ENV,
            "CII_IIT_API_KEY": "do-not-print-this",
            "CII_IIT_CA_BUNDLE_PATH": "/local/test-ca.crt",
        }
        settings = Settings.from_env(env)
        opener = lambda *_args, **_kwargs: response({"data": [{"id": "Qwen/Qwen3-8B"}]})
        with patch("cii.preflight.ssl.create_default_context"):
            results = check_iit_chat(settings, opener=opener)
        self.assertEqual([item.status for item in results], ["pass", "pass"])
        self.assertNotIn("do-not-print-this", repr(results))

    def test_iit_missing_credentials_are_skipped_without_network_call(self) -> None:
        settings = Settings.from_env(BASE_ENV)
        results = check_iit_chat(settings, opener=lambda *_a, **_k: self.fail("network called"))
        self.assertEqual(results[0].status, "skipped")
        self.assertIn("CII_IIT_API_KEY", results[0].detail)

    def test_qdrant_passes_only_when_dense_bm25_and_required_filter_indexes_match(self) -> None:
        results = self.qdrant_results(valid_collection_info())
        self.assertEqual([item.status for item in results], ["pass", "pass"])
        self.assertIn("required metadata indexes", results[1].detail)
        self.assertNotIn("do-not-print-this", repr(results))

    def test_qdrant_rejects_text_index_without_bm25_scoring(self) -> None:
        collection = valid_collection_info()
        collection["result"]["payload_schema"]["lexical_text"]["params"]["text"].pop("scoring")
        results = self.qdrant_results(collection)
        self.assertEqual(results[1].status, "fail")
        self.assertIn("BM25 scoring", results[1].detail)

    def test_qdrant_rejects_wrong_text_index_parameters(self) -> None:
        collection = valid_collection_info()
        params = collection["result"]["payload_schema"]["lexical_text"]["params"]["text"]
        params["tokenizer"] = "whitespace"
        params["lowercase"] = False
        params["phrase_matching"] = False
        results = self.qdrant_results(collection)
        self.assertEqual(results[1].status, "fail")
        self.assertIn("tokenizer must be word", results[1].detail)
        self.assertIn("lowercase normalization", results[1].detail)
        self.assertIn("phrase matching", results[1].detail)

    def test_qdrant_rejects_wrong_dense_distance(self) -> None:
        collection = valid_collection_info()
        collection["result"]["config"]["params"]["vectors"]["dense"]["distance"] = "Dot"
        results = self.qdrant_results(collection)
        self.assertEqual(results[1].status, "fail")
        self.assertIn("distance must be Cosine", results[1].detail)

    def test_qdrant_fails_when_required_metadata_index_is_missing_or_wrong_type(self) -> None:
        collection = valid_collection_info()
        schema = collection["result"]["payload_schema"]
        schema.pop("cik")
        schema["filing_date"] = {"data_type": "keyword"}
        results = self.qdrant_results(collection)
        self.assertEqual(results[1].status, "fail")
        self.assertIn("required keyword index is missing: cik", results[1].detail)
        self.assertIn("must have data_type datetime", results[1].detail)

    def test_qdrant_warns_when_optional_report_period_index_is_absent(self) -> None:
        collection = valid_collection_info()
        collection["result"]["payload_schema"].pop("report_period_end")
        results = self.qdrant_results(collection)
        self.assertEqual(results[1].status, "warn")
        self.assertIn("optional report_period_end", results[1].detail)

    def test_qdrant_does_not_accept_verbatim_text_index_as_lexical_index(self) -> None:
        collection = valid_collection_info()
        schema = collection["result"]["payload_schema"]
        schema["text"] = schema.pop("lexical_text")
        results = self.qdrant_results(collection)
        self.assertEqual(results[1].status, "fail")
        self.assertIn("lexical_text", results[1].detail)

    def test_missing_qdrant_credentials_are_skipped(self) -> None:
        settings = Settings.from_env(BASE_ENV)
        results = check_qdrant(settings, opener=lambda *_a, **_k: self.fail("network called"))
        self.assertEqual(results[0].status, "skipped")

    def test_sec_checks_send_configured_user_agent(self) -> None:
        settings = Settings.from_env(BASE_ENV)
        seen_headers: list[dict[str, str]] = []
        replies = iter([
            FakeResponse(b"<html>SEC</html>"),
            response({"cik": 320193, "name": "Apple Inc."}),
        ])

        def opener(request, **_kwargs):
            seen_headers.append(dict(request.header_items()))
            return next(replies)

        results = check_sec(settings, opener=opener)
        self.assertEqual([item.status for item in results], ["pass", "pass"])
        self.assertTrue(all(
            headers.get("User-agent") == settings.sec_user_agent
            for headers in seen_headers
        ))

    def test_preflight_redirect_handler_refuses_redirect_targets(self) -> None:
        import urllib.request

        handler = _NoRedirectHandler()
        request = urllib.request.Request("https://provider.example.test/")
        self.assertIsNone(
            handler.redirect_request(request, None, 302, "Found", {}, "https://attacker.example.test/")
        )

    def test_preflight_rejects_oversized_response_body(self) -> None:
        oversized = FakeResponse(b"x" * (_MAX_PREFLIGHT_RESPONSE_BYTES + 1))
        with self.assertRaisesRegex(RuntimeError, "response too large"):
            _http_json(
                "https://provider.example.test/",
                opener=lambda *_args, **_kwargs: oversized,
            )

    def test_full_report_counts_skipped_optional_providers(self) -> None:
        settings = Settings.from_env(BASE_ENV)
        replies = iter([
            FakeResponse(b"<html>SEC</html>"),
            response({"cik": 320193}),
        ])
        report = run_preflight(settings, opener=lambda *_a, **_k: next(replies))
        self.assertEqual(report["summary"]["pass"], 2)
        self.assertEqual(report["summary"]["skipped"], 2)
        self.assertEqual(report["summary"]["fail"], 0)


if __name__ == "__main__":
    unittest.main()
