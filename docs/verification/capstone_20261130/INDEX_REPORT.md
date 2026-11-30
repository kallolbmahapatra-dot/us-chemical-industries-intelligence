# Index report: `c2_v1_e2` (production, 2026-11-30)

Evidence: `bootstrap/stage3_index_status.json` (build), `bootstrap/stage4_probe_status.json` (pre-activation probe),
`bootstrap/stage5_activate_status.json` (activation), `coverage_after_activation/`, and read-only SQL on
`cii.index_manifest`, `cii.dense_unit_plan`, `cii.dense_unit`, `cii.chunk_index_entry`.

## Identity (manifest read back from production)

| Field | `c2_v1_e2` (new, serving) | `c2_v1_e1` (previous, retained) |
|---|---|---|
| Qdrant collection | `cii_prod_c2_v1_e2` (new) | `cii_prod_c2_v1_e1` (never written, not deleted) |
| status / serving | ready / **serving** | ready / not serving |
| points | 17,323 | 3,734 |
| chunker | `c2_section_recursive_v1` | same |
| model / dim / canary | `BAAI/bge-small-en-v1.5` / 384 / `4fdd808a…a69b` | same canary (provider unchanged) |
| planner / serializer | `dense_unit_planner_v2` / `dense_serializer_v1` | `dense_unit_planner_v1` / same |
| tokenizer id | `BAAI/bge-small-en-v1.5@5c38ec7c…#d241a60d…` | `…@unrecorded#d241a60d…` |
| token budget | 480 (recorded in the manifest) | not recorded (plans: 480) |
| layout / aggregation | `multivector_maxsim` / max, `layout_status: selected` | same / `open_owner_gate` |
| generation | 2 | 1 |
| lexical | Qdrant full-text BM25 (`k=1.2`, `b=0.75`, Snowball English) | same |

The manifest matches the D06 decision (`docs/decisions/D06_BENCHMARK_DECISION_20261130.md`) field for field.

## Build (stage `index`, deploy `dep-dc6c56uc6qcc73bp6t10`, 6,443 s on Render Free)

| Measure | Value |
|---|---:|
| filings selected (ingested 10-Ks of the 107 publishable issuers; 104 distinct filings, 3 shared by co-registrants) | 107 |
| canonical chunks queued / upserted / failed / pending | 17,323 / **17,323** / **0** / 0 |
| dense-unit plans (planner v2): planned / unprocessable | 17,323 / **0** (planner v1 had 4 over-limit chunks) |
| dense units (vectors) | 31,200 (1.80 per chunk), token counts 30–480 |
| verification | **ok**: 17,323 points = 17,323 expected; 0 payload mismatches; 0 text-hash mismatches |
| database after the build | 448.1 MB |

Every canonical chunk of every selected filing has all its vectors; there is no reason-coded failure to show.

## Pre-activation probe (stage `probe`, read-only)

The committed probe queries ran through the real hybrid retriever against `e2` (not yet serving) and `e1` (serving),
same requests, top 8, each query's issuer scope. Expected chunks are the C2 chunks holding the 61 citations verified
verbatim on sec.gov in the 2026-11-29 live evaluation (56 distinct chunks; ids matched by accession and text SHA-256).

| | `e2` | `e1` |
|---|---:|---:|
| verified citations in the top 8 | 24 / 56 | 27 / 56 |
| scored queries with ≥ 1 verified citation in the top 8 | 9 / 11 | 10 / 11 |
| wrong-issuer results | 0 / 128 | 0 / 104 |
| empty results | 0 / 16 | 3 / 16 (Tronox, Mosaic, Linde are not in `e1`) |

`e2` lost one verified chunk on each of three queries and gained none (sign test, two-sided p = 0.25). The probe uses
the raw question as the only query; the agent's plans add per-issuer steps, section filters and broadening, so the
absolute numbers understate answer-level recall. No numeric acceptance threshold had been agreed before the run; the
decision rule applied was "comparable to the serving index on identical requests, perfect issuer correctness, every
query answered", which `e2` met. The first probe run scored 0 hits on both indexes because the expected ids came from
the benchmark harness's own chunk ids; it was re-scored on the recorded output after mapping to production ids.

## Activation (stage `activate`, deploy `dep-dc6dvc97lnhs73erohm0`)

| Gate | Result |
|---|---|
| `CII_BOOTSTRAP_ACTIVATE_INDEX` names the index | `c2_v1_e2` |
| entries | upserted 17,323; pending 0; failed 0 |
| selected filings without points | 0 |
| dense generation (planner, serializer, tokenizer id, budget, layout, generation) | matches the deployment |
| fresh re-verification | ok (17,323 = 17,323; 0 mismatches) |
| result | `index_activated`: `c2_v1_e2` serving; previous serving index `c2_v1_e1` retained |
| research smoke (Dow, risk factors of the latest 10-K) | completed, 7 citations, 34.1 s |

After activation (coverage, read-only): **107 issuers searchable, 101 distinct companies searchable** (18 before).
Database 448.6 MB.

## Rollback

Re-activating `c2_v1_e1` is one `index_activate` operation; since review finding R2 it also sets the 89 issuers that
exist only in `e2` back to not indexed, so no issuer is shown research-ready without vectors. `cii_prod_c2_v1_e1` and
its manifest are intact. A full return to the pre-load database is the restore of the verified pre-migration backup.
