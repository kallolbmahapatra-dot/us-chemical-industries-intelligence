# PR disposition report (capstone, 2026-11-30)

Read-only inventory taken 2026-11-29 (raw data: `pr_audit/pr_inventory_20261129.json`). Reference heads at that
time: Render-tracked branch `claude/zen-pascal-ay5u12` = `3eba71e`, PR #31 head = `bb89e72`, `main` = `b199ec4` —
all three as the owner brief recorded. For every PR the origin head ref equals GitHub's head SHA (no PR has moved).

**Facts true of every PR:** no review submission, no review thread (so none unresolved) and no inline review
comment on any of the 31 PRs. "Content in RC" was judged by exact file equality at the RC head (`bb89e72`) and, where
the head is not an ancestor, by `git cherry` patch equivalence. CI is the check runs on the head SHA.

**Disposition rule.** Nothing is merged because it is open. The release vehicle is PR #31 alone (corrected, see the
release review). Every other PR is either already integrated through #31's history, superseded, or kept open as a
record. No PR is closed to tidy the list.

## Matrix

| PR | State | Base → head | Head | Ancestor of RC | Content in RC | CI on head | Disposition |
|---|---|---|---|---|---|---|---|
| #31 | open | zen-pascal ← `claude/cii-final-capstone-integration-20261128` | `bb89e72` | is the RC | — | 4/4 success (run 46295649489) | **Required for release** — corrected (description, records, render.yaml, contract, fixes) and merged into zen-pascal after the gates |
| #30 | open | zen-pascal ← `claude/laughing-mendel-d06y9i` | `a8574b3` | yes | fully (12/20 files identical, 8 edited later; chat-first, mobile and theme present) | none (base not then in CI list) | **Already integrated; do not merge again** |
| #29 | draft | deployment ← `fix/0014-supabase-role-membership-20261127` | `d4dbab9` | yes (and of zen-pascal) | fully (111/113 identical; the 0014 recursive role check and `SEALED_SQL_DIR`→v0.9.4 identical) | unit-tests failed at Lint; others pass | **Already integrated; do not merge again.** v0.9.4 stays *proposed* (README: "owner review required"). Migration 0014 is **not** re-run in production (production is at 0017) |
| #24 | draft | integration ← deployment | `090a719` | yes | fully (36/48 identical, 12 edited later) | 4/4 success | **Already integrated** (production image, guard, validator, deploy docs) |
| #23 | draft | remediation ← integration | `683ada1` | yes | fully (510/608) | 3/3 success | **Already integrated** (UI+backend as one app) |
| #22 | draft | remediation ← backend | `8c02e3e` | yes | fully (386/465) | 2/2 success | **Already integrated** (backend) |
| #21 | draft | remediation (stale base) ← UI | `116bdd9` | yes | fully (49/110 identical, rest edited later) | security-scans failed (gitleaks false positive the owner asked to fix) | **Already integrated**; owner comment "keep in draft, do not merge" respected |
| #20 | draft | IIT-BGE adapter ← remediation | `4f90563` | yes | fully (17/29) | security-scans failed (gitleaks) | **Already integrated** (remediation) |
| #19 | draft | IIT cleanup ← IIT-BGE adapter | `1d2eb2b` | yes | fully (4/12 identical, rest edited later) | none | **Already integrated** (IIT BGE embedding adapter) |
| #17 | draft | pr5 ← IIT cleanup | `3629697` | yes | fully (ADR-0004 moved to `docs/archive/` later) | security-scans and unit-tests failed | **Already integrated**; its IIT Qwen + IIT BGE direction is current (ADR-0017); the superseded E5/Cloud-Inference direction is not revived |
| #12 | draft | amb08 ← reassessment | `6427d90` | no | missing (its two files are now "Superseded" stubs pointing to #17/#18) | none | **Superseded** by #17 and the AMB-08 decision register |
| #18 | draft | amb08 ← AMB-08 cleanup | `c40782f` | no | missing (3 files absent, 1 differs) | none | **Proposal/investigation only; keep unapproved.** Not needed for the release |
| #25 | draft | deployment (stale) ← `claude/awesome-bell-hchifv` | `c19cae6` | no | missing (0/33 patches; 78 files absent, 42 differ; `mergeable_state: dirty`) | success | **Not required for the free-tier capstone.** Retention GC, integrity check, scheduler, M6 tooling; its paid worker/cron are commented out ("not available under the $0 decision"). Adding a background worker is outside the $0 scope; RC's `jobs.py` keeps those job types queued |
| #26 | draft | awesome-bell ← `claude/focused-cannon-vl5hxb` | `894688c` | no | missing | 5/5 success | **Not required** (test fix for #25's scheduler; depends on #25) |
| #27 | draft | awesome-bell ← docs runbook | `b56f57f` | no | missing | none | **Useful but optional; not merged.** The runbook itself forbids enabling an UptimeRobot keep-alive unless Render confirms it is acceptable; no monitor was created. CII accepts cold starts |
| #16 | draft | amb08 ← d06-conformance | `8b0382b` | no | missing | none | **Proposal/investigation only.** D06 was decided by the new benchmark on project data (`D06_BENCHMARK_DECISION_20261130.md`) |
| #13 | draft | amb08 ← d06 offline harness | `826c54a` | no | missing | none | **Superseded** by the new benchmark (its harness is a synthetic-data semantics prototype; the RC's planner supersedes it) |
| #11 | draft | amb08 ← D06 technical package | `76c8f49` | no | missing | none | **Proposal/investigation only** (inputs to the benchmark; not normative) |
| #15 | draft | amb08 ← ui-contract-gap-audit | `0d39763` | no | missing | none | **Proposal/investigation only** (audit register; keep distinct from implemented functionality) |
| #14 | draft | amb08 ← ui-integration-forensics | `5744825` | no | missing | none | **Proposal/investigation only** (forensic report) |
| #10 | draft | amb08 ← D09–D11 decisions | `f616de2` | no | missing | none | **Superseded / historical record.** The decisions it records are carried by ADR-0017 and the AMB-08 register in the RC |
| #7 | draft | d39 ← `feat/amb08-qdrant-reconciliation` | `5963dbd` | no | missing (AMB-08 package docs absent at those paths) | none | **Historical foundation; keep as record.** The current decisions live in `docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md` |
| #8 | draft | main ← `docs/m6-m8-owner-decisions-20261124` | `e2d8d9b` | no | missing | none | **Historical record; not merged.** Superseded by later owner decisions (ADR-0017/0019) |
| #6 | draft | d39 ← question-understanding | `c926a40` | no | missing | none | **Proposal only; keep unapproved.** Conversational context is not implemented; contract 1.2.0 states `conversation_context: false` |
| #9 | draft | pr5 (stale) ← M8 skeleton | `eba60d1` | no | partially (2/13 identical, 7 differ, 4 absent; `test_graph.py` = RC `test_graph_table.py`) | 2/2 success | **Superseded** by the agent implementation in the RC |
| #5 | draft | d39 ← pr5 branch | `1a33a2c` | yes | fully (52/85) | 2/2 success | **Already integrated** (integration and persistence foundation) |
| #4 | draft | m1-foundation ← d39 | `47e7658` | yes | fully (2/12 identical, rest edited later) | 1/1 success | **Already integrated** (M1 foundation) |
| #1 | closed, merged (`b199ec4` = main) | — | — | yes | fully | — | Historical (v0.9.3 baseline) |
| #2 | closed, squash-merged (`859f128`) | — | — | squash commit is | all 5 files identical | — | Historical (D-26 suite, D-38 reseal) |
| #3 | closed, squash-merged (`92f3dd1`) | — | — | squash commit is | identical | — | Historical (D-32 User-Agent contact) |
| #28 | closed, squash-merged (`090a719`) | — | — | yes | `plan: free` present; `render.yaml` edited later | — | Historical. Its body said "No merge or deployment authorized" yet it was merged about a minute after opening; recorded, not acted on |

## PRs opened and merged during the capstone

Every one was opened from `claude/pensive-clarke-tmzzua`, had all four CI jobs (security-scans, unit-tests,
postgres-tests, production-image) green on its head, and was merged with the head SHA pinned (`expectedHeadSha`).

| PR | Base | Head merged | Content | Merged (UTC) |
|---|---|---|---|---|
| [#32](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/32) | PR #31 branch | `f96a865` | Capstone corrections to #31: review fixes R1–R17, contract 1.2.0, staged bootstrap, D06 benchmark and selection, capacity settings, owner records | 2026-11-29 23:02 |
| [#33](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/33) | PR #31 branch | `6cf61c6` | CI fix: gitleaks allowlist for the public tokenizer hash (rule + commit + path), lint of the D06 tools | 2026-11-29 23:05 |
| [#31](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/31) | zen-pascal | `4d0172c` | The corrected consolidated release (GitHub then also marked #30 merged: its head is in #31's history) | 2026-11-29 23:12 |
| [#34](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/34) | zen-pascal | `942364b` | Read-only pre-activation probe stage; bootstrap and migration evidence | 2026-11-30 02:27 |
| [#35](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/35) | zen-pascal | `846dd47` | Live-acceptance fix R18 (industry fast path); acceptance-driver fix | 2026-11-30 02:52 |
| [#36](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/36) | zen-pascal | `68fdc18` | Live-acceptance fixes R19–R21; live answer verifier | 2026-11-30 03:19 |
| [#37](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/37) | zen-pascal | `525e40a` | R23: dashboard and filing list counted and paged in the store (out-of-memory restarts); pass-1 evidence; harness fixes | 2026-11-30 04:18 |
| [#38](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/38) | zen-pascal | `1bc5a1f` | R24 processing filter in the store; R25 L05 targets and figure-less calculated sentences; pass-2 evidence | 2026-11-30 04:42 |

After these, one documentation PR (live acceptance passes 3–4, final reports) goes into zen-pascal, and the promotion
PR takes zen-pascal into `main` (`MAIN_PROMOTION_REPORT.md`).

Open PRs from the audit were left as dispositioned above: none was merged or closed to tidy the list.

## Dependencies and merge order

Only one merge path exists for the release: corrections → PR #31 head → `claude/zen-pascal-ay5u12` → (after live
acceptance) promotion PR → `main`. The stacked chain #4 → #5 → … → #22/#23 → #24 → #29 → #30 is entirely in #31's
ancestry, so none of those PRs needs (or should get) a separate merge. #25/#26/#27 form an unmerged side chain on a
stale base and are not part of this release.

## File overlap among open PRs (top pairs)

#31 shares files with #23 (78), #22 (50), #21 (23), #30 (20), #25 (16). #25 with #23 (30), #22 (19), #31 (16), #24 (16).
#29 with #23 and #22 (5 each). #12, #13, #14, #15, #16 and #27 overlap with no other open PR. Every overlap with an
integrated PR is resolved in #31 by construction (those PRs are its ancestors).

## Promotion scope (main → RC at audit time)

247 commits; `git diff --stat origin/main RC`: 953 files changed, +324,049 / −15 (949 added, 4 modified:
`.gitignore`, `README.md`, `SHA256SUMS.json`, `docs/PROJECT_SPECIFICATION.md`; none deleted). By top-level path:
tests 298, cii 242, docs 145, architecture-design 107 (all `v0.9.4`, proposed), app 53, db 40, config 18,
api_contract 10, prompts 9, tools 8, docker 4, reports 3, schemas 2, deploy/.github/.streamlit 1 each. The brief's
"about 300 files" understated it; the full review is in `MAIN_PROMOTION_REPORT.md`.
