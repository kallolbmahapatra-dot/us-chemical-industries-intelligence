# D06 offline benchmark (2026-11-30)

Reproduces the evidence behind `docs/decisions/D06_BENCHMARK_DECISION_20261130.md`. Everything runs
offline and isolated: SEC is read with a generic research User-Agent at < 4 requests/s, Qdrant is a
local 1.20.2 server on loopback (collections `d06bench_*`; production names are refused), and the
only production input is the read-only logical backup of 2026-11-29 (revision 0017). Downloaded
filings, plans and Qdrant storage live in `$D06_CACHE` (default: the session scratchpad), never in
the repository.

## Environment

```bash
uv venv --python 3.13 "$D06_CACHE/venv"
VIRTUAL_ENV="$D06_CACHE/venv" uv pip install -e ".[tokenizer]" numpy
# local Qdrant 1.20.2 (musl build; the gnu build needs glibc 2.43)
curl -sSL -o q.tgz https://github.com/qdrant/qdrant/releases/download/v1.20.2/qdrant-x86_64-unknown-linux-musl.tar.gz
tar -xzf q.tgz   # sha256 of the archive used: 7c3e956b97830a9faa6391540330380c2fa4aa2f92df99bd8d1880a703b922af
QDRANT__STORAGE__STORAGE_PATH="$D06_CACHE/qdrant_storage" QDRANT__SERVICE__HTTP_PORT=16333 \
  QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__TELEMETRY_DISABLED=true ./qdrant &
```

## Steps (run from `tools/d06_benchmark/`)

| Step | Command | Output (evidence dir `docs/verification/capstone_20261130/d06_benchmark/`) |
|---|---|---|
| 1 | `python select_corpus.py 24` | `corpus_selection.json`: the 18 filings of `c2_v1_e1` + 24 approved-universe issuers |
| 2 | `python header_names.py` | adds SEC filing-header conformed names (production's chunk context) |
| 3 | `python build_corpus.py` | `corpus_manifest.json` (sha256 per document); `$D06_CACHE/chunks.jsonl` |
| 4 | `python plan_budgets.py` | `planning_results.json` (budgets 256..511, planner v2) |
| 5 | `python verify_production_conformance.py <backup_dir>` | `production_conformance.json` |
| 6 | `python production_rank_evidence.py <backup_dir>` | `production_rank_evidence.json` |
| 7 | `python lexical_eval.py` | `dev_annotations.json`, `lexical_results.json` |
| 8 | `python qdrant_bench.py 480` (also 511, 384) | `capacity_<budget>.json` |

`<backup_dir>` is the output of `tools/supabase_logical_backup.py export` (read-only).

## Dense half (pinned model, local CPU)

Model: `onnx/model.onnx` of `BAAI/bge-small-en-v1.5` revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`
(SHA-256 `828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35`, 133,093,490 bytes) from
huggingface.co, placed at `$D06_CACHE/model_5c38/model.onnx` (or `D06_MODEL`); `embed.py` refuses any
other file. Add `onnxruntime` to the venv.

| Step | Command | Output |
|---|---|---|
| 9 | `python canary.py <backup_dir>` | `canary_check.json` (local canary hash vs production's `embedding_canary_hash`) |
| 10 | `python embed_corpus.py 480` then `python embed_corpus.py --dev-filings-only 384 511` | `$D06_CACHE/vectors_<b>.npy`, `units_<b>.jsonl` |
| 11 | `python annotate_heldout.py` (pre-registered; committed before step 12) | `heldout_annotations.json` |
| 12 | `python dense_eval.py dev --qdrant-check` | `dense_results_dev.json` (all systems, paired CIs, Qdrant MaxSim fidelity) |
| 13 | `python dense_eval.py heldout` (once, after selection) | `dense_results_heldout.json` |
| 14 | `python live_bindings.py` then `python dense_eval.py live` | `live_bindings.json`, `dense_results_live.json` (acceptance only) |
| 15 | `python results_table.py dev` | the markdown table of the decision record |

The vectors in `qdrant_bench.py` remain seeded placeholders on purpose: storage size and query cost
do not depend on vector values. Quality numbers come only from `dense_eval.py`.
