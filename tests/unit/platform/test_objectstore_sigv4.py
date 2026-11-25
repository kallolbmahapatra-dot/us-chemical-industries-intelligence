"""AWS Signature Version 4 signer: published AWS examples, canonicalization rules, secret hygiene.

The four vectors are the examples of the AWS S3 documentation page "Signature Calculations for
the Authorization Header: Transferring Payload in a Single Chunk (AWS Signature Version 4)".
The access key and secret below are the fixed, non-functional example credentials printed in
that documentation; they are the correctness proof of the signer and must not be changed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from cii.platform.objectstore.sigv4 import (
    ALGORITHM,
    EMPTY_PAYLOAD_SHA256,
    SignedRequest,
    SigningError,
    SigV4Credentials,
    SigV4Signer,
    canonical_query_string,
    canonical_uri,
    credential_scope,
    derive_signing_key,
    payload_sha256,
    sign_request,
    uri_encode,
)

AWS_DOC_ACCESS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"
AWS_DOC_SECRET_KEY = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
AWS_DOC_CREDENTIALS = SigV4Credentials(AWS_DOC_ACCESS_KEY_ID, AWS_DOC_SECRET_KEY)
AWS_DOC_NOW = datetime(2013, 5, 24, 0, 0, 0, tzinfo=UTC)
AWS_DOC_HOST = "examplebucket.s3.amazonaws.com"
AWS_DOC_SCOPE = "20130524/us-east-1/s3/aws4_request"


def _sign(**request: Any) -> SignedRequest:
    return sign_request(
        AWS_DOC_CREDENTIALS, region="us-east-1", now=AWS_DOC_NOW, host=AWS_DOC_HOST, **request
    )


# (case, request, signature, signed headers, SHA-256 of the canonical request from the AWS page)
AWS_VECTORS: list[tuple[str, dict[str, Any], str, str, str]] = [
    (
        "get_object_with_range",
        {"method": "GET", "path": "/test.txt", "headers": {"Range": "bytes=0-9"}},
        "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41",
        "host;range;x-amz-content-sha256;x-amz-date",
        "7344ae5b7ee6c3e7e6b0fe0640412a37625d1fbfff95c48bbb2dc43964946972",
    ),
    (
        "put_object",
        {
            "method": "PUT",
            "path": "/test$file.text",
            "headers": {
                "Date": "Fri, 24 May 2013 00:00:00 GMT",
                "x-amz-storage-class": "REDUCED_REDUNDANCY",
            },
            "payload_hash": payload_sha256(b"Welcome to Amazon S3."),
        },
        "98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd",
        "date;host;x-amz-content-sha256;x-amz-date;x-amz-storage-class",
        "9e0e90d9c76de8fa5b200d8c849cd5b8dc7a3be3951ddb7f6a76b4158342019d",
    ),
    (
        "get_bucket_lifecycle",
        {"method": "GET", "path": "/", "query": [("lifecycle", "")]},
        "fea454ca298b7da1c68078a5d1bdbfbbe0d65c699e0f91ac7a200a0136783543",
        "host;x-amz-content-sha256;x-amz-date",
        "9766c798316ff2757b517bc739a67f6213b4ab36dd5da2f94eaebf79c77395ca",
    ),
    (
        "list_objects",
        {"method": "GET", "path": "/", "query": [("prefix", "J"), ("max-keys", "2")]},
        "34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7",
        "host;x-amz-content-sha256;x-amz-date",
        "df57d21db20da04d7fa30298dd4488ba3a2b47ca3a489c74750e0f1e7df1b9b7",
    ),
]


@pytest.mark.parametrize(
    ("case", "request_", "signature", "signed_headers", "canonical_hash"),
    AWS_VECTORS,
    ids=[vector[0] for vector in AWS_VECTORS],
)
def test_published_aws_s3_examples_are_reproduced_exactly(
    case: str, request_: dict[str, Any], signature: str, signed_headers: str, canonical_hash: str
) -> None:
    signed = _sign(**request_)
    assert signed.signature == signature
    assert signed.signed_headers == signed_headers
    assert signed.string_to_sign == (
        f"{ALGORITHM}\n20130524T000000Z\n{AWS_DOC_SCOPE}\n{canonical_hash}"
    )
    assert signed.authorization == (
        f"AWS4-HMAC-SHA256 Credential={AWS_DOC_ACCESS_KEY_ID}/{AWS_DOC_SCOPE},"
        f"SignedHeaders={signed_headers},Signature={signature}"
    )
    assert signed.headers["x-amz-date"] == "20130524T000000Z"


def test_get_object_example_canonical_request_matches_the_documentation() -> None:
    signed = _sign(method="GET", path="/test.txt", headers={"Range": "bytes=0-9"})
    assert signed.canonical_request == (
        "GET\n"
        "/test.txt\n"
        "\n"
        "host:examplebucket.s3.amazonaws.com\n"
        "range:bytes=0-9\n"
        f"x-amz-content-sha256:{EMPTY_PAYLOAD_SHA256}\n"
        "x-amz-date:20130524T000000Z\n"
        "\n"
        "host;range;x-amz-content-sha256;x-amz-date\n"
        f"{EMPTY_PAYLOAD_SHA256}"
    )
    assert EMPTY_PAYLOAD_SHA256 == (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


def test_put_object_example_encodes_the_path_once_and_signs_the_payload_hash() -> None:
    signed = _sign(**AWS_VECTORS[1][1])
    assert signed.canonical_uri == "/test%24file.text"
    assert signed.target == "/test%24file.text"
    assert signed.headers["x-amz-content-sha256"] == (
        "44ce7dd67c959e0d3524ffac1771dfbba87d2b6b4b4e99e42034a8b803f8b072"
    )


def test_query_examples_are_sorted_and_encoded() -> None:
    assert _sign(**AWS_VECTORS[2][1]).canonical_query == "lifecycle="
    listing = _sign(**AWS_VECTORS[3][1])
    assert listing.canonical_query == "max-keys=2&prefix=J"
    assert listing.target == "/?max-keys=2&prefix=J"


def test_signing_key_derivation_matches_the_published_aws_example() -> None:
    # AWS General Reference, "Examples of how to derive a signing key for Signature Version 4".
    key = derive_signing_key(
        "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", "20120215", "us-east-1", "iam"
    )
    assert key.hex() == "f4780e2d9f65fa895f9c67b32ce1baf0b0d8a43505a000a1a9e090d414db404d"
    assert credential_scope("20120215", "us-east-1", "iam") == "20120215/us-east-1/iam/aws4_request"


# --- canonicalization rules ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "encoded"),
    [
        ("AZaz09-_.~", "AZaz09-_.~"),
        (" ", "%20"),
        ("+", "%2B"),
        ("*", "%2A"),
        ("=", "%3D"),
        ("&", "%26"),
        ("/", "%2F"),
        ("%", "%25"),
        ("$", "%24"),
        ("é", "%C3%A9"),
        ("a b/c", "a%20b%2Fc"),
    ],
)
def test_uri_encode_follows_the_aws_rules(value: str, encoded: str) -> None:
    assert uri_encode(value) == encoded


def test_canonical_uri_keeps_separators_and_never_double_encodes_or_normalizes() -> None:
    assert canonical_uri("/storage/v1/s3/bucket/blobs/sha256/ab/key.gz") == (
        "/storage/v1/s3/bucket/blobs/sha256/ab/key.gz"
    )
    assert canonical_uri("/a b/c$d") == "/a%20b/c%24d"
    # The input is the decoded path: a literal percent sign is data and is encoded exactly once.
    assert canonical_uri("/a%20b") == "/a%2520b"
    assert canonical_uri("/a/../b//c/") == "/a/../b//c/"
    with pytest.raises(SigningError):
        canonical_uri("relative/path")


def test_canonical_query_sorts_by_encoded_name_then_value() -> None:
    assert canonical_query_string([]) == ""
    assert canonical_query_string(
        [("prefix", "blobs/sha256/"), ("list-type", "2"), ("continuation-token", "a+b= c")]
    ) == "continuation-token=a%2Bb%3D%20c&list-type=2&prefix=blobs%2Fsha256%2F"
    assert canonical_query_string([("b", "2"), ("a", "z"), ("a", "A"), ("B", "")]) == (
        "B=&a=A&a=z&b=2"
    )


def test_header_names_are_lower_cased_and_values_trimmed_and_collapsed() -> None:
    signed = _sign(
        method="PUT",
        path="/k",
        headers={
            "Content-Type": "  text/html;   charset=utf-8 ",
            "X-Amz-Meta-B": "b",
            "x-amz-meta-a": "a",
        },
    )
    assert signed.signed_headers == (
        "content-type;host;x-amz-content-sha256;x-amz-date;x-amz-meta-a;x-amz-meta-b"
    )
    assert "content-type:text/html; charset=utf-8\n" in signed.canonical_request
    assert set(signed.headers) == {
        "authorization", "content-type", "host", "x-amz-content-sha256", "x-amz-date",
        "x-amz-meta-a", "x-amz-meta-b",
    }


def test_every_signed_input_changes_the_signature() -> None:
    base: dict[str, Any] = {
        "method": "PUT",
        "path": "/bucket/key",
        "query": [("a", "1")],
        "headers": {"content-type": "text/html", "if-none-match": "*"},
        "payload_hash": payload_sha256(b"body"),
    }
    reference = _sign(**base).signature
    variants: list[dict[str, Any]] = [
        {**base, "method": "DELETE"},
        {**base, "path": "/bucket/other"},
        {**base, "query": [("a", "2")]},
        {**base, "headers": {"content-type": "text/plain", "if-none-match": "*"}},
        {**base, "headers": {"content-type": "text/html"}},
        {**base, "payload_hash": payload_sha256(b"tampered")},
    ]
    signatures = {_sign(**variant).signature for variant in variants}
    assert reference not in signatures and len(signatures) == len(variants)
    other_host = sign_request(
        AWS_DOC_CREDENTIALS, region="us-east-1", now=AWS_DOC_NOW, host="other.example.test", **base
    )
    other_region = sign_request(
        AWS_DOC_CREDENTIALS, region="eu-west-1", now=AWS_DOC_NOW, host=AWS_DOC_HOST, **base
    )
    other_secret = sign_request(
        SigV4Credentials(AWS_DOC_ACCESS_KEY_ID, AWS_DOC_SECRET_KEY + "x"),
        region="us-east-1", now=AWS_DOC_NOW, host=AWS_DOC_HOST, **base,
    )
    later = sign_request(
        AWS_DOC_CREDENTIALS, region="us-east-1", now=AWS_DOC_NOW + timedelta(seconds=1),
        host=AWS_DOC_HOST, **base,
    )
    assert len({reference, other_host.signature, other_region.signature,
                other_secret.signature, later.signature}) == 5


# --- clock ---------------------------------------------------------------------------------


def test_signer_uses_the_injected_clock_and_converts_to_utc() -> None:
    eastern = timezone(timedelta(hours=-5))
    ticks = iter([AWS_DOC_NOW, datetime(2013, 5, 23, 19, 0, 0, tzinfo=eastern)])
    signer = SigV4Signer(AWS_DOC_CREDENTIALS, region="us-east-1", clock=lambda: next(ticks))
    first = signer.sign(method="GET", host=AWS_DOC_HOST, path="/test.txt",
                        headers={"range": "bytes=0-9"})
    second = signer.sign(method="GET", host=AWS_DOC_HOST, path="/test.txt",
                         headers={"range": "bytes=0-9"})
    assert first.signature == AWS_VECTORS[0][2]
    assert second.amz_date == "20130524T000000Z" and second.signature == first.signature


def test_a_naive_clock_is_rejected() -> None:
    with pytest.raises(SigningError, match="timezone-aware"):
        sign_request(
            AWS_DOC_CREDENTIALS, region="us-east-1", now=datetime(2013, 5, 24),
            method="GET", host=AWS_DOC_HOST, path="/",
        )


# --- refused inputs and secret hygiene ---------------------------------------------------------

CANARY = "sigv4-canary-value-DO-NOT-ECHO"


@pytest.mark.parametrize(
    "overrides",
    [
        {"method": "get"},
        {"method": "GET /"},
        {"path": "no-leading-slash"},
        {"payload_hash": "UNSIGNED-PAYLOAD"},
        {"payload_hash": EMPTY_PAYLOAD_SHA256.upper()},
        {"headers": {"Host": "evil.example.test"}},
        {"headers": {"Authorization": CANARY}},
        {"headers": {"x-amz-date": "20130524T000000Z"}},
        {"headers": {"X-Amz-Content-Sha256": EMPTY_PAYLOAD_SHA256}},
        {"headers": {"x-amz-meta-a": f"{CANARY}\r\nx-injected: 1"}},
        {"headers": {"x-amz-meta-a": f"{CANARY}\x00"}},
        {"headers": {"x-amz-meta-a": f"{CANARY}é"}},
        {"headers": {"bad name": CANARY}},
        {"headers": {"X-Dup": "1", "x-dup": "2"}},
        {"host": ""},
        {"host": f"{CANARY} with space"},
        {"region": "us east"},
        {"region": "us-east-1/s3"},
        {"service": ""},
    ],
)
def test_unsafe_inputs_are_refused_without_echoing_them(overrides: dict[str, Any]) -> None:
    arguments: dict[str, Any] = {
        "region": "us-east-1", "now": AWS_DOC_NOW, "method": "GET", "host": AWS_DOC_HOST,
        "path": "/",
    }
    arguments.update(overrides)
    with pytest.raises(SigningError) as caught:
        sign_request(AWS_DOC_CREDENTIALS, **arguments)
    assert CANARY not in str(caught.value)
    assert AWS_DOC_SECRET_KEY not in str(caught.value)


@pytest.mark.parametrize(
    "credentials",
    [SigV4Credentials("", "secret"), SigV4Credentials("id/with/slash", "secret"),
     SigV4Credentials("id with space", "secret"), SigV4Credentials("AKIDEXAMPLE", "")],
)
def test_unusable_credentials_are_refused_without_echoing_them(
    credentials: SigV4Credentials,
) -> None:
    with pytest.raises(SigningError) as caught:
        sign_request(credentials, region="us-east-1", now=AWS_DOC_NOW, method="GET",
                     host=AWS_DOC_HOST, path="/")
    assert "secret" not in str(caught.value) and "slash" not in str(caught.value)


def test_reprs_never_show_credentials_signatures_or_authorization() -> None:
    signer = SigV4Signer(AWS_DOC_CREDENTIALS, region="us-east-1", clock=lambda: AWS_DOC_NOW)
    signed = signer.sign(method="GET", host=AWS_DOC_HOST, path="/test.txt",
                         headers={"range": "bytes=0-9"})
    rendered = " ".join(
        [repr(AWS_DOC_CREDENTIALS), str(AWS_DOC_CREDENTIALS), repr(signer), str(signer),
         repr(signed), str(signed)]
    )
    for hidden in (AWS_DOC_SECRET_KEY, AWS_DOC_ACCESS_KEY_ID, signed.signature, "Credential="):
        assert hidden not in rendered
    assert "region='us-east-1'" in repr(signer)
    assert "signed_headers='host;range;x-amz-content-sha256;x-amz-date'" in repr(signed)


def test_the_secret_never_appears_in_any_signing_output() -> None:
    signed = _sign(**AWS_VECTORS[1][1])
    material = " ".join(
        [signed.canonical_request, signed.string_to_sign, signed.target, *signed.headers.values()]
    )
    assert AWS_DOC_SECRET_KEY not in material
    # The access key id is public by design: it appears in the Authorization header only.
    assert [name for name, value in signed.headers.items() if AWS_DOC_ACCESS_KEY_ID in value] == [
        "authorization"
    ]


def test_signed_headers_are_immutable() -> None:
    signed = _sign(method="GET", path="/")
    with pytest.raises(TypeError):
        signed.headers["x-injected"] = "1"  # type: ignore[index]
