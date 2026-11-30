# Data retention and logging

Status: **what the code does is stated from the code; what the providers do is UNKNOWN and is marked so.** This document does
not, and must not be used to, claim that visitor data is never collected. ADR-0017 D-01 forbids that claim until the
infrastructure's logging and retention have been verified.

## 1. Headline findings

1. **The 3-day visitor policy is approved, but production enforcement is not deployed.** ADR-0020 approves
   deletion of visitor sessions and associated UI research history after 3 days of inactivity. The feature branch
   now contains a bounded PostgreSQL cleanup service, a worker handler, and an operator CLI. The CLI defaults to
   SELECT-only preview; deletion requires `--apply` plus an exact confirmation phrase. The feature is not merged
   or deployed, and no production cleanup has run. Render's current Free service has no background worker or cron
   resource; therefore automatic daily execution is not configured. Do not add a paid resource or keep-awake monitor
   to work around that limitation. Other categories remain proposals: SEC request log 30 days, ingestion events/jobs
   90 days, model usage ledger 180 days, and superseded derived artifacts 14 days.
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

## 5. Retention: approved visitor-history policy and implementation status

ADR-0020 approves **3 days after last activity** for visitor sessions and associated UI research history only:
`chat_session`, UI-origin `query_run`, and their `query_step` / `answer_evidence` children.

The current hardening branch implements:

- `PostgresVisitorRetentionStore`: bounded batches (default 100, maximum 1,000), restartable transactions, run-first deletion, and cascade removal of steps/evidence.
- Protection for running UI requests and evaluation-linked runs. Non-UI history, issuer/filing/fact records, canonical chunks and source artifacts are out of scope.
- `VisitorRetentionService`: fixed three-day cutoff. Dry-run is SELECT-only and writes no audit event. Apply records counts in a `gc` event.
- `python -m cii.cli.retention`: preview by default. Apply requires `--apply --confirm "DELETE VISITOR HISTORY OLDER THAN 3 DAYS"`.
- `retention_gc` worker handler: job payload defaults to dry-run.

**Execution limitation:** no automatic scheduler is configured. Render Free has no worker or cron resource, and the current deployment must not be kept awake with monitoring traffic. The operator CLI can be run from an approved environment with the worker database role. An automated daily trigger remains a separate operational gap.

Before production cleanup:

- [x] Owner approval: 3-day visitor-history period (ADR-0020).
- [ ] CI passes the disposable-PostgreSQL tests for cutoff, protected records, cascade deletion, batch restartability and idempotence.
- [ ] Operator reviews a production dry-run count report before the first apply.
- [ ] Backup retention is separately reconciled with the same 3-day policy; provider-managed backup/log retention remains unverified.
- [ ] Visitor advisory wording and its verification flag are updated only after the deployed mechanism and provider/backup retention are verified.

No production records have been deleted by this change.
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
