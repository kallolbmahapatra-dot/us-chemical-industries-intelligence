# D06 dense units and Qdrant layout — offline benchmark and selection (2026-11-30)

**Status:** engineering selection under the owner's delegation (ADR-0019 §2). Additive record; no sealed file and no
earlier decision record is edited.  
**Evidence:** `docs/verification/capstone_20261130/d06_benchmark/` (raw JSON) · **Reproduce:** `tools/d06_benchmark/README.md`  
**Scope of the measurement:** offline and isolated (local Qdrant 1.20.2 on loopback, SEC reads, the read-only production
backup of 2026-11-29). Nothing was written to any production provider.

## 1. Selected configuration

| Item | Selected value | Changed from current? |
|---|---|---|
| Tokenizer artifact | `BAAI/bge-small-en-v1.5` `tokenizer.json`, HF revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, SHA-256 `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66` | **Revision label**: `unrecorded` → `5c38ec7c…`; file and hash unchanged |
| Tokenizer id recorded on plans/manifests | `BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a#d241a60d…9e5c66` | yes (new generation only) |
| Token budget / safety margin | **480** tokens per serialized input (special tokens included) / **32** tokens (6.25 %) below the 512 service limit | no |
| Planner / serializer | `dense_unit_planner_v2` / `dense_serializer_v1` (whole chunk if it fits; else paragraph → sentence → table row groups with repeated header → v2 clause/comma/word fallback; never truncates; any failure makes the whole plan unprocessable) | no |
| Physical layout | `multivector_maxsim`: one Qdrant point per canonical chunk (point id = chunk id), one row per dense unit, comparator `max_sim` | no |
| Dense-unit → chunk aggregation | `max` (identical to MaxSim for a single query vector) | no |
| Candidate K / fusion | `dense_k = lexical_k = 40`, one broadening to 80; RRF `k = 60`; roll-up to canonical chunks before fusion and de-duplication | no |
| Lexical | Qdrant full-text BM25 on `lexical_text` (word tokenizer, lowercase, Snowball English, English stopwords; `k = 1.2`, `b = 0.75`) | no |
| Generation | `c2_v1_e2` (planner v2 + pinned revision label); never mixed with `c2_v1_e1` plans | — |

Selection rule, fixed before the comparison: (1) hard constraints — every serialized input < 512 tokens, no truncation,
no partially indexed chunk, zero unprocessable chunks on the corpus, deterministic plans; (2) among compliant budgets,
fewest dense units and lowest multi-unit exposure (unit-count bias, embedding volume) subject to a safety margin of at
least 5 % of the service limit against a provider-side tokenizer difference; (3) where a choice could not be measured,
keep the configuration already proven in production (`c2_v1_e1`).

## 2. What was measured and what was not

| Measured on actual project data | Not measured (blocked) |
|---|---|
| Tokenizer identity, hash, revision, image path | Dense retrieval quality (Recall/MRR/nDCG with BGE vectors) |
| Exact reproduction of production chunks and token counts | Multivector/MaxSim vs single-vector-per-unit **quality** |
| Planner behaviour at seven budgets (failures, splitting, units) | Aggregation alternatives (mean, top-2, length-normalized) **quality** |
| Unit-count distribution (bias exposure), long-document effect | Candidate K effect on **fused** ranking |
| BM25 retrieval on dev-subset bindings (silver labels) | Dense-only vs hybrid on labelled dev data |
| Capacity: points, vectors, payload, disk, RSS; query cost | Held-out confirmation (deliberately not run, §10) |
| Production observational evidence on dense vs lexical (58 runs) | |

**Why the dense side is missing.** The pinned weights (`onnx/model.onnx`, LFS SHA-256
`828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35`) are served from the Hugging Face CDN host
`us.aws.cdn.hf.co`, which this environment's egress policy refuses; the IIT embedding service and Qdrant Cloud are also
unreachable from it. A copy from an unofficial package mirror was not used. Dense vectors in the capacity runs are
seeded placeholders and no quality number is computed from them.

**Consequence.** The evidence supports the selected configuration as **safe** (all hard constraints met, exact
conformance with the production pipeline, capacity within the free tier) and as the **continuation of the
production-proven configuration**. It does **not** show that the dense parameters are optimal versus alternatives. The
dense and hybrid quality of `c2_v1_e2` must therefore be checked at its verification/acceptance gate before
activation (live smoke questions, the 15-question regression set, citation checks), or measured offline once the
weights host is allowed for this environment.

## 3. Tokenizer

- `config/models/bge-small-en-v1.5/tokenizer.json` SHA-256 `d241a60d…9e5c66`, 711,396 bytes; byte-identical to the file
  at HF revisions `5c38ec7c…` (current `main`), `982532469…` and `b49342cb…` (2023-10-12); `tokenizer_config.json`
  at `5c38ec7c` says `BertTokenizer`, `do_lower_case: true`, `model_max_length: 512`.
- In the image: `docker/Dockerfile.production` has `WORKDIR /srv/cii` and `COPY config ./config`, and `.dockerignore`
  does not exclude it, so the file is at `/srv/cii/config/models/bge-small-en-v1.5/tokenizer.json`
  (`CII_BGE_TOKENIZER_PATH` on Render).
- The loader verifies the hash before parsing and disables truncation and padding; counts include `[CLS]`/`[SEP]`.
- Conformance: re-counting the serialized input of all **6,809** production dense units (`c2_v1_e1`) gives the stored
  token count for **6,809 / 6,809**.

## 4. Corpus and production conformance

- 42 latest 10-Ks: the 18 filings of `c2_v1_e1` and 24 approved core/adjacent issuers spread over the CIK-ordered
  approved universe (`corpus_selection.json`, `corpus_manifest.json` with a SHA-256 per document); 7,310 canonical
  chunks of `c2_section_recursive_v1` produced by the project's own normalizer, sectioner and chunker.
- The chunk context uses the SEC filing-header conformed names (as production does).
- Reproduction of production: **18 / 18** filings identical; **3,738 / 3,738** chunk `text` and `embed_text` SHA-256
  identical to `cii.document_chunk`.
- Planner v2 at 480 reproduces the production v1 spans for **3,734 / 3,734** planned chunks and plans the **4** chunks
  production v1 rejected (`over_limit_no_safe_split` ×3, `over_limit_table_row` ×1) as 2 units each.

## 5. Token budget and safety margin

Canonical chunks are long: whole-chunk input tokens p50 571, p90 791, p99 1,031, max 1,385; **67.9 %** exceed 511, so
splitting is the norm, not the exception, at any compliant budget.

| Budget | Margin | Unprocessable | Whole chunk kept | Dense units | Units/chunk mean · max | IIT requests (16/batch) |
|---:|---:|---:|---:|---:|---:|---:|
| 256 | 256 | 12 (`over_limit_table_row`) | 10.3 % | 24,172 | 3.31 · 41 | 1,511 |
| 320 | 192 | 0 | 12.7 % | 18,962 | — | — |
| 384 | 128 | 0 | 15.6 % | 15,696 | 2.15 · 8 | 981 |
| 448 | 64 | 0 | 21.3 % | 13,929 | — | — |
| **480** | **32** | **0** | **26.0 %** | **13,258** | **1.81 · 4** | **829** |
| 500 | 12 | 0 | 30.1 % | 12,838 | 1.76 · 4 | 803 |
| 511 | 1 | 0 | 32.2 % | 12,624 | 1.73 · 4 | 789 |

480 is the largest budget that keeps a ≥ 5 % margin. Going to 500 or 511 saves 3.2–4.8 % of units at the cost of a
12- or 1-token margin; the margin is kept.

## 6. Splitting and serialization (planner v2 at 480, 7,310 chunks)

Whole chunk 1,900; split chunks 5,410 into paragraph atoms, table rows (with repeated header rows, 485 header
groups) and 767 sentence atoms; the v2 fallback was needed **5 times** (4 clause-level, 1 sentence-level inside a
table row); no word-level split and no failure. Every unit's input is `context + [table header] + span`, so each unit
carries the issuer/section header.

## 7. Unit-count bias

With `max`/MaxSim a chunk with more units has more chances of a high similarity. Exposure at 480: 1 unit 26.0 %,
2 units 66.9 %, 3 units 6.9 %, 4 units 0.2 % (`unit_distribution.json`); in the longest quartile of filings (12 filings with ≥ 194 chunks) 23.4 % / 69.0 % / 7.3 % / 0.2 %, so long documents do not change the exposure.
At 256 the range is 1–41 units, which is where the bias would matter. Larger budgets reduce the exposure monotonically;
480 keeps 93 % of chunks at one or two units. The size of the residual 1-vs-2 effect on ranking needs real vectors
(§2).

## 8. Layout and comparator

For one query vector, MaxSim over a chunk's rows equals the max over per-unit points rolled up to the chunk, so the two
layouts rank identically under `max`. They differ in: point identity (multivector keeps AMB-08 D04 *point = chunk*;
per-unit points need new identities and a separate chunk-level store for citation text and BM25); K semantics
(multivector `limit` counts chunks, per-unit `limit` counts units, which yields fewer distinct chunks); and storage. The
per-unit layout is required only for non-max aggregations, whose benefit could not be measured. Multivector is kept.

## 9. Retrieval evidence available

**Production, observational** (`production_rank_evidence.json`; `c2_v1_e1`, real IIT vectors, K = 40, RRF 60):
of 328 evidence items placed before the model in 58 runs, 283 (86.3 %) were found by both retrievers, 36 (11.0 %) by
BM25 only and 9 (2.7 %) by dense only — both halves of the hybrid contribute. Of the 61 verified citations of the live
regression set, 60 had both ranks. Final evidence comes from deep in the candidate lists: dense rank p90 31 (32 items
> 30, max 80 after broadening), lexical rank p90 27 (26 items > 30). Lowering K below 40 would drop evidence;
raising it is not shown to help the fused result (below).

**BM25 on the dev subset** (`lexical_results.json`; 20 bindings of 7 dev cases to production-indexed filings; silver
structural labels, §10): hit@40 1.00; gold recall@10 0.36, @40 0.68, @100 0.82; MRR@10 0.33; nDCG@10 0.27. Per case
nDCG@10 ranges from 0.07 (segments) to 0.70 (climate). Recall@100 > recall@40 for lexical alone, but whether the extra
candidates improve the fused top-8 needs the dense side; K stays 40 with the existing broadening to 80.

**Live regression set, acceptance only:** all 61 verified citations exist unchanged in the reproduced corpus; BM25
alone ranks 22 within 8, 50 within 40 and 57 within 100 (scope = cited issuers), while production's hybrid placed all 61
in its final evidence, consistent with the hybrid being necessary.

Issuer and period correctness are enforced structurally (mandatory issuer filter, registry check, fiscal-year filter) and
the corpus holds one fiscal period per issuer, so they were not separate measurements here.

## 10. Evaluation partitions

Tuning inputs used only the 16-case dev subset (`dev_subset` of errata v1.0.2); 7 of its narrative cases were bound
(3 bindings each; 2 for CII-US-057, 4 issuers per binding). Labels are **silver, model-defined and structural**: gold =
canonical chunks of the bound filing under the filing's own subsection headings for the asked topic, by a rule fixed
before any retrieval run (`dev_annotations.json`); ERR-04 verbatim answer spans were not annotated. The 64 held-out
core cases and the 20 locked supplemental cases were not used. The held-out confirmation was deliberately not run:
the only quality measurement available offline (BM25) does not depend on any D06 choice, so it could not confirm the
selection, and keeping the held-out cases unexposed preserves them for the dense/hybrid confirmation.

## 11. Capacity, latency and request volume

Local Qdrant 1.20.2, placeholder vectors (`capacity_480.json`; RSS from a fresh process; 384/511 disk figures in their
files, their RSS figures are from a warm process and not comparable).

| At 480 | 42 filings (measured) | 107 filings (linear) | Qdrant Free |
|---|---:|---:|---:|
| Points (chunks) | 7,310 | ~18,600 | — |
| Vector rows (dense units) | 13,258 (20.4 MB raw) | ~33,800 (51.9 MB raw) | — |
| Payload JSON | 46.4 MB | ~118 MB | — |
| Disk allocated (apparent incl. preallocation) | 126 MB (561 MB) | ~322 MB (≤ 1.43 GB) | 4 GB |
| Qdrant RSS increase while loading | +180 MiB | ~+458 MiB (upper bound) | 1 GB |

`c2_v1_e1` (3,734 points) stays alongside, adding roughly a fifth of these figures. The RSS figure is an indexing-time
upper bound with `on_disk: false`; it fits the 1 GB free cluster with headroom but is the tightest resource. Query cost
(local, loopback): multivector k = 40 p50 9.4 ms (1 issuer) / 10.3 ms (12 issuers), k = 100 over all issuers 17.9 ms;
BM25 k = 40 10.0 ms; per-unit points k = 40 7.6 ms — negligible next to the IIT embedding and chat calls. Embedding
volume for 107 filings at 480: ~33,800 inputs, ~2,110 requests of 16. Planning time: ~93 s for 7,310 chunks on one
core.

## 12. Limitations

- Dense/hybrid quality, layout/aggregation alternatives and K on the fused result are not measured (§2).
- Silver structural labels are broad (whole topic subsections) and partly share words with the questions, which favours
  BM25; they are not owner-verified golds.
- Capacity is extrapolated linearly from 42 to 107 filings; free-cluster CPU (0.5 vCPU) is slower than the local run.
- Production evidence is observational (no ground truth) and covers 18 issuers.
