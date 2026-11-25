# ADR-0018 — UI/Backend HTTP Boundary

**Status:** Proposed recommendation; owner approval pending  
**Date:** 2026-11-25  
**Authority:** Project owner  
**Related:** ADR-0017; Phase UI PR #21; `docs/api/cii-api-v1.yaml`

## Context

The sealed v0.9.3 architecture describes the UI calling `cii.app_services`. The owner-directed implementation brief requires a separately deployable UI and backend. Phase UI therefore created a Streamlit application under `app/` that imports nothing from `cii` and communicates only through a versioned HTTP API.

## Decision proposed

Adopt an additive HTTP boundary:
- Streamlit UI (`app/`) calls the CII FastAPI backend using `docs/api/cii-api-v1.yaml`.
- The FastAPI backend implements HTTP routes as transport adapters over `cii.app_services` and existing typed domain/application contracts.
- UI does not import backend modules, access databases, call IIT/Qdrant/Supabase/SEC directly, or hold provider credentials.
- API contract is generated/validated from a canonical source; the backend owner must confirm or amend the UI-proposed v1.0.0 contract and coordinate updates with UI branch.
- Preserve sealed v0.9.3 documents. This ADR does not rewrite the prior architecture baseline.

## Rationale

This retains application-service layering while allowing the UI and backend to be independently tested, secured, deployed and scaled. It makes the transport boundary explicit without duplicating domain logic in Streamlit.

## Consequences

- UI and backend agree on OpenAPI routes, schemas, error envelope, provenance and session behavior.
- Backend route handlers should be thin and delegate to application services.
- Contract changes require coordinated model/schema regeneration, tests and versioning.
- Mock UI backend remains synthetic and must not be mistaken for the product API.
- Public API responses must not expose credentials, provider endpoints, internal hostnames or sensitive configuration.

## Owner approval requested

Approve the HTTP boundary as the product architecture, or specify another boundary. Until approved, treat this ADR and the UI contract as proposed. The backend may implement behind an adapter but must record any deviation and request owner input for material trade-offs.
