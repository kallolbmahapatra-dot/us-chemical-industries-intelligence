"""The visitor's address reaches the API so limits apply per visitor, never as free-form text."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from api_contract.routes import BY_ID
from app.api import visitor_address
from app.api.http_backend import HttpBackend
from app.api.mock import MockBackend
from app.config import UiConfigError, load_settings
from tests.ui_support import FakeClock


@pytest.fixture(autouse=True)
def _clean() -> None:
    visitor_address.bind(None)


@pytest.mark.parametrize(
    ("header", "hops", "expected"),
    [
        ("203.0.113.7", 1, "203.0.113.7"),
        ("198.51.100.9, 203.0.113.7", 1, "203.0.113.7"),  # a client-supplied left entry is ignored
        ("198.51.100.9, 203.0.113.7, 10.0.0.1", 2, "203.0.113.7"),
        ("2001:db8::1", 1, "2001:db8::1"),
        ("203.0.113.7", 2, None),  # fewer entries than trusted hops
        ("not-an-address", 1, None),  # never forward free-form text
        ("203.0.113.7\r\nX-Evil: 1", 1, None),
        ("203.0.113.7", 0, None),  # off
        ("", 1, None),
        (None, 1, None),
    ],
)
def test_the_address_is_taken_from_the_right_and_validated(header: str | None, hops: int, expected: str | None) -> None:
    assert visitor_address.visitor_address(header, hops) == expected


def test_headers_are_matched_case_insensitively() -> None:
    assert visitor_address.bind_from_headers({"x-forwarded-for": "203.0.113.7"}, 1) == "203.0.113.7"
    assert visitor_address.current() == "203.0.113.7"
    assert visitor_address.bind_from_headers({}, 1) is None and visitor_address.current() is None


def test_each_script_run_thread_has_its_own_address() -> None:
    seen: dict[str, str | None] = {}

    def run(name: str, address: str) -> None:
        visitor_address.bind(address)
        threading.Event().wait(0.05)
        seen[name] = visitor_address.current()

    threads = [threading.Thread(target=run, args=(n, a)) for n, a in (("a", "203.0.113.1"), ("b", "203.0.113.2"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert seen == {"a": "203.0.113.1", "b": "203.0.113.2"}
    assert visitor_address.current() is None  # the main thread never saw either


def _health_json() -> dict:
    return json.loads(MockBackend(clock=FakeClock()).execute(BY_ID["getHealth"]).model_dump_json())


def test_the_http_backend_forwards_the_bound_address_and_otherwise_nothing() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.headers))
        return httpx.Response(200, json=_health_json())

    backend = HttpBackend("http://127.0.0.1:8000", transport=httpx.MockTransport(handler))
    backend.execute(BY_ID["getHealth"])
    visitor_address.bind("203.0.113.7")
    backend.execute(BY_ID["getHealth"])
    assert "x-forwarded-for" not in seen[0]
    assert seen[1]["x-forwarded-for"] == "203.0.113.7"


def test_the_hop_setting_is_validated_and_defaults_to_off() -> None:
    assert load_settings({}).trusted_proxy_hops == 0
    assert load_settings({"CII_UI_TRUSTED_PROXY_HOPS": "2"}).trusted_proxy_hops == 2
    for bad in ("-1", "6", "x", "1.5"):
        with pytest.raises(UiConfigError):
            load_settings({"CII_UI_TRUSTED_PROXY_HOPS": bad})


def test_the_diagnostic_counts_entries_and_never_returns_an_address() -> None:
    count = visitor_address.forwarded_entry_count
    assert count({}) == 0 and count({"X-Forwarded-For": ""}) == 0
    assert count({"x-forwarded-for": "203.0.113.7"}) == 1
    assert count({"X-Forwarded-For": "198.51.100.9, 203.0.113.7 , 10.0.0.1"}) == 3
    assert isinstance(count({"X-Forwarded-For": "203.0.113.7"}), int)


def test_the_diagnostic_setting_is_off_by_default_and_validated() -> None:
    assert load_settings({}).diagnose_forwarded_for is False
    assert load_settings({"CII_UI_DIAGNOSE_FORWARDED_FOR": "TRUE"}).diagnose_forwarded_for is True
    with pytest.raises(UiConfigError):
        load_settings({"CII_UI_DIAGNOSE_FORWARDED_FOR": "yes"})
