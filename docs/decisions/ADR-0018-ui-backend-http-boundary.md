# ADR-0018 — UI/Backend HTTP Boundary

**Status:** Accepted  
**Decision date:** 2026-11-25  
**Authority:** Project owner direction confirmed during PR #22 remediation  
**Related:** ADR-0017; Phase UI PR #21; `docs/api/cii-api-v1.yaml`; `docs/implementation/API_CONTRACT_ALIGNMENT_UI_V1.md`

## Context

The sealed v0.9.3 architecture describes the UI calling `cii.app_services`. The product implementation requires a separately deployable UI and backend. The Streamlit UI under `app/` imports nothing from `cii` and communicates only through a versioned HTTP API. PR #21 supplied an OpenAPI 3.1 contract and typed UI client. PR #22 supplied a functioning backend API, but its paths, response envelope, session flow and research-answer shape differ from the UI contract.

## Accepted decision

Adopt an additive HTTP boundary and make the UI-proposed API v1 contract the canonical public contract, with the security amendments below.

- Streamlit UI (`app/`) calls the CII FastAPI backend using `docs/api/cii-api-v1.yaml`.
- FastAPI routes are transport adapters over `cii.app_services` and existing typed domain/application contracts. The UI does not import backend modules, access databases, call IIT/Qdrant/Supabase/SEC directly, or hold provider credentials.
- The UI v1 route set, request/response schemas, success envelope, provenance fields, error envelope and typed research-answer shape are canonical for public API v1.
- The backend's currently implemented `/api/v1/*` routes remain an internal implementation surface during transition. A compatibility router must expose the canonical UI contract; do not require the UI to adopt backend-specific shapes.
- API contract changes are versioned, tested against both backend and UI clients, and updated in the canonical OpenAPI document.

### Security amendments to the UI proposal

- The session token is a bearer credential. It must never appear in a URL, path, query parameter, analytics event or ordinary access log.
- Advisory acceptance therefore uses `POST /sessions/current/advisory-acceptance` with the `X-CII-Session` header, not `/sessions/{session_id}/advisory-acceptance`.
- Research submission uses `202 Accepted` followed by bounded polling as the primary v1 flow. SSE may remain an optional backend extension; it is not required of the UI.
- Validation errors remain HTTP 422. Error details must be allowlisted and must not echo submitted values or upstream responses.

### Decisions intentionally not bundled into this ADR

- **A3:** `capex_to_revenue_fy` is not approved or exposed until its formula, period basis, units, denominator rules and provenance requirements are explicitly defined.
- **A4:** comparison thresholds and foreign-exchange policy remain owner decisions. The API may return comparability status and reasons, but the backend must not invent unapproved numeric thresholds.
- **A6:** session TTL and rate-limit values/scope remain owner decisions. The API exposes the applicable limits and retry metadata; implementation defaults must remain configurable and documented.
- **A5:** the visitor advisory remains draft until provider logging, retention and processor-sharing statements are verified.
- **A7:** section excerpts must be bounded and tied to a real stored section identifier; never fabricate a section ID.

## Rationale

The UI contract already has a typed client, mock backend, contract tests and complete page integration. Making it canonical minimizes duplicated interface work and prevents the backend's implementation details from leaking into the UI. The security amendment prevents a bearer session token from appearing in URL logs while preserving the intended two-step advisory flow.

## Consequences and implementation follow-up

1. `docs/api/cii-api-v1.yaml` is the canonical public v1 contract. Its session-acceptance path includes the security amendment above.
2. PR #22 must add a compatibility router and missing read views over existing application services; it must not rewrite domain logic to fit UI presentation.
3. PR #21 must update its route table, generated OpenAPI snapshot, client/mock tests and README to the amended session path before integration.
4. Add contract-conformance tests that validate the actual backend responses against the canonical OpenAPI schemas, plus a UI client test against the backend.
5. Keep sealed v0.9.3 documents unchanged. This ADR is additive and does not rewrite the prior architecture baseline.
6. Do not merge either PR until the contract implementation and required CI/security checks are green.

## Approval

Accepted as the project direction by the owner's explicit instruction to resolve the API contract direction while remediating PR #22. This accepts the HTTP boundary and public contract baseline only; it does not approve the separate A3, A4, A6, privacy or live-operation decisions.
