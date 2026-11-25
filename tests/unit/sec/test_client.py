"""``HttpSecClient``: gate, identification, limiter, G §3.2 response matrix, back-off, cache, limits.

SEC-U-02 … SEC-U-05 and SEC-T-08/10 at unit level. Every response comes from ``FakeSecServer``
(``httpx.MockTransport``); time, sleep and randomness are injected.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import httpx
import pytest

from cii.config import ConfigurationError
from cii.contracts.enums import ErrorCode, SecHost, SecRequestOutcome, SecRequestPurpose
from cii.contracts.errors import CIIError, SecError
from cii.platform.ratelimit import TokenBucket
from cii.sec.api import SecClient
from cii.sec.cache import InMemorySecCache, JsonFileSecCache
from cii.sec.client import HttpSecClient, SecClientPolicy
from cii.sec.log import InMemorySecRequestLog
from tests.fakes.sec import (
    JSON_TYPE,
    SEC_TEST_USER_AGENT,
    FakeSecServer,
    SecHarness,
    connect_error,
    fixture_bytes,
    fixture_json,
    make_sec_client,
    ok,
    ok_json,
    raises,
    status,
    timeout_error,
)

CIK = "0009990001"
SUBMISSIONS_PATH = "/submissions/CIK0009990001.json"
FACTS_PATH = "/api/xbrl/companyfacts/CIK0009990001.json"
PAGE_NAME = "CIK0009990001-submissions-001.json"
ACCESSION = "0009990099-26-000040"
HEADER_PATH = "/Archives/edgar/data/9990001/000999009926000040/0009990099-26-000040-index-headers.html"
DOC_PATH = "/Archives/edgar/data/9990001/000999009926000040/d900040d8k.htm"
SUBMISSIONS = fixture_bytes("submissions_CIK0009990001.json")
LEAK_MARKER = "DO-NOT-LEAK"


def _client(tmp_path: Path, *responses_by_path: tuple[str, list[object]], **kwargs: object
            ) -> SecHarness:
    server = FakeSecServer()
    for path, responses in responses_by_path:
        server.add(path, *responses)  # type: ignore[arg-type]
    return make_sec_client(tmp_path, server, **kwargs)  # type: ignore[arg-type]


def _sec_error(call: object, *args: object, **kwargs: object) -> SecError:
    with pytest.raises(SecError) as excinfo:
        call(*args, **kwargs)  # type: ignore[operator]
    error = excinfo.value
    assert error.__cause__ is None and error.__context__ is None  # raised outside except blocks
    assert set(error.details) <= {"component", "failure", "http_status", "url_path"}
    return error


def test_the_client_implements_the_sec_client_protocol(tmp_path: Path) -> None:
    assert isinstance(make_sec_client(tmp_path).client, SecClient)


# --- ADR-0017 egress gate -------------------------------------------------------------------


def _every_call(client: HttpSecClient, tmp_path: Path) -> list[tuple[object, tuple[object, ...]]]:
    return [
        (client.get_submissions, (CIK,)),
        (client.get_submissions_page, (PAGE_NAME,)),
        (client.get_companyfacts, (CIK,)),
        (client.get_companyconcept, (CIK, "us-gaap", "Revenues")),
        (client.get_filing_document_list, (CIK, ACCESSION)),
        (client.get_filing_index, (CIK, ACCESSION)),
        (lambda: client.download_document(CIK, ACCESSION, "d900040d8k.htm", max_bytes=10), ()),
        (client.download_bulk_submissions, (tmp_path,)),
    ]


def test_without_egress_authorization_every_method_refuses_before_any_request(
    tmp_path: Path,
) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]), egress_authorized=False)
    for call, args in _every_call(harness.client, tmp_path):
        error = _sec_error(call, *args)
        assert error.code is ErrorCode.SEC_EGRESS_LOCK_HELD and error.retryable is False
    assert harness.server.requests == [] and harness.log.entries == []
    assert harness.limiter.acquired == 0 and harness.staged_files() == []


def test_the_gate_also_refuses_cache_hits_and_bad_input(tmp_path: Path) -> None:
    cache = InMemorySecCache()
    warm = _client(tmp_path / "a", (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]), cache=cache)
    warm.client.get_submissions(CIK)
    cold = _client(tmp_path / "b", egress_authorized=False, cache=cache)
    assert _sec_error(cold.client.get_submissions, CIK).code is ErrorCode.SEC_EGRESS_LOCK_HELD
    assert _sec_error(cold.client.get_submissions, "../x").code is ErrorCode.SEC_EGRESS_LOCK_HELD


def test_a_lost_egress_lock_refuses_like_a_missing_authorization(tmp_path: Path) -> None:
    held = [True]
    harness = _client(
        tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]), egress_lock_held=lambda: held[0]
    )
    harness.client.get_submissions(CIK)
    held[0] = False
    assert _sec_error(harness.client.get_submissions, CIK, max_age=timedelta(0)).code is (
        ErrorCode.SEC_EGRESS_LOCK_HELD
    )
    assert len(harness.server.requests) == 1


# --- identification and limiter --------------------------------------------------------------


@pytest.mark.parametrize("user_agent", ["", "   ", "CII\r\nX-Injected: 1", "CII\tTab", " CII x@y"])
def test_a_missing_or_unsafe_user_agent_is_refused_at_construction(
    tmp_path: Path, user_agent: str
) -> None:
    with pytest.raises(SecError) as excinfo:
        HttpSecClient(
            user_agent=user_agent,
            egress_authorized=True,
            staging_dir=tmp_path,
            cache=InMemorySecCache(),
            request_log=InMemorySecRequestLog(),
            clock=make_sec_client(tmp_path).clock,
        )
    assert excinfo.value.code is ErrorCode.SEC_USER_AGENT_MISSING


def test_every_request_carries_the_user_agent_and_accepts_gzip(tmp_path: Path) -> None:
    harness = _client(
        tmp_path,
        (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]),
        (FACTS_PATH, [ok_json(fixture_bytes("companyfacts_CIK0009990001.json"))]),
        (HEADER_PATH, [ok(fixture_bytes(f"{ACCESSION}-index-headers.html"))]),
    )
    harness.client.get_submissions(CIK)
    harness.client.get_companyfacts(CIK)
    harness.client.get_filing_document_list(CIK, ACCESSION)
    assert len(harness.server.requests) == 3
    for request in harness.server.requests:
        assert request.headers["user-agent"] == SEC_TEST_USER_AGENT
        assert request.headers["accept-encoding"] == "gzip, deflate"


def test_every_attempt_takes_a_token_from_the_shared_limiter(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(503), status(500), ok_json(SUBMISSIONS)]))
    harness.client.get_submissions(CIK)
    assert harness.limiter.acquired == len(harness.server.requests) == 3


def test_a_limiter_above_the_hard_ceiling_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        HttpSecClient(
            user_agent=SEC_TEST_USER_AGENT,
            egress_authorized=True,
            staging_dir=tmp_path,
            cache=InMemorySecCache(),
            request_log=InMemorySecRequestLog(),
            clock=make_sec_client(tmp_path).clock,
            rate_limiter=TokenBucket(10, 5),
        )


# --- 200 and the staged download ----------------------------------------------------------------


def test_a_200_is_streamed_to_a_random_staging_file_hashed_and_logged(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS, etag='"v1"')]))
    result = harness.client.get_submissions(CIK)
    download = result.download
    assert result.from_cache is False and result.snapshot_artifact_id is None
    assert result.parsed.cik == CIK and result.parsed.name == "SYNTHETIC POLYMERS CORP"
    assert download.url == "https://data.sec.gov" + SUBMISSIONS_PATH
    assert download.sha256 == hashlib.sha256(SUBMISSIONS).hexdigest()
    assert download.byte_size == len(SUBMISSIONS) and download.http_status == 200
    assert download.etag == '"v1"' and download.content_type == JSON_TYPE
    assert download.staging_path.parent == harness.staging
    assert download.staging_path.read_bytes() == SUBMISSIONS
    assert "CIK" not in download.staging_path.name and "json" not in download.staging_path.name
    [entry] = harness.log.entries
    assert (entry.host, entry.path, entry.purpose, entry.attempt) == (
        SecHost.data_sec_gov, SUBMISSIONS_PATH, SecRequestPurpose.submissions, 1
    )
    assert (entry.http_status, entry.outcome, entry.bytes, entry.conditional) == (
        200, SecRequestOutcome.ok, len(SUBMISSIONS), False
    )


def test_hash_and_size_are_computed_over_the_decoded_bytes_of_a_gzip_response(
    tmp_path: Path,
) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS, gzip_body=True)]))
    download = harness.client.get_submissions(CIK).download
    assert download.sha256 == hashlib.sha256(SUBMISSIONS).hexdigest()
    assert download.byte_size == len(SUBMISSIONS)
    assert download.staging_path.read_bytes() == SUBMISSIONS


def test_company_facts_values_are_parsed_as_exact_decimals(tmp_path: Path) -> None:
    harness = _client(tmp_path, (FACTS_PATH, [ok_json(fixture_bytes("companyfacts_CIK0009990001.json"))]))
    facts = harness.client.get_companyfacts(CIK).parsed
    [eps] = facts.facts["us-gaap"]["EarningsPerShareBasic"].units["USD/shares"]
    assert eps.val == Decimal("3.47") and isinstance(eps.val, Decimal)
    assert facts.cik == CIK


def test_the_header_page_is_parsed_and_its_staging_file_kept_for_registration(
    tmp_path: Path,
) -> None:
    page = fixture_bytes(f"{ACCESSION}-index-headers.html")
    harness = _client(tmp_path, (HEADER_PATH, [ok(page)]))
    result = harness.client.get_filing_document_list(CIK, ACCESSION)
    assert result.parsed.accession_number == ACCESSION
    assert [f.cik for f in result.parsed.filers] == [CIK]
    assert result.download.staging_path.read_bytes() == page
    assert harness.log.entries[0].purpose is SecRequestPurpose.filing_header


def test_a_malformed_header_page_is_a_schema_mismatch_and_leaves_no_staging_file(
    tmp_path: Path,
) -> None:
    harness = _client(tmp_path, (HEADER_PATH, [ok(b"<html><body>maintenance</body></html>")]))
    error = _sec_error(harness.client.get_filing_document_list, CIK, ACCESSION)
    assert error.code is ErrorCode.SEC_SCHEMA_MISMATCH and error.retryable is False
    assert error.details["failure"] == "header_sec_header_missing"
    assert harness.staged_files() == []


def test_documents_and_the_filing_index_are_downloaded_from_the_given_cik(tmp_path: Path) -> None:
    index = {"directory": {"name": "/Archives/edgar/data/9990001/000999009926000040",
                           "item": [{"name": "d900040d8k.htm", "size": "1234"}]}}
    harness = _client(
        tmp_path,
        (DOC_PATH, [ok(fixture_bytes("syn-20251231.htm"))]),
        ("/Archives/edgar/data/9990001/000999009926000040/index.json", [ok_json(index)]),
    )
    download = harness.client.download_document(CIK, ACCESSION, "d900040d8k.htm", max_bytes=10**6)
    assert download.url.endswith(DOC_PATH) and download.byte_size > 0
    listing = harness.client.get_filing_index(CIK, ACCESSION)
    assert listing.parsed.directory.item[0].name == "d900040d8k.htm"
    assert [e.purpose for e in harness.log.entries] == [
        SecRequestPurpose.document, SecRequestPurpose.filing_index
    ]


def test_an_invalid_document_name_is_refused_before_any_request(tmp_path: Path) -> None:
    harness = _client(tmp_path)
    error = _sec_error(
        harness.client.download_document,
        CIK,
        ACCESSION,
        "../.." + "/etc/passwd",
        max_bytes=10,
    )
    assert error.code is ErrorCode.SEC_SCHEMA_MISMATCH
    assert harness.server.requests == [] and harness.limiter.acquired == 0


def test_the_bulk_census_is_streamed_into_the_destination_directory(tmp_path: Path) -> None:
    zip_bytes = b"PK\x03\x04synthetic-zip-bytes"
    harness = _client(
        tmp_path,
        ("/Archives/edgar/daily-index/bulkdata/submissions.zip",
         [ok(zip_bytes, content_type="application/zip")]),
    )
    dest = tmp_path / "bulk"
    dest.mkdir()
    download = harness.client.download_bulk_submissions(dest)
    assert download.staging_path.parent == dest and download.staging_path.read_bytes() == zip_bytes
    assert harness.log.entries[0].purpose is SecRequestPurpose.bulk_submissions


# --- response matrix ----------------------------------------------------------------------------


@pytest.mark.parametrize("code", [404, 410])
def test_not_found_is_definitive_and_never_retried(tmp_path: Path, code: int) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(code)]))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_HTTP_404 and error.retryable is False
    assert error.details == {
        "component": "sec_client", "failure": "not_found", "http_status": code,
        "url_path": SUBMISSIONS_PATH,
    }
    assert len(harness.server.requests) == 1 and harness.sleeps == []
    assert harness.log.entries[0].outcome is SecRequestOutcome.http_error


def test_403_opens_the_breaker_until_ten_minutes_have_passed(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(403), ok_json(SUBMISSIONS)]))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_HTTP_403 and error.retryable is False
    assert harness.breaker.is_open()
    refused = _sec_error(harness.client.get_submissions, CIK)
    assert refused.code is ErrorCode.SEC_CIRCUIT_OPEN and refused.retryable is True
    assert len(harness.server.requests) == 1
    assert harness.log.entries[-1].outcome is SecRequestOutcome.circuit_open
    assert harness.log.entries[-1].http_status is None
    harness.clock.advance(timedelta(minutes=10))
    assert harness.client.get_submissions(CIK).parsed.cik == CIK
    assert len(harness.server.requests) == 2


def test_a_single_429_is_retried_after_the_back_off(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(429), ok_json(SUBMISSIONS)]),
                      random_values=(0.5,))
    assert harness.client.get_submissions(CIK).from_cache is False
    assert harness.sleeps == [0.5]  # min(60, 2^0) * 0.5
    assert [e.attempt for e in harness.log.entries] == [1, 2]
    assert not harness.breaker.is_open()


def test_retry_after_is_honoured_when_longer_than_the_back_off(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(429, retry_after="7"),
                                                    ok_json(SUBMISSIONS)]))
    harness.client.get_submissions(CIK)
    assert harness.sleeps == [7.0]


def test_retry_after_as_an_http_date_is_measured_against_the_clock(tmp_path: Path) -> None:
    harness = _client(
        tmp_path,
        (SUBMISSIONS_PATH, [status(503, retry_after="Wed, 25 Nov 2026 12:00:09 GMT"),
                            ok_json(SUBMISSIONS)]),
    )
    harness.client.get_submissions(CIK)
    assert harness.sleeps == [9.0]


def test_a_retry_after_beyond_the_cap_ends_the_request_as_retryable(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(429, retry_after="120")]))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_HTTP_429 and error.retryable is True
    assert harness.sleeps == [] and len(harness.server.requests) == 1


def test_two_429_within_sixty_seconds_open_the_breaker(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(429), status(429), ok_json(SUBMISSIONS)]))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_CIRCUIT_OPEN and error.retryable is True
    assert len(harness.server.requests) == 2 and harness.breaker.is_open()
    assert [e.outcome for e in harness.log.entries] == [
        SecRequestOutcome.http_error, SecRequestOutcome.http_error, SecRequestOutcome.circuit_open
    ]


def test_429s_more_than_sixty_seconds_apart_do_not_open_the_breaker(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [status(429, retry_after="300")]))
    _sec_error(harness.client.get_submissions, CIK)
    harness.clock.advance(timedelta(seconds=61))
    assert _sec_error(harness.client.get_submissions, CIK).code is ErrorCode.SEC_HTTP_429
    assert not harness.breaker.is_open()


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (status(503), ErrorCode.SEC_HTTP_5XX),
        (status(500), ErrorCode.SEC_HTTP_5XX),
        (raises(timeout_error), ErrorCode.SEC_TIMEOUT),
        (raises(connect_error), ErrorCode.SEC_CONNECTION),
    ],
)
def test_transient_failures_are_retried_at_most_five_times_with_full_jitter(
    tmp_path: Path, response: object, code: ErrorCode
) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [response]), random_values=(1.0,))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is code and error.retryable is True
    assert len(harness.server.requests) == 5 and harness.limiter.acquired == 5
    assert harness.sleeps == [1.0, 2.0, 4.0, 8.0]  # min(60, 2^(n-1)) * U with U = 1
    assert harness.staged_files() == []


def test_the_back_off_is_scaled_by_the_uniform_draw_and_capped_at_sixty_seconds(
    tmp_path: Path,
) -> None:
    jittered = _client(tmp_path / "a", (SUBMISSIONS_PATH, [status(502)]),
                       random_values=(0.25, 0.0, 0.75, 0.5))
    _sec_error(jittered.client.get_submissions, CIK)
    assert jittered.sleeps == [0.25, 0.0, 3.0, 4.0]
    capped = _client(tmp_path / "b", (SUBMISSIONS_PATH, [status(502)]), random_values=(1.0,),
                     policy=SecClientPolicy(max_attempts=9))
    _sec_error(capped.client.get_submissions, CIK)
    assert capped.sleeps == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]
    assert all(0 <= delay <= min(60, 2 ** n) for n, delay in enumerate(capped.sleeps))


def test_timeouts_are_logged_without_a_status(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [raises(timeout_error), ok_json(SUBMISSIONS)]))
    harness.client.get_submissions(CIK)
    assert [(e.outcome, e.http_status) for e in harness.log.entries] == [
        (SecRequestOutcome.timeout, None), (SecRequestOutcome.ok, 200)
    ]


def test_the_per_request_deadline_is_checked_while_streaming(tmp_path: Path) -> None:
    ticks = iter([0.0] + [500.0] * 100)
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]),
                      monotonic=lambda: next(ticks), policy=SecClientPolicy(max_attempts=1))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_TIMEOUT
    assert harness.staged_files() == []


@pytest.mark.parametrize("code", [301, 302, 307, 400, 401, 418])
def test_redirects_and_other_statuses_are_not_followed_or_retried(tmp_path: Path, code: int) -> None:
    harness = _client(
        tmp_path,
        (SUBMISSIONS_PATH, [status(code, location="https://evil.example/steal")]),
        ("/steal", [ok_json(SUBMISSIONS)]),
    )
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_CONNECTION and error.retryable is True
    assert error.details["failure"] == "unexpected_status" and error.details["http_status"] == code
    assert harness.server.paths == [SUBMISSIONS_PATH]


# --- size, content type and schema --------------------------------------------------------------


def test_the_decoded_size_cap_stops_a_gzip_bomb(tmp_path: Path) -> None:
    bomb = gzip.compress(b"0" * 50_000, mtime=0)
    assert len(bomb) < 1_000
    harness = _client(
        tmp_path,
        (SUBMISSIONS_PATH, [ok(bomb, content_type=JSON_TYPE, content_encoding="gzip")]),
        policy=SecClientPolicy(max_api_json_bytes=10_000),
    )
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_TOO_LARGE and error.retryable is False
    assert len(harness.server.requests) == 1 and harness.staged_files() == []
    assert harness.log.entries[0].outcome is SecRequestOutcome.too_large


def test_a_declared_length_above_the_cap_is_refused_without_reading(tmp_path: Path) -> None:
    harness = _client(tmp_path, (DOC_PATH, [ok(b"x" * 101)]))
    error = _sec_error(harness.client.download_document, CIK, ACCESSION, "d900040d8k.htm",
                       max_bytes=100)
    assert error.code is ErrorCode.SEC_TOO_LARGE
    assert harness.staged_files() == []


@pytest.mark.parametrize("content_type", ["text/html", "application/octet-stream", None, "json"])
def test_api_json_with_another_content_type_is_refused(
    tmp_path: Path, content_type: str | None
) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok(SUBMISSIONS, content_type=content_type)]))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_BAD_CONTENT_TYPE and error.retryable is False
    assert len(harness.server.requests) == 1 and harness.staged_files() == []


@pytest.mark.parametrize(
    ("content_type", "accepted"),
    [("text/html; charset=utf-8", True), ("text/plain", True), ("application/xml", True),
     ("application/json", False), ("application/pdf", False), ("image/jpeg", False)],
)
def test_archive_documents_must_be_html_xml_or_text(
    tmp_path: Path, content_type: str, accepted: bool
) -> None:
    harness = _client(tmp_path, (DOC_PATH, [ok(b"<html></html>", content_type=content_type)]))
    if accepted:
        harness.client.download_document(CIK, ACCESSION, "d900040d8k.htm", max_bytes=1000)
    else:
        error = _sec_error(harness.client.download_document, CIK, ACCESSION, "d900040d8k.htm",
                           max_bytes=1000)
        assert error.code is ErrorCode.SEC_BAD_CONTENT_TYPE


def _without_filings() -> bytes:
    data = fixture_json("submissions_CIK0009990001.json")
    del data["filings"]
    return json.dumps(data).encode()


def _unequal_arrays() -> bytes:
    data = fixture_json("submissions_CIK0009990001.json")
    data["filings"]["recent"]["form"].pop()
    return json.dumps(data).encode()


@pytest.mark.parametrize(
    "body",
    [b"{not json", b'{"cik": NaN}', b"[]", b"\xff\xfe\x00garbage", _without_filings(),
     _unequal_arrays(), b"[" * 100_000 + b"]" * 100_000],
)
def test_json_that_does_not_fit_the_tolerant_models_is_a_schema_mismatch(
    tmp_path: Path, body: bytes
) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(body)]),
                      policy=SecClientPolicy(max_api_json_bytes=10**6))
    error = _sec_error(harness.client.get_submissions, CIK)
    assert error.code is ErrorCode.SEC_SCHEMA_MISMATCH and error.retryable is False
    assert harness.staged_files() == []
    assert harness.cache.get("https://data.sec.gov" + SUBMISSIONS_PATH) is None


def test_unknown_fields_are_tolerated(tmp_path: Path) -> None:
    data = fixture_json("submissions_CIK0009990001.json")
    data["aFieldSecAddedLater"] = {"nested": [1, 2]}
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(data)]))
    assert harness.client.get_submissions(CIK).parsed.name == "SYNTHETIC POLYMERS CORP"


# --- cache: TTL and conditional GET -------------------------------------------------------------


def test_a_snapshot_younger_than_its_ttl_is_returned_without_a_request(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]))
    first = harness.client.get_submissions(CIK)
    harness.clock.advance(timedelta(hours=11, minutes=59))
    second = harness.client.get_submissions(CIK)
    assert second.from_cache is True and len(harness.server.requests) == 1
    assert second.download.sha256 == first.download.sha256
    assert second.download.retrieved_at == first.download.retrieved_at
    assert second.download.staging_path != first.download.staging_path
    assert second.download.staging_path.read_bytes() == SUBMISSIONS
    assert harness.limiter.acquired == 1


def test_max_age_zero_forces_revalidation(tmp_path: Path) -> None:
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]))
    harness.client.get_submissions(CIK)
    harness.client.get_submissions(CIK, max_age=timedelta(0))
    assert len(harness.server.requests) == 2


def test_a_304_reuses_the_cached_snapshot_and_refreshes_only_the_index(tmp_path: Path) -> None:
    harness = _client(
        tmp_path,
        (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS, etag='"v1"', last_modified="Tue, 24 Nov 2026 "
                                    "10:00:00 GMT"), status(304)]),
    )
    first = harness.client.get_submissions(CIK)
    harness.clock.advance(timedelta(hours=13))
    second = harness.client.get_submissions(CIK)
    conditional = harness.server.requests[1]
    assert conditional.headers["if-none-match"] == '"v1"'
    assert conditional.headers["if-modified-since"] == "Tue, 24 Nov 2026 10:00:00 GMT"
    assert second.from_cache is True
    assert second.download.sha256 == first.download.sha256
    assert second.download.retrieved_at == first.download.retrieved_at
    assert second.download.http_status == 200
    assert second.download.staging_path.read_bytes() == SUBMISSIONS
    entry = harness.log.entries[1]
    assert (entry.outcome, entry.http_status, entry.conditional) == (
        SecRequestOutcome.not_modified, 304, True
    )
    cached = harness.cache.get(first.download.url)
    assert cached is not None and cached.validated_at == harness.clock.now()
    harness.client.get_submissions(CIK)  # fresh again: no third request
    assert len(harness.server.requests) == 2


def test_a_corrupt_cached_body_is_a_miss_never_a_wrong_answer(tmp_path: Path) -> None:
    cache = InMemorySecCache()
    harness = _client(tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS), ok_json(SUBMISSIONS)]),
                      cache=cache)
    first = harness.client.get_submissions(CIK)
    cache.corrupt_body_for_test(first.download.sha256, b'{"tampered": true}')
    second = harness.client.get_submissions(CIK)
    assert second.from_cache is False and len(harness.server.requests) == 2
    assert "if-none-match" not in harness.server.requests[1].headers


def test_a_304_without_a_usable_cached_body_asks_again_unconditionally(tmp_path: Path) -> None:
    cache = InMemorySecCache()
    harness = _client(
        tmp_path, (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS, etag='"v1"'), status(304),
                                      ok_json(SUBMISSIONS)]),
        cache=cache,
    )
    first = harness.client.get_submissions(CIK)
    harness.clock.advance(timedelta(hours=13))
    cache.corrupt_body_for_test(first.download.sha256, b"gone")
    again = harness.client.get_submissions(CIK)
    assert again.from_cache is False
    assert [("if-none-match" in r.headers) for r in harness.server.requests] == [False, True, False]


def test_company_facts_use_a_24_hour_ttl(tmp_path: Path) -> None:
    body = fixture_bytes("companyfacts_CIK0009990001.json")
    harness = _client(tmp_path, (FACTS_PATH, [ok_json(body)]))
    harness.client.get_companyfacts(CIK)
    harness.clock.advance(timedelta(hours=23))
    assert harness.client.get_companyfacts(CIK).from_cache is True
    harness.clock.advance(timedelta(hours=2))
    assert harness.client.get_companyfacts(CIK).from_cache is False


def test_a_submissions_page_older_than_a_year_is_cached_as_immutable(tmp_path: Path) -> None:
    harness = _client(tmp_path, ("/submissions/" + PAGE_NAME,
                                 [ok_json(fixture_bytes(PAGE_NAME))]))
    page = harness.client.get_submissions_page(PAGE_NAME)
    assert len(page.parsed) == 2
    harness.clock.advance(timedelta(days=800))
    assert harness.client.get_submissions_page(PAGE_NAME).from_cache is True
    assert len(harness.server.requests) == 1


def test_the_concept_api_is_never_cached(tmp_path: Path) -> None:
    concept = {"cik": 9990001, "taxonomy": "us-gaap", "tag": "Revenues", "units": {"USD": []}}
    harness = _client(
        tmp_path,
        ("/api/xbrl/companyconcept/CIK0009990001/us-gaap/Revenues.json", [ok_json(concept)]),
    )
    harness.client.get_companyconcept(CIK, "us-gaap", "Revenues")
    harness.client.get_companyconcept(CIK, "us-gaap", "Revenues")
    assert len(harness.server.requests) == 2


def test_the_json_file_cache_survives_a_new_client(tmp_path: Path) -> None:
    root = tmp_path / "cache"
    first = _client(tmp_path / "a", (SUBMISSIONS_PATH, [ok_json(SUBMISSIONS)]),
                    cache=JsonFileSecCache(root))
    first.client.get_submissions(CIK)
    second = _client(tmp_path / "b", cache=JsonFileSecCache(root))
    assert second.client.get_submissions(CIK).from_cache is True
    assert second.server.requests == []
    assert [p.name for p in (root / "bodies").iterdir()] == [hashlib.sha256(SUBMISSIONS).hexdigest()]


# --- secrets and logs ---------------------------------------------------------------------------


def test_no_header_value_reaches_errors_logs_or_reprs(tmp_path: Path) -> None:
    user_agent = f"CII Test {LEAK_MARKER}-ua@example.com"
    server = FakeSecServer()
    server.add(SUBMISSIONS_PATH, status(404, set_cookie=f"session={LEAK_MARKER}"))
    server.add(FACTS_PATH, status(503))
    log = InMemorySecRequestLog()
    base = make_sec_client(tmp_path, server)
    client = HttpSecClient(
        user_agent=user_agent,
        egress_authorized=True,
        staging_dir=tmp_path / "staging2",
        cache=InMemorySecCache(),
        request_log=log,
        clock=base.clock,
        transport=server.transport(),
        sleep=lambda _s: None,
        random=lambda: 0.0,
        job_id=lambda: UUID("00000000-0000-4000-8000-000000000001"),
    )
    errors: list[CIIError] = []
    for call in (client.get_submissions, client.get_companyfacts):
        with pytest.raises(SecError) as excinfo:
            call(CIK)
        errors.append(excinfo.value)
    rendered = [repr(e) + str(e) + json.dumps(e.details) + e.to_payload().model_dump_json()
                for e in errors]
    rendered += [entry.model_dump_json() for entry in log.entries] + [repr(client)]
    assert rendered and not any(LEAK_MARKER in text for text in rendered)
    assert all(entry.job_id == UUID("00000000-0000-4000-8000-000000000001")
               for entry in log.entries)
    assert server.requests[0].headers["user-agent"] == user_agent


def test_httpx_client_settings_refuse_redirects_and_ignore_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:1")
    harness = make_sec_client(tmp_path)
    http: httpx.Client = harness.client._http
    assert http.follow_redirects is False and http.trust_env is False
    assert http.timeout.connect == 10.0 and http.timeout.read == 60.0


class _FailingLog:
    def record(self, _entry: object) -> None:
        raise CIIError(ErrorCode.STORE_WRITE_FAILED, retryable=True,
                       user_message="Synthetic log failure.")


def test_a_request_log_failure_hands_out_nothing_and_leaves_no_staging_file(
    tmp_path: Path,
) -> None:
    server = FakeSecServer().add(SUBMISSIONS_PATH, ok_json(SUBMISSIONS))
    staging = tmp_path / "staging-log"
    client = HttpSecClient(
        user_agent=SEC_TEST_USER_AGENT,
        egress_authorized=True,
        staging_dir=staging,
        cache=InMemorySecCache(),
        request_log=_FailingLog(),
        clock=make_sec_client(tmp_path).clock,
        transport=server.transport(),
    )
    with pytest.raises(CIIError) as excinfo:
        client.get_submissions(CIK)
    assert excinfo.value.code is ErrorCode.STORE_WRITE_FAILED
    assert list(staging.iterdir()) == []
