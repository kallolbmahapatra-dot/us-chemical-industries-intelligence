"""Circuit breaker, cache index, request-log record and policy defaults (G §3; sec_access_policy)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from cii.contracts.enums import SecHost, SecRequestOutcome, SecRequestPurpose
from cii.platform.clock import FixedClock
from cii.sec.breaker import CircuitBreaker
from cii.sec.cache import CacheEntry, InMemorySecCache, JsonFileSecCache
from cii.sec.client import SecClientPolicy
from cii.sec.log import SecRequestRecord
from tests.helpers import REPO_ROOT

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
SHA = "a" * 64


def test_the_breaker_opens_on_403_and_closes_after_ten_minutes() -> None:
    clock = FixedClock(T0)
    opened: list[datetime] = []
    breaker = CircuitBreaker(clock, on_open=opened.append)
    assert not breaker.is_open()
    breaker.record_403()
    assert breaker.open_until() == T0 + timedelta(minutes=10) and opened == [breaker.open_until()]
    clock.advance(timedelta(minutes=9, seconds=59))
    assert breaker.is_open()
    clock.advance(timedelta(seconds=1))
    assert not breaker.is_open()


def test_the_breaker_opens_on_the_second_429_within_sixty_seconds_only() -> None:
    clock = FixedClock(T0)
    breaker = CircuitBreaker(clock)
    assert breaker.record_429() is False
    clock.advance(timedelta(seconds=60))
    assert breaker.record_429() is False  # the first one is exactly 60 s old: outside the window
    clock.advance(timedelta(seconds=59))
    assert breaker.record_429() is True and breaker.is_open()


def _entry(url: str = "https://data.sec.gov/submissions/CIK0000000001.json") -> CacheEntry:
    return CacheEntry(url=url, sha256=SHA, byte_size=3, http_status=200, retrieved_at=T0,
                      validated_at=T0, etag='"e"', last_modified=None, content_type="application/json")


def test_cache_entries_expire_by_validation_time_unless_immutable() -> None:
    entry = _entry()
    assert entry.fresh(T0 + timedelta(hours=11), timedelta(hours=12))
    assert not entry.fresh(T0 + timedelta(hours=12), timedelta(hours=12))
    assert replace(entry, immutable=True).fresh(T0 + timedelta(days=999), timedelta(0))


@pytest.mark.parametrize("factory", ["memory", "file"])
def test_cache_store_touch_and_forget(tmp_path: Path, factory: str) -> None:
    cache = InMemorySecCache() if factory == "memory" else JsonFileSecCache(tmp_path / "c")
    body = tmp_path / "body"
    body.write_bytes(b"abc")
    entry = _entry()
    cache.store(entry, body)
    assert body.exists()  # the caller's file is left alone
    assert cache.get(entry.url) == entry
    stream = cache.open_body(entry)
    assert stream is not None and stream.read() == b"abc"
    stream.close()
    later = T0 + timedelta(hours=1)
    touched = cache.touch(entry.url, later)
    assert touched is not None and touched.validated_at == later and touched.retrieved_at == T0
    cache.forget(entry.url)
    assert cache.get(entry.url) is None and cache.touch(entry.url, later) is None


def test_an_unreadable_file_index_is_an_empty_cache(tmp_path: Path) -> None:
    cache = JsonFileSecCache(tmp_path)
    (tmp_path / "index.json").write_text("{not json")
    assert cache.get("https://data.sec.gov/x") is None
    (tmp_path / "index.json").write_text('{"https://data.sec.gov/x": {"url": 1}}')
    assert cache.get("https://data.sec.gov/x") is None


def test_request_log_records_hold_paths_only() -> None:
    record = SecRequestRecord(requested_at=T0, host=SecHost.www_sec_gov, path="/Archives/x.htm",
                              purpose=SecRequestPurpose.document, attempt=1,
                              outcome=SecRequestOutcome.ok)
    assert record.method.value == "GET"
    for bad_path in ("/x?token=1", "https://www.sec.gov/x", "/x y", "relative"):
        with pytest.raises(ValidationError):
            SecRequestRecord(requested_at=T0, host=SecHost.www_sec_gov, path=bad_path,
                             purpose=SecRequestPurpose.document, attempt=1,
                             outcome=SecRequestOutcome.ok)


def test_client_policy_defaults_match_the_sec_access_policy_file() -> None:
    spec = yaml.safe_load((REPO_ROOT / "config" / "sec_access_policy.v1.1.yaml").read_text())
    policy = SecClientPolicy()
    assert policy.connect_timeout_s == spec["timeouts_seconds"]["connect"]
    assert policy.read_timeout_s == spec["timeouts_seconds"]["read"]
    assert policy.total_timeout_s == spec["timeouts_seconds"]["total_per_request"]
    assert policy.max_attempts == spec["retry"]["max_attempts"]
    assert policy.backoff_base_s == spec["retry"]["backoff"]["base_seconds"]
    assert policy.backoff_cap_s == spec["retry"]["backoff"]["cap_seconds"]
    assert policy.max_api_json_bytes == spec["size_limits_bytes"]["api_json"]
    assert policy.max_document_bytes == spec["size_limits_bytes"]["document"]
    assert policy.max_bulk_zip_bytes == spec["size_limits_bytes"]["bulk_zip"]
    assert policy.submissions_ttl == timedelta(hours=spec["cache"]["submissions_ttl_hours"])
    assert policy.companyfacts_ttl == timedelta(hours=spec["cache"]["companyfacts_ttl_hours"])
    assert policy.submissions_page_ttl == timedelta(
        hours=spec["cache"]["submissions_page_ttl_hours"]
    )
    assert spec["egress"]["allowed_hosts"] == ["www.sec.gov", "data.sec.gov"]
    assert spec["circuit_breaker"]["open_minutes"] == 10
