"""Local BAAI/bge-small-en-v1.5 embeddings for the D06 benchmark (offline, CPU, ONNX Runtime).

Artifact: ``onnx/model.onnx`` of HF revision ``5c38ec7c405ec4b44b94cc5a9bb96e735b38267a``, SHA-256
``828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35`` (= the LFS object id Hugging
Face reports for that revision); the hash is checked before the session is created.

Preprocessing = the project's ``bge_raw_v1`` contract: inputs are embedded exactly as given (no
instruction prefix for queries, no truncation: the IIT adapter adds nothing and the retriever embeds
the query raw), tokenized with the pinned ``tokenizer.json``; pooling and normalization follow the
model's own sentence-transformers configuration (``1_Pooling``: CLS token; ``2_Normalize``: L2).
An input longer than 512 tokens is refused, never truncated."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import numpy as np
from common import CACHE, TOKENIZER_PATH, TOKENIZER_SHA256

MODEL_PATH = Path(os.environ.get("D06_MODEL", str(CACHE / "model_5c38" / "model.onnx")))
MODEL_SHA256 = "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35"
MODEL_REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
MAX_TOKENS = 512


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class LocalBge:
    def __init__(self, threads: int = 4) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        if _sha256(MODEL_PATH) != MODEL_SHA256:
            raise SystemExit("model.onnx does not match the pinned SHA-256")
        data = TOKENIZER_PATH.read_bytes()
        if hashlib.sha256(data).hexdigest() != TOKENIZER_SHA256:
            raise SystemExit("tokenizer.json does not match the pinned SHA-256")
        self.tokenizer = Tokenizer.from_buffer(data)
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(MODEL_PATH), options, providers=["CPUExecutionProvider"])

    def embed(self, texts: list[str], batch: int = 32) -> np.ndarray:
        out = np.zeros((len(texts), 384), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # length-sorted batches
        for start in range(0, len(order), batch):
            idx = order[start : start + batch]
            enc = self.tokenizer.encode_batch([texts[i] for i in idx])
            width = max(len(e.ids) for e in enc)
            if width > MAX_TOKENS:
                raise ValueError("input over the 512-token limit (never truncated)")
            ids = np.zeros((len(idx), width), dtype=np.int64)
            mask = np.zeros_like(ids)
            for row, e in enumerate(enc):
                ids[row, : len(e.ids)] = e.ids
                mask[row, : len(e.ids)] = 1
            hidden = self.session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
            cls = hidden[:, 0, :]
            cls = cls / np.linalg.norm(cls, axis=1, keepdims=True)
            out[idx] = cls
        return out
