# Data retention and logging

Status: **what the code does is stated from the code; what the providers do is UNKNOWN and is marked so.** This document does
not, and must not be used to, claim that visitor data is never collected. ADR-0017 D-01 forbids that claim until the
infrastructure's logging and retention have been verified.

## 1. Headline findings

1. **Retention is not enforced.** The sealed data model (`E_DATA_MODEL.md` section 7) assigns deletion rules to a daily
   `retention_gc` job. Owner decision ADR-0020 (2026-12-01) approves **3 days after last activity** for visitor sessions
   and their associated UI research history (questions, steps and answer evidence). The previously proposed 30-day visitor
   period is superseded. Other categories remain unchanged proposals: SEC request log 30 days, ingestion events and jobs
   90 days, model usage ledger 180 days, and superseded derived artifacts 14 days. The job type exists in the contracts,
   but **the backend has no handler for it** (`cii/app_services/jobs.py`: "Not handled in this phase ... `retention_gc`"),
   and nothing schedules it. Until it exists, records accumulate with no end date, and the approved 3-day visitor-history
   period is not true of the running system. **This blocks public launch.**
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

- [x] Visitor session and associated UI research-history retention is approved at 3 days after last activity (ADR-0020). Other retention categories remain proposals.
- [ ] The mechanism is deployed and **shown to work** on a test database: rows older than the period are gone, rows within it are untouched.
- [ ] A backup rotation deletes dumps older than the period.
- [ ] The advisory's retention statement matches what the system does, and its `verification.retention_policy_approved` flag is set only then.

The owner has approved the visitor-history period in ADR-0020. The enforcement mechanism remains unimplemented and must be reviewed and tested before production cleanup.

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
