# 01 — Baseline (2026-12-02T17:51:41Z, before any change of this remediation)

All production checks were read-only: Render API (service and deploy listing), the public health endpoint, Supabase
read-only SQL, Render logs.

| Item | Value |
|---|---|
| `main` | `ebfc8571bd6966eb6285903de5dba7e9d3a123b5` (merge of kallolbmahapatra-dot/us-chemical-industries-intelligence#51) |
| Open PRs | #48 (not draft, head `b4e858d`, untouched), #25 (draft, head `a93abf0`, kept draft) |
| Render service | `srv-dc4p0q4ipgvc738euof0` (cii-web), branch `claude/zen-pascal-ay5u12`, auto-deploy off, free plan, not suspended |
| Live deploy | `dep-dc85086i0phs738evg30`, commit `ebfc8571bd69`, finished 2026-12-02T17:09:06Z |
| Health | HTTP 200 (63 s, cold start) |
| Logs since deploy | no error, exception or traceback lines |
| Database revision | Alembic `0018` (migration 0019 not run; not part of this task) |
| Serving index | `c2_v1_e2`, Qdrant collection `cii_prod_c2_v1_e2`, active, 17,323 points, `BAAI/bge-small-en-v1.5`, ready 2026-11-30 02:14:26 UTC |
| Lexical retrieval | Qdrant full-text BM25 (word tokenizer) |
| Model of recorded runs | `Qwen/Qwen3-8B` (29 runs; latest 2026-12-02 17:21:27 UTC) |
| Availability evaluated | 2026-11-29 23:50:49 → 2026-11-30 00:22:20 UTC |
| Company Facts last seen | 2026-11-30 00:22:25 UTC; latest fact filed 2026-11-25 |
| Filing rows updated | 2026-11-30 02:32:22 UTC; latest filing date 2026-11-27 |

## Defects open at baseline (from the live acceptance of 2026-12-02 on `ebfc857` and the mandate)

6.1 repeated identical draft abstained as a loop; 6.2 Apple answered as an industry question; 6.3 evidence requests
showed no filing text; 6.4 claims cited to passages that do not state them shown as filing facts; 6.5 repair
instructions and prompt-talk reaching users; 6.6 "stale" shown when only the availability check was overdue;
6.7 calculation coverage not independently checked against SEC. Details: `02_DEFECT_REGISTER.md`.
