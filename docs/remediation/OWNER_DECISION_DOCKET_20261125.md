# CII remediation owner decision docket — 2026-11-25

Status: Owner decisions recorded for D-01 through D-07. Remaining implementation details and formal approval gates are tracked below.
Branch: remediation/consolidated-audit-20261125
Starting point: PR #19 head 1d2eb2bcd6cf7d77cad3a76538e02e30e88f6e7d

## Purpose

Resolve owner-level conflicts found in the consolidated repository audit. Technical defects and documentation/contract reconciliation can proceed independently where they do not depend on these decisions. No live service, database, Qdrant collection, SEC ingestion, embedding generation, migration, or deployment action is authorized by this docket.

## Decision D-01 — Product access model (P1)

Conflicting source directions:
- Sealed v0.9.3 D-22: shared passcode gate and rate limits; no anonymous public URL.
- AMB-08 D12-R product-scope note: publicly accessible anonymous chatbot with no login.

Choose one product-wide rule, or explicitly scope separate environments:
- A. Shared passcode for all internet-accessible deployments; no anonymous public URL. Anonymous access may be allowed only for localhost/private evaluation.
- B. Anonymous public chatbot, no login, with visitor advisory, rate limits, abuse controls and explicit data-handling acceptance.
- C. Different rules by environment (specify production, staging/demo, and local).

Recommendation for safety and consistency: C, with A for production until an explicit public-anonymous risk acceptance is recorded. This is a recommendation, not an applied decision.

Owner answer: B (2026-11-25) — anonymous public chatbot without login, with visitor advisory, rate limits, abuse controls, and explicit data-handling acceptance.

## Decision D-02 — D06 dense-unit design boundaries (P1)

Already owner-directed:
- Dense units derive from canonical chunks.
- Canonical chunks remain citation/evaluation units.
- Dense-unit hits roll up to canonical chunks before chunk-level fusion/dedup.
- Option B multivector/MaxSim is the first conformance candidate.
- No live Qdrant operation or collection write is authorized.

Still open: tokenizer/checkpoint pin, serializer and deterministic identity, accepted token budget, splitting/overlap, table and repeated-header rules, physical Qdrant layout, candidate K, missing-unit/readiness semantics, over-limit handling, score aggregation/unit-count bias, capacity and latency.

Please confirm or amend these proposed defaults:
1. Tokenizer: pin the exact tokenizer artifact/revision belonging to BAAI/bge-small-en-v1.5; record artifact hash and preprocessing version. No floating tokenizer.
2. Token budget: do not set a guessed 500-token limit. Run offline token-count measurements against the pinned tokenizer and choose a hard budget below the documented 512-token service limit with measured safety margin. Owner must approve the resulting numeric budget.
3. Splitting: minimum splitting; preserve existing canonical chunk boundaries when the whole chunk fits. Split only oversized chunks using deterministic sentence/paragraph-aware boundaries; avoid arbitrary truncation.
4. Tables: preserve table header context in every derived table unit; split by row groups; never silently truncate an oversized row/table. Emit a reason-coded unprocessable/over-limit state where no safe split exists.
5. Readiness: a canonical chunk is dense-ready only when every required dense unit has a validated vector and deterministic identity; no partial readiness.
6. Retrieval: roll up unit hits before RRF/dedup; evaluate max-score versus another explicitly specified aggregation and unit-count bias before fixing the score rule.
7. Overflow: fail closed with explicit reason codes; no provider-side silent truncation.
8. Candidate K, physical layout, capacity and latency remain experimental gates, not assumptions.

Owner answer: A (2026-11-25) — approve the proposed D06 dense-unit design defaults (items 1–8). The numeric token budget remains an evidence-based value to be measured using the pinned tokenizer and then documented; do not invent a value or treat the 512-token service limit as the application budget.

## Decision D-03 — Qdrant v2.0.0 scope and authority (P1)

Owner decision: B — there is only one CII environment; v2.0.0 is intended as the common collection contract for that single environment, subject to completion and formal approval.

Important: v1.0.1 remains the approved interim contract until v2.0.0 is completed, owner-approved, and formally takes effect. The selected no-phrase direction is not permission to deploy phrase-disabled collections under unchanged v1.0.1.

Owner answer: B (2026-11-25) — one environment; v2.0.0 is intended as the common collection contract for that environment, subject to completion and formal approval.

## Decision D-04 — Industry research issuer ordering (P2)

Already owner-selected: maximum 12 research-ready issuers with per-issuer quotas. This is distinct from the selected-issuer cap/comparison rule in D-35.

Choose deterministic ordering when more than 12 issuers qualify:
- A. User-selected issuers first (preserving user order), then remaining eligible issuers by most recent qualifying filing date, then CIK ascending.
- B. Tier/eligibility priority first, then filing recency, then CIK ascending.
- C. Filing recency first, then CIK ascending.
- D. Other (specify).

Recommendation: A, because explicit user intent should outrank automatic ranking. Do not use the UI demo's Tier A/date/name fallback unless approved.

Owner answer: A (2026-11-25) — user-selected issuers first, preserving user order; then remaining eligible issuers by most recent qualifying filing date; then CIK ascending.

## Decision D-05 — IIT provider data-handling and region (P2)

Existing owner record accepts IIT BGE service retention/logging and data handling, including retention of submitted text. It does not establish IIT's physical processing region.

Owner decision: D — no geographic processing-region restriction is required for the intended CII workload. The product focuses on public information about US chemical-industry companies and is not intended to collect user data.

Implementation/operating boundary: this decision is not permission to send credentials, secrets, personal data, or accidentally included sensitive content to an inference provider. Continue to minimize prompt content and protect API keys. Do not claim a specific IIT processing region unless independently verified.

Owner answer: D (2026-11-25) — no geographic processing-region restriction for the intended public-data workload. CII focuses on public information about US chemical-industry companies and is not intended to collect user data. This does not authorize sending credentials, secrets, personal data, or accidentally included sensitive content to the provider. Do not claim a specific IIT processing region unless verified.

## Decision D-06 — IIT adapter contract and transport implementation (P2)

Two related discrepancies need a single direction:
- v0.9.3 F contract uses inputs/vectors/dimension and a restricted embedding purpose.
- PR #19 uses texts/embeddings/dimensions and a broader purpose enum.
- ADR-0013 specifies the OpenAI SDK over an explicit HTTPX client; PR #19 uses raw HTTPX.

Choose:
- A. Conform to v0.9.3 and ADR-0013: preserve canonical domain contract names/purpose restrictions and use the OpenAI SDK with an explicit hardened HTTPX transport.
- B. Retain raw HTTPX and current wire/domain shape, and formally amend the architecture contract and ADR-0013 before acceptance.
- C. Other (specify).

Recommendation: A unless a concrete SDK incompatibility is demonstrated. Do not retain two competing public contract shapes.

Owner answer: A (2026-11-25) — conform to the v0.9.3 embedding contract and ADR-0013, retaining canonical domain contract names/purpose restrictions and using the OpenAI SDK with an explicit hardened HTTPX transport.

## Decision D-07 — Object storage provider (P2)

Owner decision: B — use Supabase Storage as the object-storage provider for the single CII environment.

Platform component responsibilities:
- GitHub: source-code repository, versioned configuration, schemas, documentation, and change history. GitHub is not the runtime store for SEC filing artifacts.
- Supabase Postgres: canonical application metadata and relational records, subject to the existing database architecture and security controls.
- Supabase Storage: authoritative object store for original SEC filing artifacts and other immutable source objects, with stable object keys, content hashes, access controls, and retention/integrity rules.
- Qdrant: vector/retrieval index and associated retrieval payloads; not the authoritative store for original filing documents.

Implementation boundary: select Supabase Storage for the provider adapter and document its operational contract. This owner decision does not authorize creating buckets, changing live Supabase configuration, uploading production artifacts, running migrations, or modifying live infrastructure. Those actions remain separately gated.

Owner answer: B (2026-11-25) — GitHub, Qdrant, and Supabase are the intended platform components; Supabase Storage is the selected object-storage provider.
## Technical corrections that do not require owner choice

These may proceed once their exact implementation is independently verified:
- Add required TokenUsage to successful embedding response or make the contract's optionality explicit; add positive-path test.
- Harden preflight against redirects, ambient proxy use and unbounded response bodies; use consistent TLS and credential-redaction policy.
- Correct UnsafeResponse exception classification and add regression tests.
- Enforce content-address SHA-256 in object-store fake and conformance tests.
- Reconcile environment enum/variable names with the architecture.
- Resolve ADR numbering collision (baseline already has ADR-0004; use the next valid unique ADR number and full-path references).
- Correct CI pull-request base filters so the actual integration PRs run.
- Reconcile PR #9 M8 contracts/schema against current PR #5/#19 contracts.
- Correct stale README/status, manifest status and traceability without editing sealed baseline content.
- Carry exact D10 index table and D11 fiscal-year semantics into the approved specification/register.
- Preserve PR #11–#16 experiment evidence with explicit synthetic/offline status; do not overstate it as live Qdrant conformance.
- Reconcile PR #17 and #18 into one authority-consistent documentation line before any merge.

## Acceptance discipline

For every correction:
1. State the source of truth and exact affected files.
2. Add or update focused regression tests.
3. Run targeted tests, then the complete offline suite where practical.
4. Report failures without suppressing or reclassifying them.
5. Keep live service and destructive operations disabled unless separately authorized.
6. Do not merge until PR ancestry, CI, owner decisions, and independent review are all reconciled.

