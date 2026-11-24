# D06 Qdrant Conformance and Experiment Plan — B1 / B2 / Option A

**Status:** Technical investigation record and test plan. **This is not a decision.** D06 is not
approved. Nothing here selects a physical layout, dense-unit serialization, accepted token budget,
slot count K, prefetch-vector definition, score aggregation, readiness rule or capacity. The owner
directions on record (minimum splitting; explicit, reason-coded over-limit handling; Option B as the
first investigation) are *investigation-order* directions only (PR #11 §0.1 and §6). Option A stays the
comparator/fallback; Option C conflicts with D04-A and is not pursued.

**Date:** 2026-11-24 · **Branch:** `experiment/d06-qdrant-conformance-20261124`, created from
`feat/amb08-qdrant-reconciliation` @ `5963dbd` · **Scope of change:** this directory only
(`experiments/d06-qdrant-conformance/`). No sealed architecture document, ADR, approved spec, D06/AMB-08
decision register, or PR #11 / PR #13 file was modified.

**What was and was not done.** Executed: an audit of the PR #13 harness (commands and output in §4 and
§13), research in public vendor documentation and package registries (§5), an independent offline
score oracle with 45 tests, a mutation audit, and deterministic synthetic experiments (§8). **Not done,
by instruction:** no live Qdrant (no server started, no collection created, no client installed or
imported), no IIT call, no embedding, no SEC or Supabase contact, no credential, no corpus data. The
only network activity was read-only fetches of public documentation, registry metadata and one wheel
(listed in §5.1). Every live-test and corpus item below is a *design*, marked NOT RUN.

**Evidence classes** used in every table: **D** vendor-documented (read at a pinned commit; not observed
on any server) · **R** repository record · **M** measured or executed in this session · **K** read from
the `qdrant-client` 1.20.0 source (client behaviour; not server evidence) · **I** inference ·
**A** analysis/derivation · **L** needs live observation · **C3** needs the M3 canonical chunk export ·
**P** needs provider (BGE) vectors.

---

## 1. Findings in brief

1. **The branches differ from their descriptions.** The base branch contains neither the D06 package
   (PR #11) nor the harness (PR #13); both are open drafts with no reviews and no CI check runs. No text file in the
   base tree mentions BGE or BAAI; the BGE provider update and the Option-B-first directions exist only in
   PR #11 §0.1/§6. I read each PR from its own head (§3).
2. **PR #13's "9 passed" reproduces — but only from inside `experiments/d06-option-b-offline/`** (or with
   an explicit path). Run from the repository root, the README's `python -m pytest -q` collects 18 tests
   from `tests/` and none from the harness (pyproject `testpaths = ["tests"]`), and the PR body's
   `python -m unittest discover -v` runs **0 tests** (exit 5). Details and the full mismatch list: §4.3.
3. **PR #13's tests catch the core semantics but miss four behaviours** (5 of 14 injected faults survive,
   one of them equivalent): cosine normalization, tie-breaking, recall's denominator, zero-vector rejection.
   Its Option A model *silently truncates*, which is the behaviour the owner's explicit over-limit direction
   rules out for production. Its mathematics nevertheless agrees with an independently written oracle (§4.5).
4. **Documented Qdrant facts support the B1 hypothesis at the formula level:** `max_sim` is the sum over
   query vectors of the best similarity; one query row therefore reduces to the best row; the score is
   point-level (no winning row); the sub-vector limit is `rows × dim < 1,048,576` (2,730 rows at 384-d,
   derived). **Nothing documented says whether a direct multivector query (B1) is served by HNSW.** The
   docs' own advice for multivectors used in reranking is `m=0`, and `m=0` "alone does not guarantee exact
   search". B1 must therefore not be assumed ANN-accelerated, nor assumed brute-force: it is measurable
   (§6.4, LC-17/18).
5. **Proposed pins, with their evidence:** server `qdrant/qdrant:v1.20.2` (repo-recorded 1.20.2; OpenAPI
   at tag `v1.20.2` hash-matches the repo's recorded SHA-256; image tag exists) and client
   `qdrant-client==1.20.0` (latest release; compatible by the client's own rule). Neither was pulled,
   installed or run (§5.4).
6. **B2's weakness is structural, not numerical.** Re-ranking cannot recover a point the prefetch missed,
   and CII has no chunk-level dense vector to prefetch with: spec v1.0.1's single `dense` vector is
   undefined for an over-budget chunk once silent truncation is forbidden. On the synthetic fixture a
   first-unit prefetch finds later-unit evidence at roughly chance level (tail candidate ceiling 0.00 / 0.03
   / 0.10 / 0.23 / 0.57 at depth 10 / 25 / 50 / 100 / 200 of 400), while a centroid prefetch reaches 0.95 at
   depth 10 — an artifact of near-orthogonal synthetic rows that says nothing about real BGE vectors (§8.4).
7. **Option A under "explicit over-limit handling" costs recall that silent truncation hides:** at K=4 the
   fail-closed variant leaves 2.0 % of points without dense retrieval and tail recall 0.917, versus 0.967
   for silent truncation. Whether "explicit" permits *index first K units + explicit overflow flag* or
   requires whole-chunk dense exclusion is an owner question (Q-04).
8. **What synthetic evidence cannot show** is everything that matters for the decision: server/client
   behaviour, HNSW recall and latency, real embedding geometry, unit-count bias magnitude, corpus
   distributions, retrieval quality. §8.5 draws the line; §9 lists the M3 measurements and metrics; §15 the gates.

---

## 2. Governance boundaries kept

| Boundary | How it was kept |
|---|---|
| D06 not approved; no layout selected | Disposition column in §10 reads "not decided" for every row |
| Sealed v0.9.3, ADRs, spec v1.0.1, D06/AMB-08 registers untouched | Only `experiments/d06-qdrant-conformance/` added; `git diff --stat` in the PR |
| PR #11 / PR #13 files untouched | Read from detached worktrees outside the repo checkout; PR #13 worktree: no tracked or untracked-unignored file changed after any run (`git status --short` empty; only git-ignored `__pycache__`/`.pytest_cache` appeared in the scratch worktree) |
| No live provider, database, collection, embedding, deployment | None created or called; wheel contents were read as data and never imported |
| No credentials, no SEC/Supabase | None used |
| No corpus substitution | No eval question, gold answer, raw filing or historical E5 number stands in for M3 chunk data |
| No merges; no push to other branches | Upstream tracking to the base branch was removed from the local branch before any commit |

---

## 3. Repository state, verified rather than assumed

| Item | Observed (commit / hash) | Notes |
|---|---|---|
| Base branch `feat/amb08-qdrant-reconciliation` | `5963dbd3177859f4acf8ea6ead2f05c74cc40135`, 247 tracked blobs | Contains `OPEN_DECISIONS.md`, `OWNER_DECISION_BRIEF.md`, `TRACEABILITY_MATRIX.md` etc.; **does not contain** `D06_DENSE_UNIT_TECHNICAL_DECISION_PACKAGE.md` or `experiments/` |
| PR #11 (draft, open) | head `76c8f49…`, 1 file, +434 lines; file SHA-256 `d0ca996b…8632` | `docs/amb08-d06-dense-unit-technical-package-20261124`; no reviews/comments; 0 check runs |
| PR #13 (draft, open) | head `826c54a2…`, 3 files, +196 lines | `experiment/d06-option-b-offline-harness-20261124`; no reviews/comments; 0 check runs |
| PR #13 file hashes | README `dfd12293…7c71` · `d06_semantics.py` `1937c6b8…8be4` · `test_d06_semantics.py` `220cc461…2aaf22` | |
| BGE / BAAI in the base tree | 0 mentions in any `.md/.yaml/.json/.py/.sql/.txt` file (every file with those extensions) | The provider update is recorded only in PR #11 §0.1 (and the task brief). Base `OPEN_DECISIONS.md` D06 still says the provider "remains unresolved" and treats E5 figures as historical |
| M3 chunk export on base | none: only `chunking_experiments.v1.0.yaml`, `corpus_selection.v1.0.yaml` (v0.9.1–0.9.3) and `sql/0008_corpus.sql` match chunk/corpus names | Independently confirms PR #11 §15 (R, M). Says nothing about artifacts outside the Git snapshot |
| Governing vector contract | spec v1.0.1: named vector `dense`, 384 dims, `Cosine` (L23–25); validators (PR #4/#5) enforce it | A multivector collection necessarily fails today's validator until a separately approved amendment (D08-A authorizes drafting only) (R) |

PR #11's statements I could check against primary sources hold: the `max_sim` formula, point-level
score, and the `< 1,048,576` limit (§5.2 F-03, F-04, F-08). Two things it cites I could not re-check:
the `qdrant.tech` pages (HTTP 403 from this session's proxy) and the Cloud Inference catalogue.

---

## 4. Audit of the PR #13 harness

### 4.1 Environment (M)

Linux 6.18.44-fc-v819 x86_64 container; Python **3.13.18** (`/usr/local/bin/python`) and **3.12.3**
(`/usr/bin/python3.12`); pytest **9.1.1**, pluggy 1.6.0, iniconfig 2.3.0, anyio 4.15.1 (pytest plugin);
numpy 2.5.3 present but unused by either harness. Nothing was installed. The repo declares
`requires-python >=3.12` and dev extra `pytest>=8.3,<9`: **the pytest used here (9.1.1) is outside that
declared range**, and pytest 8.x was not tested. The harness was run from a detached worktree at `826c54a`.

### 4.2 Commands and observed output (M)

| ID | Working dir | Command | Result |
|---|---|---|---|
| X-01 | `experiments/d06-option-b-offline` | `python -m unittest discover -v` (3.13) | `Ran 9 tests in 0.001s` · `OK` · exit 0 |
| X-02 | same | `python -m pytest -q` (3.13) | `9 passed in 0.01s` · exit 0 |
| X-03 | repo root | `python -m pytest -q` (3.13) | **`18 passed in 0.03s`** — all from `tests/test_config.py` (6) and `tests/test_preflight.py` (12); pytest header: `configfile: pyproject.toml`, `testpaths: tests`; **no harness test collected** |
| X-04 | repo root | `python -m unittest discover -v` (3.13) | **`Ran 0 tests`** · `NO TESTS RAN` · exit 5 |
| X-05 | repo root | `python -m pytest -q experiments/d06-option-b-offline` | `9 passed in 0.01s` |
| X-06 | `experiments/d06-option-b-offline` | `python -m unittest discover -v` with `/usr/bin/python3.12` | `Ran 9 tests` · `OK` (pytest is not installed for 3.12) |

Also verified: the harness imports only `dataclasses`, `math`, `typing`, `unittest` (no network, Qdrant,
IIT or database code); its three files are exactly the PR's three changed files; GitHub shows no review,
comment or check run on the PR.

### 4.3 Mismatches between README / PR body and observed results

Not edited, not silently reconciled: PR #13 files are unchanged; corrections below are *recommendations*.

| # | README / PR #13 body says | Observed | Assessment |
|---|---|---|---|
| M-1 | README "Run": `python -m unittest discover -v`; PR body: "`python -m unittest discover -v`: 9 passed" (no working directory) | From the repo root: 0 tests, exit 5 (X-04). 9 pass only after `cd experiments/d06-option-b-offline` (X-01) | **Mismatch** of the command as written; count reproduces with the right directory |
| M-2 | README "Run result": "`python -m pytest -q`: **9 passed**"; PR body the same | From the repo root: 18 passed, none from the harness (X-03). 9 from the harness dir or with an explicit path (X-02, X-05) | **Mismatch** of the command as written; the number 9 is real but a reader running the README command at the root sees a different, unrelated 18 |
| M-3 | README "Run" lists only `unittest`; "Run result" cites only `pytest`; PR body cites both | Both pass in the right directory | Minor inconsistency; fence is labelled `powershell` for portable commands |
| M-4 | "What the tests establish" (1) "One-row MaxSim equals the maximum **cosine** similarity" | All fixture vectors are unit length, so normalization is never exercised: replacing cosine by a raw dot product still passes (mutant M8, §4.4) | Claim stronger than the tests support |
| M-5 | "(6) Basic invalid input checks" | Zero-vector rejection is untested (M13 survives); `maxsim`'s own dimension guard is shadowed by `cosine`'s (M12, equivalent) | Partly unsupported |
| M-6 | (6) "a simple Recall@K calculation" | The only recall test has `k` equal to the number of relevant items, so a wrong denominator passes (M10) | Test cannot distinguish the formula |
| M-7 | Implicit: "9 passed" as a verification claim | No CI runs on the PR; the repo workflow targets only `implementation/m1-foundation` and runs `tests/` only | Reproduced locally here; not independently verifiable on GitHub |

### 4.4 Test adequacy: injected-fault ("mutation") audit (M)

`python -B experiments/d06-qdrant-conformance/mutation_audit.py pr13 <harness-dir>` copies the harness to
a temp dir, injects one fault, runs the **unmodified** tests: **9 of 14 killed**. Survivors:

| Mutant | Fault | Verdict |
|---|---|---|
| M8 | cosine → raw dot (no normalization) | **Real gap**: fixture is unit-length |
| M9 | tie-break order reversed | **Real gap**: no tie fixture |
| M10 | recall denominator `k` instead of the number of relevant items | **Real gap**: the test has `k` equal to that number |
| M13 | zero-norm check removed | **Real gap**: no zero-vector test |
| M12 | `maxsim` dimension check removed | Equivalent: `cosine` re-checks, so behaviour is unchanged |

Killed: min-for-max, mean-for-sum, max-for-sum over query rows, B2 ignoring `prefetch_k`, B2 prefetch
worst-first, Option A without the K bound, Option A taking the last K slots, one-row MaxSim summing doc
rows, B2 candidates chosen by MaxSim. The oracle in this PR received the same audit: the first pass
killed 20 of 27 (its own tests had the same blind spots — `0+1 == max(0,1)`, `k` equal to the number of relevant items);
five tests were added and three strengthened, and it now kills **27 of 27**.

### 4.5 Model-fidelity gaps (A) and what does hold

- **Option A silently truncates** (`dense_units[:k_slots]`, no signal). The owner direction forbids
  silent truncation; a fail-closed variant is needed to price the alternative (`d06_oracle.option_a_ranking`,
  `overflow="fail_closed"`).
- **Float64, on-the-fly cosine.** The server stores float32 and, per the vendor, pre-normalizes (F-09);
  the harness cannot show float32 or read-back effects.
- **Invented tie rule** (id order). The vendor specifies no server tie order (G-03); comparisons must be
  tolerance-aware (`topk_equivalent`).
- **B2's prefetch vector is an abstract input**, as its README says; the harness cannot show how
  sensitive B2 is to its definition (§6.6).
- **What holds:** an independently written oracle (different numerics: float32-stored normalized rows,
  exactly-rounded sums) agrees with the harness on the 14 analytic cases, on B1 scores to within 1e-6, on
  B2 candidate sets and scores at three depths, and on Option A truncation (test class `CrossCheckPR13Tests`,
  run with `D06_PR13_HARNESS_DIR` pointing at the `826c54a` worktree: pass on 3.12 and 3.13, X-11/X-12).

---

## 5. Qdrant API and client research

### 5.1 Sources and provenance (M)

`qdrant.tech` returned **HTTP 403** from this session's proxy and was not bypassed. As AMB-08 did
(`EVIDENCE_LOG.md` E2/E5), documentation was read from the vendor's published source repository at the
**same pinned commit** `a774bf5fe6ad1d16f618a1c90eaa8f51b3792427`; the OpenAPI schema from tag `v1.20.2`.
Files already recorded in the repo hash identically — evidence that this reads the same text:

| File | SHA-256 | vs repo record |
|---|---|---|
| `openapi.json` @ `qdrant/qdrant` tag `v1.20.2` | `86eea457b136f628b28fd431daab56bbe6913b4b73090c7d64d8bec1957fa1b1` | **identical** to EVIDENCE_LOG E2.1 |
| `manage-data/indexing.md` | `fd4673ab…c0627` | identical |
| `manage-data/collections.md` | `3c78cd82…49e0934a` | identical |
| `manage-data/points.md` | `0e2f7e5b…fb50cb50` | identical |
| `manage-data/vectors.md` | `8d300532a5…cbef31` | new (not previously recorded) |
| `search/search.md` | `a863687f29…5e9df1` | new |
| `search/hybrid-queries.md` | `0186a5b74e…276289` | new |
| REST snippets (`create-collection/with-multivector`, `insert-points/with-multivector`, `query-points/multivector`) | `e5b75eab97…146c26`, `0d551b332e…0ac715`, `05f1ac3735…cc6019` | new |

Other reads: PyPI JSON for `qdrant-client`; wheel `qdrant_client-1.20.0-py3-none-any.whl` (SHA-256
`0ab261197a497d16f3bf8a663c22e994f485c9fd7212d3c8b07c1a9de32fc152`, equal to the registry digest;
unzipped as data, **never imported or executed**); Docker Hub tag metadata for `qdrant/qdrant:v1.20.2`.
The pinned commit was the head of the vendor's `master` on 2026-11-23 (`EVIDENCE_LOG.md` E2), so it may lag the
live pages PR #11 cites (2026-11-24); differences were not assessed. Qdrant Cloud may also run behaviour newer than the OSS tag.

### 5.2 Documented facts (D unless noted)

| ID | Fact | Source |
|---|---|---|
| F-01 | Multivectors exist since **1.10.0**; a point stores a matrix of same-shaped dense vectors | `vectors.md` §Multivectors |
| F-02 | The number of rows may differ per point. (Wording: "The length of the matrix is fixed, but the number of vectors in the matrix can be different for each point" — ambiguous; test LC-02) | `vectors.md` |
| F-03 | Only comparator is `max_sim`: `score = Σ_i max_j Sim(A_i, B_j)` over the two matrices | `vectors.md`; OpenAPI `MultiVectorComparator = ["max_sim"]` |
| F-04 | "MaxSim returns a single combined score per point, not per subvector" | `vectors.md` |
| F-05 | Create: `"vectors": {"size":N,"distance":"Cosine","multivector_config":{"comparator":"max_sim"}}`; `multivector_config` is a `VectorParams` property in v1.20.x | snippet; OpenAPI |
| F-06 | Write: `"vector": [[…],[…],[…]]` (array of arrays); read-back type `VectorStructOutput` also allows array-of-arrays | snippet; OpenAPI |
| F-07 | Query: `POST /collections/{c}/points/query` with `"query": [[…],…]`; `VectorInput` accepts dense `[…]` **or** array-of-arrays (the example uses 3 rows; a one-row matrix is an application of the same shape, not shown) | snippet; OpenAPI |
| F-08 | Hard limit **`sub_vectors × vector_size < 1,048,576`**, not configurable; the vendor's example: 4096-d → 255. Derived for 384-d: **2,730** rows (A; unit-tested: 2730×384 = 1,048,320; 2731×384 = 1,048,704) | `vectors.md` |
| F-09 | Cosine is dot product over normalized vectors; "Vectors are automatically normalized during upload" | `collections.md` |
| F-10 | Dense dimensions 1…65,536 | `vectors.md`; OpenAPI |
| F-11 | Upsert of an existing id **overwrites**; API is idempotent. `PUT …/points/vectors` updates named vectors and "keep[s] unspecified vectors intact" | `points.md`; OpenAPI |
| F-12 | "Named vectors are optional. When uploading points, some vectors may be omitted." Named vectors can be added to an existing collection since 1.18.0 | `points.md`; `vectors.md` |
| F-13 | With `prefetch`: Qdrant runs the prefetch queries, then applies the main query to their results; dense-prefetch-then-multivector-rescore is a documented pattern. `QueryRequest.params` and `Prefetch.params` are "Search params for **when there is no prefetch**"; prefetch `limit` defaults to 10 | `hybrid-queries.md`; OpenAPI |
| F-14 | "Disable the HNSW index for vectors used only for rescoring by setting `m=0`… Rescoring does not use the HNSW index." OpenAPI: `m=0` "disable[s] the main HNSW graph… **This setting alone does not guarantee exact search.**" | `hybrid-queries.md`; OpenAPI `HnswConfigDiff` |
| F-15 | `params.exact=true`: "search without approximation… may run long"; exact search bypasses HNSW and gives "stable, deterministic order" | `search.md`; OpenAPI `SearchParams` |
| F-16 | HNSW is approximate; ranking "can shift slightly between requests" | `search.md` |
| F-17 | A new index segment is built only past `indexing_threshold` (default **20,000 kB**; "1 kB = 1 vector of size 256"; 0 disables); small collections may have no HNSW segment; `indexed_vectors_count` is approximate and "may be removed in a future version" | `collections.md`; OpenAPI `OptimizersConfigDiff` |
| F-18 | `GET /telemetry?details_level=…` returns, per segment, `VectorIndexSearchesTelemetry` counters `unfiltered_hnsw`, `unfiltered_plain`, `unfiltered_exact`, `filtered_*` (schema only; whether they populate for multivector fields, and on Cloud, is unverified) | OpenAPI v1.20.x |
| F-19 | `ScoredPoint.score` is a `float` (float32) | OpenAPI |
| F-20 | Per-vector `datatype`: `float32` (default), `float16`, `uint8`, `turbo4/8/16`; quantization is separate | `vectors.md`; OpenAPI |
| F-21 | Vendor guidance when the row limit is exceeded: pool, or "split the document into multiple points and aggregate scores at query time" (= Option C, blocked by D04-A) | `vectors.md` |

### 5.3 Client facts (K — `qdrant-client` 1.20.0 source; these describe the *client*, not the server)

| ID | Fact |
|---|---|
| K-01 | Registry: latest release **1.20.0**, uploaded 2026-10-22; `requires-python >=3.10`; preceding releases 1.19.1 (2026-09-16), 1.19.0 (2026-08-04), 1.18.0 (2026-05-11). **No 1.20.2 client exists.** |
| K-02 | `common/version_check.is_compatible`: compatible iff majors are equal and `abs(minor_server − minor_client) ≤ 1`. Client 1.20.0 vs server 1.20.2 passes. (This is the client's own rule, not a vendor compatibility matrix.) |
| K-03 | Local mode (`:memory:`/path) "performs exact (brute-force) search, so `search_params` has no effect" — it **can never exercise HNSW** |
| K-04 | Local MaxSim = `sum(max(sim_matrix, axis=-1))`; Cosine rows are normalized row-wise in float32 on write. A re-implementation, not server evidence |
| K-05 | Local `validate_multivector` rejects an empty matrix, an empty sub-vector and NaN "as the server does" — a client author's claim about the server; test LC-09 |

### 5.4 Proposed version pins — only what the evidence supports

| Component | Proposed pin | Evidence | What is *not* verified |
|---|---|---|---|
| Server (disposable container) | `qdrant/qdrant:v1.20.2`, pinned by **index digest** `sha256:d277592721d2e3b73f9b797b53cf05e6a5bb2134f6d13fdbda4ca51782afbcac` (amd64 `c5e32ee2…8b386`, arm64 `6903f528…b99`; tag last pushed 2026-11-16) | R: repo records "observed 1.20.2" on the owner's Cloud cluster (`CANONICAL_PAYLOAD_PROPOSAL.md` L19/L49, `EVIDENCE_LOG.md` L20/L154); OpenAPI at tag `v1.20.2` hash-matches; tag exists on Docker Hub (M) | Image never pulled or run. Tags are mutable: **re-read the digest at pull time**. "Observed 1.20.2" is owner-reported and due to be re-read at O-3. OSS image ≠ Cloud (e.g. Cloud Inference); multivector with raw vectors is core-server behaviour but must still be confirmed |
| Python client | `qdrant-client==1.20.0` | K-01, K-02; wheel hash verified | Not installed or imported. Transitive deps (httpx, numpy, pydantic, grpcio, protobuf, portalocker, urllib3) must be frozen at install time; gRPC vs REST parity untested (LC-13) |
| Python | 3.12 or 3.13 | `pyproject.toml` ≥3.12; client ≥3.10; this oracle passes on 3.12.3 and 3.13.18 | — |
| API surface | REST `POST /collections/{c}/points/query`, OpenAPI v1.20.x | F-05…F-07, F-13 | — |

### 5.5 Documentation gaps — what neither the pages nor the schema say

| ID | Gap | Consequence |
|---|---|---|
| G-01 | Whether a direct multivector query (B1) uses HNSW, over what graph metric, with what recall | B1's cost class is unknown (§6.4) |
| G-02 | Whether default creation builds an HNSW graph over multivector fields (only *inferred* from the `m=0` tip, I) | Same |
| G-03 | Tie order for equal scores | Compare tolerance-aware, never id-for-id |
| G-04 | Server behaviour for empty/NaN/zero rows, a dense `[q]` sent to a multivector field, row order on read-back | LC-05, LC-07, LC-09 |
| G-05 | Whether `indexed_vectors_count` counts rows or points for multivectors | Do not use it as proof of indexing; use telemetry/ef probes |
| G-06 | Final state when one upsert batch repeats an id | Client must de-duplicate; LC-10 records it |
| G-07 | Read-back values: normalized or original (I: normalized) | LC-07 |
| G-08 | Whether Qdrant Cloud exposes `/telemetry` and matches OSS 1.20.2 | Live work stays on a disposable local server |

---

## 6. B1, B2 and Option A — definitions, API shapes, consequences

Shapes below are assembled from F-05…F-07 and F-13. The **named-multivector + prefetch combination is not
shown verbatim in the pages read** (the vendor's rescoring snippet could not be retrieved); its validity is
test LC-14. Collection and field names are test-only (`d06_conf_*`); vectors are float32, no quantization.

### 6.1 B1 — direct one-row MaxSim (single stage)

```jsonc
// collection (one point per chunk; point_id = chunk_id UUID per D04-A)
PUT /collections/d06_conf_b1
{"vectors": {"units": {"size": 384, "distance": "Cosine",
                       "multivector_config": {"comparator": "max_sim"}}}}
// write: one matrix per point, rows in deterministic unit order
PUT /collections/d06_conf_b1/points?wait=true
{"points": [{"id": "<chunk_id>", "vector": {"units": [[…384…],[…384…]]},
             "payload": {"unit_count": 2, "unit_ids": ["<u0>","<u1>"]}}]}   // payload = test-only sidecar
// query: ONE-ROW MATRIX (note the double brackets)
POST /collections/d06_conf_b1/points/query
{"query": [[…384…]], "using": "units", "limit": 10, "params": {"exact": true}}
```
For a one-row query `q`, score = `max_j cos(q, d_j)` (F-03). Every point is a candidate; there is no
prefetch ceiling. Cost depends on how the field is searched (§6.4).

### 6.2 B2 — ordinary dense prefetch, then MaxSim re-rank (two stages)

```jsonc
PUT /collections/d06_conf_b2
{"vectors": {"dense": {"size": 384, "distance": "Cosine"},
             "units": {"size": 384, "distance": "Cosine",
                       "multivector_config": {"comparator": "max_sim"},
                       "hnsw_config": {"m": 0}}}}                 // F-14: rescoring-only field
POST /collections/d06_conf_b2/points/query
{"prefetch": {"query": […384…], "using": "dense", "limit": 100,   // depth; params go HERE (F-13)
              "params": {"exact": false}},
 "query": [[…384…]], "using": "units", "limit": 10}
```
B2 needs a **second vector per point** (`dense`) — which must be *defined* for multi-unit chunks (§6.6) —
and its final result can only contain points that survived the prefetch.

### 6.3 Option A — fixed named-vector slots (comparator)

```jsonc
PUT /collections/d06_conf_a
{"vectors": {"dense_00": {"size": 384, "distance": "Cosine"}, … "dense_<K-1>": {…}}}
// point carries only the slots it has (F-12); K queries, then client-side max-merge by point id:
POST …/points/query  {"query": […384…], "using": "dense_03", "limit": <slot_limit>}   // × K
```
Max (not sum) across slots. A chunk with more than K units must be handled explicitly: fail-closed
exclusion, or an owner-approved explicit partial rule (Q-04). Partial slot updates leave other slots
intact (F-11). Slots can be added later (≥1.18, F-12) but existing points need back-filling.

### 6.4 HNSW implications and the risk that B1 is brute force

| Statement | Class | Basis |
|---|---|---|
| Dense fields are ANN-searched only once a segment exceeds `indexing_threshold` (default 20,000 kB ≈ **13,300 rows of 384-d** by the vendor's "1 kB = 1 vector of size 256" accounting); below it search is a plain scan | D, A | F-17; 20,000 kB ÷ 1.5 kB per 384-d row; how multivector rows are counted against the threshold is unverified (G-05) |
| `params.exact=true` forces a full scan; `m=0` does **not** guarantee exactness | D | F-14, F-15 |
| Rescoring stages do not use HNSW, so B2's `units` field can be `m=0` | D | F-14 |
| Docs are **silent** on whether B1 is HNSW-served and on its recall | gap | G-01 |
| The `m=0` tip implies a graph *is* built over multivector fields by default | I | G-02 |
| B2's `units` field set to `m=0` cannot also serve as an ANN-searchable B1 field: testing both needs two fields or two collections (+storage) | A | F-14 |
| MaxSim is asymmetric and not a metric. If the graph is built from doc-vs-doc MaxSim while queries are one-row-vs-matrix, build-time and query-time geometry differ, so ANN recall for **later-unit** matches may be lower than for a plain dense field. **Hypothesis only.** | A | tested by LC-17 |
| A small test cannot exercise HNSW: <13,300 rows → no HNSW segment. Tests must lower `indexing_threshold` and **prove** HNSW ran (telemetry delta of `unfiltered_hnsw`, and recall that varies with `hnsw_ef`) | D, A | F-17, F-18 |
| Local mode (K-03) is brute force and says nothing about HNSW | K | K-03 |

**Cost regimes.** With N points, U rows, r̄ = U/N, D = 384, prefetch depth M (multiply-adds per query):

| | Exact / full scan | ANN available |
|---|---|---|
| B1 | U·D | unknown (G-01) |
| B2 | N·D (prefetch) + M·r̄·D (re-rank) | ≈ O(ef·log N)·D (prefetch, standard dense HNSW) + M·r̄·D |
| A | Σₖ Nₖ·D ≈ U′·D (U′ = rows kept in K slots) | K × O(ef·log N)·D |

Synthetic cost proxy (row-dot products per query; **full-scan proxy, not latency**): B1 = 597;
B2 = 412–997 for depth 10–400 (depth = N costs more than B1 because B2 scans N prefetch vectors *and*
re-scores everything); Option A fail-closed K=4 = 546. Two consequences: (i) in a pure full-scan regime B2
is not cheaper than B1 except at small depth and r̄ well above 1; B2 pays off only if its prefetch is
HNSW-served and B1 is not; (ii) **under minimum splitting r̄ may be close to 1**, in which case B1 costs
about as much as plain dense brute force over N vectors and the real question becomes whether a
~1-row-per-point multivector field is ANN-served as well as a plain dense field. N, r̄ and the latency
budget are all unknown (Q-08, §9).

### 6.5 B2 candidate-recall ceiling

For any query with relevant set Rel, `Recall_B2@k ≤ CandRecall(M) = |Rel ∩ C_M(q)| / |Rel|`, where
`C_M(q)` is the prefetch's top-M; re-ranking only permutes `C_M(q)`, and when stage 1 is ANN the ceiling
is also bounded by that stage's recall. If M < k the result has fewer than k points. The ceiling is a
property of *what the prefetch vector can see*, so it depends on §6.6 more than on M.

### 6.6 Prefetch-vector ambiguity

CII has no chunk-level dense vector. Spec v1.0.1 requires one named `dense` vector per point (R), built
from one dense input per chunk. Once silent truncation is forbidden, a chunk that does not fit the
accepted budget has **no** legitimate whole-chunk embedding. Candidates:

| Option | What it is | Problem |
|---|---|---|
| P1 first-unit vector | Row 0; what a head-truncated whole-chunk embedding approximates | Blind to later-unit evidence (§8.4: tail ceiling ≈ chance) |
| P2 centroid of unit vectors | Normalized mean of rows | App-side aggregate, not a model output; its behaviour on anisotropic BGE vectors is unknown (P) |
| P3 provider embedding of the whole chunk | Natural for chunks that fit | For R=1 it **duplicates** the unit (2× vectors); for over-budget chunks it needs truncation, which is prohibited |
| P4 other pooling (max-pool etc.) | — | Unspecified, unvalidated |
| P5 non-dense candidate stage (BM25 on `lexical_text`, then MaxSim re-rank; the docs show BM25-prefetch rescoring) | Avoids needing a chunk vector | Outside "ordinary dense prefetch"; ceiling = lexical recall at depth; noted, not pursued |

Which (if any) is acceptable is an owner/technical decision after evidence (Q-03).

---

## 7. Minimal disposable/local conformance test design (**NOT RUN**)

### 7.1 Preconditions (all must hold before anything is started)

1. Written authorization naming: the pinned image digest, the pinned client, the host (loopback only),
   and that **no CII data, credential, embedding call or corpus artifact is involved** (G-2).
2. Owner answer to Q-01: D05-A states there are "no separate `dev`, `ci`, `local`, `test` or `staging`
   Qdrant environments"; this plan treats a disposable loopback container used only for this experiment as
   *outside* CII's environment model. That reading needs confirmation.
3. The runner (not written here) must hard-refuse any non-loopback URL, any collection not prefixed
   `d06_conf_`, any deletion of a collection it did not create, and any input not produced by
   `d06_fixture`. Evidence capture: server `GET /` version, image digest, client version, `pip freeze`,
   collection read-backs, telemetry deltas.

### 7.2 Test matrix

Oracle = `d06_oracle`; analytic = `d06_fixture.analytic_cases()` (14 hand-derived cases A01–A14, 384-d).
"Tol" is §7.3. All rows: **Status NOT RUN**.

| ID | Checks | Oracle expectation | Pass criterion |
|---|---|---|---|
| LC-01 | Create multivector collection (384, Cosine, `max_sim`, float32, no quantization) | request == read-back | `multivector_config.comparator`, size, distance, datatype equal |
| LC-02 | Variable row counts (1, 2, 3, 9 rows); read back with vectors | row count and **order** preserved; values == `store_rows` | ≤ Tol_vec; resolves F-02 wording |
| LC-03 | One-row query `[[q]]` on analytic A01–A05, A09–A12 and fixture points | `maxsim` exact | ≤ Tol_score |
| LC-04 | Multi-row query on A06–A08, A13, A14 | sum of per-row maxima; order-invariant; score ≤ n_query_rows | ≤ n × Tol_score |
| LC-05 | Dense `[q]` (single brackets) sent to a multivector field | *record* (error vs coerced) | outcome documented; app wrapper must reject shape confusion |
| LC-06 | Non-unit norms (fixture rows 0.5–3.0, A05) | cosine invariance | ≤ Tol_score |
| LC-07 | Read-back normalization | record normalized vs original | outcome documented; compared to `normalize_f32` ≤ Tol_vec |
| LC-08 | Row limit at 384-d: 2,730 accepted, 2,731 rejected; (optional 4096-d 255/256) | `matrix_defects` | server accepts/rejects exactly as the oracle flags; error text recorded |
| LC-09 | Invalid input: empty matrix, empty row, NaN, Inf, zero row, ragged dims, wrong dim | `matrix_defects` codes | each outcome recorded and compared to the oracle code; zero row checked for NaN/garbage scores |
| LC-10 | Point identity: canonical-UUID round-trip; upsert same id (3 rows → 1 row) replaces the whole matrix; `update_vectors` replaces the matrix; same id twice in one batch | overwrite (F-11) | final state recorded; "twice in one batch" marked *do-not-rely* (G-06) |
| LC-11 | Missing / duplicate rows: drop a row, duplicate a row, reorder rows, against payload `unit_ids` | `unit_mapping_defects` | server stores all silently (expected); the client validator flags each defect (the detection is client-side by construction) |
| LC-12 | Engineered ties; repeat each exact query 20× | `topk_equivalent` | every result valid within Tol; tie order recorded, never asserted |
| LC-13 | REST JSON vs gRPC parity | identical oracle scores | ≤ Tol_score (fixture is float32-exact, so JSON adds no error) |
| LC-14 | B2 shape: named `dense` + `units`; prefetch + `[[q]]` re-rank | results ⊆ candidates; scores == MaxSim; ≤ depth results; main-query `params` ignored | validates §6.2 and F-13 |
| LC-15 | B2 ceiling: a planted point with poor `dense` | `b2_ranking` with the same prefetch vector | absent at small depth, present at depth = N, equal to oracle |
| LC-16 | B1 `exact:true` over the 400-point fixture | `topk_equivalent(k=10)` for all 120 queries | 100 % valid |
| LC-17 | B1 default vs exact with HNSW *proven to run* (low `indexing_threshold`; telemetry `unfiltered_hnsw` delta > 0); `hnsw_ef` ∈ {default, 1, 16, 64, 256} | recall@10 vs LC-16 | **measured, not pass/fail**; if recall is independent of `ef` and telemetry shows plain/exact, B1 is a scan |
| LC-18 | Same with `m=0` | as LC-17 | records whether `m=0` alone changes the plan (F-14) |
| LC-19 | Option A: `dense_00…dense_(K-1)`; 1…K slots, omitted slots; per-slot query + client max-merge; K+1 units fails closed in the client; partial `update_vectors` leaves other slots intact; add a slot (≥1.18) | `option_a_ranking(overflow="fail_closed")` | ≤ Tol_score; defects flagged |

PR #11 §12.4's Option B list maps to: matrix shape/variable rows → LC-02; one/multi-row MaxSim → LC-03/04;
row ordering and missing/duplicate rows → LC-02/LC-11; subvector×dim limit → LC-08.

### 7.3 Tolerance policy (proposed; pre-register before running)

| Quantity | Starting tolerance | Basis |
|---|---|---|
| Score, per query row | `1e-5` absolute (so `n × 1e-5` for an n-row query) | Observed worst naive float32-sequential error vs exact: **1.5e-7** over 450 row-dots (SE-06) — ~65× margin. If a server exceeds it, investigate (datatype, quantization, accumulation) before widening |
| Read-back vector element | `1e-6` | float32 ulp ≈ 6e-8 at magnitude ≤ 1 |
| Ranking | `topk_equivalent(oracle, ids, k, tol)`: no omitted point beats an included one by more than tol; order non-increasing within tol | Float32 near-ties may legitimately swap (G-03); id equality is never asserted |
| Exact-mode baseline | must be 100 % `topk_equivalent` | LC-16 |
| ANN mode | **reported as recall vs exact**, not pass/fail | LC-17 |

---

## 8. Experiments

### 8.1 Fixture (`d06_fixture.py`, synthetic)

Planted-needle design: 400 points, 384-d, row-count distribution (1: 70 %, 2: 18 %, 3: 7 %, 4: 3 %,
6: 1.5 %, 9: 0.5 % — **placeholders, not a prediction of M3**), rows = 0.6·(one of 12 shared cluster
directions) + 0.8·(row-specific facet), random positive scale 0.5–3.0 (exercises normalization), float32-exact.
Each query is built from one row of one point (unit target row + 1.0 × random unit noise, cosine ≈ 0.7 to the target): 60 *head* queries (row 0) and 60 *tail* queries (a row ≥ 1,
i.e. evidence only in a later unit). The tail share is a design parameter chosen to stress later-unit
evidence; the "all" figures in the runner's JSON/markdown output therefore overstate B2's/Option A's average loss — read the strata.
Determinism: only `random.random()` (stable per seed), an Irwin–Hall normal (explicit float additions),
`math.fsum`; UUIDs use a **test-only** namespace (not a proposed CII identity formula). Fixture digest
(400×120) `33e4ae42…f99c1`; (60×20 test fixture) `79a0e4fd…58543`; identical on Python 3.12 and 3.13.

### 8.2 Independent oracle (`d06_oracle.py`)

Rows normalized once and stored as float32 (F-09); dot products via `math.fsum`; B1 = max over row dots;
B2 = top-M by prefetch vector then re-score; Option A with `fail_closed` or `truncate`, optional per-slot
candidate limit; Recall@k, reciprocal rank, nDCG@k, candidate recall; `matrix_defects`,
`unit_mapping_defects`, `max_rows_for_dim`; tolerance-aware `topk_equivalent` / `max_abs_score_diff`.
Validated by 14 hand-derived analytic cases (which discriminate sum/mean/max/clamp/no-normalization
alternatives, tested), by the cross-check against PR #13, and by the 27/27 mutation audit.

### 8.3 Experiment matrix

| ID | Question | Factors | Metrics | Status |
|---|---|---|---|---|
| SE-01 | Does the oracle match hand-derived scores and the PR #13 harness? | 14 analytic cases; B1/B2/A cross-check | abs diff ≤ 1e-6 | **EXECUTED — pass** |
| SE-02 | B2 candidate ceiling vs depth and prefetch hypothesis | prefetch ∈ {first, mean}; depth ∈ {10,25,50,100,200,400} | ceiling and R@10 per stratum; top-10 overlap with B1 | **EXECUTED** |
| SE-03 | Option A: fail-closed vs silent truncation | K ∈ {1,2,3,4,8} | R@10 per stratum; excluded-point fraction | **EXECUTED** |
| SE-04 | Per-slot candidate limit | K=4, limit 20 | same | **EXECUTED** (no effect at this scale) |
| SE-05 | Unit-count bias probe | rows per point | mean / p95 of B1 score of *non-target* points | **EXECUTED** |
| SE-06 | Numeric noise floor | float32-sequential vs exact dots | max / mean abs diff | **EXECUTED** |
| LE-01 | B1 exact baseline vs oracle | = LC-16 | validity | NOT RUN (G-2) |
| LE-02 | B1 ANN vs exact, **scale**: rows ∈ {5k, 20k, 50k, 100k} (synthetic; 5k is below the ≈13.3k default-HNSW threshold, i.e. the plain-scan baseline) | `hnsw_ef`, `m` ∈ {16, 0} | recall@10 vs exact, p50/p95 latency, telemetry plan counters | NOT RUN (G-2; real geometry G-4) |
| LE-03 | B2: depth ∈ {10,25,50,100,200,500,1000} × prefetch ∈ {first, centroid, lexical (P5)} × stage-1 ∈ {ANN, exact} | | candidate ceiling, recall vs B1-exact, latency | NOT RUN |
| LE-04 | Option A: K ∈ {2,4,8,16}: latency (K requests), storage, update behaviour, recall at equal storage | | | NOT RUN |
| LE-05 | Storage / RAM / disk per row for B (units), B2 (dense+units), A (K fields) | N tiers | bytes/row, build time | NOT RUN (capacity: G-5) |
| LE-06 | Write path: matrix-replace cost on chunk change; failure injection for readiness | | throughput, defects detected | NOT RUN |

The generator is pure Python (O(N·D)); runs beyond ~20k points need a faster generator (not included;
its digest would differ).

### 8.4 Executed synthetic results (seed 20261124; 400 points / 597 rows / 112 multi-unit points; 120 queries)

Strata sizes: head-single-unit 45, head-multi-unit 15, tail 60. Metric: Recall@10 (one relevant point per
query). *Ceiling* = fraction of tail queries whose target survived the prefetch. *Overlap* = mean top-10
overlap with B1. *Cost* = row-dot products per query, full-scan proxy.

| Config | head 1-unit | head multi | **tail** | tail ceiling | overlap with B1 | cost |
|---|---|---|---|---|---|---|
| **B1** | 1.00 | 1.00 | 1.00 | — | 1.000 | 597 |
| B2 / first-unit / depth 10 | 1.00 | 1.00 | **0.000** | 0.000 | 0.661 | 415 |
| B2 / first-unit / depth 25 | 1.00 | 1.00 | 0.033 | 0.033 | 0.672 | 438 |
| B2 / first-unit / depth 50 | 1.00 | 1.00 | 0.100 | 0.100 | 0.695 | 474 |
| B2 / first-unit / depth 100 | 1.00 | 1.00 | 0.233 | 0.233 | 0.743 | 549 |
| B2 / first-unit / depth 200 | 1.00 | 1.00 | 0.567 | 0.567 | 0.832 | 698 |
| B2 / first-unit / depth 400 (=N) | 1.00 | 1.00 | 1.000 | 1.000 | 1.000 | 997 |
| B2 / centroid / depth 10 | 1.00 | 1.00 | 0.950 | 0.950 | **0.575** | 412 |
| B2 / centroid / depth 25 | 1.00 | 1.00 | 0.967 | 0.967 | 0.699 | 433 |
| B2 / centroid / depth 50 | 1.00 | 1.00 | 1.000 | 1.000 | 0.954 | 489 |
| B2 / centroid / depth 100 | 1.00 | 1.00 | 1.000 | 1.000 | 0.993 | 567 |
| B2 / centroid / depth 200 | 1.00 | 1.00 | 1.000 | 1.000 | 0.999 | 709 |
| A fail-closed K=1 | 1.00 | 0.000 | 0.000 | — | 0.464 | 288 |
| A fail-closed K=2 | 1.00 | 0.533 | 0.667 | — | 0.693 | 416 |
| A fail-closed K=3 | 1.00 | 0.933 | 0.883 | — | 0.848 | 506 |
| A fail-closed K=4 | 1.00 | 1.000 | 0.917 | — | 0.903 | 546 |
| A fail-closed K=8 | 1.00 | 1.000 | 1.000 | — | 0.985 | 588 |
| A truncate K=1 (silent) | 1.00 | 1.000 | 0.000 | — | 0.661 | 400 |
| A truncate K=2 | 1.00 | 1.000 | 0.800 | — | 0.858 | 512 |
| A truncate K=3 | 1.00 | 1.000 | 0.950 | — | 0.932 | 560 |
| A truncate K=4 | 1.00 | 1.000 | 0.967 | — | 0.967 | 578 |
| A truncate K=8 | 1.00 | 1.000 | 1.000 | — | 0.998 | 596 |

Points excluded by fail-closed overflow: 28.0 % (K=1), 12.0 % (K=2), 4.5 % (K=3), 2.0 % (K=4), 0.25 % (K=8).
Per-slot limit 20 at K=4 changed nothing. Unit-count bias probe (mean B1 score of non-target points):
rows=1 → 0.018 · 2 → 0.059 · 3 → 0.090 · 4 → 0.107 · 6 → 0.142 · 9 → 0.157 (p95 0.243 → 0.322).
Numeric noise floor: max 1.5e-7, mean 1.5e-8 (450 row-dots).

**Reading the table (what it does and does not mean):**

- **B1 = 1.00 everywhere is a property of the easy planted-needle fixture** (isotropic 384-d noise),
  not evidence that B1 retrieves well. The experiment shows mechanics, not quality.
- With a first-unit prefetch the tail ceiling tracks depth/N (0.025, 0.063, 0.125, 0.25, 0.5 expected by
  chance; observed 0.00, 0.03, 0.10, 0.23, 0.57 — within sampling error of 60 queries): the prefetch
  vector carries no information about later rows, so later-unit evidence is found *by luck*. Head queries
  are unaffected because the prefetch equals the head row. This is the mechanism §6.6 warns about; its
  weight in CII depends on how many chunks are multi-unit and on the prefetch definition.
- The centroid prefetch looks strong only because synthetic rows are nearly orthogonal (a centroid keeps
  ~1/√R of each row). Its top-10 overlap with B1 is only 0.575 at depth 10: the *needle* survives but the
  rest of the ranking differs, which single-needle recall hides. Real BGE vectors are anisotropic; this
  is **P**-gated.
- Fail-closed exclusion gives lower overall Recall@10 than silent truncation at every K ≤ 4 (e.g. tail 0.917 vs
  0.967 at K=4; at K=1 the tail is equal but head-multi-unit targets are lost, 0.00 vs 1.00) — the price of the owner's "explicit" direction under a fixed-K layout, and the reason Q-04 matters.
- Non-target points with more rows score higher under max-aggregation (0.018 → 0.157), a bias that exists
  qualitatively for any max over rows; the size here reflects the fixture's cluster structure and is not a
  prediction.
- Cost: see §6.4 — B2 beats B1 in the full-scan proxy only at small depth; B2 at depth N is the most expensive.

### 8.5 What synthetic evidence proves, and what it cannot

| Statement | Offline synthetic | Needs |
|---|---|---|
| One-row MaxSim = best row cosine; multi-row = sum of per-row maxima; scores are not clamped; query-row order irrelevant | Proven for the **documented formula** (analytic cases, oracle, PR #13 cross-check) | **L** (LC-03/04) to show the *server* does it |
| B2 cannot return a point its prefetch missed; ceiling = prefetch candidate recall | Proven by definition and illustrated | **L** (LC-14/15) for API semantics |
| Magnitude of B2's ceiling, of unit-count bias, of centroid behaviour in CII | **No** | **C3 + P** |
| Option A's overflow consequences | Mechanism only | **C3** for the units-per-chunk distribution and K |
| Server accepts the shapes, the 2,730-row limit, invalid-input behaviour, row order, read-back, overwrite/update semantics | **No** | **L** (LC-01…13) |
| HNSW is/isn't used by B1; B1 ANN recall; latency; storage | **No** | **L** (LC-17/18, LE-02/05) |
| Score tolerance | Floor only (1.5e-7, naive float32) | **L** |
| Retrieval quality, citation coverage, tables, numeric queries | **No** | **C3 + P + labelled queries** |

---

## 9. Corpus measurements and retrieval metrics required before a D06 decision

### 9.1 Measurements from the M3 canonical chunk export (**C3**; read-only; record source revision/hash, chunk count, strata, exclusions)

| ID | Measurement |
|---|---|
| M3-01 | N canonical chunks; counts by content type (prose / MD&A / table / other), form, section |
| M3-02 | Tokens of the **complete final serialized input** (context header + repeated table header + text) with the pinned **BGE** tokenizer revision/hash — p50/p90/p95/p99/max by stratum. E5/XLM-R figures are not substitutes |
| M3-03 | Fraction of chunks fitting each candidate budget, as a curve (the budget itself is an open owner item) |
| M3-04 | Units per chunk under minimum splitting: U, r̄ = U/N, p50/p90/p95/p99/max; share needing > K for candidate K; maximum rows vs the 2,730 limit |
| M3-05 | Tables: rows per table chunk, header tokens, largest single row, oversized-row frequency, repeated-header overhead |
| M3-06 | Over-limit counts by reason code (explicit-exclusion direction) |
| M3-07 | Exact-duplicate units within and across chunks (boilerplate) — affects duplicate-row handling and bias |
| M3-08 | Deterministic row-order inputs per chunk (stability under rebuild) |
| M3-09 | Raw capacity projections: U·384·4 B (B1), + N·384·4 B (B2 `dense`), Σ min(R,K)·384·4 B (A) — arithmetic only; measured storage needs LE-05. (Illustrative arithmetic: 100,000 rows × 1,536 B = 153.6 MB, as in PR #11 §11.) |
| M3-10 | **P-gated:** embedding geometry (within-chunk and cross-chunk cosine distribution, anisotropy) on a small authorized BGE sample — sets realistic bias and centroid behaviour; needs separate provider authorization |

### 9.2 Retrieval evaluation (**C3 + P + labelled queries**; baseline = today's one vector per canonical chunk)

- **Labels** at canonical-chunk level (the citation unit), mapped from existing evaluation datasets *to*
  the real chunk ids once the export exists; a held-out split; stratified by content type and by
  **evidence position** (first unit / later unit); numeric/table queries included.
- **Metrics:** Recall@{1,5,10,20}, MRR@10, nDCG@10, citation coverage (gold evidence chunk in top-k);
  each stratified by units-per-chunk (1, 2, 3–4, ≥5), by head/tail evidence, by content type; B2 candidate
  ceiling at each depth; top-k overlap with exact B1; **after hybrid fusion** with BM25 at canonical-chunk
  granularity (the unit that matters); paired bootstrap confidence intervals for layout deltas.
- **Operational:** p50/p95/p99 latency and throughput at measured N, build and re-upsert time, bytes/row,
  RAM/disk, behaviour under failure injection (missing/duplicate/stale rows → fail closed).
- **Pre-registration:** the pass/fail thresholds (score tolerance, ANN recall floor, B2 ceiling floor,
  maximum dense-excluded share, latency/capacity budget) must be fixed *before* measuring, by the owner.
  This plan supplies the tolerance starting values (§7.3) and leaves the rest **TBD** — none is derived here.

---

## 10. Decision table — no layout is selected

| Question | B1 direct | B2 prefetch + re-rank | A fixed slots | Evidence now | Resolves via |
|---|---|---|---|---|---|
| Keeps `point_id = chunk_id` (D04-A) | Yes | Yes | Yes | R, D | — |
| Fits spec v1.0.1 (`dense`, 384, Cosine) | No: multivector field; amendment | Closest: keeps `dense`, adds `units` | Can keep `dense` as a slot; adds fields | R | v2.0.0 draft (D08-A), later approval |
| Variable units per chunk | Yes, ≤ 2,730 rows @ 384 (A) | Same, plus `dense` | Bounded by K; slots addable ≥ 1.18 | D | LC-02/08; M3-04 |
| One-row score semantics | max cosine (D) | re-rank scores = MaxSim (D) | client max over slots | D; oracle | LC-03/04 |
| Candidate ceiling | none by design; ANN loss unknown | **yes** (depth × prefetch definition) | per-slot limit, K | M (synthetic) | LC-15/17; M3 + P |
| HNSW-served | **undocumented** | stage 1 standard dense HNSW; stage 2 rescoring | K standard dense fields | D, gap G-01 | LC-17/18 |
| Brute-force risk | **uncertain** | low (stage 1) | low | gap | LC-17/18; LE-02 |
| Extra vectors | rows only | rows **+ N** | Σ min(R,K) | A | LE-05 |
| Winning-unit identity | none (D) | none | slot known if queried per slot | D | diagnostic path if needed |
| Over-limit | > 2,730 rows (rare, A) | same + prefetch vector undefined | K overflow (common, §8.4) | M, A | Q-03, Q-04; M3-04 |
| Missing/duplicate rows | client-side only | client-side only | named-vector presence checkable | oracle | LC-11 |
| Update | replace whole matrix (D) | same | per-slot update (D) | D | LC-10/19 |
| Requests per query | 1 | 1 (2 internal stages) | K (or batch) | D | LE-04 |
| Unit-count bias | max over more rows (M, mechanism) | same | same | M | M3-10; retrieval eval |
| **Disposition** | **Not decided — first investigation (owner direction)** | **Not decided** | **Not decided — comparator/fallback** | | G-6 |

Option C: blocked by D04-A (F-21 shows the vendor's own suggestion for the limit); not pursued.

---

## 11. Risks

| ID | Risk | Mitigation / test |
|---|---|---|
| R-01 | B1 is a brute-force scan (docs silent, G-01/G-02), so latency scales with U·D | LC-17/18, LE-02 with proof-of-plan via telemetry/`ef` probes; latency budget Q-08 |
| R-02 | B1 ANN recall is poor for later-unit matches (non-metric MaxSim graph; hypothesis) | Recall vs exact by stratum |
| R-03 | B2 prefetch vector undefined / blind to later units; chunk-level vector impossible without truncation | §6.6; Q-03; M3 + P |
| R-04 | B2 doubles vectors and duplicates the unit when R=1 | LE-05; M3-04 (r̄) |
| R-05 | Unit-count bias in max aggregation | M3-10; stratified evaluation |
| R-06 | No winning-row identity; explainability needs a separate path | Decide if required (PR #11 §4.2) |
| R-07 | Missing/duplicate/reordered rows are invisible to the server | Sidecar `unit_ids` + read-back validation; LC-11; whole-matrix replace on change |
| R-08 | Dense `[q]` vs matrix `[[q]]` shape confusion | LC-05; application wrapper must enforce nesting |
| R-09 | Float32 and unspecified tie order make equality tests flaky | Tolerance policy §7.3 |
| R-10 | Version drift: Cloud vs OSS vs client | Pins §5.4; capture versions in every run; re-read O-3 |
| R-11 | Local mode mistaken for server evidence | K-03/K-04: never accept local mode for HNSW or parity claims |
| R-12 | Governance: validators enforce v1.0.1; D05-A wording on local environments | Q-01; v2.0.0 amendment |
| R-13 | PR #13 README misleads (M-1/M-2) | Recommend a correction on that branch (Q-09); not made here |
| R-14 | Synthetic optimism read as evidence | §8.4 caveats; §8.5 table |
| R-15 | Docs read from a pinned source repository, not the live site (403) | Hash-matched files; re-check live pages at G-2 |
| R-16 | Provider truncation/behaviour for BGE service unverified | PR #11 tokenizer gate; local-tokenizer budget check |

---

## 12. Evidence matrix

| Claim | Source | Class | Status |
|---|---|---|---|
| MaxSim = Σ max similarity; point-level score | `vectors.md` | D | Supported (formula); server behaviour **L** |
| One query row ⇒ best-row score | formula; analytic cases A01–A14; oracle | D, A, M | Supported (math); **L** |
| Limit `rows × dim < 1,048,576` ⇒ 2,730 rows @ 384 | `vectors.md`; unit test | D, A | Supported; **L** boundary |
| Cosine pre-normalized at upload | `collections.md` | D | Supported; read-back **L** (G-07) |
| B1 is HNSW-accelerated | — | — | **Unsupported; not assumed** (G-01) |
| Assumption: `m=0` yields exact search | OpenAPI `HnswConfigDiff.m` says it does not guarantee it | D | **Contradicted by the vendor schema** (use `params.exact`) |
| B2 prefetch+rescore is a documented pattern | `hybrid-queries.md` | D | Supported; combination shape **L** (LC-14) |
| Server 1.20.2 | EVIDENCE_LOG; OpenAPI hash; Docker Hub tag | R, M | Supported; image never run |
| Client 1.20.0 compatible with 1.20.2 | wheel `version_check.py` | K | Supported (client rule) |
| PR #13 "9 passed" | X-01, X-02, X-05, X-06 | M | **Reproduced** from the harness dir; **mismatch** at repo root (M-1/M-2) |
| PR #13 harness has no network code | grep of imports | M | Confirmed |
| PR #13 tests catch normalization/ties/recall-denominator/zero-vector | mutation audit | M | **Not supported** (M8, M9, M10, M13) |
| PR #13 and the independent oracle agree on the math | `CrossCheckPR13Tests` | M | Confirmed (3.12, 3.13) |
| No M3 chunk export in the Git snapshot | `git ls-tree` (247 blobs) | R, M | Confirmed; external artifacts unknown |
| BGE direction is recorded on the base branch | grep of every text file in the base tree | R, M | **Absent** (0 mentions); only PR #11 |
| Fixture/results reproducible | digest + JSON hash identical on 3.12/3.13, 2 runs | M | Confirmed |
| Real corpus B2 ceiling / bias / recall | — | C3 + P | **Unknown** |

---

## 13. Exact commands and results (all executed in this session)

Environment: §4.1. Working directory is stated per line; `-B` suppresses bytecode.

**PR #13 audit (detached worktree at `826c54a`, outside the checkout):** X-01…X-06 in §4.2.

```text
$ python -B experiments/d06-qdrant-conformance/mutation_audit.py pr13 <worktree>/experiments/d06-option-b-offline
SURVIVED  M8, M9, M10, M12, M13        →  9/14 mutants killed
$ python -B experiments/d06-qdrant-conformance/mutation_audit.py self
27/27 mutants killed
```

**This PR's tests** (45 tests: 43 run + 2 skipped without the cross-check variable):

| ID | Directory | Command | Result |
|---|---|---|---|
| X-07 | `experiments/d06-qdrant-conformance` | `python -B -m unittest discover` (3.13.18) | `Ran 45 tests` · `OK (skipped=2)` |
| X-08 | same | same with `/usr/bin/python3.12` (3.12.3) | `Ran 45 tests` · `OK (skipped=2)` |
| X-09 | same | `python -B -m pytest -q -p no:cacheprovider` | `43 passed, 2 skipped, 24 subtests passed` |
| X-10 | repo root | `python -B -m pytest -q -p no:cacheprovider experiments/d06-qdrant-conformance` | `43 passed, 2 skipped, 24 subtests passed` |
| X-10b | repo root | `python -B -m unittest discover -s experiments/d06-qdrant-conformance -t experiments/d06-qdrant-conformance` | `Ran 45 tests` · `OK (skipped=2)` |
| X-11 | `experiments/d06-qdrant-conformance` | `D06_PR13_HARNESS_DIR=<worktree>/experiments/d06-option-b-offline python -B -m unittest discover` (3.13) | `Ran 45 tests` · `OK` |
| X-12 | same | same with 3.12 | `Ran 45 tests` · `OK` |
| X-13 | same | same via `pytest` | `45 passed, 38 subtests passed` |

One failure occurred during development and was fixed, not hidden: the first cross-check run errored
(`AttributeError: 'NoneType' object has no attribute '__dict__'`) because a module loaded with
`importlib` must be registered in `sys.modules` before `@dataclass` + `from __future__ import annotations`
executes; the loader was corrected. The first mutation pass on the oracle killed 20/27 (§4.4).

**Synthetic experiments:**

```text
$ python -B experiments/d06-qdrant-conformance/run_synthetic_experiments.py \
      --json experiments/d06-qdrant-conformance/results/synthetic_results_seed20261124.json
python 3.13.18 | fixture sha256 33e4ae4236b07cab7f039f56f6a1e45365572226620dc910163e0ac14c8f99c1   (3.1 s)
sha256(results JSON, 3.13 first run) = 2111c4362ebe7fe1a5aa3c2fa3a4b94e5945e04697d8c6063ac52ae34f82cc0e
sha256(results JSON, 3.13 second run) = 2111c436…cc0e      sha256(3.12.3 run) = 2111c436…cc0e   (identical)
```

**Reproduce** (repository root, this branch):

```bash
python -B -m unittest discover -s experiments/d06-qdrant-conformance -t experiments/d06-qdrant-conformance -v
python -B experiments/d06-qdrant-conformance/run_synthetic_experiments.py --markdown
python -B experiments/d06-qdrant-conformance/mutation_audit.py self
```

```bash
# optional: cross-check and PR #13 audit need a read-only checkout of PR #13's head (826c54a), e.g.
git worktree add --detach ../pr13-ro origin/experiment/d06-option-b-offline-harness-20261124
D06_PR13_HARNESS_DIR=../pr13-ro/experiments/d06-option-b-offline \
  python -B -m unittest discover -s experiments/d06-qdrant-conformance -t experiments/d06-qdrant-conformance
python -B experiments/d06-qdrant-conformance/mutation_audit.py pr13 ../pr13-ro/experiments/d06-option-b-offline
```

**Network, for the record:** reads only — `raw.githubusercontent.com` (vendor docs at the pinned commit,
three REST snippets, OpenAPI at `v1.20.2`), `pypi.org` JSON, `files.pythonhosted.org` (one wheel),
`hub.docker.com` tag metadata. `qdrant.tech`: HTTP 403, not bypassed. No Qdrant/IIT/SEC/Supabase endpoint.

---

## 14. Open questions

| ID | Question | Who |
|---|---|---|
| Q-01 | Does D05-A ("no separate `local`/`test` Qdrant environments") allow a **disposable loopback container** used only for this experiment, and who authorizes the image pull and client install? | Owner |
| Q-02 | Accept `qdrant/qdrant:v1.20.2@sha256:d2775927…` + `qdrant-client==1.20.0` as the test pair? Re-read the Cloud server version (O-3). | Owner |
| Q-03 | What is the B2 prefetch vector for a multi-unit chunk (P1–P5), and must spec v1.0.1's `dense` be retained? | Owner + technical |
| Q-04 | Does "explicit over-limit handling" permit **indexing the first K units with an explicit overflow flag** (Option A), or require whole-chunk dense exclusion? SE-03 prices the difference. | Owner |
| Q-05 | Accepted input budget, tokenizer revision and unit size (still open in PR #11). | Owner |
| Q-06 | Does an M3 chunk export exist outside the Git snapshot, where, and may it be measured read-only? | Owner |
| Q-07 | May a small BGE geometry sample (M3-10) be generated, under which authorization and cost control? | Owner |
| Q-08 | Expected N and units per chunk, and the latency/concurrency budget — needed to judge whether a B1 scan is acceptable. | Owner |
| Q-09 | Should PR #13's README be corrected (run directory, runner, claims in M-4…M-6)? Not done here. | Owner / PR author |
| Q-10 | Should the base-branch D06 register and brief be updated for the BGE provider and Option-B-first directions? (Separate PR; not done here.) | Owner |
| Q-11 | Pre-registered thresholds (§9.2). | Owner |
| Q-12 | Is unit-level explainability (winning row) required? | Owner |

---

## 15. Next gates (nothing below is authorized by this document)

| Gate | Entry | Exit |
|---|---|---|
| **G-0 (this PR)** | Offline oracle, fixture, 45 tests, mutation audit, plan | Owner review of the plan |
| **G-1** | Answers to Q-01…Q-04, Q-09, Q-11; decision whether to correct PR #13's README | Pre-registered thresholds; authorization scope written down |
| **G-2** | Written authorization (§7.1); pinned digest + client; runner written with the §7.1 guards | LC-01…LC-19 evidence report with captured versions; **no CII data**; collections destroyed; results reviewed |
| **G-3** | M3 export available and authorized read-only (Q-06) | M3-01…M3-09 report with source hash and strata |
| **G-4** | Provider authorization for a BGE sample and an isolated environment per D05-A/L-09 (cost and cleanup controls) | M3-10; retrieval evaluation §9.2; LE-02/03 with real geometry |
| **G-5** | G-2…G-4 complete | Capacity/latency at scale (LE-04…06) |
| **G-6** | All evidence | Owner takes the coherent D06 decision (layout, serialization, planner, budget, overflow, tables, aggregation, readiness); then v2.0.0 drafting |

---

## Appendix A — Files in this PR

| File | Purpose |
|---|---|
| `CONFORMANCE_AND_EXPERIMENT_PLAN.md` | This document |
| `d06_oracle.py` | Independent oracle: MaxSim/B1/B2/Option A, metrics, validators, tolerance-aware comparators |
| `d06_fixture.py` | Deterministic synthetic fixture, digest, 14 analytic cases |
| `run_synthetic_experiments.py` | SE-02…SE-06 runner (deterministic JSON/markdown) |
| `test_d06_oracle.py` | 45 tests, including the optional PR #13 cross-check |
| `mutation_audit.py` | Reproduces the 9/14 (PR #13) and 27/27 (this oracle) audits |
| `results/synthetic_results_seed20261124.json` | Executed SE results (SHA-256 `2111c436…cc0e`) |
