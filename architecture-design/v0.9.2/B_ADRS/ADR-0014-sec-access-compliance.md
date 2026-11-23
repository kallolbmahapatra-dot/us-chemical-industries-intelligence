# ADR-0014: SEC Access Compliance — Single Egress, Global Rate Limit, Caching, Back-off

**Status:** Proposed (2026-11-23) · **Relates to:** Spec §7.3, master prompt §6 · **Decisions:** D-32

## Context

SEC's published rules **[C]**: maximum 10 requests per second regardless of the number of machines; excess traffic may be limited until the rate stays below the threshold for 10 minutes; automated tools must declare a User-Agent such as "Sample Company Name AdminContact@<domain>"; `Accept-Encoding: gzip, deflate` recommended; download only what is needed. The spec forbids parallel workers that collectively exceed the limit and relying on a library's rate-limit claims.

## Decision

1. **Single SEC egress process**: only the `worker` process may call SEC. At start-up it acquires the PostgreSQL session-level advisory lock `pg_try_advisory_lock(hashtext('cii.sec_egress'))`. Without the lock, the SEC client refuses every request (`SEC_EGRESS_LOCK_HELD`). CLI commands that need SEC enqueue jobs or run inside the worker; development scripts acquire the same lock.
2. **Global token bucket** in the SEC client: default **5 requests/second**, burst 5; configuration above **9** is rejected at start-up; the limiter is shared by all threads of the process (concurrency ≤ 2 in-flight requests).
3. **Headers**: `User-Agent: "<CII_SEC_UA_ORG> <CII_SEC_UA_EMAIL>"` from configuration — the application refuses to start the worker if either part is missing or the e-mail is syntactically invalid (D-32); `Accept-Encoding: gzip, deflate`; no cookies; `Host` set by the client.
4. **Host allowlist**: `www.sec.gov`, `data.sec.gov`. URLs are built only by `cii.sec.urls` from validated CIK, accession and document-name components; no user-supplied URL is ever fetched.
5. **Caching**:
   * Archive documents (per accession) are immutable except for post-acceptance corrections: never re-downloaded once stored, except by an explicit integrity check;
   * API JSON (submissions, Company Facts) is cached as snapshot artifacts with a TTL (default 12 h for submissions, 24 h for Company Facts) and conditional requests (`If-None-Match` / `If-Modified-Since`) when the previous response supplied ETag/Last-Modified — used opportunistically, not relied upon;
   * Bulk ZIP: downloaded at most once per discovery run.
6. **Retry and back-off**: retry on 429, 5xx, timeouts and connection errors with exponential back-off and full jitter (base 1 s, factor 2, cap 60 s, max 5 attempts); honour `Retry-After` if present; no retry on 404 or other 4xx except 429.
7. **Circuit breaker**: two 429 responses, or a 403 response, within 60 s open a **global** breaker for 10 minutes (matching SEC's stated cool-down) during which all SEC jobs are re-queued; the event is logged and visible on the admin page.
8. **Limits**: connect timeout 10 s, read timeout 60 s; maximum response sizes: documents 50 MB, API JSON 100 MB, bulk ZIP 5 GB streamed to disk (all configurable); larger → `SEC_TOO_LARGE`.
9. **Request log**: every request (URL without secrets, purpose, status, bytes, duration, attempt, cache outcome, job ID) is written to `sec_request_log` (30-day retention).

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Per-process limiter only | Cannot guarantee the global limit if two processes run. |
| Distributed limiter in Redis | Adds infrastructure; single egress process is simpler and sufficient. |
| Running at 9–10 req/s | No headroom for clock skew or concurrent manual browsing from the same IP; 5 req/s is ample for CII's volume. |

## Consequences

* Positive: compliance is structural, not a convention.
* Negative: SEC throughput capped at 5 req/s (sufficient: an availability pass over N issuers needs about 2–4 N requests).
* Operational rule: no other automated SEC client may run from the same egress IP during CII jobs (A-14).

## Verification

* Unit test with a fake clock: sustained rate ≤ configured rate over 1,000 requests; burst ≤ bucket size.
* Integration test: second worker cannot obtain the lock and makes zero requests.
* M1 preflight: one live request with the configured User-Agent; measured rate ≤ 5 req/s.
