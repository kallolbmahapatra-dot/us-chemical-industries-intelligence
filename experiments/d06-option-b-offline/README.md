# D06 Option B — offline semantic harness

## Purpose

This dependency-free Python harness checks the *mathematical experiment contract* for:

- **B1:** direct one-query-row MaxSim over every point;
- **B2:** single-vector prefetch followed by MaxSim reranking;
- **Option A comparator:** fixed-K named-vector-slot scoring.

It uses deterministic synthetic vectors only. It makes no network calls and does not import Qdrant, IIT SDKs, SEC clients, databases, or application code.

## Run

```powershell
python -m unittest discover -v
```

## What the tests establish

1. One-row MaxSim equals the maximum cosine similarity over document dense-unit rows.
2. Multi-row MaxSim is the sum of each query row's best document-row similarity.
3. B2 has a candidate-recall ceiling: a relevant point omitted by prefetch cannot be recovered by reranking.
4. B2 converges to B1 ranking when prefetch includes every point (for this deterministic fixture and scoring contract).
5. Fixed-K Option A can miss a relevant later unit when the point's units exceed K.
6. Basic invalid input checks, list/tuple input compatibility, and a simple Recall@K calculation.

## Explicit limitations

- This is **not** a Qdrant server/client integration test and does not prove the target Qdrant version accepts the proposed vector/query payload shape.
- It does not prove Qdrant's deployed MaxSim score parity, cosine normalization/read-back behavior, HNSW behavior, or performance.
- It does not measure CII corpus recall, unit-count bias, storage, latency, or dense-unit planning quality.
- The prefetch vector is intentionally an abstract input. Selecting/constructing it for CII is an open algorithm decision, not approved by this harness.
- No final D06 layout decision is implied. B1/B2 remain investigations; Option A remains a comparator/fallback.

## Run result (local verification)

The checked-in test suite was run with `python -m pytest -q`: **9 passed**. This is an offline unit-test result only; it is not a Qdrant integration result.

## Next evidence required

1. Add a pinned Qdrant client/server version and run payload-shape + score-parity integration tests against a disposable local Qdrant instance (only after explicitly authorized).
2. Obtain the M3 canonical chunk export for actual unit-count, token-length, table, and over-limit distribution measurements.
3. Compare B1, B2 at multiple prefetch depths, and Option A on a fixed evaluation set; report Recall@5/10, MRR, nDCG, latency, storage, and recall stratified by units-per-chunk.
4. Keep all dense-unit results rolled up to canonical chunk IDs before chunk-level fusion/RRF.
