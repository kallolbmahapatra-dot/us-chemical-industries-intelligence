# Security and privacy report

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · Deliverable 9.

Controls were verified in code and by tests on this branch; nothing was verified on a live host (nothing is deployed). "Verified" below means: a test or a local run on this branch exercised it.

## 1. Application controls

| Control | Implementation | Verification on this branch |
|---|---|---|
| Prompt-injection prevention | Input guard + policy gate (`cii/guardrails/`), strict families (exfiltration, relayed instructions, obfuscation, fabrication), evidence sanitizer before any model call | SEC-T-01: `tests/security/test_sec_t01_injection.py` (40-item corpus, controls, cases 076–080 through the agent) — in the passing suite |
| Secret disclosure | Output guard with canary token and every configured secret value; log redactor registers secret values; settings `repr=False` for secrets | SEC-T-03, `tests/security/test_secret_handling.py` |
| Citation suppression / fabrication | Critic checks V1–V8 and numeric support (V6); the LLM never computes authoritative numbers (deterministic `Decimal` engine) | RES-06, RES-15, `test_citations.py` |
| Exfiltration | No outbound tool; SEC/IIT/Qdrant/object store behind gates; HTTPX guards refuse redirects, bound bodies, disable ambient proxies for providers | `tests/unit/platform/test_httpx_guards.py` |
| Public / internal route isolation | Public API under `/api/v1`; internal `/api/internal/v1` off in staging/production; the start-up guard refuses production with internal routes on (exit 78) | guard tests; **container run: exit 78 reproduced locally** |
| API reachable only through the UI host | In the `web` role the API binds to `127.0.0.1` | entrypoint tests; container smoke `api_not_exposed_on_ui_host: pass` |
| CORS | Explicit origins only; non-loopback `http://` origins refused in production | guard tests |
| Trusted proxy / visitor address | `X-Forwarded-For` ignored unless hops are configured; UI forwards exactly one address; guard checks consistency | entrypoint + guard tests; G6 measurement pending |
| HTTPS / HSTS / headers | UI: HSTS, `frame-ancestors 'none'`, `X-Frame-Options`, `nosniff`, referrer policy; API: deny-all CSP. No script/style CSP for Streamlit (accepted residual risk B-8) | container smoke `ui_security_headers: pass`; `https_certificate` cannot pass locally (no TLS) |
| Request limits | Body size 413, per-client fixed window, request timeout 504, 20 questions/hour per session, one chat request at a time | middleware tests |
| Database least privilege | Roles `cii_migrator`/`cii_worker`/`cii_app`/`cii_eval`, RLS on every table, evaluation tables writable only by `cii_eval` behind 0014 guards | EV-I-02 (127 tests), role tests; new retention test runs as `cii_worker`; heartbeat read as `cii_app` |
| No migration at start-up | Migrations only through the `alembic` role command, operator-run | unchanged |
| Retention | **New:** `retention_gc` handler + daily schedule (see §3) | `tests/integration/test_retention_pg.py` |
| Storage integrity | **New:** `integrity_check` handler (re-hash, quarantine, bounded audit events) | `tests/unit/registry/test_integrity.py` |

## 2. Supply chain and scanning

| Scan | Result on this branch | Where it runs |
|---|---|---|
| Secret scan, history (gitleaks 8.30.1, SHA-256 verified) | **no leaks** | local run + CI `security-scans` |
| Secret scan, working tree of a clean `git archive HEAD` export, run from its root | **no leaks** | local run + CI |
| Dependency audit (`pip-audit 2.10.1`, hash-locked export of `uv.lock`) | **No known vulnerabilities found** | local run + CI |
| Container vulnerability scan | **New CI step** (Trivy 0.58.1 pinned by registry index digest; fails on fixable CRITICAL, lists fixable HIGH). First scan (run 45888388725): 0 CRITICAL, **1 HIGH** — `libzstd1` CVE-2026-124851 in the pinned Debian base, fixed in `1.5.7+dfsg-1+deb13u1`. Fixed in `5fb94f4` (runtime stage upgrades only that package and asserts the version, fail closed). Re-scan (run 45889515852): **0 HIGH, 0 CRITICAL** | CI `production-image` job (the scanner and the Debian mirror are blocked in this build environment) |
| Production image checks | non-root uid 10001; no `.env*`, `*.pem`, `*.key` or tests in the image; guard refusal exit 78; web smoke healthy and clean SIGTERM exit 0 | local run (Docker 29.9.3) + CI |

Note on the working-tree secret scan: run from a directory other than the checkout root, gitleaks reports 6 `generic-api-key` hits in the sealed `architecture-design/*/MANIFEST.sha256.json` files. They are SHA-256 digests, allowlisted by path in `.gitleaks.toml`; the allowlist is path-relative, so the scan must start at the repository root (as CI does).

## 3. Privacy and retention

What the application stores about a visitor is documented from the code in `docs/deployment/DATA_RETENTION_AND_LOGGING.md` §2 (keyed hash of the session token, redacted question text, plan, steps, evidence labels; the network address only as a keyed hash in process memory).

| Item | State |
|---|---|
| Retention mechanism | **Implemented and verified on PostgreSQL** (this session): sealed E §7 periods for logs/events/jobs; visitor records only when `CII_RETENTION_VISITOR_DAYS` is set |
| Visitor period (D-24) | **OPEN.** No default; guard warns `visitor_retention_unset`; the advisory's "proposed 30 days" is still not true of a deployment until the owner approves and sets the period **and** a worker or the daily cron job runs |
| Model usage ledger | Kept (export-before-delete not automated; no visitor identity in it) |
| Stored artifacts GC | Not automated (owner-reviewed purge) |
| Provider logging/retention terms (hosting, Supabase, Qdrant, IIT) | **UNKNOWN.** Must be obtained in writing (B-3). The advisory says these parties "may process" request data and that CII "has not yet verified" it; that wording is accurate and was kept |
| Advisory `verification.*` flags | all `false`; must stay so until the above is done |

**Public launch must not happen while the retention period is unapproved or the provider terms are unknown** (G8). This report does not claim that no visitor data is collected.

## 4. Open security items

| # | Item | Owner action |
|---|---|---|
| S-1 | Edge rate limit and abuse contact (in-process limits do not stop a distributed client) | B-7 |
| S-2 | No script/style CSP on the Streamlit UI | B-8 (accept or add a nonce-capable proxy) |
| S-3 | Public filing views expose full SHA-256 and job summaries where J §8/§9 say admin-only | PD-05 |
| S-4 | Held-out case exposure (process disclosure) | PD-07 (`docs/closeout/m6-m8-20261126/DECISIONS_AND_BLOCKERS.md` §5) |
| S-5 | The `libzstd1` upgrade step must be removed once the pinned base digest carries the fix (otherwise harmless) | bump the base digest in a reviewed change |
