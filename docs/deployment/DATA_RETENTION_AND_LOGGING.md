# Data retention and logging

Status: **what the code does is stated from the code; what the providers do is UNKNOWN and is marked so.** This document does
not, and must not be used to, claim that visitor data is never collected. ADR-0017 D-01 forbids that claim until the
infrastructure's logging and retention have been verified.

## 1. Headline findings

1. **The 3-day visitor policy is approved, but production enforcement is not deployed.** ADR-0020 approves
   deletion of visitor sessions and associated UI research history after 3 days of inactivity. `main` contains a
   bounded PostgreSQL cleanup service, a worker handler, and an operator CLI (PR #42, merge commit `68497f6`,
   2026-12-01). The CLI defaults to SELECT-only preview; deletion requires `--apply` plus an exact confirmation
   phrase. The feature is merged but **not deployed**: production runs `43322c9` from `claude/zen-pascal-ay5u12`,
   which predates PR #42; migration 0019 is not applied, and no production preview or cleanup has run. Render's
   current Free service has no background worker or cron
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

`main` implements (merged in PR #42; source of truth: `cii/platform/retention.py`):

- **Eligibility, identical for preview and apply.** A session is eligible when it is anonymous (`user_ref` starts with `anon:`), `last_active_at <= cutoff` (run start minus 3 days) and none of its query runs is protected: a non-UI run, a running run, a run created or completed after the cutoff, an evaluation-linked run, or a run referenced by `evaluation_result` or by `model_usage_ledger`. A protected session is retained whole. A UI run is deleted only with an eligible session; **UI runs without a session (`session_id IS NULL`) are out of scope and never deleted** (ADR-0020 covers history associated with a qualifying session).
- **No out-of-scope row is deleted or rewritten.** The foreign keys into the deleted tables are: `query_step` and `answer_evidence` (cascade; in scope), `evaluation_result` (no action; its runs are protected), `model_usage_ledger.query_run_id` (`ON DELETE SET NULL`; its runs are protected, because ADR-0020 leaves the ledger unchanged) and `query_run.session_id` (`ON DELETE SET NULL`; a session is deleted only when no query run references it). The application writes no ledger rows today, so the ledger rule costs nothing now; if a future writer links UI runs to the ledger, those sessions are retained and show up in `retained_sessions` until the owner decides the ledger's own retention.
- **Least privilege.** The job runs as `cii_worker`. That role cannot see evaluation-linked runs (row-level security) or `evaluation_result` (no privilege), so the protection check is the `SECURITY DEFINER` function `cii.visitor_retention_session_protected(uuid)` of **migration 0019**, executable by `cii_worker` only; the migration refuses to finish unless the function's owner also owns the tables it reads. **Migration 0019 must be applied (with the usual backup, rehearsal and owner approval) before the job can run; without it every run fails closed** (the function does not exist).
- **Bounded, concurrency-safe batches of whole sessions** (default 100, maximum 1,000 sessions and runs per transaction): lock eligible sessions `FOR UPDATE SKIP LOCKED`, re-check them under the lock, choose the sessions whose runs fit in the batch (whole sessions, in order; the first is always taken, so a session with more runs than the batch size gets a batch of its own), lock every UI run of the chosen sessions (`SKIP LOCKED`), re-check those sessions once more (with the runs locked, no new evaluation or ledger reference can be added), then delete each session together with all of its runs (steps and evidence cascade). **A session and its history are deleted in one transaction or not at all**: a session with a run the batch could not lock is left untouched, runs included, for a later run, and a batch that deleted a session's runs but could not delete the session raises and rolls back. So a session that is kept (it became active or protected in the meantime, or the run stopped part-way) never has part of its history missing. A session a visitor is touching is skipped, and once that update has committed the session is recent and is kept. A visitor request that arrives while a batch holds its session waits on its activity update; if the batch deletes the session, the update matches no row, the session repository reports it and the request is refused as an invalid session (401 `SESSION_INVALID` on the internal routes, 410 `SESSION_EXPIRED` on the public API) before any research run starts, any model is called or anything is stored. If the batch rolls back, the request proceeds on the surviving session. A query run also cannot be inserted for a deleted session (foreign key), so no orphan run can exist.
- **Audit in the same transaction.** Each batch writes its `gc` event (counts, cutoff, policy, batch number, job id; no visitor content) in the transaction that deletes; if the audit write fails the batch rolls back. A summary event follows the last batch (with `batches` and `retained_chat_session`); if it fails the run raises, while committed batches keep their own events. A run is identified by `job_id` and `cutoff` (batch numbers restart at 1 on every run). Dry-run is SELECT-only, inside a `READ ONLY` transaction, and writes nothing. Every batch pins `READ COMMITTED`, so a database or role default cannot change the locking semantics.
- **Retained sessions are reported.** Preview and apply report `retained_sessions`: anonymous sessions past the cutoff kept because they are protected or still in use. Non-zero means some visitor history is held longer than 3 days (for example behind a run left `running` by a crash; there is no sweeper for those, and changing that would be a new rule needing owner approval).
- **Sessions a run could not take are reported too.** An apply run reports `pending_sessions` (`pending_chat_session` in its summary event): sessions that were still eligible when it ended, because another transaction held the session row or one of its runs while the run was there. They are left whole and the next run takes them. After a run, `retained_sessions` plus `pending_sessions` is every anonymous session past the cutoff that still exists; "deleted N, retained 0" alone does not mean nothing older than 3 days is left.
- `python -m cii.cli.retention`: preview by default. Apply requires `--apply --confirm "DELETE VISITOR HISTORY OLDER THAN 3 DAYS"`. Invalid confirmation or batch size is refused before the application connects to anything. Errors print only the exception type; a failed apply also says that committed batches stay deleted with their own audit events and that a rerun is safe.
- `retention_gc` worker handler: an omitted `dry_run` is a preview; deletion needs the JSON boolean `"dry_run": false` in the stored payload. Any other value the payload model accepts (`0`, `"false"`, `"no"`) is a preview as well. Nothing enqueues this job automatically, and the web role cannot enqueue it (row-level security). The payload model's own default is still `false` (the sealed contract is unchanged), so code that enqueues this job must spell the flag out; the handler does not rely on the default.

| State | Status |
|---|---|
| Implemented in source | yes (`main`) |
| Tested on disposable PostgreSQL as `cii_worker` | yes (`tests/integration/test_visitor_retention_pg.py`; the visitor-request race on two connections in `tests/integration/test_visitor_retention_race_pg.py`). CI runs them on PostgreSQL 16 (run `46702988477`, PR #42 head `de5a36d`); production reports PostgreSQL 17.12, which PR #44 adds to CI |
| Merged into `main` | yes (PR #42, `68497f6`, 2026-12-01) |
| In the deployed code | no (production runs `43322c9`, which predates PR #42) |
| Migration 0019 applied to production | no |
| Deployed / enabled in production | no (no worker or scheduler exists on Render Free) |
| Executed against production data | **never** |

**Known limitations (accepted for review, not hidden):**

- Preview and apply each compute their cutoff from their own start time; an apply run later than the reviewed preview can delete sessions that became eligible in between (all of them still past 3 days).
- With `CII_API_SESSION_TTL_HOURS` above 72, a visitor whose session a batch deletes while their request waits is told that the session is no longer valid and must start a new one; the request does nothing else. With the default 24 hours an eligible session's token is already refused, so this cannot happen. The research agent itself still returns an answer when its run row cannot be stored (its existing contract, unchanged here); the session gate is what stops a request for a deleted session before the agent is reached.
- **Clock skew: an apply fails closed (in source; not deployed and never run against production).** The cutoff is still computed once per run from the clock of the machine that runs the job, and `last_active_at` from the web service's clock, so a job clock running ahead by X would move the cutoff forward by X. Every deleting transaction therefore first reads the database clock (`clock_timestamp()`) on its own connection, before it locks anything, and refuses with `RetentionClockSkewError` when the job machine's clock differs from it by more than 60 seconds in either direction, or when the run's cutoff is more than 60 seconds later than the database's own "now minus 3 days". The refusing transaction deletes nothing and writes no audit event: a refusal in the first batch leaves the database untouched; one later in a run (a clock stepped mid-run) keeps the batches already committed, each with its audit event, and writes no run summary. The CLI exits 1 and says which of the two happened; a worker job fails without retry. Preview and apply report `clock_skew_seconds` (job clock minus database clock; positive means the machine is ahead) and `max_clock_skew_seconds`; a preview never refuses, and the CLI prints a warning when an apply from that machine would. The cutoff is checked against the database clock rather than taken from it: the database clock does not write `last_active_at` either, the check bounds the difference to 60 seconds, and the cutoff stays one fixed value per run, which the batch re-checks and each audit event's `cutoff` rely on. Not covered: the web service's clock; a web clock running behind writes `last_active_at` early and makes a session look idle for longer than it is.
- An evaluation result or ledger row cannot be added for a run while a batch holds it locked; one committed between the session re-check and the run lock is caught by the second re-check (tested). One still being written when the batch reaches the run (not committed) makes the batch leave that whole session for a later run (tested).
- A batch holds at most the batch size in runs, except that one session's runs are never split: a session with more runs than the batch size is deleted in a single transaction of its own size.
- Each batch scans `chat_session` (no index on `last_active_at`) and calls the protection function per candidate. At the current scale this is cheap; at a much larger scale a statement timeout would fail the run closed. `model_usage_ledger.query_run_id` and `evaluation_result.query_run_id` have no index either, which costs nothing while the ledger is empty and would slow the function once a ledger writer exists.
- Batches are taken in a fixed order and a batch error ends the run. A session whose deletion fails every time (for example one so large that its transaction exceeds the statement timeout) would stop every run at the same place until it is dealt with by hand.
- The protection function is correct only while its owner is exempt from row-level security on the tables it reads. Migration 0019 checks that once, when it is applied. Any later DDL that changes the owner of `query_run`, `evaluation_result` or `model_usage_ledger`, or sets `FORCE ROW LEVEL SECURITY` on them, must re-check it first: the function would then see fewer rows and report a protected session as unprotected.
- Anything that runs the job worker runs queued `retention_gc` jobs: `python -m cii.cli.worker` (the image's `worker` role; not deployed on Render Free) and the unused job-drain helper `_drain_jobs` in `cii/deploy/bootstrap_role.py`. Such a job deletes only with `"dry_run": false`. **Before a worker is ever started against production, check `cii.ingestion_job` for queued `retention_gc` rows**: this has not been checked, and a queued row with `"dry_run": false` would be applied by the first worker that leases it.

**Execution limitation:** no automatic scheduler is configured. Render Free has no worker or cron resource, and the current deployment must not be kept awake with monitoring traffic. The operator CLI can be run from an approved environment with the worker database role. An automated daily trigger remains a separate operational gap.

**What the operator CLI needs (from the code; no such environment has been identified or tested yet):**

- `CII_DATABASE_URL` = the **`cii_worker`** connection (session pooler, port 5432). The protection function is executable by `cii_worker` only: `cii_app` calling it is refused with SQLSTATE 42501 (`test_the_worker_role_has_exactly_what_the_job_needs`), and the preview's eligibility predicate calls it, so a preview with the `cii_app` URL fails closed as well. Do not use the `cii_migrator` (table owner) URL: row-level security would not apply to it.
- `CII_DATABASE_SSL_ROOT_CERT` = the path of the Supabase CA **file** (or `system` only if that CA is in the machine's trust store). The retention CLI does not read `*_PEM` variables: only the container roles and `cii.deploy.validate` turn them into files (`cii/deploy/pem.py`), and the CLI runs outside them. TLS is always `verify-full`.
- `CII_SEC_USER_AGENT_ORG` and `CII_SEC_USER_AGENT_EMAIL`: required by the settings for every command, retention included. Without them the CLI prints `Could not initialize CII retention: ConfigurationError` and exits 2 before it connects to anything.
- A clock synchronised with NTP (see the clock limitation above).
- Migration 0019 applied: preview calls the protection function too, so without 0019 a preview fails closed as well.

CLI runs write their audit events with `job_id` NULL; such a run is identified by its `cutoff` (printed in the report).

Before production cleanup:

- [x] Owner approval: 3-day visitor-history period (ADR-0020).
- [x] CI passes the disposable-PostgreSQL tests for cutoff, protected records, cascade deletion, concurrency, audit atomicity, batch restartability and idempotence: run `46702988477` on PR #42's head `de5a36d`, PostgreSQL 16. Production's major version (17) is added to CI by PR #44; until that is merged it is not covered.
- [ ] Migration 0019 rehearsed on a disposable restored copy, backed up and approved before it is applied to production.
- [ ] Operator reviews a production dry-run count report before the first apply.
- [ ] Backup retention is separately reconciled with the same 3-day policy; provider-managed backup/log retention remains unverified. The two logical exports of 2026-11-29 (`docs/verification/capstone_20261130/backup/`, revision 0017) contain the visitor-history tables (`chat_session` 29 rows, `query_run` 58, `query_step` 396, `answer_evidence` 365: table totals from the manifests, not only visitor rows) and pass 3 days old at 2026-12-02 21:01 UTC and 23:12 UTC. Where the export files are kept is not recorded in this repository (`BACKUP_AND_RECOVERY.md`).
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
