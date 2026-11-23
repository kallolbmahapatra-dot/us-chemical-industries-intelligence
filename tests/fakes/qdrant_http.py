"""Qdrant REST double for ``httpx.MockTransport``, serving the synthetic 1.20.x fixtures."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from cii.platform.vectorstore.qdrant import QdrantConfig
from tests.helpers import QDRANT_TEST_KEY, load_qdrant_fixture

Handler = Callable[[httpx.Request], httpx.Response]
UPSTREAM_SECRET_BODY = "qdrant-upstream-detail-must-not-leak"


def qdrant_config(**overrides: Any) -> QdrantConfig:
    values: dict[str, Any] = {
        "url": "https://cluster.example.test:6333",
        "api_key": QDRANT_TEST_KEY,
        "collection": "cii_dev_v1",
        "timeout_s": 5.0,
    }
    values.update(overrides)
    return QdrantConfig(**values)


def fixture_server(
    *, root: Any = None, collection: Any = None, status: dict[str, int] | None = None
) -> tuple[Handler, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    root = root if root is not None else load_qdrant_fixture("synthetic_root_v1_20_2.json")
    collection = (
        collection
        if collection is not None
        else load_qdrant_fixture("synthetic_collection_cii_dev_v1_rest.json")
    )
    status = status or {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        code = status.get(path, 200)
        body = root if path == "/" else collection
        if code != 200:
            return httpx.Response(code, text=UPSTREAM_SECRET_BODY)
        return httpx.Response(200, json=body)

    return handler, seen
