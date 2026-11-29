"""Pinned tokenizer loading and counting (ADR-0017 D-02). No network, no downloads."""

from __future__ import annotations

from pathlib import Path

import pytest

from cii.platform.models.tokenizer import (
    MODEL_NAME,
    SERVICE_MAX_MODEL_TOKENS,
    PinnedTokenizer,
    TokenCounter,
    TokenizerUnavailable,
)
from tests.fakes.tokenizer import WhitespaceTokenCounter, build_wordpiece_tokenizer_json

pytest.importorskip("tokenizers")


def test_the_service_limit_is_recorded_but_is_not_an_application_budget() -> None:
    assert SERVICE_MAX_MODEL_TOKENS == 512
    assert MODEL_NAME == "BAAI/bge-small-en-v1.5"


def test_loads_only_the_artifact_whose_hash_matches(tmp_path: Path) -> None:
    path = tmp_path / "tokenizer.json"
    digest = build_wordpiece_tokenizer_json(path)
    tokenizer = PinnedTokenizer.load(path, expected_sha256=digest, revision="rev1")
    assert isinstance(tokenizer, TokenCounter)
    assert tokenizer.sha256 == digest
    assert tokenizer.tokenizer_id == f"BAAI/bge-small-en-v1.5@rev1#{digest}"
    assert str(tmp_path) not in repr(tokenizer)


def test_counts_include_special_tokens_and_wordpieces(tmp_path: Path) -> None:
    path = tmp_path / "tokenizer.json"
    tokenizer = PinnedTokenizer.load(path, expected_sha256=build_wordpiece_tokenizer_json(path))
    # [CLS] the company sells chemical ##s . [SEP]
    assert tokenizer.count("The company sells chemicals.") == 8
    # an unknown word is one [UNK] token
    assert tokenizer.count("zzzz") == 3
    assert tokenizer.count_many(["the company", "net sales were"]) == [4, 5]


def test_truncation_stored_in_the_artifact_is_switched_off(tmp_path: Path) -> None:
    """A truncating tokenizer would report the cap for an over-limit input and hide it."""
    path = tmp_path / "tokenizer.json"
    digest = build_wordpiece_tokenizer_json(path, truncate_to=4)
    tokenizer = PinnedTokenizer.load(path, expected_sha256=digest)
    assert tokenizer.count("the company sells chemicals and resin in 2025") == 11


def test_a_modified_artifact_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "tokenizer.json"
    digest = build_wordpiece_tokenizer_json(path)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(TokenizerUnavailable) as excinfo:
        PinnedTokenizer.load(path, expected_sha256=digest)
    assert excinfo.value.reason == "hash_mismatch"
    assert str(tmp_path) not in str(excinfo.value)


@pytest.mark.parametrize(
    ("expected", "reason"),
    [("abc", "invalid_expected_hash"), ("A" * 64, "invalid_expected_hash")],
)
def test_the_expected_hash_must_be_a_sha256(tmp_path: Path, expected: str, reason: str) -> None:
    with pytest.raises(TokenizerUnavailable) as excinfo:
        PinnedTokenizer.load(tmp_path / "tokenizer.json", expected_sha256=expected)
    assert excinfo.value.reason == reason


def test_a_missing_file_is_reported_without_its_path(tmp_path: Path) -> None:
    with pytest.raises(TokenizerUnavailable) as excinfo:
        PinnedTokenizer.load(tmp_path / "absent.json", expected_sha256="a" * 64)
    assert excinfo.value.reason == "artifact_unreadable"
    assert "absent.json" not in str(excinfo.value)


def test_a_file_that_is_not_a_tokenizer_is_refused(tmp_path: Path) -> None:
    import hashlib

    path = tmp_path / "tokenizer.json"
    path.write_text('{"not": "a tokenizer"}', encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(TokenizerUnavailable) as excinfo:
        PinnedTokenizer.load(path, expected_sha256=digest)
    assert excinfo.value.reason == "artifact_invalid"


def test_an_invalid_revision_label_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "tokenizer.json"
    digest = build_wordpiece_tokenizer_json(path)
    with pytest.raises(TokenizerUnavailable) as excinfo:
        PinnedTokenizer.load(path, expected_sha256=digest, revision="bad revision!")
    assert excinfo.value.reason == "invalid_revision"


def test_the_test_stand_in_is_a_token_counter_but_is_labelled_as_a_test_tokenizer() -> None:
    counter = WhitespaceTokenCounter()
    assert isinstance(counter, TokenCounter)
    assert counter.count("one two three") == 5
    assert counter.tokenizer_id.startswith("test-")


def test_the_committed_tokenizer_is_identified_by_its_hugging_face_revision() -> None:
    """D06 benchmark (2026-11-30): the committed file is byte-identical to revision 5c38ec7c; the
    composition root records that revision in the tokenizer id instead of 'unrecorded'."""
    import hashlib
    from pathlib import Path

    from cii.app_services.providers import build_token_counter
    from cii.config import Settings

    root = Path(__file__).resolve().parents[3]
    artifact = root / "config/models/bge-small-en-v1.5/tokenizer.json"
    env = {
        "CII_SEC_USER_AGENT_ORG": "Org",
        "CII_SEC_USER_AGENT_EMAIL": "ops@example.com",
        "CII_BGE_TOKENIZER_PATH": str(artifact),
        "CII_BGE_TOKENIZER_SHA256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
    }
    counter = build_token_counter(Settings.from_env(env))
    assert counter is not None
    assert counter.tokenizer_id == (
        "BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
        "#d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
    )
