# Data retention and logging

Status: **what the code does is stated from the code; what the providers do is UNKNOWN and is marked so.** This document does
not, and must not be used to, claim that visitor data is never collected. ADR-0017 D-01 forbids that claim until the
infrastructure's logging and retention have been verified.

## 1. Headline findings

1. **Retention is implemented; the visitor period still needs owner decision D-24.** (Updated 2026-11-26, branch
   `claude/awesome-bell-hchifv`; the previous text said no handler existed.) The worker now has a `retention_gc` handler
   (`cii/platform/retention.py`, wired in `cii/app_services/jobs.py`) and schedules it daily at 07:00 ET
   (`cii/platform/jobs/scheduler.py`, idempotency key `retention_gc:<date>`). Each run records one `ingestion_event(stage = gc)`
   per rule with counts only, and is idempotent. Applied: `sec_request_log` 30 days, `ingestion_event` 90 days (the latest event
   per corpus filing and stage is kept), terminal `ingestion_job` 90 days (jobs still named by a `discovery_run` are kept), and
   visitor sessions with their questions, steps and answer evidence **only when `CII_RETENTION_VISITOR_DAYS` is set**. That
   variable has no default because D-24 is open; while it is unset the run records `visitor_period_not_configured`, deletes no
   visitor record, and the start-up guard warns `visitor_retention_unset`. Not executed by the job (reported each run): the model
   usage ledger (E §7 requires the daily view to be exported to reports first; the export is not automated; the ledger holds no
   visitor identity) and stored-artifact GC (needs object-store write authorization and an owner-reviewed purge). Verified on
   PostgreSQL 16 as `cii_worker` (`tests/integration/test_retention_pg.py`). **Launch remains blocked until the owner approves the
   D-24 period, it is set, and a worker runs** (the single-web-service plan has no worker: see `DEPLOYMENT_GUIDE.md`).
2. **Provider logging and retention are unverified** for the hosting platform, Supabase, Qdrant Cloud and the IIT services.
3. **Backups copy visitor records** and so carry the same retention duty (`BACKUP_AND_RECOVERY.md`).

## 2. What the application stores about a visitor (from the code and schema)

| Data | Where | Notes |
|---|---|---|
| A keyed hash of the visitor's random session token (`anon:` + HMAC-SHA256 with the server key) | `cii.chat_session.user_ref` (`anon:<hmac>`) | the token is never stored; the hash cannot be reversed without `CII_SESSION_HMAC_KEY` |
| The visitor's question, **redacted** (e-mail addresses, telephone numbers, card-like numbers, network addresses masked) | `cii.query_run.query_text_redacted` | the column comment says "NULL after retention expiry"; the redaction cannot detect every kind of sensitive text |
| SHA-256 of the question, scope filters, the validated plan, status, model id, prompt versions | `cii.query_run` | no free-form model reasoning |
| Steps, tool-call summaries, evidence labels, citations and quote excerpts (at most 300 characters) | `cii.query_step`, `cii.answer_evidence` | |
| Advisory acceptance and the version accepted | session record | |
| Network address | **not stored**: a keyed hash of it is held **in process memory** for rate limiting (`ClientKeyer`), lost on restart | the UI forwards the address to the API in an `X-Forwarded-For` header over loopback; neither process writes it down |

Nothing here is collected beyond what the advisory lists (`config/visitor_advisory.v1.yaml`): that file is the visitor-facing
statement and carries `verification` flags that are all `false`.

## 3. What the application logs

| Log | Content | Where it goes |
|---|---|---|
| API application log | redacted JSON on stderr; every configured secret value is registered with the redactor; keys such as prompts, messages and history are redacted by name | the platform's log stream |
| API access log | **off** (`access_log=False`): it would hold addresses and query strings | none |
| UI (Streamlit) log | start-up banner and warnings; no request log of visitor addresses. `CII_UI_DIAGNOSE_FORWARDED_FOR` (off by default) logs a **count** of header entries, never an address | the platform's log stream |
| Start-up guard | findings by variable name, never by value | the platform's log stream |
| Worker log | job types and outcomes, no payload bodies | the platform's log stream |

## 4. What the infrastructure logs (UNVERIFIED: the owner must obtain each answer)

| Party | Likely processes (to confirm) | Question to answer in writing |
|---|---|---|
| Hosting platform and its edge | request logs with client IP, path, status, user agent | What is recorded, for how long, can it be shortened or disabled, who can read it? |
| Supabase | connection and query logs; backups | Log retention; backup retention; location of data |
| Qdrant Cloud | request metadata | Whether search vectors/terms are logged and for how long |
| IIT inference services | requests (the question and filing excerpts are sent, by design) | Whether prompts and completions are logged or kept, by whom, for how long |
| SEC | public filings; CII's requests carry the User-Agent contact | nothing about visitors is sent |

Until these are answered, the visitor advisory says only that these parties "may process" the network address and request details
and that CII "has not yet verified" it. That wording is accurate and is kept.

## 5. Retention: what must exist before launch (owner decisions D-1 and D-2)

Two ways to enforce a retention period; the owner chooses one and the choice is recorded as an ADR.

| Option | What | Effort | Risk |
|---|---|---|---|
| **A (recommended)** | Implement the `retention_gc` handler as designed (a reviewed backend change with tests) and schedule it daily; deploy the worker | a backend change plus the worker's cost | follows the sealed design; also covers logs, ledgers and derived artifacts |
| **B (interim)** | A reviewed, owner-approved SQL statement run on a schedule (for example Supabase's scheduled jobs) that redacts or deletes only visitor records past the approved period | small | not the sealed design; covers visitor data only; must be kept in step with the schema |

Whichever is chosen, before launch:

- [ ] The retention period is approved (the sealed proposal is 30 days after last activity; D-24 is open).
- [ ] The mechanism is deployed and **shown to work** on a test database: rows older than the period are gone, rows within it are untouched.
- [ ] A backup rotation deletes dumps older than the period.
- [ ] The advisory's retention statement matches what the system does, and its `verification.retention_policy_approved` flag is set only then.

Option A's handler now exists (see §1). What remains an owner decision is the period (D-24) and running a worker: the job is
enqueued and executed by `python -m cii.cli.worker` (or `python -m cii.cli.worker --once` from a daily scheduled job), so a
deployment without any worker process enforces nothing.

## 6. Platform log retention: actions for the operator

- [ ] Find the platform's log retention and whether request logs can be shortened. Record it here: ______.
- [ ] If the platform's logs include client addresses, say so in the advisory (it already says providers may).
- [ ] Limit who can read the logs; remove access when people leave.
- [ ] Do not ship logs to a third party without adding it to the advisory's processor list.

## 7. Wording rules for the advisory (until verification is done)

* Do **not** say "no data is collected", "we never store", or "anonymous" without the qualifications already in the file.
* Do say what the code does (questions stored in redacted form, linked to an anonymous session; address used in memory only).
* Do say that hosting, database, retrieval and model providers may process addresses and request details and that retention
  has not been verified, **until it has**.
