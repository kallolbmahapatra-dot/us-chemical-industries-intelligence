"""AWS Signature Version 4 for S3-compatible APIs (header-based, single-chunk payload).

A small pure signer, used by ``s3.py`` to authenticate requests over CII's own hardened httpx
transport and by the offline S3 double in ``tests/fakes/s3_http.py`` to verify them. Nothing here
performs I/O, reads the process environment or looks for ambient credentials.

Algorithm (AWS "Signature Calculations for the Authorization Header: Transferring Payload in a
Single Chunk (AWS Signature Version 4)"):

* canonical request = method, canonical URI, canonical query string, canonical headers, signed
  header names and the hex SHA-256 of the payload, joined by newlines;
* string to sign = ``AWS4-HMAC-SHA256``, the ``x-amz-date`` timestamp, the credential scope
  ``{date}/{region}/{service}/aws4_request`` and the hex SHA-256 of the canonical request;
* signing key = HMAC-SHA256 chain over ``"AWS4" + secret``, date, region, service, ``aws4_request``;
* signature = hex HMAC-SHA256 of the string to sign under the signing key.

S3 rules that differ from other AWS services, and that are easy to get wrong:

* The canonical URI is the absolute path with every segment URI-encoded exactly once. It is not
  normalized and not double-encoded. The caller passes the *decoded* path; the encoded form
  returned in ``SignedRequest.canonical_uri`` is the one that must go on the wire.
* The payload hash is always the real SHA-256 of the body and is also sent as
  ``x-amz-content-sha256``. ``UNSIGNED-PAYLOAD`` and chunked signing are deliberately unsupported:
  CII's bodies are in memory, so there is no reason to give up payload integrity.
* Every header handed to ``sign_request`` is signed; ``host``, ``x-amz-date`` and
  ``x-amz-content-sha256`` are always signed.

``tests/unit/platform/test_objectstore_sigv4.py`` reproduces the four published AWS examples.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import MappingProxyType
from urllib.parse import quote

ALGORITHM = "AWS4-HMAC-SHA256"
EMPTY_PAYLOAD_SHA256 = hashlib.sha256(b"").hexdigest()
_TERMINATOR = "aws4_request"
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
_HEADER_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
_METHOD = re.compile(r"[A-Z]+")
_SCOPE_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Set by the signer itself; a caller that supplies them would create two sources of truth.
_RESERVED_HEADERS = frozenset({"authorization", "host", "x-amz-date", "x-amz-content-sha256"})


class SigningError(ValueError):
    """An input that cannot be signed safely. The message never contains the offending value."""


@dataclass(frozen=True, slots=True)
class SigV4Credentials:
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SignedRequest:
    """The result of signing. ``headers`` must be sent unchanged with the request.

    ``canonical_uri`` and ``canonical_query`` are already percent-encoded: build the request URL
    from ``target`` so that the bytes on the wire are the bytes that were signed.
    """

    method: str
    canonical_uri: str
    canonical_query: str
    amz_date: str
    signed_headers: str
    # Not secret, but they identify the credential and authorize one request: keep out of repr.
    headers: Mapping[str, str] = field(repr=False)
    signature: str = field(repr=False)
    canonical_request: str = field(repr=False)
    string_to_sign: str = field(repr=False)

    @property
    def target(self) -> str:
        """Request target (path plus query) exactly as signed."""
        if self.canonical_query:
            return f"{self.canonical_uri}?{self.canonical_query}"
        return self.canonical_uri

    @property
    def authorization(self) -> str:
        return self.headers["authorization"]


def utc_now() -> datetime:
    return datetime.now(UTC)


def uri_encode(value: str, *, encode_slash: bool = True) -> str:
    """AWS ``UriEncode``: keep ``A-Z a-z 0-9 - _ . ~``; ``%XX`` (upper-case hex, UTF-8) the rest."""
    return quote(value, safe="" if encode_slash else "/", encoding="utf-8", errors="strict")


def canonical_uri(path: str) -> str:
    """Encode a decoded absolute path once, segment by segment (S3: no normalization)."""
    if not path.startswith("/"):
        raise SigningError("the request path must be absolute")
    return uri_encode(path, encode_slash=False)


def canonical_query_string(query: Iterable[tuple[str, str]]) -> str:
    """Encode names and values, then sort by encoded name and encoded value."""
    encoded = sorted((uri_encode(name), uri_encode(value)) for name, value in query)
    return "&".join(f"{name}={value}" for name, value in encoded)


def payload_sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _canonical_header_value(value: str) -> str:
    if not all(" " <= character <= "~" for character in value):
        raise SigningError("a signed header value must be printable ASCII")
    return " ".join(value.split())


def _canonical_headers(headers: Mapping[str, str]) -> list[tuple[str, str]]:
    canonical: dict[str, str] = {}
    for name, value in headers.items():
        lowered = name.strip().lower()
        if not _HEADER_NAME.fullmatch(lowered):
            raise SigningError("a signed header name is not a valid lower-case token")
        if lowered in canonical:
            raise SigningError("a signed header is given more than once")
        canonical[lowered] = _canonical_header_value(value)
    return sorted(canonical.items())


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def derive_signing_key(secret_access_key: str, date: str, region: str, service: str) -> bytes:
    """``HMAC(HMAC(HMAC(HMAC("AWS4"+secret, date), region), service), "aws4_request")``."""
    key = _hmac(("AWS4" + secret_access_key).encode("utf-8"), date)
    for part in (region, service, _TERMINATOR):
        key = _hmac(key, part)
    return key


def credential_scope(date: str, region: str, service: str) -> str:
    return f"{date}/{region}/{service}/{_TERMINATOR}"


def sign_request(
    credentials: SigV4Credentials,
    *,
    region: str,
    service: str = "s3",
    now: datetime,
    method: str,
    host: str,
    path: str,
    query: Iterable[tuple[str, str]] = (),
    headers: Mapping[str, str] | None = None,
    payload_hash: str = EMPTY_PAYLOAD_SHA256,
) -> SignedRequest:
    """Sign one request. ``path`` and ``query`` are decoded; ``headers`` are all signed.

    ``payload_hash`` is the lower-case hex SHA-256 of the exact body that will be sent.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise SigningError("the signing clock must return a timezone-aware datetime")
    if not _METHOD.fullmatch(method):
        raise SigningError("the HTTP method must be upper-case letters")
    if not _SHA256_HEX.fullmatch(payload_hash):
        raise SigningError("the payload hash must be a lower-case hexadecimal SHA-256")
    if not _SCOPE_PART.fullmatch(region) or not _SCOPE_PART.fullmatch(service):
        raise SigningError("the region and service must be plain scope tokens")
    if not _SCOPE_PART.fullmatch(credentials.access_key_id) or not credentials.secret_access_key:
        raise SigningError("the credentials are not usable for signing")
    supplied = dict(headers or {})
    if any(name.strip().lower() in _RESERVED_HEADERS for name in supplied):
        raise SigningError("host, x-amz-date, x-amz-content-sha256 and authorization are reserved")
    if not host or not all("!" <= character <= "~" for character in host):
        raise SigningError("the host must be a non-empty printable ASCII authority")

    timestamp = now.astimezone(UTC)
    amz_date = timestamp.strftime("%Y%m%dT%H%M%SZ")
    date = amz_date[:8]
    supplied.update({"host": host, "x-amz-date": amz_date, "x-amz-content-sha256": payload_hash})
    canonical_headers = _canonical_headers(supplied)
    signed_headers = ";".join(name for name, _ in canonical_headers)
    encoded_path = canonical_uri(path)
    encoded_query = canonical_query_string(query)
    canonical_request = "\n".join(
        [
            method,
            encoded_path,
            encoded_query,
            "".join(f"{name}:{value}\n" for name, value in canonical_headers),
            signed_headers,
            payload_hash,
        ]
    )
    scope = credential_scope(date, region, service)
    string_to_sign = "\n".join(
        [ALGORITHM, amz_date, scope, hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()]
    )
    signing_key = derive_signing_key(credentials.secret_access_key, date, region, service)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    authorization = (
        f"{ALGORITHM} Credential={credentials.access_key_id}/{scope},"
        f"SignedHeaders={signed_headers},Signature={signature}"
    )
    return SignedRequest(
        method=method,
        canonical_uri=encoded_path,
        canonical_query=encoded_query,
        amz_date=amz_date,
        signed_headers=signed_headers,
        headers=MappingProxyType({**dict(canonical_headers), "authorization": authorization}),
        signature=signature,
        canonical_request=canonical_request,
        string_to_sign=string_to_sign,
    )


class SigV4Signer:
    """``sign_request`` bound to one credential, region and service, with an injected clock."""

    def __init__(
        self,
        credentials: SigV4Credentials,
        *,
        region: str,
        service: str = "s3",
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._credentials = credentials
        self._region = region
        self._service = service
        self._clock = clock

    def __repr__(self) -> str:
        return f"SigV4Signer(region={self._region!r}, service={self._service!r})"

    def sign(
        self,
        *,
        method: str,
        host: str,
        path: str,
        query: Iterable[tuple[str, str]] = (),
        headers: Mapping[str, str] | None = None,
        payload_hash: str = EMPTY_PAYLOAD_SHA256,
    ) -> SignedRequest:
        return sign_request(
            self._credentials,
            region=self._region,
            service=self._service,
            now=self._clock(),
            method=method,
            host=host,
            path=path,
            query=query,
            headers=headers,
            payload_hash=payload_hash,
        )


__all__ = [
    "ALGORITHM",
    "EMPTY_PAYLOAD_SHA256",
    "SigV4Credentials",
    "SigV4Signer",
    "SignedRequest",
    "SigningError",
    "canonical_query_string",
    "canonical_uri",
    "credential_scope",
    "derive_signing_key",
    "payload_sha256",
    "sign_request",
    "uri_encode",
    "utc_now",
]
