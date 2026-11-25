"""Token counters for tests.

``WhitespaceTokenCounter`` is a deterministic stand-in (one token per whitespace-separated word
plus two special tokens). It is NOT the BGE tokenizer: tests use it to drive the dense-unit
planner's budget logic, never to claim real model-token counts.

``build_wordpiece_tokenizer_json`` writes a tiny but real BERT-style WordPiece ``tokenizer.json``
with the ``tokenizers`` library, so ``PinnedTokenizer`` is exercised against a genuine artifact
without downloading anything.
"""

from __future__ import annotations

import hashlib
from pathlib import Path


class WhitespaceTokenCounter:
    tokenizer_id = "test-whitespace@v1#" + "0" * 64

    def __init__(self, special_tokens: int = 2) -> None:
        self._special_tokens = special_tokens
        self.calls = 0

    def count(self, text: str) -> int:
        self.calls += 1
        return len(text.split()) + self._special_tokens


def build_wordpiece_tokenizer_json(path: Path, *, truncate_to: int | None = None) -> str:
    """Write a small WordPiece tokenizer file and return its SHA-256."""
    from tokenizers import Tokenizer
    from tokenizers.models import WordPiece
    from tokenizers.normalizers import BertNormalizer
    from tokenizers.pre_tokenizers import BertPreTokenizer
    from tokenizers.processors import TemplateProcessing

    words = [
        "[PAD]", "[UNK]", "[CLS]", "[SEP]", "the", "company", "sells", "chemical", "##s",
        "resin", "and", "coat", "##ing", "in", "2025", ",", ".", "net", "sales", "were",
        "environment", "##al", "liabilit", "##ies",
    ]
    vocab = {word: index for index, word in enumerate(words)}
    tokenizer = Tokenizer(WordPiece(vocab, unk_token="[UNK]"))
    tokenizer.normalizer = BertNormalizer(lowercase=True)
    tokenizer.pre_tokenizer = BertPreTokenizer()
    tokenizer.post_processor = TemplateProcessing(
        single="[CLS] $A [SEP]", special_tokens=[("[CLS]", 2), ("[SEP]", 3)]
    )
    if truncate_to is not None:
        tokenizer.enable_truncation(max_length=truncate_to)
    tokenizer.save(str(path))
    return hashlib.sha256(path.read_bytes()).hexdigest()
