"""In-memory S3-compatible service for ``httpx.MockTransport`` (the offline "Supabase Storage").

Path-style addressing under an endpoint path prefix: ``{endpoint path}/{bucket}/{key}``.

* Every request must carry a valid AWS Signature Version 4, recomputed here with the production
  signer from the bytes that actually arrived (wire path and query, signed headers, body hash);
  anything else is answered with ``403`` and an S3 ``<Error>`` document.
* ``HEAD``/``GET``/``PUT``/``DELETE`` on objects and ``ListObjectsV2`` with pagination.
  ``PUT`` honours ``If-None-Match: *`` with ``412 PreconditionFailed``.
* Every request is recorded. ``unconditional_puts`` and ``overwrites`` let a test prove that no
  overwriting request was ever sent, and ``unsupported_calls`` that no bucket-level or
  sub-resource call was attempted.

All credentials below are obviously fake values used to prove that secrets never leak.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import unquote
from xml.sax.saxutils import escape

import httpx

from cii.platform.objectstore.s3 import S3ObjectStoreConfig
from cii.platform.objectstore.sigv4 import SigningError, SigV4Credentials, sign_request

S3_TEST_ENDPOINT = "https://project-ref.storage.example.test/storage/v1/s3"
S3_TEST_REGION = "us-east-1"
S3_TEST_BUCKET = "cii-test-artifacts"
S3_TEST_ACCESS_KEY_ID = "s3-test-access-id-DO-NOT-LEAK-77cc"
S3_TEST_SECRET_KEY = "s3-test-secret-DO-NOT-LEAK-55aa"
UPSTREAM_SECRET_BODY = "s3-upstream-detail-must-not-leak"
FIXED_NOW = datetime(2026, 11, 25, 12, 0, 0, tzinfo=UTC)

_XMLNS = "http://s3.amazonaws.com/doc/2006-03-01/"
_MAX_SKEW = timedelta(minutes=15)
_TOKEN_PREFIX = "tok+/= "  # reserved characters and a space: the client must encode it correctly
_AUTHORIZATION = re.compile(
    r"AWS4-HMAC-SHA256 Credential=(?P<key>[^/,\s]+)/(?P<date>\d{8})/(?P<region>[^/,\s]+)/"
    r"(?P<service>[^/,\s]+)/aws4_request,\s?SignedHeaders=(?P<headers>[a-z0-9;-]+),\s?"
    r"Signature=(?P<signature>[0-9a-f]{64})"
)
_ALWAYS_SIGNED = frozenset({"host", "x-amz-date", "x-amz-content-sha256"})

Intercept = Callable[["FakeS3Service", httpx.Request], httpx.Response | None]


def fixed_clock() -> datetime:
    return FIXED_NOW


def s3_config(**overrides: Any) -> S3ObjectStoreConfig:
    values: dict[str, Any] = {
        "endpoint_url": S3_TEST_ENDPOINT,
        "region": S3_TEST_REGION,
        "bucket": S3_TEST_BUCKET,
        "access_key_id": S3_TEST_ACCESS_KEY_ID,
        "secret_access_key": S3_TEST_SECRET_KEY,
        "timeout_s": 5.0,
        "connect_timeout_s": 2.0,
    }
    values.update(overrides)
    return S3ObjectStoreConfig(**values)


@dataclass(frozen=True)
class StoredObject:
    body: bytes
    content_type: str | None
    metadata: dict[str, str] = field(default_factory=dict)


def error_document(code: str, message: str = UPSTREAM_SECRET_BODY) -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><Error><Code>{escape(code)}</Code>'
        f"<Message>{escape(message)}</Message><RequestId>fake</RequestId></Error>"
    ).encode()


def error_response(status: int, code: str) -> httpx.Response:
    return httpx.Response(
        status, content=error_document(code), headers={"Content-Type": "application/xml"}
    )


class FakeS3Service:
    def __init__(
        self,
        *,
        endpoint_path: str = "/storage/v1/s3",
        bucket: str = S3_TEST_BUCKET,
        region: str = S3_TEST_REGION,
        access_key_id: str = S3_TEST_ACCESS_KEY_ID,
        secret_access_key: str = S3_TEST_SECRET_KEY,
        clock: Callable[[], datetime] = fixed_clock,
        page_size: int = 1000,
        enforce_if_none_match: bool = True,
        intercept: Intercept | None = None,
    ) -> None:
        self.endpoint_path = endpoint_path
        self.bucket = bucket
        self.region = region
        self._credentials = SigV4Credentials(access_key_id, secret_access_key)
        self.clock = clock
        self.page_size = page_size
        self.enforce_if_none_match = enforce_if_none_match
        # Called for every correctly signed request before routing; a response short-circuits.
        self.intercept = intercept
        self.objects: dict[str, StoredObject] = {}
        self.requests: list[httpx.Request] = []
        self.rejected_signatures = 0
        self.unconditional_puts = 0
        self.overwrites = 0
        self.unsupported_calls: list[str] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def seed(self, key: str, body: bytes, content_type: str | None = "text/html") -> None:
        """Place an object directly, as another writer would."""
        self.objects[key] = StoredObject(body, content_type)

    def methods(self) -> list[str]:
        return [request.method for request in self.requests]

    # --- request handling ----------------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        refused = self._verify_signature(request)
        if refused is not None:
            self.rejected_signatures += 1
            return refused
        if self.intercept is not None:
            intercepted = self.intercept(self, request)
            if intercepted is not None:
                return intercepted
        raw_path, _, raw_query = request.url.raw_path.decode("ascii").partition("?")
        query = _parse_query(raw_query)
        path = unquote(raw_path)
        prefix = self.endpoint_path + "/"
        if not path.startswith(prefix):
            return error_response(404, "NoSuchBucket")
        bucket, _, key = path[len(prefix) :].partition("/")
        if bucket != self.bucket:
            return error_response(404, "NoSuchBucket")
        if not key:
            if request.method == "GET" and query.get("list-type") == "2":
                return self._list(query)
            self.unsupported_calls.append(f"{request.method} bucket")
            return error_response(405, "MethodNotAllowed")
        if query:
            self.unsupported_calls.append(f"{request.method} object sub-resource")
            return error_response(501, "NotImplemented")
        if request.method == "HEAD":
            return self._head(key)
        if request.method == "GET":
            return self._get(key)
        if request.method == "PUT":
            return self._put(key, request)
        if request.method == "DELETE":
            self.objects.pop(key, None)
            return httpx.Response(204)
        self.unsupported_calls.append(f"{request.method} object")
        return error_response(405, "MethodNotAllowed")

    def _verify_signature(self, request: httpx.Request) -> httpx.Response | None:
        match = _AUTHORIZATION.fullmatch(request.headers.get("authorization", ""))
        if match is None:
            return error_response(403, "AccessDenied")
        if match["key"] != self._credentials.access_key_id:
            return error_response(403, "InvalidAccessKeyId")
        amz_date = request.headers.get("x-amz-date", "")
        try:
            when = datetime.strptime(amz_date, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        except ValueError:
            return error_response(403, "AccessDenied")
        if abs(self.clock() - when) > _MAX_SKEW:
            return error_response(403, "RequestTimeTooSkewed")
        names = match["headers"].split(";")
        must_sign = set(_ALWAYS_SIGNED)
        must_sign.update(name for name in request.headers if name.startswith("x-amz-"))
        if "content-type" in request.headers:
            must_sign.add("content-type")
        if not must_sign <= set(names) or any(name not in request.headers for name in names):
            return error_response(403, "AccessDenied")
        content_hash = request.headers["x-amz-content-sha256"]
        if hashlib.sha256(request.content).hexdigest() != content_hash:
            return error_response(400, "XAmzContentSHA256Mismatch")
        raw_path, _, raw_query = request.url.raw_path.decode("ascii").partition("?")
        try:
            expected = sign_request(
                self._credentials,
                region=self.region,
                service="s3",
                now=when,
                method=request.method,
                host=request.headers["host"],
                path=unquote(raw_path),
                query=list(_parse_query(raw_query).items()),
                headers={
                    name: request.headers[name] for name in names if name not in _ALWAYS_SIGNED
                },
                payload_hash=content_hash,
            )
        except SigningError:
            return error_response(403, "AccessDenied")
        scope_ok = (match["date"], match["region"], match["service"]) == (
            amz_date[:8], self.region, "s3",
        )
        if (
            not scope_ok
            or expected.signed_headers != match["headers"]
            or expected.target != request.url.raw_path.decode("ascii")
            or not hmac.compare_digest(expected.signature, match["signature"])
        ):
            return error_response(403, "SignatureDoesNotMatch")
        return None

    def _head(self, key: str) -> httpx.Response:
        stored = self.objects.get(key)
        if stored is None:
            return httpx.Response(404)  # HEAD responses have no body
        return httpx.Response(200, headers=self._object_headers(stored))

    def _get(self, key: str) -> httpx.Response:
        stored = self.objects.get(key)
        if stored is None:
            return error_response(404, "NoSuchKey")
        headers = self._object_headers(stored)
        del headers["Content-Length"]  # httpx derives it from the content
        return httpx.Response(200, content=stored.body, headers=headers)

    def _put(self, key: str, request: httpx.Request) -> httpx.Response:
        conditional = request.headers.get("if-none-match") == "*"
        if not conditional:
            self.unconditional_puts += 1
        if request.headers.get("content-length") != str(len(request.content)):
            return error_response(411, "MissingContentLength")
        exists = key in self.objects
        if exists and conditional and self.enforce_if_none_match:
            return error_response(412, "PreconditionFailed")
        if exists:
            self.overwrites += 1
        metadata = {
            name: value for name, value in request.headers.items() if name.startswith("x-amz-meta-")
        }
        self.objects[key] = StoredObject(
            request.content, request.headers.get("content-type"), metadata
        )
        return httpx.Response(200, headers={"ETag": _etag(request.content)})

    def _list(self, query: dict[str, str]) -> httpx.Response:
        prefix = query.get("prefix", "")
        limit = min(int(query.get("max-keys", self.page_size)), self.page_size)
        keys = sorted(key for key in self.objects if key.startswith(prefix))
        token = query.get("continuation-token")
        if token is not None:
            after = _decode_token(token)
            if after is None:
                return error_response(400, "InvalidArgument")
            keys = [key for key in keys if key > after]
        page, rest = keys[:limit], keys[limit:]
        parts = [
            f'<?xml version="1.0" encoding="UTF-8"?><ListBucketResult xmlns="{_XMLNS}">',
            f"<Name>{escape(self.bucket)}</Name><Prefix>{escape(prefix)}</Prefix>",
            f"<KeyCount>{len(page)}</KeyCount><MaxKeys>{limit}</MaxKeys>",
            f"<IsTruncated>{'true' if rest else 'false'}</IsTruncated>",
        ]
        for key in page:
            body = self.objects[key].body
            parts.append(
                f"<Contents><Key>{escape(key)}</Key>"
                "<LastModified>2026-11-25T12:00:00.000Z</LastModified>"
                f"<ETag>{escape(_etag(body))}</ETag><Size>{len(body)}</Size>"
                "<StorageClass>STANDARD</StorageClass></Contents>"
            )
        if rest:
            parts.append(
                f"<NextContinuationToken>{escape(_encode_token(page[-1]))}</NextContinuationToken>"
            )
        parts.append("</ListBucketResult>")
        return httpx.Response(
            200, content="".join(parts).encode(), headers={"Content-Type": "application/xml"}
        )

    @staticmethod
    def _object_headers(stored: StoredObject) -> dict[str, str]:
        headers = {
            "Content-Length": str(len(stored.body)),
            "ETag": _etag(stored.body),
            "Last-Modified": "Wed, 25 Nov 2026 12:00:00 GMT",
            **stored.metadata,
        }
        if stored.content_type is not None:
            headers["Content-Type"] = stored.content_type
        return headers


def _parse_query(raw_query: str) -> dict[str, str]:
    pairs = (item.partition("=") for item in raw_query.split("&") if item)
    return {unquote(name): unquote(value) for name, _, value in pairs}


def _etag(body: bytes) -> str:
    return f'"{hashlib.md5(body, usedforsecurity=False).hexdigest()}"'


def _encode_token(last_key: str) -> str:
    return _TOKEN_PREFIX + base64.b64encode(last_key.encode()).decode()


def _decode_token(token: str) -> str | None:
    if not token.startswith(_TOKEN_PREFIX):
        return None
    try:
        return base64.b64decode(token[len(_TOKEN_PREFIX) :], validate=True).decode()
    except ValueError:
        return None
