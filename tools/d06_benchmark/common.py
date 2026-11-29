"""Shared helpers of the D06 offline benchmark (see README.md). Offline and isolated: nothing here
touches a production provider. SEC is read with a generic research User-Agent at <= 4 requests/s;
documents are cached outside the repository (``D06_CACHE``)."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
CACHE = Path(
    os.environ.get(
        "D06_CACHE",
        "/tmp/claude-0/-home-user-us-chemical-industries-intelligence/"
        "a1e28186-227c-5810-a983-f9180dd58e7a/scratchpad/d06_cache",
    )
)
EVIDENCE = REPO / "docs" / "verification" / "capstone_20261130" / "d06_benchmark"
USER_AGENT = "CII-D06-benchmark research-bot@example.invalid"
TOKENIZER_PATH = REPO / "config" / "models" / "bge-small-en-v1.5" / "tokenizer.json"
TOKENIZER_SHA256 = "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
TOKENIZER_REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"  # HF commit whose file has this hash
QDRANT_URL = os.environ.get("D06_QDRANT_URL", "http://127.0.0.1:16333")  # local, loopback only

_lock = threading.Lock()
_last = [0.0]


def sec_get(url: str, *, min_interval: float = 0.26) -> bytes:
    """GET a sec.gov URL through the on-disk cache, rate-limited to < 4 requests per second."""
    key = hashlib.sha256(url.encode()).hexdigest()
    path = CACHE / "sec" / key[:2] / key
    if path.exists():
        return path.read_bytes()
    with _lock:
        wait = _last[0] + min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
            break
        except Exception:  # noqa: BLE001 - bounded retry of a public read
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def load_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")


def pinned_tokenizer() -> Any:
    from cii.platform.models.tokenizer import PinnedTokenizer

    return PinnedTokenizer.load(TOKENIZER_PATH, expected_sha256=TOKENIZER_SHA256, revision=TOKENIZER_REVISION)
