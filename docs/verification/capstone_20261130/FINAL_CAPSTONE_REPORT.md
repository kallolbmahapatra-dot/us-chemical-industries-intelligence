# Final capstone report — CII completion, PR audit, free-tier deployment and main promotion (2026-11-30)

**Outcome:** the application is deployed on free tiers and accepted live at https://cii-web.onrender.com, with 107
research-ready issuers (101 companies) served from the new index `c2_v1_e2`. Defects found by driving the deployed
application were fixed, merged through CI-green pull requests and redeployed until the acceptance passed.
`claude/zen-pascal-ay5u12` is promoted to `main` by pull request (`MAIN_PROMOTION_REPORT.md`).

No money was spent and no paid resource or plan was used. No secret value was printed, committed or placed in a
report, comment or screenshot. `cii_prod_c2_v1_e1` was never written, renamed or deleted. The sealed
`architecture-design/v0.9.3/` package, the original evaluation datasets and the earlier evidence were not modified
(v0.9.3 manifest: 99/99 entries match).

## Evidence package

| Item | Document |
|---|---|
| PR disposition (31 audited PRs, PRs #32–#38 of this capstone) | `PR_DISPOSITION_REPORT.md`, `pr_audit/` |
| Release review (R1–R17 code review, R18–R25 live findings) | `INDEPENDENT_RELEASE_REVIEW.md` |
| Owner decision record (six classifications, D06 delegation, authorized operations) | `../../decisions/ADR-0019-owner-authorization-capstone-launch-20261130.md`, `../OWNER_DECISIONS_20261129.md`, `../classification_evidence_reconciliation_20261129.json` |
| D06 benchmark and selection | `../../decisions/D06_BENCHMARK_DECISION_20261130.md`, `d06_benchmark/` |
| Free-tier capacity, backup and disposable restore | `FREE_TIER_CAPACITY_REPORT.md`, `capacity/`, `backup/` |
| Migration 0018 | `migration_0018/MIGRATION_0018_REPORT.md` and the guarded payload with its apply evidence |
| Census and ingestion | `CENSUS_AND_INGESTION_REPORT.md`, `coverage_after_corpus/`, `bootstrap/` |
| Index build, probe and activation | `INDEX_REPORT.md`, `coverage_after_activation/`, `bootstrap/` |
| Live acceptance | `LIVE_ACCEPTANCE_REPORT.md`, `live_acceptance/` (answers, run-record verification, screenshots) |
| Main promotion | `MAIN_PROMOTION_REPORT.md` |

## What was done, in order

1. **Repository and provider state verified** against the brief (branch heads, PR heads, Render, Supabase, Qdrant
   inventory) before any change.
2. **PR audit.** All 31 PRs inventoried read-only and dispositioned; none merged or closed merely to tidy the list.
   The stacked chain #4 … #30 was already in PR #31's history. #31 was the only release vehicle.
3. **Owner decisions recorded** additively (ADR-0019; ADR-0017 untouched): the six classification approvals with their
   qualifications (Ecolab Global Water, Valhi 89.5 % / holding company), ASP Isotopes unchanged, the D06 delegation and
   the authorized write operations.
4. **Functional remediation and API contract** (contract 1.2.0): canonical issuer names (L02), industry routing (L04),
   fallback figures (L05/L08), multi-year questions, historical-report attribution (L09), recorded planner fallbacks;
   20 questions/hour shown truthfully, five-company caps, `conversation_context: false`.
5. **D06 benchmark** on project data with locked partitions (tokenizer hash, 480-token budget, planner v2, layouts with
   MaxSim versus the comparator, K, aggregation, dense/lexical/hybrid, storage and latency): the current production
   choices were kept by the pre-registered rule; the tokenizer revision label is now recorded.
6. **Capacity gate** on Supabase Free (500 MB database), Render Free (0.15 CPU / 512 MiB) and Qdrant free (1 GB RAM /
   4 GB disk): census growth measured on a restored copy of production (production settings ≈ 445 MB projected); a
   verified free logical backup (46 tables, consistent snapshot) restored into a disposable database before any write.
7. **Production load, staged:** migration 0018 (insert-only, 253 codes, pre-existing rows unchanged); `preflight`;
   `corpus` on Render (54.5 min: 1,355 issuers discovered, 107 eligible, 108 filings ingested, 0 failed); `index`
   (6,443 s: 17,323 canonical chunks upserted to the new collection `cii_prod_c2_v1_e2`, 0 failed); read-only `probe`
   of both indexes; explicit gated `activate`. Database after the load: 449.3 MB of 500 MB.
8. **PR #31 corrected** (PRs #32/#33: review fixes R1–R17, staged bootstrap, capacity settings, accurate
   `render.yaml`, docs and OpenAPI, CI false positives) and merged into `claude/zen-pascal-ay5u12` at its exact head.
9. **Deployment and live acceptance.** Manual Render deploys of the web role; four acceptance passes in a real browser
   with every answer joined to its production run record and checked against sec.gov and SEC Company Facts. Found
   and fixed live (PRs #35–#38): industry questions out of time (R18), unpadded CIKs in plans (R19), context overflow
   on table-heavy evidence (R20), a false clarification text (R21), **out-of-memory restarts caused by the dashboard
   and filing list loading all 27,981 filings** (R23), an 86-second processing filter (R24), and a selected company
   dropped from a comparison by the fallback planner plus a figure-less sentence shown as a calculated value (R25).
10. **Promotion** of `claude/zen-pascal-ay5u12` to `main` after a full-diff review (`MAIN_PROMOTION_REPORT.md`).

## Live state at the end

| Item | Value |
|---|---|
| Application | https://cii-web.onrender.com, Render `cii-web` (Free, Singapore, one instance, auto-deploy off) |
| Deployed | `dep-dc6ftj56e07s73drobtg`, commit `43322c9` (code head of `claude/zen-pascal-ay5u12`) |
| Database | Supabase `cii-production` (Free), revision 0018, 449.3 MB of the 500 MB quota |
| Index | `c2_v1_e2` serving (Qdrant `cii_prod_c2_v1_e2`, 17,323 points); `c2_v1_e1` retained, not serving |
| Universe | 1,355 discovered; 107 eligible, ingested, searchable and research-ready (101 companies; tier A 99, tier B 8) |
| Memory under acceptance load | steady ≈ 446 MiB of 512 MiB after the fixes (two out-of-memory restarts before them) |
| Answers | median run 36 s (pass 2); every cited excerpt found on sec.gov; every calculation input equal to SEC Company Facts |

## Open items for the owner (not done; outside the authorized scope or the owner's decision)

1. **Database headroom.** About 50 MB remain of the 500 MB Free quota; each research run stores about 15 KB
   (121 runs: 1.8 MB). Visitor-record retention is not enforced (an earlier open decision). Before adding 10-Qs or more
   filings per issuer, decide on pruning or a plan change.
2. **Memory headroom.** The single 512 MiB instance runs the UI and the API; steady state is ≈ 446 MiB after the fixes.
   Watch Render's memory metric; the free plan cannot be scaled without cost.
3. **Baseline checksum file.** `SHA256SUMS.json` entries for `README.md` and `docs/PROJECT_SPECIFICATION.md` no longer
   match (those documents were updated by owner-merged PRs and by this release's status section). Re-seal or declare
   them living documents (`MAIN_PROMOTION_REPORT.md`).
4. **Render branch.** `cii-web` tracks `claude/zen-pascal-ay5u12`; switching it to `main` is a dashboard choice.
5. **`cii_prod_c2_v1_e1`** remains in Qdrant (3,734 points) as instructed; deleting it later would free space.
6. **Visitor advisory** remains a draft until provider logging and retention are verified.
7. **Open PRs** remain as dispositioned (records, proposals and the unmerged side chain #25–#27).
8. **v0.9.4** remains a proposed package awaiting owner review.

## Known limitations (accepted for this release)

See `LIVE_ACCEPTANCE_REPORT.md` ("Known limitations") and `INDEPENDENT_RELEASE_REVIEW.md`: sentences citing two
calculations shown as unverified; fiscal years without the issuer's own 10-K not computed from later comparatives;
generic industry answers; residual planner fallbacks (answered correctly by the deterministic plan); first-visit and
page latency on the 0.15-CPU instance.
