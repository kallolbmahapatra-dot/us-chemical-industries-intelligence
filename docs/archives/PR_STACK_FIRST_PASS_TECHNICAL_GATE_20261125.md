# PR #4 / #5 / #9 Technical Gate — First-Pass Diff Review

**Checked:** 2026-11-25  
**Review type:** Read-only first-pass review of current GitHub PR metadata and changed-file patches. This is not a formal independent human review, not a full local test run, and not owner approval.

## Scope and current heads

- PR #4 head: `47e765825ac221908fbcca6b86c3d37f1fa25f18`
- PR #5 head: `1a33a2c1fe57f64bdc89a2ce9c3e79da8f1a8cf5`
- PR #9 head: `eba60d19c57cdb0d8531cd1d416dc81c3585344d`

The three PRs remain draft/open/unmerged. Their current-head Python CI workflow runs were successful (PR #4 run #18, PR #5 run #26, PR #9 run #25). No submitted review approvals were visible in the review-list endpoint.

## Blocking architecture consistency finding

The owner-confirmed embedding boundary (2026-11-24) is IIT BAAI `bge-small-en-v1.5` dense embeddings via the separate port-1035 embedding service; IIT Qwen/Qwen3-8B remains chat on port 1034; Qdrant full-text payload BM25 over `lexical_text` is lexical retrieval. Qdrant remains storage/retrieval. Qdrant Cloud Inference E5 remains a proposed/conditional feature-branch direction, not a replacement for the sealed IIT embedding baseline.

Against that current owner-confirmed direction:

1. PR #4's `.env.example` and ADR-0004 / spec text still select Qdrant Cloud Inference `intfloat/multilingual-e5-small` as the dense embedding provider and describe the prior E5 smoke test as the selected direction.
2. PR #5's `cii/contracts/model_gateway.py` explicitly says embedding contracts are intentionally not implemented because ADR-0004 moved dense embeddings to Qdrant Cloud Inference.
3. PR #5's settings/contracts and provider architecture therefore appear to encode the older E5 decision and omit the currently owner-confirmed IIT BGE embedding service boundary.

This is a material decision-to-implementation/documentation inconsistency. It must be reconciled before treating PR #4/#5 as the approved integration foundation. Do not silently reinterpret owner acceptance of IIT BGE as a change to sealed ADR/spec text; follow the established governance process and required amendment approvals. No code or ADR was changed in this review.

## Other observations from first-pass diff inventory

- PR #4 adds initial configuration, read-only preflight, CI and Qdrant collection specification versions. Its preflight checks lexical full-text phrase matching, which must be checked against the currently governing v1.0.1 contract and any separately approved amendments; do not treat proposed D07 changes as already governing.
- PR #5 adds shared contracts, database/Qdrant/IIT adapters, live-check entry points, security tests and CI security scanning. Its scale and security-sensitive surface warrant detailed module-by-module review; green unit CI alone does not prove provider interoperability or live database semantics.
- PR #9 adds a deliberately offline agent skeleton, graph transition table, JSON extraction and typed state models. Its tests assert conformance to architecture source documents. This is useful scaffolding but does not demonstrate live agent execution, model calls, SEC access, retrieval, or tool orchestration; its own boundary tests/documentation say those integrations remain gated.
- PR #9 is based on PR #5's earlier commit `e07c529`; the two commits from that base to current PR #5 head affect only two documentation files. This is not a reason by itself to retarget PR #9 during the stack review.

## Required next gate

1. Keep PR #4/#5/#9 open and draft; do not merge or retarget based on this review.
2. Reconcile PR #4 ADR/spec/config and PR #5 provider contracts/settings with the owner-confirmed IIT BGE embedding service direction, using the correct decision/amendment path. Keep sealed artifacts unchanged unless separately authorized.
3. Independently review PR #4's full configuration/preflight and Qdrant spec changes.
4. Independently review PR #5's DB TLS/timeout/error handling, Qdrant read-only contract, IIT chat adapter, shared error/ID contracts, secret scanning and CI.
5. Review PR #9's graph/state/JSON extraction against the exact governing architecture docs; preserve its explicit no-live-integration boundary.
6. Re-run CI on final exact heads after any approved corrections, then progress the dependency sequence #4 → #5 → #9.
7. After actual merges, pin the resulting base SHA before any UI/M2/M3 transfer or implementation.

## Verdict

**Not ready to accept as the integration baseline yet.** CI is green, but the PR #4/#5 dense-embedding assumptions are stale against the owner's latest explicit IIT BGE provider confirmation. This is a governance/architecture reconciliation blocker, not proof that all code in these PRs is defective. No source branches, PR metadata, sealed documents, production systems, or live providers were modified.
