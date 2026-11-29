# ADR-0019 — Owner authorization for the capstone launch (2026-11-30)

**Status:** Owner-approved  
**Date:** 2026-11-30 (date set by the owner for this record)  
**Authority:** Project owner  
**Relationship to earlier records:** additive. It does **not** edit ADR-0017. ADR-0017 (2026-11-25), "Authority and
release gates", states that no live IIT calls, embedding generation, Qdrant collection operations, SEC ingestion,
Supabase bucket operations, database migrations or deployment were authorized by that ADR. That statement remains a
true record of what was authorized on 2026-11-25. This ADR supersedes that boundary **only** for the actions listed
in §3 below, for the named targets, from 2026-11-30. Everything not listed stays unauthorized.

Earlier owner records that this ADR builds on, unchanged: the ASP Isotopes decision of 2026-11-29
(`docs/verification/OWNER_DECISIONS_20261129.md` §2) and the earlier approved classifications.

## 1. Classification decisions: six recommendations approved

The owner approves all six recommendations of `docs/verification/OWNER_DECISIONS_20261129.md` §4 as recommended.
No classification or business category changes; the six move from "pending owner approval" to **approved**.

| # | Company (CIK) | Approved classification / business category | Qualification kept on record |
|---|---|---|---|
| 1 | Ecolab (0000031462) | adjacent / `soaps_detergents_cleaning` | Ecolab's largest segment is Global Water (49.6% of 2025 net sales). The owner nevertheless approves the recommended adjacent classification **and** the category label. |
| 2 | The Dow Chemical Company (0000029915) | core / `plastics_resins_elastomers` | Co-registrant of the combined Dow Inc./TDCC 10-K; counted once with Dow Inc. |
| 3 | Westlake Chemical Partners (0001604665) | core / `industrial_organic` | Captive to its sponsor; counted once with Westlake (approved relationship). |
| 4 | Entegris (0001101302) | adjacent / `specialty_chemicals` | Most sales come from filtration, purification and handling products. |
| 5 | Qnity Electronics (0002058873) | adjacent / `specialty_chemicals` | Fiscal 2025 statements partly carve-out (separated from DuPont 2025-11-01). |
| 6 | Valhi (0000059255) | core / `industrial_inorganic` | Accepted on the basis that Chemicals was about 89.5% of 2025 consolidated net sales. Valhi is primarily a holding company; "principal" holds **by net sales, not by operating result** (Chemicals had a 2025 operating loss of USD 24.5 million while real estate earned USD 65.2 million). Counted once with Kronos. |

The ASP Isotopes decision (adjacent / `industrial_gases`, approved 2026-11-29) is not altered.

Where the approval is recorded: `docs/verification/classification_evidence_reconciliation_20261129.json`
(`owner_decision`, status `approved`, date `2026-11-30`), the `review` field of
`docs/verification/classification_review_final_20261128.json`, and dated addenda in
`docs/verification/OWNER_DECISIONS_20261129.md` and `docs/verification/FINAL_CORRECTIONS_REPORT_20261129.md`.
`config/classification_reviews.v1.csv` is unchanged (it has no owner-approval column and the decisions it holds did
not change).

## 2. D06 dense units and Qdrant layout: delegated to offline evidence

The owner delegates to the engineering lead the choice of, by offline benchmark on the actual project evaluation
data and corpus: the exact tokenizer artifact and hash; the dense-unit token budget and safety margin; splitting and
serialization behaviour; the physical Qdrant layout (including multivector/MaxSim and its comparator); the candidate
K and candidate strategy; dense-unit to canonical-chunk score aggregation; unit-count bias trade-offs; and
dense-only, lexical-only and hybrid retrieval performance.

Constraints that remain binding: the exact pinned `BAAI/bge-small-en-v1.5` tokenizer (no floating artifact, no
silent preprocessing change); the documented 512-token service limit with no reliance on provider-side truncation;
no silent content drop and no partially indexed canonical chunk marked dense-ready; canonical chunks remain the
citation and evaluation units, and dense units roll up to canonical chunks before fusion and de-duplication; the
locked evaluation partitions (no tuning on held-out core cases or on the 20 locked supplemental cases); sealed
architecture files are not edited. The selected values and the benchmark evidence are recorded in
`docs/decisions/D06_BENCHMARK_DECISION_20261130.md`.

## 3. Production operations authorized

| Action | Exact scope |
|---|---|
| SEC outbound egress | The approved ingestion workload (census discovery, Company Facts, filing downloads), within SEC fair-access limits and with the declared User-Agent. |
| Supabase Storage writes | Bucket `cii-artifacts` only (`CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET=cii-artifacts`). |
| Production database writes | Supabase project `cii-production`: migration 0018 and the corpus ingestion writes of the approved census/bootstrap. |
| Migration | `0018_reference_location_codes_foreign` only (forward-only, insert-only reference data). No historical migration is re-run. |
| Qdrant writes | Collection `cii_prod_c2_v1_e2` only (`CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=cii_prod_c2_v1_e2`). |
| Census and corpus bootstrap | The SEC census, the corpus bootstrap, and building, verifying and activating the new index, as separately gated stages. |
| Release | Merge the consolidated release (PR #31) into `claude/zen-pascal-ay5u12`; manual deployment through the existing Render service `cii-web`; promotion to `main` after successful live acceptance. |

Conditions:

1. **`cii_prod_c2_v1_e1` is preserved.** It is not deleted, overwritten, renamed or repurposed, and stays available
   for rollback throughout migration and acceptance.
2. **No spending.** No paid plan, upgrade, add-on, subscription, additional worker or other paid resource without a
   further owner decision. If a free-tier limit blocks the target, work stops at that gate and reports the evidence.
3. **Recovery before forward-only writes.** A verified backup and a demonstrated restore path are required before
   the forward-only migration and the ingestion writes.
4. **Gates stay narrow.** The write gates name exactly the targets above; no other bucket, collection or
   environment is authorized.
5. **Promotion follows live acceptance**, not CI alone.

## 4. Consequences

- ADR-0017's 2026-11-25 statement is preserved verbatim; readers find the later scope here.
- `deploy/render.yaml` and the deployment documents must describe the state actually verified on Render, not an
  intended state.
- Evidence of every action taken under this ADR is in `docs/verification/capstone_20261130/`.
