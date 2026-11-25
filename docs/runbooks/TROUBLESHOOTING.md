# Troubleshooting

What the visitor sees for each failure, what it means, and what an operator checks. Every error the API returns has
one envelope, `{"error": {"code", "message", "retryable", "retry_after_seconds", "details", "request_id"}}`; the
message is safe to show and never contains a key, host, stack trace, submitted value or upstream body. Quote the
`request_id` (also the `X-Request-ID` header) when asking for support; the server log line carries the same id.

## Failures a visitor can meet

| What the UI shows | Code (HTTP) | Meaning | Operator check |
|---|---|---|---|
| Advisory gate before the first question | `ADVISORY_REQUIRED` (403) | The anonymous session has not accepted the advisory version in force. | None: the visitor accepts it. After changing the advisory version, every session must accept again. |
| Session renewed silently, or "session expired" | `SESSION_EXPIRED` (410) | Missing, unknown, closed or expired session token. The client creates a new session and re-records acceptance once. | `CII_API_SESSION_TTL_HOURS`; local compose generates a new HMAC key on every API restart, which ends all sessions. |
| "That advisory version is no longer current" | `ADVISORY_VERSION_MISMATCH` (400) | The page accepted an old version. | Reload; check `CII_API_ADVISORY_VERSION` matches `config/visitor_advisory.v1.yaml`. |
| "Too many requests" with a wait | `RATE_LIMITED` / `SESSION_RATE_LIMITED` (429, `Retry-After`) | Per-client request limit, or per-session question limit / one active question per session. | `CII_API_REQUESTS_PER_MINUTE`, `CII_API_SESSION_QUESTIONS_PER_HOUR` (A6). Several API processes multiply the in-process limit. |
| "Research is unavailable" with a reason | `SERVICE_UNAVAILABLE` (503) on submit; capabilities show the mode unavailable | Chat, embeddings, Qdrant, the D06 values or the context window are not configured, or no index is serving. | `GET /api/v1/system/status`, `GET /api/v1/capabilities`. |
| "The research run took too long" | Query state `failed`, `GRAPH_DEADLINE_EXCEEDED` | The agent's 90 s run deadline passed (IIT queue wait included). | IIT latency; one active request per shared key. |
| The UI stops waiting | `QUERY_DEADLINE` (client side) | The server's `deadline_seconds` (390 s) passed while polling. | Queue depth (≤ 8 active runs on 2 workers). |
| Answer "not enough evidence" | outcome `abstained`, reason `insufficient_evidence` | Retrieval found no passage covering ≥ 30 % of the question's content terms in the issuers' indexed filings, or the filters excluded every filing. | Correct behaviour, not an outage. Check the issuers are research-ready and indexed. |
| A metric cell is a dash with a reason | cell `not_computable` / `not_meaningful` / `conflict` | The finance engine could not compute it (missing input, zero denominator, conflicting facts); the reason names the code. | Company Facts coverage on the issuer page. |
| "The database is temporarily unavailable" | `STORE_READ_FAILED` (503, retryable) | The database answered with an error or is unreachable. | `/health/ready`; `CII_DATABASE_URL`, `CII_DATABASE_SSL_ROOT_CERT`; the PostgreSQL log. |
| A filing or section "does not exist" | `NOT_FOUND` (404) | Unknown accession for that CIK, an excluded issuer, a section id that is not a stored section of that filing, or another visitor's query. | None. |
| A field is named as invalid | `VALIDATION_ERROR` (422) | The request failed validation; only the field name is returned. | None. |

## Provider failures (operator view)

| Symptom in logs / status | Cause | What to do |
|---|---|---|
| `LLM_HTTP_4XX failure=authentication` | IIT 401: wrong or expired chat key. Not retried. | Rotate `CII_IIT_API_KEY` (the chat key, not the embedding key). |
| `LLM_RATE_LIMITED` / `LLM_HTTP_5XX` with retries | IIT 429/503. Retried after 2, 4 and 8 s, then the run abstains or fails. | Wait; IIT allows one active request per shared key. Do not raise concurrency. |
| `LLM_TLS_ERROR failure=tls` or `ca_bundle_unreadable` | Certificate failure or unreadable CA file. Never bypassed. | Check `CII_IIT_CA_BUNDLE_PATH` (chat: `vm04-ca.crt`) and `CII_IIT_EMBEDDING_CA_BUNDLE_PATH` (embeddings: `vm02-ca.crt`). Never disable verification. |
| Qdrant query errors, research abstains or fails | Qdrant unavailable. Retrieval fails closed: no answer is invented. | Qdrant health (non-mutating `python -m cii.preflight`), `CII_QDRANT_URL`, key. |
| Job `availability_refresh` queued again with `SEC_TIMEOUT` | SEC timed out; the client retried (bounded, ≤ 5 attempts) and the job is rescheduled. The last good availability result is kept. | Visible on the status page (job list). Check SEC reachability; egress must be authorized. |
| Jobs fail with `SEC_EGRESS_LOCK_HELD` | SEC egress is off (default). | Expected until the owner authorizes SEC access. |
| `The public API needs: CII_SESSION_HMAC_KEY` at start | The key is missing. | Set it (≥ 32 random characters). Local compose generates one per run. |
| `Required configuration is missing: CII_SEC_USER_AGENT_ORG` | Required even with SEC egress off. | Compose sets placeholders on `example.invalid`; set the real operator identity before enabling SEC access. |

## Local stack

**`docker compose up` stops at `migrate`.** Read `docker compose logs migrate`. "refusing" means the admin URL is not
the compose `postgres` host or `CII_ENVIRONMENT` is not `local` — by design. A TLS error means the `certs` volume is
stale: `docker compose down --volumes` and start again (this deletes local data).

**PostgreSQL refuses the key file.** `docker/make-local-certs.sh` sets the key to `0600` and uid/gid 70 (the
`postgres:16-alpine` server user). If you swap the image for a Debian-based one, change the owner to 999.

**The UI says "plain http is allowed for localhost only".** The UI accepts an http backend only on loopback. Compose
runs the UI in the API container's network namespace for that reason; elsewhere put the API behind https and set
`CII_UI_CA_BUNDLE_PATH` for a private CA.

**The explorer shows no issuers in the full stack.** Nothing has been discovered: SEC access is off. Use the `demo`
profile, or authorize SEC access and run discovery and availability jobs.

**The explorer shows no issuers in a custom in-memory setup.** The default Domicile filter is "US-domiciled"; without
the US location codes (migration 0016 in PostgreSQL), domicile is unknown and such issuers are excluded until you
choose "Both". The demo backend seeds the same codes for this reason.

### Building behind a TLS-intercepting proxy

Containers neither reach a host-local proxy nor trust its CA. Pass both to the build only (nothing is kept in the
image):

```bash
docker build --network host --build-arg HTTPS_PROXY="$HTTPS_PROXY" \
  --secret id=build_ca,src=/path/to/proxy-ca.pem -f docker/Dockerfile -t cii-local-app:dev .
docker compose up --no-build
```

**Docker Hub answers 429 (rate limit).** Wait, or `docker login`; the compose file needs only `python:3.12-slim` and
`postgres:16-alpine`, both digest-pinned.

## Diagnostics that are safe to share

`GET /health/live`, `GET /health/ready`, `GET /api/v1/system/status` and `GET /api/v1/capabilities` contain no key,
host, certificate or connection string (tested). The logs are redacted JSON; configured secret values are registered
with the redactor and never written.
