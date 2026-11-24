# Next Step: OD-01 Integration Base and Sequencing Decision

**Status:** Decision preparation only — owner decision still required.  
**Related work:** Streamlit UI branch `claude/clever-noether-d0dzb6`; architecture branch `feat/amb08-qdrant-reconciliation`; PR #5; PR #9; provisional branch `feat/m2-m3-issuer-registry-vertical-slice-20261125`.

## Why OD-01 is the immediate next gate

The UI branch and the architecture work have materially diverged. The evidence identifies three path collisions against the AMB-08 architecture base (`README.md`, `cii/__init__.py`, `pyproject.toml`) and nine collisions against each of PR #5 and PR #9 in the reviewed comparisons. The UI branch also contains provisional service/type assumptions that are not yet shared kernel contracts.

Starting M2/M3 implementation on a branch based on PR #5 before deciding the integration sequence risks implementing against a moving or incompatible contract surface. The existing provisional branch was created from PR #5 head `1a33a2c1fe57f64bdc89a2ce9c3e79da8f1a8cf5`; it should remain paused and receive no further commits until OD-01 is decided.

## Decision required

The owner must select the intended integration base and sequencing. The options below are decision alternatives, not recommendations already approved.

### Option A — wait for PR #5 and PR #9 to land, then integrate UI
- Establishes a single post-merge architecture base before UI transfer.
- Reduces risk of resolving the same contract/build conflicts more than once.
- Delays UI integration until PR outcomes are known.
- Requires re-verifying the actual merge commits and resulting base before work resumes.

### Option B — select the current AMB-08 architecture branch as the integration base
- UI transfer would be prepared against `feat/amb08-qdrant-reconciliation` at the explicitly pinned reviewed SHA, not against PR #5/#9.
- This requires the owner to accept that PR #5/#9 may later change the contract/build surface and require another reconciliation.
- No full-branch merge or cherry-pick; transfer remains selective and gated by contract decisions.

### Option C — choose another explicitly pinned base
- Owner names the branch and immutable commit SHA.
- The integration plan must then be regenerated against that exact tree.

## Evidence and constraints

- UI branch reviewed head: `63980003289a1841230818b4aa7896958c790241`.
- AMB-08 architecture branch snapshot: `5963dbd3177859f4acf8ea6ead2f05c74cc40135`.
- PR #5 reviewed head: `1a33a2c1fe57f64bdc89a2ce9c3e79da8f1a8cf5`.
- PR #9 reviewed head: `eba60d19c57cdb0d8531cd1d416dc81c3585344d`.
- The UI branch is not merged; do not treat its implementation or provisional types as approved architecture.
- UI QA acceptance at `6398000` is FAIL; resolving OD-01 does not waive those defects.
- Open decisions OD-02/OD-25 and OD-03–08 remain separate gates. Selecting a base does not approve provisional types, CIIError/enum changes, packaging, boundary changes, auth decisions, or citation registry ownership.
- D06 decisions and sealed architecture constraints are outside OD-01.

## Recommendation for owner consideration

Prefer Option A if PR #5 and PR #9 are expected to land soon and are intended to define the shared kernel. Otherwise, choose Option B only with explicit acceptance that subsequent PR merges may require another integration pass. Do not choose a base implicitly from whichever branch is easiest to access.

## Execution gates after decision

1. Pin and re-fetch the selected base SHA and all relevant PR heads.
2. Recompute merge-tree conflicts and contract/build differences against that exact base.
3. Reconcile shared kernel contracts (CIIError construction, ErrorCode casing, SEC payload/citation ownership, service boundaries, and dependency/test conventions).
4. Fix UI QA blockers independently; a green unit suite alone is insufficient.
5. Create a fresh transfer branch from the selected base. Do not reuse the paused M2/M3 branch unless its base is proven identical and its history is intentionally retained.
6. Transfer only owner-approved modules and tests; no full UI branch merge/cherry-pick.
7. Run the complete architecture and UI test/lint/security gates on the resulting tree before requesting review.

**No implementation authorization is implied by this document.**


## Live GitHub status recheck (2026-11-25)

The GitHub PR metadata was re-fetched after this decision note was first drafted:

| PR | State | Base branch / SHA | Head branch / SHA |
|---|---|---|---|
| #4 | Open, draft, unmerged | `implementation/m1-foundation` / `92f3dd1109d7877c9d1e23dc1e1f170bb37b6ad7` | `feat/d39-qdrant-cloud-retrieval-decision` / `47e765825ac221908fbcca6b86c3d37f1fa25f18` |
| #5 | Open, draft, unmerged | `feat/d39-qdrant-cloud-retrieval-decision` / `47e765825ac221908fbcca6b86c3d37f1fa25f18` | `feat/pr5-integration-persistence-foundation` / `1a33a2c1fe57f64bdc89a2ce9c3e79da8f1a8cf5` |
| #9 | Open, draft, unmerged | `feat/pr5-integration-persistence-foundation` / `e07c529c6b99460f0675a0800379c1649118be6e` | `feat/m8-agent-skeleton-json-extraction` / `eba60d19c57cdb0d8531cd1d416dc81c3585344d` |

This confirms the dependency chain is still open: #5 is stacked on #4, and #9 is stacked on #5. It also exposes a sequencing detail: PR #9's recorded base SHA is `e07c529`, while PR #5's current head is `1a33a2c`. PR #5's own description says the later commits after `e07c529` are documentation-only, but this must still be checked by commit ancestry/tree comparison before treating the PR #9 base as current.

**Updated recommendation:** Option A is the safer default: do not transfer UI or continue M2/M3 implementation until the owner-approved PR #4 → #5 → #9 sequence has settled and the resulting base SHA is pinned. If schedule constraints make that impossible, the owner must explicitly choose Option B or C and accept the rebase/reconciliation risk. No PR was merged or changed by this recheck.


## Owner decision — Option A selected (2026-11-25)

The owner selected **Option A: wait for PR #4, PR #5 and PR #9 to settle in their intended dependency sequence before UI integration or M2/M3 continuation**.

Consequences:
- Keep the UI branch standalone and unchanged.
- Keep `feat/m2-m3-issuer-registry-vertical-slice-20261125` paused; do not add commits.
- Do not transfer UI code or cherry-pick the UI branch.
- Recheck PR #4/#5/#9 state, merge commits, ancestry and final tree after the sequence settles.
- Pin the actual resulting base SHA before creating any fresh implementation/transfer branch.
- Re-run the integration and contract comparison against that pinned base. PR #5's current head and PR #9's recorded base are not assumed equivalent merely because the PR description calls intervening commits documentation-only.
- This selection does not approve the UI QA result (which remains FAIL), close OD-02/OD-25 or OD-03–08, or authorize any D06 change.

Option B was not selected. Its specific risks are described in the decision rationale in the project handoff; it remains available only if the owner later reopens OD-01 with an explicit reason and pinned base.
