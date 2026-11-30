"""S3-compatible ``ObjectStore`` adapter for Supabase Storage (ADR-0017 D-07; ADR-0005; G §8).

Supabase Storage is reached through its S3-compatible API with path-style addressing:
``{endpoint}/{bucket}/{key}``, where the endpoint is an absolute HTTPS base such as
``https://<project-ref>.supabase.co/storage/v1/s3``. The endpoint's own path prefix is part of
every request path and therefore of the SigV4 canonical URI.

Design decision, flagged for owner review
    Requests are signed with AWS Signature Version 4 (``sigv4.py``) and sent over the same hardened
    ``httpx`` transport as the other provider adapters, instead of through boto3 (F §3 names boto3
    in a comment). Reasons:

    * one hardened transport: no ambient proxy, environment, credential-file or instance-metadata
      discovery, redirects off, bounded responses, verified TLS and explicit timeouts;
    * a much smaller dependency surface (no boto3/botocore/s3transfer);
    * fully offline tests with ``httpx.MockTransport`` (``tests/fakes/s3_http.py``).

    The choice is contained behind the provider-neutral ``ObjectStore`` port.

What the adapter can and cannot do
    Object ``HEAD``, ``GET``, conditional ``PUT`` and ``DELETE`` on content-addressed keys, and
    ``ListObjectsV2`` on the configured bucket. It has no method that creates, lists or deletes
    buckets, sets ACLs or policies, or produces public or presigned URLs, and a request hook
    refuses any request outside that set (defence in depth): another host, another bucket, a key
    that is not a content address, a sub-resource query or any other method never leaves the
    process. ADR-0017 D-07 does not authorize bucket creation or live Supabase operations; the
    bucket must already exist and this module is exercised offline only.

Put protocol (``base.py``; G §8 step 2)
    1. Validate the key and content type, read the stored bytes (bounded) and verify, before any
       network call, that the SHA-256 of the *original* bytes (gzip is decompressed with a bound)
       equals the digest in the key; otherwise ``STORE_HASH_MISMATCH``.
    2. ``HEAD``. Same stored size: no write, ``existed=True``. Different size:
       ``STORE_HASH_MISMATCH``.
    3. ``PUT`` with ``If-None-Match: *`` (conditional create). ``412``/``409`` means another writer
       created the object first: ``HEAD`` again and compare sizes as in step 2.
    4. After a successful ``PUT``, ``HEAD`` must report the size that was sent.

    The adapter never sends an unconditional ``PUT``. Whether Supabase Storage enforces
    ``If-None-Match`` on ``PutObject`` has not been verified against the live service (no live
    call is authorized). If a server ignored the header, the only exposure is the window between
    step 2 and step 3, and the key is a content address, so the bytes written there decode to the
    same original content.

Integrity and limits
    The payload hash is always signed and sent as ``x-amz-content-sha256``. ``Content-Encoding`` is
    never set and any encoded response is refused, so ``get`` returns exactly the stored bytes.
    Objects are bounded by ``max_object_bytes`` in both directions (a larger declared
    ``Content-Length`` is refused before reading, and streamed bytes are counted); every other
    response body is bounded to 2 MiB. Objects are held in memory.

Timeouts
    ``timeout_s`` is the httpx per-operation timeout and also the checked deadline of
    ``httpx_guards`` for the whole exchange, so it has to cover the largest upload or download.

Errors
    Every failure is a ``StorageError`` with a fixed message, raised outside ``except`` blocks so
    that no library exception, header or body is chained to it. ``details`` holds only
    ``component``, ``provider``, ``failure`` and ``http_status``. Credentials, signatures,
    ``Authorization`` headers and response bodies never appear in errors, logs or ``repr``. The
    adapter does not retry; ``retryable`` tells the caller whether it may.
"""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import BinaryIO, Self
from urllib.parse import urlparse

import httpx
from lxml import etree

from cii import __version__
from cii.config import ConfigurationError, validate_https_base_url
from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.contracts.storage import ObjectMeta, PutResult
from cii.platform.httpx_guards import (
    DEFAULT_MAX_RESPONSE_BYTES,
    UnsafeResponse,
    header_value_is_safe,
    request_identity_encoding,
    response_guard,
    stamp_deadline,
)
from cii.platform.objectstore.codec import (
    DEFAULT_MAX_DECOMPRESSED_BYTES,
    is_content_address,
    read_stored_bytes,
    require_content_type,
    require_listing_prefix,
    require_valid_key,
    storage_failure,
    verify_content_address,
)
from cii.platform.objectstore.keys import digest_of_key
from cii.platform.objectstore.sigv4 import (
    SigV4Credentials,
    SigV4Signer,
    payload_sha256,
    utc_now,
)
from cii.platform.tls import default_verified_context, has_tls_cause

_log = logging.getLogger(__name__)

_PROVIDER = "s3"
_SERVICE = "s3"
_ALLOWED_METHODS = frozenset({"GET", "HEAD", "PUT", "DELETE"})
_MAX_CONTROL_BYTES = DEFAULT_MAX_RESPONSE_BYTES
_MAX_SINGLE_PUT_BYTES = 5 * 1024 * 1024 * 1024  # S3 limit for one PutObject
_MAX_DECLARED_OBJECT_BYTES = 5 * 1024 * 1024 * 1024 * 1024  # largest S3 object (HEAD sanity bound)
_LIST_PAGE_SIZE = 1000
_MAX_CONTINUATION_TOKEN_LENGTH = 4096
_MAX_CONTENT_TYPE_LENGTH = 255

# Request-extension key that selects the response bound: object body, HEAD (no body) or control.
_KIND_KEY = "cii.s3.response_kind"
_KIND_CONTROL = "control"
_KIND_OBJECT = "object"
_KIND_HEAD = "head"
# Set on the request by the response hook when the object-sized bound was applied to a response.
_OBJECT_BODY_KEY = "cii.s3.object_body"

_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?")
_ENDPOINT_SEGMENT = re.compile(r"[A-Za-z0-9._~-]+")
_REGION = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
_ACCESS_KEY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,127}")
_OBJECT_PATH = re.compile(rb"/blobs/sha256/([0-9a-f]{2})/([0-9a-f]{64})(?:\.gz)?")
_LIST_QUERY_NAMES = frozenset({b"list-type", b"prefix", b"continuation-token", b"max-keys"})


class S3RequestRefused(PermissionError):
    """Raised if anything attempts a request outside the adapter's fixed set of S3 calls."""


def _split_endpoint(endpoint_url: str) -> tuple[str, str]:
    """Return ``(authority, path prefix)`` of a validated endpoint; never echoes the value."""
    validate_https_base_url(endpoint_url, "S3 endpoint URL")
    parsed = urlparse(endpoint_url)
    host = parsed.hostname or ""
    if not endpoint_url.isascii() or not _HOST.fullmatch(host):
        raise ConfigurationError("S3 endpoint URL must use a plain ASCII DNS host name")
    path = parsed.path.rstrip("/")
    segments = path.split("/")[1:] if path else []
    if any(
        not _ENDPOINT_SEGMENT.fullmatch(segment) or segment in (".", "..") for segment in segments
    ):
        raise ConfigurationError("S3 endpoint URL path must contain only plain path segments")
    port = parsed.port
    authority = host if port in (None, 443) else f"{host}:{port}"
    return authority, path


@dataclass(frozen=True, slots=True)
class S3ObjectStoreConfig:
    """Plain configuration of the S3 adapter (wired from ``Settings`` by the caller).

    ``timeout_s`` bounds one whole exchange (see the module docstring). ``max_object_bytes`` bounds
    stored bytes in both directions; ``max_original_bytes`` bounds the decompression that verifies
    a gzip object before it is written.
    """

    endpoint_url: str
    region: str
    bucket: str
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)
    timeout_s: float = 60.0
    connect_timeout_s: float = 10.0
    max_object_bytes: int = 256 * 1024 * 1024
    max_original_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES
    max_list_pages: int = 10_000

    def __post_init__(self) -> None:
        _split_endpoint(self.endpoint_url)
        if not _REGION.fullmatch(self.region):
            raise ConfigurationError(
                "S3 region must be lower-case letters, digits and hyphens (1 to 63 characters)"
            )
        if not _BUCKET.fullmatch(self.bucket) or ".." in self.bucket:
            raise ConfigurationError(
                "S3 bucket must be 3 to 63 lower-case letters, digits, hyphens or dots, "
                "starting and ending with a letter or digit"
            )
        if not header_value_is_safe(self.access_key_id) or not _ACCESS_KEY_ID.fullmatch(
            self.access_key_id
        ):
            raise ConfigurationError(
                "S3 access key id must be 3 to 128 letters, digits, dots, underscores or hyphens"
            )
        if not self.secret_access_key.strip() or not header_value_is_safe(self.secret_access_key):
            raise ConfigurationError(
                "S3 secret access key must contain only printable ASCII characters and no "
                "whitespace"
            )
        if not 0 < self.timeout_s <= 120:
            raise ConfigurationError("S3 timeout must be greater than 0 and at most 120")
        if not 0 < self.connect_timeout_s <= 60:
            raise ConfigurationError("S3 connect timeout must be greater than 0 and at most 60")
        if not _is_int_between(self.max_object_bytes, 1, _MAX_SINGLE_PUT_BYTES):
            raise ConfigurationError("S3 maximum object size must be between 1 byte and 5 GiB")
        if not _is_int_between(self.max_original_bytes, 1, None):
            raise ConfigurationError("S3 maximum original size must be a positive integer")
        if not _is_int_between(self.max_list_pages, 1, 1_000_000):
            raise ConfigurationError("S3 maximum listing pages must be between 1 and 1000000")


def _is_int_between(value: object, low: int, high: int | None) -> bool:
    if not isinstance(value, int) or isinstance(value, bool):
        return False
    return value >= low and (high is None or value <= high)


def _confinement_hook(authority: str, bucket_path: str) -> Callable[[httpx.Request], None]:
    """Request hook: allow only this adapter's S3 calls on the configured bucket."""
    root = bucket_path.encode("ascii")

    def confine(request: httpx.Request) -> None:
        url = request.url
        if url.scheme != "https" or url.netloc != authority.encode("ascii"):
            raise S3RequestRefused("The request is outside the configured S3 endpoint")
        if request.method not in _ALLOWED_METHODS:
            raise S3RequestRefused("The S3 adapter only issues GET, HEAD, PUT and DELETE")
        path, _, query = url.raw_path.partition(b"?")
        if path == root:
            if request.method != "GET" or not _is_listing_query(query):
                raise S3RequestRefused("The S3 adapter performs no bucket-level operation")
            return
        if not path.startswith(root + b"/"):
            raise S3RequestRefused("The request is outside the configured S3 bucket")
        match = _OBJECT_PATH.fullmatch(path[len(root) :])
        if match is None or match.group(1) != match.group(2)[:2]:
            raise S3RequestRefused("The request does not address a content-addressed object")
        if query:
            raise S3RequestRefused("The S3 adapter uses no object sub-resource")

    return confine


def _is_listing_query(query: bytes) -> bool:
    pairs = [item.partition(b"=") for item in query.split(b"&")] if query else []
    names = [name for name, _, _ in pairs]
    return (
        (b"list-type", b"=", b"2") in pairs
        and len(set(names)) == len(names)
        and set(names) <= _LIST_QUERY_NAMES
    )


def _response_hook(max_object_bytes: int) -> Callable[[httpx.Response], None]:
    """Response hook: bound every body; only a successful object GET may be object-sized."""
    control = response_guard(_MAX_CONTROL_BYTES)
    object_body = response_guard(max_object_bytes)
    head = response_guard(_MAX_DECLARED_OBJECT_BYTES)  # Content-Length describes the object

    def guard(response: httpx.Response) -> None:
        kind = response.request.extensions.get(_KIND_KEY)
        if kind == _KIND_HEAD and response.request.method == "HEAD":
            head(response)
        elif kind == _KIND_OBJECT and response.status_code == 200:
            response.request.extensions[_OBJECT_BODY_KEY] = True
            object_body(response)
        else:
            control(response)

    return guard


def _xml_root(body: bytes) -> etree._Element | None:
    """Parse a bounded S3 XML body with entities, DTDs and network access disabled."""
    if not body or b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        return None
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
        recover=False,
    )
    root: etree._Element | None = None
    try:
        root = etree.fromstring(body, parser)
    except (etree.LxmlError, ValueError):
        return None
    if root is None or root.getroottree().docinfo.internalDTD is not None:
        return None
    return root


def _local_name(element: etree._Element) -> str:
    tag = element.tag
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _child_text(element: etree._Element, name: str) -> str | None:
    for child in element:
        if _local_name(child) == name:
            return child.text or ""
    return None


def _error_code(body: bytes) -> str | None:
    """The ``<Code>`` of an S3 ``<Error>`` document, used only to choose a fixed failure slug."""
    root = _xml_root(body)
    if root is None or _local_name(root) != "Error":
        return None
    return _child_text(root, "Code")


@dataclass(frozen=True, slots=True)
class _ListPage:
    keys: tuple[str, ...]
    next_token: str | None


def _parse_listing(body: bytes) -> _ListPage | None:
    """Parse one ``ListObjectsV2`` page; ``None`` for anything that is not a complete page."""
    root = _xml_root(body)
    if root is None or _local_name(root) != "ListBucketResult":
        return None
    keys: list[str] = []
    for child in root:
        if _local_name(child) != "Contents":
            continue
        key = _child_text(child, "Key")
        if not key:
            return None
        keys.append(key)
    truncated = (_child_text(root, "IsTruncated") or "").strip().lower()
    if truncated == "false":
        return _ListPage(tuple(keys), None)
    token = _child_text(root, "NextContinuationToken")
    if truncated != "true" or not token or len(token) > _MAX_CONTINUATION_TOKEN_LENGTH:
        return None
    return _ListPage(tuple(keys), token)


@dataclass(frozen=True, slots=True)
class _Reply:
    status: int
    headers: httpx.Headers  # response headers
    body: bytes


def _declared_length(headers: httpx.Headers) -> int | None:
    declared = headers.get("content-length", "").strip()
    if declared.isascii() and declared.isdigit():
        return int(declared)
    return None


class S3ObjectStore:
    """``ObjectStore`` over an S3-compatible API (Supabase Storage), path-style, SigV4-signed."""

    def __init__(
        self,
        config: S3ObjectStoreConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._config = config
        self._authority, endpoint_path = _split_endpoint(config.endpoint_url)
        self._origin = f"https://{self._authority}"
        self._bucket_path = f"{endpoint_path}/{config.bucket}"
        self._signer = SigV4Signer(
            SigV4Credentials(config.access_key_id, config.secret_access_key),
            region=config.region,
            service=_SERVICE,
            clock=clock,
        )
        self._http = httpx.Client(
            headers={"User-Agent": f"cii/{__version__}", "Accept": "*/*"},
            verify=default_verified_context(),
            timeout=httpx.Timeout(config.timeout_s, connect=config.connect_timeout_s),
            follow_redirects=False,
            # No proxy, CA bundle or credentials from the process environment: the route and the
            # identity of a signed request are decided by CII's own configuration only.
            trust_env=False,
            transport=transport,
            event_hooks={
                "request": [
                    _confinement_hook(self._authority, self._bucket_path),
                    request_identity_encoding,
                    stamp_deadline,
                ],
                "response": [_response_hook(config.max_object_bytes)],
            },
        )

    def __repr__(self) -> str:
        return (
            f"S3ObjectStore(endpoint_url={self._config.endpoint_url!r}, "
            f"region={self._config.region!r}, bucket={self._config.bucket!r})"
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def storage_uri(self, key: str) -> str:
        """``s3://{bucket}/{key}`` for ``storage_location.storage_uri`` (ADR-0005 decision 8)."""
        require_valid_key(key, ErrorCode.STORE_READ_FAILED, provider=_PROVIDER)
        return f"s3://{self._config.bucket}/{key}"

    # --- port ------------------------------------------------------------------------------

    def put(self, key: str, src: BinaryIO, *, content_type: str, codec: StorageCodec) -> PutResult:
        code = ErrorCode.STORE_WRITE_FAILED
        require_valid_key(key, code, codec, provider=_PROVIDER)
        require_content_type(content_type, provider=_PROVIDER)
        data = read_stored_bytes(src, max_bytes=self._config.max_object_bytes, provider=_PROVIDER)
        verify_content_address(
            key,
            data,
            codec,
            max_original_bytes=self._config.max_original_bytes,
            provider=_PROVIDER,
        )
        size = len(data)

        existing = self._head_object("put", code, key)
        if existing is not None:
            return self._reconcile(existing, key, size, codec)

        reply = self._exchange(
            "put",
            code,
            "PUT",
            key=key,
            headers={
                "content-type": content_type,
                "if-none-match": "*",
                "x-amz-meta-cii-codec": codec.value,
                "x-amz-meta-cii-sha256": digest_of_key(key),
            },
            body=data,
        )
        if reply.status in (409, 412):
            # Another writer created the object between the HEAD and the conditional PUT.
            winner = self._head_object("put", code, key)
            if winner is None:
                raise self._logged(
                    "put",
                    self._error(
                        code,
                        retryable=True,
                        failure="conditional_write_conflict",
                        message="The object store reported a conflicting write; retry the put.",
                        http_status=reply.status,
                    ),
                )
            return self._reconcile(winner, key, size, codec)
        if reply.status == 404:
            raise self._logged("put", self._bucket_missing(code))
        if reply.status not in (200, 201, 204):
            raise self._logged("put", self._status_error(code, reply.status))

        written = self._head_object("put", code, key)
        if written is None:
            raise self._logged(
                "put",
                self._error(
                    code,
                    retryable=True,
                    failure="write_not_visible",
                    message="The object store accepted the write but does not show the object.",
                ),
            )
        if written.stored_byte_size != size:
            raise self._logged(
                "put",
                self._error(
                    ErrorCode.STORE_HASH_MISMATCH,
                    retryable=False,
                    failure="stored_size_mismatch",
                    message="The stored object does not have the size that was written.",
                ),
            )
        return PutResult(key=key, existed=False, stored_byte_size=size, codec=codec)

    def get(self, key: str) -> BinaryIO:
        code = ErrorCode.STORE_READ_FAILED
        require_valid_key(key, code, provider=_PROVIDER)
        reply = self._exchange("get", code, "GET", key=key, kind=_KIND_OBJECT)
        if reply.status == 404:
            if _error_code(reply.body) == "NoSuchBucket":
                raise self._logged("get", self._bucket_missing(code))
            # A missing key is an ordinary answer, not a failure of the store: not logged.
            raise self._error(
                ErrorCode.STORE_NOT_FOUND,
                retryable=False,
                failure="not_found",
                message="The requested object does not exist.",
                http_status=404,
            )
        if reply.status != 200:
            raise self._logged("get", self._status_error(code, reply.status))
        return io.BytesIO(reply.body)

    def head(self, key: str) -> ObjectMeta | None:
        code = ErrorCode.STORE_READ_FAILED
        require_valid_key(key, code, provider=_PROVIDER)
        return self._head_object("head", code, key)

    def delete(self, key: str) -> None:
        """Remove one object (retention and purge processes of E §7 only). Idempotent."""
        code = ErrorCode.STORE_WRITE_FAILED
        require_valid_key(key, code, provider=_PROVIDER)
        reply = self._exchange("delete", code, "DELETE", key=key)
        if reply.status == 404:
            if _error_code(reply.body) == "NoSuchBucket":
                raise self._logged("delete", self._bucket_missing(code))
            return  # the object is already absent
        if reply.status not in (200, 202, 204):
            raise self._logged("delete", self._status_error(code, reply.status))

    def iter_keys(self, prefix: str) -> Iterator[str]:
        """Yield the content-addressed keys that start with ``prefix`` (``ListObjectsV2``)."""
        listed_prefix = require_listing_prefix(prefix, provider=_PROVIDER)
        return self._iter_listing(prefix, listed_prefix)

    # --- internals -------------------------------------------------------------------------

    def _iter_listing(self, prefix: str, listed_prefix: str) -> Iterator[str]:
        code = ErrorCode.STORE_READ_FAILED
        token: str | None = None
        for _ in range(self._config.max_list_pages):
            query = [
                ("list-type", "2"),
                ("max-keys", str(_LIST_PAGE_SIZE)),
                ("prefix", listed_prefix),
            ]
            if token is not None:
                query.append(("continuation-token", token))
            reply = self._exchange("list", code, "GET", query=query)
            if reply.status == 404:
                raise self._logged("list", self._bucket_missing(code))
            if reply.status != 200:
                raise self._logged("list", self._status_error(code, reply.status))
            page = _parse_listing(reply.body)
            if page is None or (page.next_token is not None and page.next_token == token):
                raise self._logged("list", self._malformed(code))
            for key in page.keys:
                if key.startswith(prefix) and is_content_address(key):
                    yield key
            if page.next_token is None:
                return
            token = page.next_token
        raise self._logged(
            "list",
            self._error(
                code,
                retryable=False,
                failure="listing_too_long",
                message="The object listing exceeds the configured number of pages.",
            ),
        )

    def _reconcile(
        self, existing: ObjectMeta, key: str, size: int, codec: StorageCodec
    ) -> PutResult:
        if existing.stored_byte_size != size:
            raise self._logged(
                "put",
                self._error(
                    ErrorCode.STORE_HASH_MISMATCH,
                    retryable=False,
                    failure="size_mismatch",
                    message="An object with this key exists with a different size.",
                ),
            )
        return PutResult(key=key, existed=True, stored_byte_size=size, codec=codec)

    def _head_object(self, operation: str, code: ErrorCode, key: str) -> ObjectMeta | None:
        reply = self._exchange(operation, code, "HEAD", key=key, kind=_KIND_HEAD)
        if reply.status == 404:
            return None
        if reply.status != 200:
            raise self._logged(operation, self._status_error(code, reply.status))
        size = _declared_length(reply.headers)
        if size is None:
            raise self._logged(operation, self._malformed(code))
        content_type = reply.headers.get("content-type", "").strip()
        if len(content_type) > _MAX_CONTENT_TYPE_LENGTH or not content_type.isprintable():
            content_type = ""
        return ObjectMeta(key=key, stored_byte_size=size, content_type=content_type or None)

    def _exchange(
        self,
        operation: str,
        code: ErrorCode,
        method: str,
        *,
        key: str | None = None,
        query: Sequence[tuple[str, str]] = (),
        headers: Mapping[str, str] | None = None,
        body: bytes = b"",
        kind: str = _KIND_CONTROL,
    ) -> _Reply:
        """Sign, send and read one bounded exchange; translate every transport failure."""
        path = self._bucket_path if key is None else f"{self._bucket_path}/{key}"
        error: StorageError | None = None
        reply: _Reply | None = None
        try:
            signed = self._signer.sign(
                method=method,
                host=self._authority,
                path=path,
                query=query,
                headers=headers,
                payload_hash=payload_sha256(body),
            )
            request_headers = dict(signed.headers)
            if method == "PUT":
                request_headers["content-length"] = str(len(body))
            request = self._http.build_request(
                method,
                self._origin + signed.target,
                headers=request_headers,
                content=body if method == "PUT" else None,
                extensions={_KIND_KEY: kind},
            )
            if request.url.raw_path != signed.target.encode("ascii"):
                # The bytes on the wire must be the bytes that were signed.
                raise S3RequestRefused("The request target changed after signing")
            response = self._http.send(request, stream=True)
            try:
                limit = (
                    self._config.max_object_bytes
                    if request.extensions.get(_OBJECT_BODY_KEY)
                    else _MAX_CONTROL_BYTES
                )
                payload = b"" if method == "HEAD" else _read_body(response, limit)
            finally:
                response.close()
            reply = _Reply(response.status_code, response.headers, payload)
        except httpx.TimeoutException:
            error = self._error(
                code,
                retryable=True,
                failure="timeout",
                message="The object store did not respond within the timeout.",
            )
        except httpx.TransportError as exc:
            if has_tls_cause(exc):
                error = self._error(
                    code,
                    retryable=False,
                    failure="tls",
                    message="TLS verification of the object store endpoint failed.",
                )
            else:
                error = self._error(
                    code,
                    retryable=True,
                    failure="connection",
                    message="The object store is unreachable or closed the connection.",
                )
        except UnsafeResponse as exc:
            message = "The object store returned a response that CII refuses to read."
            if exc.reason != "too_large":
                failure = "content_encoding_refused"
            elif exc.request.extensions.get(_OBJECT_BODY_KEY):
                failure = "object_too_large"
                message = "The object is larger than the configured size limit."
            else:
                failure = "response_too_large"
            error = self._error(code, retryable=False, failure=failure, message=message)
        except httpx.HTTPError:
            error = self._malformed(code)
        except S3RequestRefused:
            error = self._error(
                code,
                retryable=False,
                failure="request_refused",
                message="The object store adapter refused to send the request.",
            )
        except Exception:  # noqa: BLE001 - F §6 rule 1: no raw library exception escapes
            error = self._error(
                code,
                retryable=False,
                failure="client_error",
                message="The object store client failed unexpectedly.",
            )
        if error is not None:
            raise self._logged(operation, error)
        assert reply is not None
        return reply

    @staticmethod
    def _error(
        code: ErrorCode,
        *,
        retryable: bool,
        failure: str,
        message: str,
        http_status: int | None = None,
    ) -> StorageError:
        return storage_failure(
            code,
            failure=failure,
            message=message,
            retryable=retryable,
            provider=_PROVIDER,
            http_status=http_status,
        )

    @staticmethod
    def _logged(operation: str, error: StorageError) -> StorageError:
        """Log a failure with fixed, secret-free fields (never the key, URL, headers or body)."""
        _log.warning(
            "object_store call failed provider=%s operation=%s code=%s retryable=%s failure=%s "
            "http_status=%s",
            _PROVIDER,
            operation,
            error.code.value,
            error.retryable,
            error.details.get("failure"),
            error.details.get("http_status"),
        )
        return error

    def _malformed(self, code: ErrorCode) -> StorageError:
        return self._error(
            code,
            retryable=False,
            failure="malformed_response",
            message="The object store returned a response with an unexpected shape.",
        )

    def _bucket_missing(self, code: ErrorCode) -> StorageError:
        return self._error(
            code,
            retryable=False,
            failure="bucket_missing",
            message="The configured object store bucket does not exist.",
            http_status=404,
        )

    def _status_error(self, code: ErrorCode, status: int) -> StorageError:
        if status in (401, 403):
            return self._error(
                code,
                retryable=False,
                failure="authentication",
                message="The object store rejected the configured credentials.",
                http_status=status,
            )
        if status == 408:
            return self._error(
                code,
                retryable=True,
                failure="request_timeout",
                message="The object store timed out while handling the request.",
                http_status=status,
            )
        if status == 429:
            return self._error(
                code,
                retryable=True,
                failure="rate_limited",
                message="The object store is rate limiting requests.",
                http_status=status,
            )
        if status >= 500:
            return self._error(
                code,
                retryable=True,
                failure="unavailable",
                message="The object store is temporarily unavailable.",
                http_status=status,
            )
        if 300 <= status < 400:
            return self._error(
                code,
                retryable=False,
                failure="redirect_refused",
                message="The object store answered with a redirect, which CII does not follow.",
                http_status=status,
            )
        return self._error(
            code,
            retryable=False,
            failure="unexpected_status",
            message="The object store returned an unexpected HTTP status.",
            http_status=status,
        )


def _read_body(response: httpx.Response, limit: int) -> bytes:
    """Read a response body, counting bytes against ``limit`` and the declared length."""
    declared = _declared_length(response.headers)
    if declared is not None and declared > limit:
        raise UnsafeResponse("too_large", response.request)
    buffer = io.BytesIO()
    received = 0
    for chunk in response.iter_bytes():
        received += len(chunk)
        if received > limit:
            raise UnsafeResponse("too_large", response.request)
        buffer.write(chunk)
    if declared is not None and received != declared:
        raise httpx.RemoteProtocolError(
            "response body is shorter or longer than declared", request=response.request
        )
    return buffer.getvalue()


__all__ = ["S3ObjectStore", "S3ObjectStoreConfig", "S3RequestRefused"]
