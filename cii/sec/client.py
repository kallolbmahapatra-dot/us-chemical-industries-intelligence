"""``HttpSecClient``: the SEC connector over httpx (F §2.2 ``SecClient``; G §3; K §8; ADR-0014/0017).

Request pipeline (G §3.1), in this order for every call:

1. **Egress gate** (ADR-0017): ``egress_authorized`` false (``Settings.sec_egress_authorized``),
   or the optional egress-lock probe (ADR-0014 advisory lock) answering false, raises
   ``SEC_EGRESS_LOCK_HELD`` before anything else happens — no cache read, no request, no log row.
2. **Circuit breaker**: open ⇒ ``SEC_CIRCUIT_OPEN`` (retryable), logged as ``circuit_open``.
3. **URL** from ``EdgarUrls`` (validated components) and re-checked by ``require_sec_url``.
4. **Cache** (API JSON only): a snapshot younger than its TTL is returned without a request.
5. **Token bucket**: one token per attempt from the shared limiter (5/s, burst 5, ceiling 9).
6. **Send**: ``User-Agent`` on every request, ``Accept-Encoding: gzip, deflate``, conditional
   headers when the cache has validators; connect 10 s / read 60 s timeouts, a 120 s per-request
   deadline checked while streaming, ``trust_env=False``, redirects refused, system trust store.
   The body is streamed to a staging file with a random name (never an SEC-provided name) while
   SHA-256 and the size are computed over the *decoded* bytes; more than ``max_bytes`` decoded
   bytes aborts with ``SEC_TOO_LARGE``.
7. **Classify** (G §3.2 matrix), log one ``sec_request_log`` row per attempt (path only, never
   headers), retry 429 / 5xx / timeout / connection errors up to 5 attempts with full-jitter
   back-off ``min(60, 2^(n-1)) * U(0, 1)``, honouring ``Retry-After`` (a ``Retry-After`` beyond
   60 s ends the request as retryable instead of sleeping); 403 opens the breaker, two 429 within
   60 s open it.
8. **Validate**: content-type family (JSON for data.sec.gov and ``index.json``; HTML/XML/text for
   Archive documents; ZIP for the census), ``json.loads`` without object hooks (floats as
   ``Decimal``, ``NaN``/``Infinity`` refused) into the tolerant ``sec_payloads`` models, or the
   bounded-regex header parser; failures are ``SEC_BAD_CONTENT_TYPE`` / ``SEC_SCHEMA_MISMATCH``.

Every error is a ``SecError`` (``StorageError`` for a local staging-disk failure) raised outside any
``except`` block, with details limited to ``{component, failure, http_status, url_path}``. A staging
file is deleted on every failure path; on success it belongs to the caller (the artifact registry
deletes it after storing it, G §8 step 4).

Not done here: no artifact registration, no database writes other than the request log, no
archive-CIK selection (G §2.1 belongs to ingestion and the registry).
"""

from __future__ import annotations

import hashlib
import json
import os
import random as _random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, Self, TypeVar
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel

from cii.config import ConfigurationError
from cii.contracts.enums import ErrorCode, SecHost, SecRequestOutcome, SecRequestPurpose
from cii.contracts.errors import CIIError, SecError, StorageError
from cii.contracts.sec_payloads import (
    CompanyConceptDoc,
    CompanyFactsDoc,
    FilingDirectoryIndex,
    FilingDocumentList,
    SecDownload,
    SecJson,
    SecParsed,
    SubmissionsDoc,
    SubmissionsPage,
)
from cii.platform.clock import Clock
from cii.platform.ratelimit import SEC_HARD_CEILING_PER_SECOND, TokenBucket
from cii.platform.tls import default_verified_context
from cii.sec.api import SecClient, SecUrls
from cii.sec.breaker import CircuitBreaker
from cii.sec.cache import (
    COMPANYFACTS_TTL,
    PAGE_IMMUTABLE_AFTER,
    SUBMISSIONS_PAGE_TTL,
    SUBMISSIONS_TTL,
    CacheEntry,
    SecCache,
)
from cii.sec.errors import sec_error
from cii.sec.headers import HeaderParseError, decode_header_bytes, parse_index_headers
from cii.sec.log import SecRequestLog, SecRequestRecord
from cii.sec.urls import EdgarUrls, require_sec_url, url_host, url_path

M = TypeVar("M", bound=BaseModel)

MIB = 1024 * 1024
_COPY_CHUNK = 1024 * 1024
_MAX_HEADER_VALUE = 512


class ContentFamily(Enum):
    json = "json"
    archive_text = "archive_text"
    zip = "zip"


_FAMILY_TYPES: dict[ContentFamily, frozenset[str]] = {
    ContentFamily.json: frozenset({"application/json", "text/json"}),
    ContentFamily.archive_text: frozenset(
        {"text/html", "application/xhtml+xml", "text/xml", "application/xml", "text/plain"}
    ),
    ContentFamily.zip: frozenset(
        {"application/zip", "application/x-zip-compressed", "application/octet-stream"}
    ),
}
_FAMILY_SUFFIXES: dict[ContentFamily, tuple[str, ...]] = {
    ContentFamily.json: ("+json",),
    ContentFamily.archive_text: ("+xml",),
    ContentFamily.zip: (),
}


def content_type_in_family(content_type: str | None, family: ContentFamily) -> bool:
    if not content_type:
        return False
    media = content_type.split(";", 1)[0].strip().lower()
    return media in _FAMILY_TYPES[family] or media.endswith(_FAMILY_SUFFIXES[family])


@dataclass(frozen=True, slots=True)
class SecClientPolicy:
    """``specs/sec_access_policy.v1.1.yaml`` values used by the client (G §3)."""

    connect_timeout_s: float = 10.0
    read_timeout_s: float = 60.0
    total_timeout_s: float = 120.0
    max_attempts: int = 5
    backoff_base_s: float = 1.0
    backoff_cap_s: float = 60.0
    max_api_json_bytes: int = 100 * MIB
    max_document_bytes: int = 50 * MIB
    max_header_bytes: int = 8 * MIB
    max_bulk_zip_bytes: int = 5 * 1024 * MIB
    submissions_ttl: timedelta = SUBMISSIONS_TTL
    companyfacts_ttl: timedelta = COMPANYFACTS_TTL
    submissions_page_ttl: timedelta = SUBMISSIONS_PAGE_TTL
    page_immutable_after: timedelta = PAGE_IMMUTABLE_AFTER

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ConfigurationError("SEC max_attempts must be at least 1")
        positive = (
            self.connect_timeout_s,
            self.read_timeout_s,
            self.total_timeout_s,
            self.backoff_base_s,
            self.backoff_cap_s,
            self.max_api_json_bytes,
            self.max_document_bytes,
            self.max_header_bytes,
            self.max_bulk_zip_bytes,
        )
        if any(value <= 0 for value in positive):
            raise ConfigurationError("SEC client timeouts and size limits must be positive")


class _Kind(Enum):
    ok = "ok"
    not_modified = "not_modified"
    http_error = "http_error"
    timeout = "timeout"
    connection_error = "connection_error"
    decoding_error = "decoding_error"
    too_large = "too_large"
    bad_content_type = "bad_content_type"


_LOG_OUTCOME = {
    _Kind.ok: SecRequestOutcome.ok,
    _Kind.bad_content_type: SecRequestOutcome.ok,  # HTTP-wise a 200; refused by step 8
    _Kind.not_modified: SecRequestOutcome.not_modified,
    _Kind.http_error: SecRequestOutcome.http_error,
    _Kind.timeout: SecRequestOutcome.timeout,
    _Kind.connection_error: SecRequestOutcome.connection_error,
    _Kind.decoding_error: SecRequestOutcome.connection_error,
    _Kind.too_large: SecRequestOutcome.too_large,
}


class _DeadlineExceeded(Exception):
    pass


class _TooLarge(Exception):
    pass


@dataclass
class _Attempt:
    kind: _Kind
    http_status: int | None = None
    retry_after_s: float | None = None
    download: SecDownload | None = None
    bytes: int | None = None
    error: CIIError | None = None


@dataclass
class _Request:
    url: str
    purpose: SecRequestPurpose
    family: ContentFamily
    max_bytes: int
    dest_dir: Path
    deadline: bool = True
    cache_ttl: timedelta | None = None
    host: SecHost = field(init=False)
    path: str = field(init=False)

    def __post_init__(self) -> None:
        self.host = SecHost(url_host(self.url))
        self.path = url_path(self.url)


@dataclass(frozen=True)
class _Fetched:
    download: SecDownload
    from_cache: bool


def _reject_constant(_value: str) -> Any:
    raise ValueError("non-finite JSON number")


def _header_value(response: httpx.Response, name: str) -> str | None:
    value = response.headers.get(name)
    if value is None:
        return None
    value = value.strip()
    if not value or len(value) > _MAX_HEADER_VALUE or not (value.isascii() and value.isprintable()):
        return None
    return value


def _user_agent_is_valid(user_agent: object) -> bool:
    return (
        isinstance(user_agent, str)
        and bool(user_agent.strip())
        and len(user_agent) <= _MAX_HEADER_VALUE
        and user_agent.isascii()
        and user_agent.isprintable()
        and user_agent == user_agent.strip()
    )


class HttpSecClient:
    """``SecClient`` (F §2.2). See the module docstring for the guarantees."""

    def __init__(
        self,
        *,
        user_agent: str,
        egress_authorized: bool,
        staging_dir: Path,
        cache: SecCache,
        request_log: SecRequestLog,
        clock: Clock,
        rate_limiter: TokenBucket | None = None,
        breaker: CircuitBreaker | None = None,
        urls: EdgarUrls | None = None,
        policy: SecClientPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        random: Callable[[], float] = _random.random,
        monotonic: Callable[[], float] = time.monotonic,
        egress_lock_held: Callable[[], bool] | None = None,
        job_id: Callable[[], UUID | None] | None = None,
    ) -> None:
        if not _user_agent_is_valid(user_agent):
            raise sec_error(
                ErrorCode.SEC_USER_AGENT_MISSING, retryable=False, failure="user_agent_missing"
            )
        limiter = rate_limiter or TokenBucket(
            5, 5, hard_ceiling_per_second=SEC_HARD_CEILING_PER_SECOND
        )
        if limiter.rate_per_second > SEC_HARD_CEILING_PER_SECOND:
            raise ConfigurationError("The SEC request rate exceeds the hard ceiling of 9/s")
        self._user_agent = user_agent
        self._egress_authorized = egress_authorized is True
        self._egress_lock_held = egress_lock_held
        self._staging_dir = Path(staging_dir)
        self._staging_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._cache = cache
        self._log = request_log
        self._clock = clock
        self._limiter = limiter
        self._breaker = breaker or CircuitBreaker(clock)
        self._urls = urls or EdgarUrls()
        self._policy = policy or SecClientPolicy()
        self._sleep = sleep
        self._random = random
        self._monotonic = monotonic
        self._job_id = job_id
        timeout = httpx.Timeout(
            self._policy.read_timeout_s,
            connect=self._policy.connect_timeout_s,
            pool=self._policy.connect_timeout_s,
        )
        self._http = httpx.Client(
            transport=transport,
            timeout=timeout,
            trust_env=False,
            follow_redirects=False,
            verify=default_verified_context(),
        )

    def __repr__(self) -> str:
        return f"HttpSecClient(egress_authorized={self._egress_authorized!r})"

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # --- SecClient ---------------------------------------------------------------------------

    def get_submissions(
        self, cik: str, *, max_age: timedelta | None = None
    ) -> SecJson[SubmissionsDoc]:
        self._require_egress()
        ttl = self._policy.submissions_ttl if max_age is None else max_age
        return self._get_json(
            self._urls.submissions(cik), SecRequestPurpose.submissions, SubmissionsDoc, ttl=ttl
        )

    def get_submissions_page(self, file_name: str) -> SecJson[SubmissionsPage]:
        self._require_egress()
        return self._get_json(
            self._urls.submissions_page(file_name),
            SecRequestPurpose.submissions_page,
            SubmissionsPage,
            ttl=self._policy.submissions_page_ttl,
            page=True,
        )

    def get_companyfacts(
        self, cik: str, *, max_age: timedelta | None = None
    ) -> SecJson[CompanyFactsDoc]:
        self._require_egress()
        ttl = self._policy.companyfacts_ttl if max_age is None else max_age
        return self._get_json(
            self._urls.companyfacts(cik), SecRequestPurpose.companyfacts, CompanyFactsDoc, ttl=ttl
        )

    def get_companyconcept(self, cik: str, taxonomy: str, tag: str) -> SecJson[CompanyConceptDoc]:
        self._require_egress()
        return self._get_json(
            self._urls.companyconcept(cik, taxonomy, tag),
            SecRequestPurpose.companyconcept,
            CompanyConceptDoc,
            ttl=None,
        )

    def get_filing_document_list(
        self, cik: str, accession: str
    ) -> SecParsed[FilingDocumentList]:
        self._require_egress()
        request = _Request(
            url=self._urls.filing_index_headers(cik, accession),
            purpose=SecRequestPurpose.filing_header,
            family=ContentFamily.archive_text,
            max_bytes=self._policy.max_header_bytes,
            dest_dir=self._staging_dir,
        )
        download = self._fetch(request).download
        failure: str | None = None
        parsed: FilingDocumentList | None = None
        try:
            parsed = parse_index_headers(decode_header_bytes(download.staging_path.read_bytes()))
        except HeaderParseError as exc:
            failure = f"header_{exc.reason}"
        except OSError:
            failure = "staging_unreadable"
        if parsed is None:
            download.staging_path.unlink(missing_ok=True)
            raise sec_error(
                ErrorCode.SEC_SCHEMA_MISMATCH,
                retryable=False,
                failure=failure or "header_malformed",
                http_status=download.http_status,
                url_path=request.path,
            )
        return SecParsed(download=download, parsed=parsed)

    def get_filing_index(self, cik: str, accession: str) -> SecJson[FilingDirectoryIndex]:
        self._require_egress()
        return self._get_json(
            self._urls.filing_index_json(cik, accession),
            SecRequestPurpose.filing_index,
            FilingDirectoryIndex,
            ttl=None,
            max_bytes=self._policy.max_header_bytes,
        )

    def download_document(
        self, cik: str, accession: str, document_name: str, *, max_bytes: int
    ) -> SecDownload:
        self._require_egress()
        url = self._urls.document(cik, accession, document_name)
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
            raise ValueError("max_bytes must be a positive integer")
        request = _Request(
            url=url,
            purpose=SecRequestPurpose.document,
            family=ContentFamily.archive_text,
            max_bytes=min(max_bytes, self._policy.max_document_bytes),
            dest_dir=self._staging_dir,
        )
        return self._fetch(request).download

    def download_bulk_submissions(self, dest_dir: Path) -> SecDownload:
        self._require_egress()
        directory = Path(dest_dir)
        if not directory.is_dir():
            raise ValueError("dest_dir must be an existing directory")
        request = _Request(
            url=self._urls.bulk_submissions(),
            purpose=SecRequestPurpose.bulk_submissions,
            family=ContentFamily.zip,
            max_bytes=self._policy.max_bulk_zip_bytes,
            dest_dir=directory,
            deadline=False,  # a multi-GB stream; the per-read timeout still applies
        )
        return self._fetch(request).download

    # --- pipeline ----------------------------------------------------------------------------

    def _require_egress(self) -> None:
        allowed = self._egress_authorized and (
            self._egress_lock_held is None or self._egress_lock_held() is True
        )
        if not allowed:
            raise sec_error(
                ErrorCode.SEC_EGRESS_LOCK_HELD, retryable=False, failure="egress_not_authorized"
            )

    def _get_json(
        self,
        url: str,
        purpose: SecRequestPurpose,
        model: type[M],
        *,
        ttl: timedelta | None,
        page: bool = False,
        max_bytes: int | None = None,
    ) -> SecJson[M]:
        request = _Request(
            url=url,
            purpose=purpose,
            family=ContentFamily.json,
            max_bytes=max_bytes or self._policy.max_api_json_bytes,
            dest_dir=self._staging_dir,
            cache_ttl=ttl,
        )
        fetched = self._fetch(request)
        parsed = self._parse_json(fetched, request, model)
        if ttl is not None and not fetched.from_cache:
            immutable = page and isinstance(parsed, SubmissionsPage) and self._page_is_old(parsed)
            self._remember(fetched.download, immutable=immutable)
        return SecJson(
            download=fetched.download,
            from_cache=fetched.from_cache,
            snapshot_artifact_id=None,
            parsed=parsed,
        )

    def _parse_json(self, fetched: _Fetched, request: _Request, model: type[M]) -> M:
        download = fetched.download
        parsed: M | None = None
        try:
            data = download.staging_path.read_bytes()
            document = json.loads(data, parse_float=Decimal, parse_constant=_reject_constant)
            parsed = model.model_validate(document)
        except (ValueError, RecursionError, OSError):  # ValidationError is a ValueError
            parsed = None
        if parsed is None:
            download.staging_path.unlink(missing_ok=True)
            if fetched.from_cache:
                self._safe_forget(download.url)
            raise sec_error(
                ErrorCode.SEC_SCHEMA_MISMATCH,
                retryable=False,
                failure="json_schema_mismatch",
                http_status=download.http_status,
                url_path=request.path,
            )
        return parsed

    def _page_is_old(self, page: SubmissionsPage) -> bool:
        cutoff = (self._clock.now() - self._policy.page_immutable_after).date()
        try:
            dates = [datetime.fromisoformat(value).date() for value in page.filingDate]
        except ValueError:
            return False
        return bool(dates) and max(dates) < cutoff

    def _fetch(self, request: _Request) -> _Fetched:
        require_sec_url(request.url)
        self._require_closed_breaker(request, attempt=1)
        entry: CacheEntry | None = None
        if request.cache_ttl is not None:
            entry = self._safe_cache_get(request.url)
            if entry is not None and entry.fresh(self._clock.now(), request.cache_ttl):
                hit = self._from_cache(entry, request)
                if hit is not None:
                    return _Fetched(hit, from_cache=True)
                self._safe_forget(request.url)
                entry = None
        attempt = 0
        while True:
            attempt += 1
            if attempt > 1:
                self._require_closed_breaker(request, attempt=attempt)
            self._limiter.acquire()
            conditional = entry is not None and bool(entry.etag or entry.last_modified)
            result = self._attempt(request, attempt, entry if conditional else None)
            if result.error is not None:
                raise result.error
            if result.kind is _Kind.ok and result.download is not None:
                return _Fetched(result.download, from_cache=False)
            if result.kind is _Kind.not_modified and conditional and entry is not None:
                touched = self._safe_touch(request.url)
                hit = self._from_cache(touched or entry, request)
                if hit is not None:
                    return _Fetched(hit, from_cache=True)
                # The cached body vanished or was corrupt: ask again without validators.
                self._safe_forget(request.url)
                entry = None
                if attempt < self._policy.max_attempts:
                    continue
            error, retry = self._classify(result, request)
            if not retry or attempt >= self._policy.max_attempts:
                raise error
            delay = self._delay(attempt, result.retry_after_s)
            if delay is None:
                raise error
            if self._breaker.is_open():
                self._require_closed_breaker(request, attempt=attempt + 1)
            self._sleep(delay)

    def _attempt(self, request: _Request, attempt: int, entry: CacheEntry | None) -> _Attempt:
        requested_at = self._clock.now()
        started = self._monotonic()
        headers = {"User-Agent": self._user_agent, "Accept-Encoding": "gzip, deflate"}
        if entry is not None:
            if entry.etag:
                headers["If-None-Match"] = entry.etag
            if entry.last_modified:
                headers["If-Modified-Since"] = entry.last_modified
        result = _Attempt(kind=_Kind.connection_error)
        staging: Path | None = None
        try:
            with self._http.stream("GET", request.url, headers=headers) as response:
                result.http_status = response.status_code
                if response.status_code == 200:
                    content_type = _header_value(response, "content-type")
                    if not content_type_in_family(content_type, request.family):
                        result.kind = _Kind.bad_content_type
                    elif self._declared_too_large(response, request.max_bytes):
                        result.kind = _Kind.too_large
                    else:
                        staging = self._new_staging_path(request.dest_dir)
                        size, digest = self._stream_body(response, staging, request, started)
                        result.kind, result.bytes = _Kind.ok, size
                        result.download = SecDownload(
                            url=request.url,
                            http_status=200,
                            retrieved_at=self._clock.now(),
                            etag=_header_value(response, "etag"),
                            last_modified=_header_value(response, "last-modified"),
                            content_type=content_type,
                            byte_size=size,
                            sha256=digest,
                            staging_path=staging,
                        )
                elif response.status_code == 304:
                    result.kind = _Kind.not_modified
                else:
                    result.kind = _Kind.http_error
                    result.retry_after_s = self._retry_after(response)
        except _TooLarge:
            result.kind = _Kind.too_large
        except _DeadlineExceeded:
            result.kind = _Kind.timeout
        except httpx.TimeoutException:
            result.kind = _Kind.timeout
        except httpx.DecodingError:
            result.kind = _Kind.decoding_error
        except httpx.HTTPError:
            result.kind = _Kind.connection_error
        except OSError:
            result.error = StorageError(
                ErrorCode.STORE_WRITE_FAILED,
                retryable=True,
                user_message="The SEC response could not be written to the staging directory.",
                details={"component": "sec_client", "failure": "staging_write_failed"},
            )
        if result.kind is not _Kind.ok or result.error is not None:
            result.download = None
            if staging is not None:
                staging.unlink(missing_ok=True)
        record = SecRequestRecord(
            requested_at=requested_at,
            host=request.host,
            path=request.path,
            purpose=request.purpose,
            attempt=min(attempt, 32767),
            http_status=result.http_status,
            outcome=_LOG_OUTCOME[result.kind],
            conditional=entry is not None,
            bytes=result.bytes if result.kind is _Kind.ok else None,
            duration_ms=max(0, int((self._monotonic() - started) * 1000)),
            job_id=self._job_id() if self._job_id is not None else None,
        )
        try:
            self._log.record(record)
        except BaseException:
            # The audit row could not be written: the download is not handed out (no staging
            # file is left behind) and the log's own CIIError propagates unchanged.
            if result.download is not None:
                result.download.staging_path.unlink(missing_ok=True)
            raise
        return result

    def _declared_too_large(self, response: httpx.Response, max_bytes: int) -> bool:
        # Content-Length bounds the decoded size only when no content coding is applied.
        if response.headers.get("content-encoding", "identity").strip().lower() != "identity":
            return False
        declared = response.headers.get("content-length", "").strip()
        return declared.isascii() and declared.isdigit() and int(declared) > max_bytes

    def _new_staging_path(self, directory: Path) -> Path:
        path = directory / f"sec-{uuid4().hex}"
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(handle)
        return path

    def _stream_body(
        self, response: httpx.Response, staging: Path, request: _Request, started: float
    ) -> tuple[int, str]:
        digest = hashlib.sha256()
        size = 0
        with staging.open("wb") as out:
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > request.max_bytes:
                    raise _TooLarge
                if request.deadline and self._monotonic() - started > self._policy.total_timeout_s:
                    raise _DeadlineExceeded
                digest.update(chunk)
                out.write(chunk)
        return size, digest.hexdigest()

    def _retry_after(self, response: httpx.Response) -> float | None:
        raw = (response.headers.get("retry-after") or "").strip()
        if not raw:
            return None
        if raw.isascii() and raw.isdigit():
            return float(int(raw))
        when: datetime | None = None
        try:
            when = parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError):
            when = None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0.0, (when - self._clock.now()).total_seconds())

    def _delay(self, attempt: int, retry_after_s: float | None) -> float | None:
        """Full jitter (G §3.2); ``None`` when ``Retry-After`` asks for more than the cap."""
        policy = self._policy
        backoff = min(policy.backoff_cap_s, policy.backoff_base_s * 2 ** (attempt - 1))
        delay = backoff * min(1.0, max(0.0, self._random()))
        if retry_after_s is not None:
            if retry_after_s > policy.backoff_cap_s:
                return None
            delay = max(delay, retry_after_s)
        return delay

    def _classify(self, result: _Attempt, request: _Request) -> tuple[SecError, bool]:
        status = result.http_status
        path = request.path

        def error(code: ErrorCode, retryable: bool, failure: str) -> SecError:
            return sec_error(
                code, retryable=retryable, failure=failure, http_status=status, url_path=path
            )

        if result.kind is _Kind.timeout:
            return error(ErrorCode.SEC_TIMEOUT, True, "timeout"), True
        if result.kind is _Kind.connection_error:
            return error(ErrorCode.SEC_CONNECTION, True, "connection_error"), True
        if result.kind is _Kind.decoding_error:
            return error(ErrorCode.SEC_CONNECTION, True, "content_decoding_failed"), True
        if result.kind is _Kind.too_large:
            return error(ErrorCode.SEC_TOO_LARGE, False, "too_large"), False
        if result.kind is _Kind.bad_content_type:
            return error(ErrorCode.SEC_BAD_CONTENT_TYPE, False, "unexpected_content_type"), False
        if status in (404, 410):
            return error(ErrorCode.SEC_HTTP_404, False, "not_found"), False
        if status == 403:
            self._breaker.record_403()
            return error(ErrorCode.SEC_HTTP_403, False, "forbidden"), False
        if status == 429:
            self._breaker.record_429()
            return error(ErrorCode.SEC_HTTP_429, True, "rate_limited"), True
        if status is not None and 500 <= status <= 599:
            return error(ErrorCode.SEC_HTTP_5XX, True, "server_error"), True
        # Redirects (refused), an unrequested 304 and any other status: never a definitive
        # answer (G §2.1 "any other status" is transient), but not retried within the request.
        return error(ErrorCode.SEC_CONNECTION, True, "unexpected_status"), False

    def _require_closed_breaker(self, request: _Request, *, attempt: int) -> None:
        if not self._breaker.is_open():
            return
        self._log.record(
            SecRequestRecord(
                requested_at=self._clock.now(),
                host=request.host,
                path=request.path,
                purpose=request.purpose,
                attempt=min(attempt, 32767),
                outcome=SecRequestOutcome.circuit_open,
                job_id=self._job_id() if self._job_id is not None else None,
            )
        )
        raise sec_error(
            ErrorCode.SEC_CIRCUIT_OPEN,
            retryable=True,
            failure="circuit_open",
            url_path=request.path,
        )

    # --- cache ---------------------------------------------------------------------------------

    def _from_cache(self, entry: CacheEntry, request: _Request) -> SecDownload | None:
        """A fresh staging copy of a cached body, re-hashed; ``None`` if missing or corrupt."""
        source: BinaryIO | None = None
        staging: Path | None = None
        ok = False
        try:
            source = self._cache.open_body(entry)
            if source is not None:
                staging = self._new_staging_path(request.dest_dir)
                digest = hashlib.sha256()
                size = 0
                with staging.open("wb") as out:
                    while chunk := source.read(_COPY_CHUNK):
                        size += len(chunk)
                        if size > request.max_bytes:
                            break
                        digest.update(chunk)
                        out.write(chunk)
                ok = size == entry.byte_size and digest.hexdigest() == entry.sha256
        except (OSError, ValueError):
            ok = False
        finally:
            if source is not None:
                source.close()
        if not ok or staging is None:
            if staging is not None:
                staging.unlink(missing_ok=True)
            return None
        return SecDownload(
            url=entry.url,
            http_status=entry.http_status,
            retrieved_at=entry.retrieved_at,
            etag=entry.etag,
            last_modified=entry.last_modified,
            content_type=entry.content_type,
            byte_size=entry.byte_size,
            sha256=entry.sha256,
            staging_path=staging,
        )

    def _remember(self, download: SecDownload, *, immutable: bool) -> None:
        entry = CacheEntry(
            url=download.url,
            sha256=download.sha256,
            byte_size=download.byte_size,
            http_status=download.http_status,
            retrieved_at=download.retrieved_at,
            validated_at=download.retrieved_at,
            etag=download.etag,
            last_modified=download.last_modified,
            content_type=download.content_type,
            immutable=immutable,
        )
        try:
            self._cache.store(entry, download.staging_path)
        except (OSError, ValueError):
            pass  # the cache is an accelerator; the next call simply asks SEC again

    def _safe_cache_get(self, url: str) -> CacheEntry | None:
        try:
            return self._cache.get(url)
        except (OSError, ValueError):
            return None

    def _safe_touch(self, url: str) -> CacheEntry | None:
        try:
            return self._cache.touch(url, self._clock.now())
        except (OSError, ValueError):
            return None

    def _safe_forget(self, url: str) -> None:
        try:
            self._cache.forget(url)
        except (OSError, ValueError):
            pass


if TYPE_CHECKING:  # static proof that the client and the URL builder satisfy api.py
    _client: type[SecClient] = HttpSecClient
    _urls: type[SecUrls] = EdgarUrls

__all__ = [
    "ContentFamily",
    "HttpSecClient",
    "SecClientPolicy",
    "content_type_in_family",
]
