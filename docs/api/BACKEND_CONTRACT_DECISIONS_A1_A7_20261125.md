# Backend Contract Decision Register — A1 to A7

**Status:** Proposed defaults for backend implementation; owner approval pending  
**Date:** 2026-11-25  
**Source:** UI Phase PR #21, `docs/api/README.md`  
**Contract:** `docs/api/cii-api-v1.yaml`

The UI contract v1.0.0 is a proposed baseline, not yet mutually agreed. This register gives the backend implementation team explicit recommendations. The backend must not silently treat these as owner-approved where an owner decision is still required.

| ID | Topic | Proposed implementation baseline | Owner confirmation |
|---|---|---|---|
| A1 | Research progress transport | HTTP 202 accepted + bounded GET polling; also permit synchronous 200 completion. Poll interval/deadline are server-declared. No SSE in v1.0. | Ask owner only if streaming materially changes expected UX or job architecture. |
| A2 | Issuer cap/order | Backend enforces maximum 12 research-ready issuers; preserve user selection order, then latest qualifying filing date, then CIK ascending. Return effective selection, user-selected, added-by-recency, excluded reasons and cap. | This is already consistent with ADR-0017 D-04 and should be treated as decided. |
| A3 | `capex_to_revenue_fy` | Include only after defining exact numerator/denominator, sign convention, currency/unit compatibility, fiscal-period matching, missing/conflicting fact behavior and metric catalogue entry. Otherwise return not-computable until definition is accepted. | Confirm metric definition with owner before exposing as supported. |
| A4 | Comparison thresholds | Backend owns comparability. Initial proposal: <=45 days period spread considered aligned; >45 and <=120 days considered comparable with warning; >120 days not directly comparable. Mixed currencies are not comparable unless converted using an explicit, cited FX method. Values are configurable/versioned, not UI constants. | Obtain owner approval of the proposed numerical thresholds and FX policy. |
| A5 | Visitor advisory and retention | Advisory is backend-owned. Keep status=draft until actual logging, session retention, infrastructure metadata, prompt handling and processor sharing are documented and verified. Do not make public production release with a draft notice. | Owner approves final public wording only after verified operational facts exist. |
| A6 | Session lifetime and rate limit | Opaque random anonymous session ID; explicit configurable TTL; advisory acceptance bound to session+version; rate limiting across session and network/IP signal where lawful/available; do not persist question text or visitor identity in aggregate activity. Document actual proxy/log retention. | Ask owner to approve specific session TTL, rate limits and retention schedule before public release. |
| A7 | Section excerpt locator | Keep section_id required for the section-excerpt endpoint. Citation without section_id remains a valid citation if it has another stable locator and a bounded excerpt; do not synthesize a section ID. | No further owner decision expected unless product requires full-document text retrieval. |

## Contract invariants

- The backend owns issuer research-readiness, issuer ordering, financial calculations, comparability, advisory content, citation verification and effective context.
- UI only formats values and displays backend results; no financial arithmetic in Streamlit.
- Decimal values are strings; missing/non-computable values are null with reason.
- Responses use the UI-defined success envelope and typed error envelope, or the backend proposes a versioned compatible alternative.
- No secrets, provider URLs, certificates, connection strings, internal hostnames or administrative controls in public responses.
- SEC URLs are only provided after host, CIK and accession validation.
- Research requests are not retried automatically after submission because they are non-idempotent.
- Qwen concurrency is serialized behind a shared one-request queue; UI polling cannot issue new inference work.
- UI contract tests should validate representative backend responses before the integration phase.

## Instructions to backend implementer

Use `docs/api/cii-api-v1.yaml` as the proposed baseline. Implement a compatibility layer and document deviations. If a change affects route paths, field semantics, session handling, errors, provenance or financial values, coordinate with the UI branch and update the contract plus mock conformance tests. Ask the owner for A3, A4, A5, A6 or any other material unresolved product decision; continue all independent implementation meanwhile.
