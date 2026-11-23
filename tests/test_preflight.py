from __future__ import annotations

import json
import unittest
from typing import Self
from unittest.mock import patch

from cii.config import Settings
from cii.preflight import check_iit_chat, check_qdrant, check_sec, run_preflight


class FakeResponse:
    def __init__(self, payload: bytes, status: int = 200) -> None:
        self.payload = payload
        self.status = status

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.payload


def response(payload: object, status: int = 200) -> FakeResponse:
    return FakeResponse(json.dumps(payload).encode("utf-8"), status)


BASE_ENV = {
    "CII_SEC_USER_AGENT_ORG": "Chemical Industries Intelligence (CII)",
    "CII_SEC_USER_AGENT_EMAIL": "cii-test@example.com",
}


class PreflightTests(unittest.TestCase):
    def test_iit_model_and_tls_check_uses_configured_model(self) -> None:
        env = {
            **BASE_ENV,
            "CII_IIT_API_KEY": "do-not-print-this",
            "CII_IIT_CA_BUNDLE_PATH": "/local/test-ca.crt",
        }
        settings = Settings.from_env(env)
        opener = lambda *_args, **_kwargs: response({
            "data": [{"id": "Qwen/Qwen3-8B"}],
        })

        with patch("cii.preflight.ssl.create_default_context"):
            results = check_iit_chat(settings, opener=opener)

        self.assertEqual([item.status for item in results], ["pass", "pass"])
        self.assertNotIn("do-not-print-this", repr(results))

    def test_iit_missing_credentials_are_skipped_without_network_call(self) -> None:
        settings = Settings.from_env(BASE_ENV)
        results = check_iit_chat(settings, opener=lambda *_a, **_k: self.fail("network called"))

        self.assertEqual(results[0].status, "skipped")
        self.assertIn("CII_IIT_API_KEY", results[0].detail)

    def test_qdrant_checks_auth_and_dense_schema(self) -> None:
        settings = Settings.from_env({
            **BASE_ENV,
            "CII_QDRANT_URL": "https://qdrant.example.test",
            "CII_QDRANT_API_KEY": "do-not-print-this",
            "CII_QDRANT_COLLECTION": "cii_dev_v1",
        })
        replies = iter([
            response({"status": "ok", "result": {"collections": []}}),
            response({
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
                            "params": {"tokenizer": "word"},
                        },
                    },
                },
            }),
        ])
        results = check_qdrant(settings, opener=lambda *_a, **_k: next(replies))

        self.assertEqual([item.status for item in results], ["pass", "pass"])
        self.assertNotIn("do-not-print-this", repr(results))

    def test_qdrant_does_not_accept_verbatim_text_index_as_lexical_index(self) -> None:
        settings = Settings.from_env({
            **BASE_ENV,
            "CII_QDRANT_URL": "https://qdrant.example.test",
            "CII_QDRANT_API_KEY": "do-not-print-this",
            "CII_QDRANT_COLLECTION": "cii_dev_v1",
        })
        replies = iter([
            response({"status": "ok", "result": {"collections": []}}),
            response({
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
                        "text": {
                            "data_type": "text",
                            "params": {"tokenizer": "word"},
                        },
                    },
                },
            }),
        ])

        results = check_qdrant(settings, opener=lambda *_a, **_k: next(replies))

        self.assertEqual([item.status for item in results], ["pass", "warn"])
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
