"""Does the local model reproduce IIT's vectors? Compare ``canary_hash(embed(CANARY_TEXT))`` (the
bootstrap's rule: SHA-256 of the vector rounded to 4 decimals) with the ``embedding_canary_hash``
production recorded on ``c2_v1_e1`` when it embedded the same text through the IIT service.

Also checks batch invariance (the canary embedded alone and inside a padded batch).
Usage: ``python canary.py <backup_dir>``. Writes ``canary_check.json``."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from common import EVIDENCE, load_jsonl_gz, write_json
from embed import MODEL_REVISION, MODEL_SHA256, LocalBge

from cii.cli.bootstrap import CANARY_TEXT, canary_hash


def main() -> None:
    manifest = load_jsonl_gz(Path(sys.argv[1]) / "cii.index_manifest.jsonl.gz")
    production = {m["index_id"]: m.get("embedding_canary_hash") for m in manifest}
    model = LocalBge()
    alone = model.embed([CANARY_TEXT])[0]
    batched = model.embed([CANARY_TEXT, "short", "a somewhat longer sentence about ethylene crackers and feedstock"])[0]
    local = canary_hash([float(x) for x in alone])
    result = {
        "model_revision": MODEL_REVISION,
        "model_sha256": MODEL_SHA256,
        "local_canary_hash": local,
        "production_canary_hashes": production,
        "matches_c2_v1_e1": local == production.get("c2_v1_e1"),
        "batch_invariant_hash": canary_hash([float(x) for x in batched]) == local,
        "batch_max_abs_diff": float(np.abs(alone - batched).max()),
        "rule": "sha256 of ','.join(f'{v:.4f}') of the vector (cii.cli.bootstrap.canary_hash)",
    }
    write_json(EVIDENCE / "canary_check.json", result)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
