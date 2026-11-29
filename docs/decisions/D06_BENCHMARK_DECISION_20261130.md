# D06 dense units and Qdrant layout — offline benchmark and selection (2026-11-30)

**Status:** engineering selection under the owner's delegation (ADR-0019 §2). Additive record; no sealed file and no
earlier decision record is edited.  
**Evidence:** `docs/verification/capstone_20261130/d06_benchmark/` (raw JSON) · **Reproduce:** `tools/d06_benchmark/README.md`  
**Scope of the measurement:** offline and isolated (local Qdrant 1.20.2 on loopback, local CPU embeddings with the pinned
model, SEC reads, the read-only production backup of 2026-11-29). Nothing was written to any production provider.

## 1. Selected configuration

| Item | Selected value | Changed from current? |
|---|---|---|
| Tokenizer artifact | `BAAI/bge-small-en-v1.5` `tokenizer.json`, HF revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, SHA-256 `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66` | **Revision label only**: `unrecorded` → `5c38ec7c…`; file and hash unchanged |
| Tokenizer id on plans/manifests | `BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a#d241a60d…9e5c66` | yes (new generation only) |
| Token budget / safety margin | **480** tokens per serialized input (special tokens included) / **32** tokens (6.25 %) under the 512 service limit | no |
| Planner / serializer | `dense_unit_planner_v2` / `dense_serializer_v1` (whole chunk if it fits; else paragraph → sentence → table row groups with repeated header → v2 clause/comma/word fallback; never truncates; any failure makes the whole plan unprocessable) | no |
| Physical layout | `multivector_maxsim`: one Qdrant point per canonical chunk (point id = chunk id), one row per dense unit, comparator `max_sim` | no |
| Dense-unit → chunk aggregation | `max` (what MaxSim computes for one query vector) | no |
| Candidate K / fusion | `dense_k = lexical_k = 40`, one broadening to 80; RRF `k = 60`; roll-up to canonical chunks before fusion and de-duplication | no |
| Retrieval mode | hybrid (dense + BM25) | no |
| Lexical | Qdrant full-text BM25 on `lexical_text` (word tokenizer, lowercase, Snowball English, English stopwords; `k = 1.2`, `b = 0.75`) | no |
| Generation | `c2_v1_e2` (planner v2 + pinned revision label); never mixed with `c2_v1_e1` plans | — |

**Selection rule, fixed before the dense comparison:** (1) hard constraints — every serialized input < 512 tokens, no
truncation, no partially indexed chunk, zero unprocessable chunks, deterministic plans, capacity within the free tier;
(2) primary metric: dev-subset hybrid nDCG@10 on canonical chunks, secondary: gold recall of the final evidence;
(3) an alternative replaces the current production choice only if its paired-bootstrap 95 % CI of the dev difference
excludes zero in its favour; otherwise the current choice is kept; (4) budget: largest compliant value with a ≥ 5 %
margin, unless rule 3 favours another.

**Outcome:** the current production choice is the best dev point estimate in every comparison and no alternative is
better beyond noise (§6), so every value except the tokenizer revision label stays as it is. The evidence supports this
configuration as safe. It does not show hybrid beating BM25 on the held-out set (§8).

## 2. Model, preprocessing and the canary

- Model: `onnx/model.onnx` of revision `5c38ec7c…`, 133,093,490 bytes, SHA-256
  `828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35` (the LFS id Hugging Face reports for that
  revision; downloaded from huggingface.co after the owner allowed `us.aws.cdn.hf.co`; re-verified before every run).
- Preprocessing = `bge_raw_v1`: inputs embedded exactly as given (no query instruction prefix, no truncation; the IIT
  adapter adds nothing and the retriever embeds the query raw), pinned tokenizer, CLS pooling and L2 normalization as in
  the model's own `1_Pooling` / `2_Normalize` configuration.
- **Canary: match.** `canary_hash(embed(CANARY_TEXT))` = `4fdd808a7f5be59025f10a27fd58ec9b5a1725b23373aaf3c3f1559d2a8fa69b`,
  identical to the `embedding_canary_hash` production recorded on `c2_v1_e1` from the IIT service; identical when the
  canary is embedded inside a padded batch (`canary_check.json`). The local model reproduces IIT's vectors at the
  bootstrap's 4-decimal rounding.

## 3. Tokenizer and production conformance

- `config/models/bge-small-en-v1.5/tokenizer.json`: SHA-256 `d241a60d…9e5c66`, 711,396 bytes, byte-identical to the file
  at HF revisions `5c38ec7c…` (current `main`), `982532469…` and `b49342cb…`; in the image at
  `/srv/cii/config/models/bge-small-en-v1.5/tokenizer.json` (`WORKDIR /srv/cii`, `COPY config ./config`, not in
  `.dockerignore`). The loader checks the hash before parsing and disables truncation and padding.
- Corpus: 42 latest 10-Ks (the 18 filings of `c2_v1_e1` and 24 approved core/adjacent issuers), 7,310 canonical
  `c2_section_recursive_v1` chunks from the project's own normalizer, sectioner and chunker, with the SEC filing-header
  names as chunk context (`corpus_manifest.json` has a SHA-256 per document).
- **Reproduction of production** (`production_conformance.json`): 18/18 filings and 3,738/3,738 chunk `text` and
  `embed_text` hashes identical; 6,809/6,809 production unit token counts reproduced; planner v2 at 480 gives the v1
  spans for all 3,734 planned production chunks and plans the 4 chunks v1 rejected (2 units each).

## 4. Budget, splitting and unit-count exposure (`planning_results.json`, `unit_distribution.json`)

Whole-chunk input tokens: p50 571, p90 791, p99 1,031, max 1,385; 67.9 % exceed 511, so splitting is the norm.

| Budget | Margin | Unprocessable | Whole chunk kept | Dense units | Units/chunk mean · max |
|---:|---:|---:|---:|---:|---:|
| 256 | 256 | 12 | 10.3 % | 24,172 | 3.31 · 41 |
| 384 | 128 | 0 | 15.6 % | 15,696 | 2.15 · 8 |
| 448 | 64 | 0 | 21.3 % | 13,929 | 1.91 · 5 |
| **480** | **32** | **0** | **26.0 %** | **13,258** | **1.81 · 4** |
| 500 | 12 | 0 | 30.1 % | 12,838 | 1.76 · 4 |
| 511 | 1 | 0 | 32.2 % | 12,624 | 1.73 · 4 |

At 480: 1 / 2 / 3 / 4 units for 26.0 / 66.9 / 6.9 / 0.2 % of chunks (the longest filing quartile 23.4 / 69.0 / 7.3 /
0.2 %); the v2 fallback was needed 5 times (4 clause, 1 sentence-in-row), no word-level split, no failure.

## 5. Evaluation design

- **Dev (tuning)**: the 16-case `dev_subset` of errata v1.0.2; 7 narrative cases bound 3 times each (CII-US-057: 2
  bindings of 4 issuers; CII-US-037: pairs) to the 18 production filings — 20 instances (`dev_annotations.json`).
- **Held-out (one confirmation run, after selection)**: 10 held-out core cases — CII-US-004, 005, 006, 011, 016, 043,
  049, 050, 055, 061 — bound to the 24 approved-universe filings (no overlap with the dev filings), 18 instances,
  rules committed before any dev dense result (commit `2b9c542`, `heldout_annotations.json`). **These cases are now
  exposed.** CII-US-051 (PFAS) had no eligible filing. The 20 supplemental cases were not used.
- **Labels**: silver, model-defined, structural: gold = canonical chunks of the bound filing under the filing's own
  subsection headings for the asked topic, within pre-registered items. Headings often share words with the question,
  which favours BM25; ERR-04 verbatim answer spans were not annotated; not owner-verified.
- **Live regression set (acceptance only)**: 11 of the 15 questions that have verified filing-text citations; gold =
  reproduced chunks containing a verified excerpt (148 chunks; short table-row excerpts match several chunks); scope =
  the cited issuers.
- Systems: dense in numpy exact search (Qdrant 1.20.2 MaxSim checked identical, below); BM25 on local Qdrant with the
  production index and query body; hybrid = RRF k 60 with the production tie-breaks, then the production selection
  (duplicate collapse, relevance rule `lexical_coverage ≥ 0.3` with dense tau disabled, `per_issuer_min`/`final_k` as
  `hybrid_retrieve` sets them, one broadening). Paired comparisons: per-query win/tie/loss and paired bootstrap 95 % CI
  (10,000 resamples, seed 20261130).
- **Qdrant fidelity**: with the real 480 vectors loaded as multivectors, Qdrant's MaxSim top-40 equals the exact
  max-aggregation top-40 in the same order for 20/20 dev queries.

## 6. Dev results (20 instances; `dense_results_dev.json`)

| System | nDCG@10 | MRR@10 | R@5 | R@10 | R@20 | R@40 | Final gold recall | Citation-precision proxy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BM25 only | 0.267 | 0.331 | 0.267 | 0.357 | 0.504 | 0.682 | 0.384 | 0.207 |
| Dense only, MaxSim, 480 | 0.309 | 0.432 | 0.328 | 0.367 | 0.435 | 0.634 | 0.361 | 0.208 |
| **Hybrid, MaxSim, 480, K 40 (selected)** | **0.363** | **0.467** | **0.368** | **0.469** | **0.566** | **0.730** | **0.464** | **0.232** |
| Hybrid, MaxSim, 480, K 20 | 0.333 | 0.461 | 0.293 | 0.419 | 0.495 | 0.619 | 0.435 | 0.227 |
| Hybrid, MaxSim, 480, K 80 | 0.351 | 0.466 | 0.368 | 0.440 | 0.562 | 0.689 | 0.445 | 0.231 |
| Hybrid, MaxSim, 384, K 40 | 0.350 | 0.466 | 0.368 | 0.442 | 0.533 | 0.637 | 0.423 | 0.212 |
| Hybrid, MaxSim, 511, K 40 | 0.324 | 0.431 | 0.328 | 0.381 | 0.544 | 0.686 | 0.379 | 0.213 |
| Hybrid, unit points + max, 480 | 0.353 | 0.460 | 0.368 | 0.445 | 0.533 | 0.711 | 0.439 | 0.226 |
| Hybrid, unit points + mean, 480 | 0.345 | 0.448 | 0.368 | 0.445 | 0.533 | 0.711 | 0.439 | 0.226 |
| Hybrid, unit points + top-2 sum, 480 | 0.338 | 0.439 | 0.408 | 0.428 | 0.527 | 0.704 | 0.432 | 0.219 |
| Hybrid, unit points + log-count norm, 480 | 0.346 | 0.464 | 0.408 | 0.428 | 0.527 | 0.704 | 0.432 | 0.219 |
| Hybrid, whole chunk only where it fits 511 | 0.177 | 0.237 | 0.162 | 0.239 | 0.461 | 0.665 | 0.373 | 0.162 |
| Dense, whole chunk only where it fits 511 | 0.109 | 0.239 | 0.087 | 0.125 | 0.207 | 0.267 | 0.166 | 0.098 |

Top-2 sum and log-count have a higher R@5 (0.408 vs 0.368) but lower nDCG@10, MRR@10 and R@10. Issuer correctness of the
final evidence is 1.00 for every system (mandatory issuer filter); issuer coverage 0.95 for hybrid (one issuer of one
multi-issuer binding had no item). Period correctness is structural here (one fiscal period per issuer).

Paired comparisons (selected minus alternative, nDCG@10; win/tie/loss; 95 % CI):

| vs | Δ nDCG@10 | W/T/L | CI | Final gold recall Δ (CI) |
|---|---:|---|---|---|
| BM25 only | +0.096 | 12/3/5 | [+0.025, +0.167] | +0.080 [+0.008, +0.161] |
| Dense only (480) | +0.054 | 10/4/6 | [−0.006, +0.121] | +0.103 [+0.017, +0.224] |
| K 20 | +0.030 | 5/12/3 | [−0.003, +0.073] | +0.029 [−0.013, +0.090] |
| K 80 | +0.012 | 2/17/1 | [−0.007, +0.037] | +0.019 [−0.019, +0.075] |
| Budget 384 | +0.013 | 5/12/3 | [−0.009, +0.040] | +0.041 [−0.006, +0.106] |
| Budget 511 | +0.040 | 6/10/4 | [−0.020, +0.100] | +0.085 [0.000, +0.210] |
| Unit points + max | +0.010 | 1/19/0 | [0.000, +0.031] | +0.025 [0.000, +0.075] |
| Unit points + mean | +0.018 | 6/12/2 | [−0.007, +0.046] | +0.025 [0.000, +0.075] |
| Unit points + top-2 | +0.025 | 7/10/3 | [−0.011, +0.062] | +0.032 [0.000, +0.089] |
| Unit points + log-count | +0.017 | 6/11/3 | [−0.016, +0.051] | +0.032 [0.000, +0.089] |
| Whole chunk where ≤ 511 | +0.186 | 13/3/4 | [+0.035, +0.330] | +0.091 [−0.019, +0.199] |

Reading: the hybrid beats BM25 beyond noise and beats dense-only on final-evidence recall; budget, K, layout and
aggregation alternatives are all within noise and none is better. Unit points with `max` rank the top 10 identically to
MaxSim (20/20 ties on dense nDCG) but return fewer distinct chunks for the same K (dense R@40 0.600 vs 0.634).
Whole-chunk-only indexing is clearly worse (74 % of chunks would have no vector).

**Unit-count bias** (share of multi-unit chunks in the dense top 10 vs in scope, 0.745; gold 0.847): MaxSim/max 0.780
(lift 1.047), mean 0.765 (1.027), top-2 sum and log-count norm 0.865 (1.162); budgets 384 / 511 with max: 1.034 /
1.054. `max` stays close to the scope share and below the gold share, so it shows no harmful bias; top-2 and
log-count favour multi-unit chunks without a quality gain.

## 7. Candidate K and broadening

K 40 is the best dev point estimate; K 20 increases broadening (15 % vs 10 % of instances) and K 80 adds candidates
that do not improve the fused top 10. Production observation agrees (`production_rank_evidence.json`, `c2_v1_e1`):
86.3 % of 328 evidence items were found by both retrievers, 11.0 % by BM25 only, 2.7 % by dense only, and about 10 % of
final evidence came from ranks above 30, so K should not go below 40.

## 8. Held-out confirmation and live acceptance (reported separately; not used for selection)

Held-out (18 instances, exposed; `dense_results_heldout.json`):

| System | nDCG@10 | MRR@10 | R@10 | R@40 | Final gold recall | Citation-precision proxy |
|---|---:|---:|---:|---:|---:|---:|
| BM25 only | 0.524 | 0.518 | 0.692 | 0.884 | 0.664 | 0.293 |
| Dense only (480) | 0.359 | 0.425 | 0.499 | 0.763 | 0.629 | 0.337 |
| **Hybrid (selected)** | **0.511** | **0.585** | **0.658** | **0.862** | **0.627** | **0.279** |

Hybrid vs BM25: Δ nDCG@10 −0.013, 10/4/4, CI [−0.118, +0.081] (final gold recall −0.037, CI [−0.111, 0.000]);
hybrid vs dense: +0.152, 12/2/4, CI [+0.059, +0.250]. **The held-out run confirms hybrid over dense-only but does not
confirm hybrid over BM25**: the hybrid wins more queries, but loses heavily on single-gold instances whose gold chunk is
the heading-matched subsection (e.g. CII-US-005, -006, -016), which is the lexical bias of these labels. No broadening
was needed.

Live regression set, acceptance only (11 questions; `dense_results_live.json`): hybrid nDCG@10 0.482 / final gold
recall 0.528 / citation-precision proxy 0.398; BM25 0.369 / 0.417 / 0.290; dense 0.403 / 0.424 / 0.314. Hybrid vs BM25
+0.113 (7/1/3, CI [+0.000, +0.251]); vs dense +0.079 (8/2/1, CI [+0.002, +0.161]). These labels come from production's
own hybrid citations, so they favour the hybrid.

## 9. Capacity, latency and request volume

Storage does not depend on vector values; it was measured with seeded placeholder vectors (`capacity_480.json`; RSS from
a fresh Qdrant process).

| At 480 | 42 filings (measured) | 107 filings (linear) | Qdrant Free |
|---|---:|---:|---:|
| Points (chunks) | 7,310 | ~18,600 | — |
| Vector rows (dense units) | 13,258 (20.4 MB raw) | ~33,800 (51.9 MB raw) | — |
| Payload JSON | 46.4 MB | ~118 MB | — |
| Disk allocated (apparent incl. preallocation) | 126 MB (561 MB) | ~322 MB (≤ 1.43 GB) | 4 GB |
| Qdrant RSS increase while loading | +180 MiB | ~+458 MiB (upper bound) | 1 GB |

`c2_v1_e1` (3,734 points) stays alongside, adding roughly a fifth. Memory is the tightest resource but fits. Query cost
(local CPU, loopback): Qdrant MaxSim k 40 with real vectors p50 6.6 ms; BM25 k 200 p50 8.0 ms; local query embedding
3.4 ms per query (the IIT network round trip is not included); exact numpy search 1.2 ms. Embedding volume for 107
filings at 480: ~33,800 inputs, ~2,110 IIT requests of 16. Local CPU embedding throughput (4 threads): 9.2 inputs/s at
480, 13.5 at 384, 8.8 at 511.

## 10. Limitations

- Silver structural labels (broad topic subsections, words shared with the questions); dev 20 and held-out 18
  instances, so CIs are wide; not owner-verified golds and not ERR-04 answer spans.
- Dense vectors are local reproductions; the canary shows identity with IIT at 4 decimals for one text, not for every
  input.
- Single-period corpus (latest 10-K per issuer): period correctness and historical-period retrieval are not exercised.
- Capacity extrapolated linearly from 42 to 107 filings; the free cluster has 0.5 vCPU.
- The held-out cases CII-US-004, 005, 006, 011, 016, 043, 049, 050, 055 and 061 are exposed by this run.
