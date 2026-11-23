"""VectorStoreInspector conformance: the read-only Qdrant adapter and the fake behave alike."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError
from cii.platform.vectorstore.base import VectorStoreInspector
from cii.platform.vectorstore.qdrant import QdrantReadOnlyClient, inspect_collection
from tests.fakes.qdrant_http import fixture_server, qdrant_config
from tests.fakes.vectorstore import FakeVectorStoreInspector
from tests.helpers import valid_collection_result


def qdrant() -> VectorStoreInspector:
    handler, _ = fixture_server(status={"/collections/cii_absent": 404})
    return QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(handler))


IMPLEMENTATIONS: list[tuple[str, Callable[[], VectorStoreInspector]]] = [
    ("qdrant_rest", qdrant),
    ("fake", lambda: FakeVectorStoreInspector(
        collections={"cii_dev_v1": valid_collection_result()})),
]


@pytest.fixture(params=IMPLEMENTATIONS, ids=[impl[0] for impl in IMPLEMENTATIONS])
def inspector(request: pytest.FixtureRequest) -> VectorStoreInspector:
    return request.param[1]()


def test_reports_version_and_a_compliant_collection(inspector: VectorStoreInspector) -> None:
    assert isinstance(inspector, VectorStoreInspector)
    assert inspector.server_version() == "1.20.2"
    inspection = inspect_collection(inspector, "cii_dev_v1")
    assert inspection.ok, inspection.failures


def test_missing_collection_is_index_not_ready(inspector: VectorStoreInspector) -> None:
    with pytest.raises(IndexingError) as caught:
        inspector.collection_info("cii_absent")
    assert caught.value.code is ErrorCode.INDEX_NOT_READY
    assert caught.value.retryable is False
    assert caught.value.details["failure"] == "collection_missing"
