# CII public HTTP API v1

**Status: approved canonical contract.** The public UI/backend boundary is accepted by ADR-0018. The canonical OpenAPI 3.1 document is `cii-api-v1.yaml`.

## Ownership and change process

- The OpenAPI document in this backend branch is the canonical public contract for integration.
- The UI branch owns its typed route/model source and generated snapshot; it must be updated to match the accepted contract before PR #21 and PR #22 are integrated.
- The backend implements the contract through thin FastAPI transport adapters over `cii.app_services` and existing domain/application services.
- Every change must update the OpenAPI document, UI models/client/mock, backend response models/routes and contract-conformance tests in the same coordinated change.
- Do not change sealed v0.9.3 architecture files to describe the additive HTTP boundary.

## Contract rules

1. **Success envelope:** `meta` plus `data`. Metadata carries API version, request ID, provenance, timestamps, notice and rate-limit information.
2. **Evidence and values:** monetary and financial values are decimal strings; missing values remain null with explicit reasons. Research facts require validated citations. Model interpretation remains distinguishable from filing facts and deterministic calculations.
3. **Issuer scope:** backend enforces the maximum of 12 and D-04 ordering (user selection order, then most recent qualifying filing date, then CIK ascending).
4. **Research flow:** `POST /research/queries` returns 202; the UI polls `GET /research/queries/{query_id}` within the documented bounds. SSE is an optional extension, not a v1 requirement.
5. **Session security:** the opaque session token is a bearer credential. It is sent only in `X-CII-Session`; never put it in a URL, path, query string or logs. Advisory acceptance is `POST /sessions/current/advisory-acceptance`.
6. **Errors:** use the documented error envelope, safe bounded messages and HTTP 429 with `Retry-After`. Never echo credentials, submitted secret values, stack traces or upstream response bodies.
7. **No direct provider access:** the UI never receives provider credentials, provider URLs or administrative settings.

## Explicitly unresolved product values

The API direction is settled; these values are not silently inferred:

- **A3:** the `capex_to_revenue_fy` metric remains unavailable until its formula and period/unit rules are approved.
- **A4:** numeric comparison thresholds and FX policy remain pending owner decision. The backend must not invent them.
- **A6:** session TTL and rate-limit scope/values remain configurable and pending owner decision.
- **A5:** visitor advisory remains draft until provider logging, retention and processor-sharing details are verified.
- **A7:** section excerpts must use a real section identifier and be bounded; never fabricate identifiers.

## Implementation status

The backend's existing API routes are an internal implementation surface during the transition. The canonical UI contract compatibility router, missing dashboard/facets/filing views and section-excerpt/series endpoints remain implementation work. PR #21 must update its route source, generated OpenAPI snapshot and tests to the accepted session security amendment.
