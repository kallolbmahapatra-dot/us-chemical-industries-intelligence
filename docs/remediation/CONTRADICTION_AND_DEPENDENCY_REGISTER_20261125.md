# CII Consolidated Contradiction and Dependency Register

**Date:** 2026-11-25  
**Branch:** `remediation/consolidated-audit-20261125`  
**Consolidated remediation commit:** `e11d353aa1ededc5ce62d28a8406ec2e20821b9f`  
**Owner decisions:** [ADR-0017](../decisions/ADR-0017-owner-directed-remediation-decisions.md)  
**AMB-08 technical decisions:** [Current Decision Register](../architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md)  
**Implementation PR:** [PR #20](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/20)

This register consolidates the audit contradictions, owner resolutions, technical remediation and remaining dependencies. It is the current work-planning view, not a substitute for the sealed v0.9.3 architecture baseline or formal approval of the proposed Qdrant v2.0.0 specification.

## 1. Resolved contradictions

| ID | Earlier contradiction | Current resolution | Evidence / boundary |
|---|---|---|---|
| C-01 | Sealed D-22 passcode-only access conflicted with AMB-08 anonymous chatbot scope | Owner D-01 B: anonymous public chatbot without login, visitor advisory, rate limits, abuse controls and explicit data-handling acceptance | ADR-0017 D-01. Public release controls are not yet implemented or verified |
| C-02 | IIT processing region was unverified and treated as a release gate | Owner D-05 D: no geographic processing-region restriction for intended public-data workload | ADR-0017 D-05. Do not send credentials, secrets or personal data; do not claim a specific region |
| C-03 | Qdrant v2 proposal was scoped to dev/evaluation while owner says one environment | Owner D-03 B: v2.0.0 is intended for the single CII environment | v2 remains proposed until formal approval; v1.0.1 full original preserved in docs/archive |
| C-04 | D06 dense-unit design details were treated as wholly open | Owner D-02 A approves eight design defaults | ADR-0017 D-02, AMB-08 register and D06 gate. Exact artifact/hash, numeric budget and physical/evaluation gates remain open |
| C-05 | Active embedding contract diverged from v0.9.3 F and ADR-0013 | Owner D-06 A: canonical inputs/vectors/dimension/restricted purpose/usage contract and official OpenAI SDK over hardened HTTPX | Implemented and tested in PR #20; wire-level input/data/embedding fields stay adapter-only |
| C-06 | Embedding usage was absent from the active contract | Canonical v0.9.3 requires TokenUsage; adapter now uses provider prompt usage or deterministic estimated usage | Contract snapshot and positive/fallback tests updated; 573-test CI passed |
| C-07 | New IIT ADR-0004 collided with existing project-wide ADR-0004 numbering | New owner decisions recorded as ADR-0017; both historical ADR-0004 documents archived | docs/archive contains exact historical copies; no sealed baseline files changed |
| C-08 | Supabase Storage provider was unresolved or split with local filesystem | Owner D-07 B selects Supabase Storage via S3-compatible API for the single environment | ADR-0017 D-07; provider adapter remains unimplemented; no bucket or live config changes |
| C-09 | Qdrant D10/D11 detail was absent from the proposed v2 spec | Exact 11-index set and fiscal-year derivation semantics carried into current register and v2 proposal | AMB-08 Current Decision Register §§3–4 and v2.0.0 §4 |
| C-10 | CI PR base filters omitted docs/remediation and main | Workflow filters expanded | PR #20 CI run passed |

## 2. Technical remediation completed

| Area | Change | Validation |
|---|---|---|
| Embedding domain contract | Added canonical EmbeddingRequest/EmbeddingResponse fields, restricted purpose and required TokenUsage | Schema snapshot test passed |
| IIT embedding adapter | Official OpenAI SDK with explicit hardened HTTPX; float encoding; retries disabled; usage accounting | SDK, usage, error and response tests passed |
| Unsafe response classification | SDK-wrapped UnsafeResponse maps to non-retryable response refusal | Regression tests passed |
| Preflight | No redirects, no ambient proxies, 2 MiB response-body cap | Redirect and oversized-body tests passed |
| Object-store fake | Verify SHA-256 of original bytes, including gzip-stored content | Content-address regression tests passed |
| Qdrant legacy message | Clearly labels current validator as interim/temporary, not M6 approval | Qdrant tests passed |
| Contract schema snapshot | Regenerated for canonical embedding models | Snapshot test passed |
| Secret scanning | Exact historical Streamlit widget identifiers narrowly allowlisted by path and exact value | Gitleaks passed; no findings |
| Documentation | ADR-0017, current AMB-08 register, D06 gate, Qdrant v2 details, v1.0.1 archive, README and project-spec status updated | Documentation reviewed; code CI evidence below |

### Validation evidence

GitHub Actions run [45513276249](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45513276249) succeeded for code commit `6403e06b8c8837f3b3fea8f8108dd5ae0487ca58`:
- 573 tests passed;
- Ruff passed;
- pip-audit found no known vulnerabilities;
- Gitleaks found no leaks in history or working tree.

Only documentation changes followed that tested code commit. No live provider operation or deployment was performed.

## 2A. UI phase completed — PR #21

- UI implementation branch: `feat/ui-full-application-20261125`.
- PR: [#21](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/21), draft, base is this remediation branch.
- Branch head at review: `116bdd918429162360888f1443c998b41aad3818`.
- UI report, file-change register and test evidence are in `docs/implementation/PHASE_UI_*`.
- UI PR changes 110 paths and implements nine pages, typed HTTP client, mock backend, generated OpenAPI v1.0.0 and browser evidence.
- UI test evidence: 927 tests and Ruff passed locally; browser journey/axe evidence recorded. Product backend/live integrations were not tested.
- GitHub Actions: unit-tests job passed; security-scans job failed on one `generic-api-key` finding in inherited `tests/unit/contracts/test_deterministic_ids.py` line 259. The flagged value is a deterministic SHA-256 test assertion, not shown to be a credential. A narrowly scoped exact file/rule/value allowlist is recommended; do not suppress broader tests.
- No reviews or review threads had been submitted at the time of review. PR remains draft; do not merge until Gitleaks and CI are green and contract coordination is complete.
- API contract: `docs/api/cii-api-v1.yaml` is proposed, 18 operations; contract questions A1–A7 are captured in `docs/api/BACKEND_CONTRACT_DECISIONS_A1_A7_20261125.md`.
- UI/backend HTTP boundary proposal: `docs/decisions/ADR-0018-ui-backend-http-boundary.md`; owner approval pending.
- Visitor advisory is draft; do not launch publicly until operational logging, retention and processor-sharing facts are verified and the advisory is finalized.

## 3. Open implementation and approval gates

| ID | Remaining work | Dependency / acceptance condition | Live operation? |
|---|---|---|---|
| O-01 | Complete Qdrant v2.0.0 field/payload contract and formal approval | Owner-selected D01–D12; exact schema, index read-back and migration/rebuild consequences reviewed | No |
| O-02 | Pin exact BGE tokenizer artifact/revision/hash and preprocessing version | Download/source identity and hash recorded; no floating tokenizer | Offline only |
| O-03 | Measure token distributions and select numeric application budget below 512 | Pinned tokenizer, final serializer and measured safety margin; owner separately approves numeric value | Offline only |
| O-04 | Finalize dense-unit serializer/identity, detailed reason codes, score aggregation and unit-count bias | D06 approved defaults; test canonical chunk roll-up before RRF/dedup | Offline only |
| O-05 | Decide final Qdrant physical layout, candidate K, capacity and latency thresholds | Multivector/MaxSim is first conformance candidate, not a final selection; require measured evidence | Offline first; live later only with authorization |
| O-06 | Reconcile single-environment naming | AMB-08 D05 defines `prod`; active config and .env example still include `local`/`cii_dev_v1`; reconcile execution profiles, validator and collection defaults without changing live state | No |
| O-07 | Implement Supabase Storage adapter through S3-compatible API | D-07 B; preserve ObjectStore port, SHA-256 of original bytes, immutability/idempotency, TLS, secret handling and mocked conformance | Offline only; no bucket operation |
| O-08 | Implement public anonymous access controls | D-01 B; visitor advisory, rate limits, abuse controls, accurate logging/retention disclosure and data minimization | Offline only |
| O-09 | Reconcile D10/D11 payload writer and validator | Exact 11 indexes, required normalized_artifact_id, issuer_ids MatchAny, status fail-closed, fiscal-year rule | Offline only |
| O-10 | Align v0.9.3 ADR-0013 SDK requirements across chat and embeddings | Embedding adapter converted; audit chat adapter for identical hardened transport and usage/error policy | Offline only |
| O-11 | Reconcile environment names in configuration | Architecture uses dev/ci/prod while active config uses local/test/staging/production; owner-approved mapping and tests required | No |
| O-12 | Reconcile stale requirements/manifest status claims | Preserve sealed manifests and v0.9.3 files; add additive status/traceability overlays rather than rewriting historical artifacts | No |
| O-13 | Complete SEC discovery/ingestion, XBRL, full retrieval/RRF, LangGraph and integrated UI | M1 foundation first; separate scope and acceptance tests | No live ingestion until separately authorized |

## 4. Pull-request dependency and merge sequence

| PR / line | Current role | Dependency / disposition |
|---|---|---|
| #4 / #5 | Initial M1 integration and persistence foundation | Source of current platform contracts; reconcile with PR #19/#20 before merge |
| #17 | IIT/Qdrant authority cleanup, based on PR #5 | Parent of PR #19. Review its config/schema changes together with PR #19/#20; do not treat v2.0.0 as approved solely because PR #17 exists |
| #18 | AMB-08 documentation consolidation on a separate branch based on PR #7 | Its current decision register was reconciled into this branch; do not merge its stale ADR-0004/obsolete register separately |
| #19 | IIT BGE embedding adapter implementation, based on PR #17 | Parent/base of PR #20 |
| #20 | Owner-decision and technical remediation, stacked on PR #19 | Draft PR; CI passed for code commit; independent review required; not merged |
| #9 | M8 skeleton based on older PR #5 contracts/schema | Stale; rebase/reconcile against accepted current contracts after M1 authority chain is stable. Do not blind-merge |
| #11–#16 | Synthetic/offline experiments and UI-related work | Preserve evidence and labels; no live Qdrant conformance claim. UI integration remains separate |

Recommended sequence:
1. Review PR #17's authority/config changes with the archived v1.0.1 and current v2.0.0 proposal.
2. Review/merge PR #19 only after PR #17 base is accepted and embedding adapter contract is reconciled.
3. Review/merge PR #20 after PR #19, because PR #20 is stacked on PR #19 and contains the current owner decisions, AMB-08 register and remediation.
4. Retire or explicitly supersede PR #18 only after confirming its remaining useful content is represented by the reconciled register; do not merge its old branch as-is.
5. Rebase PR #9 and other downstream work only after the canonical contracts and schema are stable.

No PR is merged by this register. Merge order remains subject to independent review, branch ancestry, required checks and formal owner approval of Qdrant v2.0.0.

## 5. Prohibited actions until separately authorized

- Live IIT calls or embedding generation.
- Qdrant collection creation, schema mutation, canary writes, upserts, deletes or rebuilds.
- SEC census/filing ingestion or downloads at scale.
- Supabase bucket creation, live Storage operations, database migrations or production data changes.
- Deployment, production cutover or PR merges.

GitHub source/documentation changes and offline tests are permitted under the owner's existing authorization. This register does not expand authorization for live services or infrastructure.
