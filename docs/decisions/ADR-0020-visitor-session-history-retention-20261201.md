# ADR-0020 — Visitor session and research-history retention (2026-12-01)

**Status:** Owner decision recorded; implementation and deployment pending  
**Authority:** Project owner  
**Scope:** Visitor sessions and the associated UI research history only

## Decision

Retain anonymous visitor sessions and their associated UI research history for **3 days after the session's last activity**. After that period, the records become eligible for deletion by the retention process.

The 3-day period replaces the previously proposed 30-day period for these visitor records only.

## Records in scope

For a qualifying inactive visitor session, the retention process must remove:

- the `cii.chat_session` row;
- UI-origin `cii.query_run` rows associated with that session;
- each such run's `cii.query_step` rows;
- each such run's `cii.answer_evidence` rows.

The query-run dependency graph must be respected. The deployed schema has `query_run.session_id ON DELETE SET NULL`, while query steps and answer evidence cascade from query_run. Therefore, the implementation must explicitly delete eligible UI query runs before deleting the session, within bounded transactions. It must not rely on deleting the session alone.

Evaluation-linked runs and evaluation records are not visitor history and must not be deleted by this policy. Any query run with an evaluation relationship or origin other than `ui` is excluded. Issuer, filing, financial fact, calculation, canonical chunk, index manifest, and citation source records are never in scope.

## Clock and eligibility

Use the session's `last_active_at` as the retention clock. A session becomes eligible only when `last_active_at <= now() - interval '3 days'`. The existing 24-hour session token expiry is an access-control expiry and is not the deletion deadline.

Run cleanup at least daily when an approved execution mechanism is available, in small, restartable batches. A dry-run must report eligible session and child-row counts without changing data. The deletion operation must be idempotent and must not remove a session or run updated after the cutoff was calculated. The current Render Free deployment has no worker or cron resource; automatic daily execution is therefore not authorized or configured. The implementation must provide an operator-run preview/apply command until a $0-compliant scheduler is separately approved. Do not use keep-awake monitoring or add a paid resource to create a schedule.

## Backups and copies

Any backup containing these visitor records is subject to the same 3-day retention requirement. The backup process must either rotate complete dumps no later than the approved period or otherwise ensure the visitor records are not retained beyond the approved limit in backup copies. Provider-managed logs and backups must be verified separately; this ADR does not claim their retention has been configured.

## Explicitly unchanged

This decision does not approve or change retention periods for:

- SEC request logs;
- ingestion events or jobs;
- model usage ledger;
- superseded derived artifacts;
- evaluation datasets, runs, results, freezes or audit logs;
- provider/platform logs.

The periods previously proposed for those categories remain unapproved and unchanged.

## Preconditions before production cleanup

1. Implement the bounded handler and operator-run preview/apply command; automatic scheduling remains blocked by the current $0 Render topology.
2. Test on a disposable restored database, including the foreign-key graph, concurrent session activity, evaluation-linked runs, dry-run accuracy, batch limits, restartability and idempotent reruns.
3. Review dry-run evidence before the first production deletion.
4. Update the visitor advisory only when the mechanism is deployed and verified.
5. Verify provider and backup retention terms separately; do not claim that all infrastructure copies are covered until confirmed.

No production data was deleted when this decision was recorded.

## Implementation notes (2026-12-01, PR #42; the decision above is unchanged)

- Runs without a session (`session_id IS NULL`) are not deleted: this decision covers UI history associated with a qualifying session and sets no clock for history without one.
- Only anonymous sessions (`user_ref` starting `anon:`) are in scope, as this decision says.
- A session linked to any record outside this policy (a non-UI run, an evaluation-linked run, a run referenced by `evaluation_result` or by `model_usage_ledger`) is retained whole, because deleting it or its runs would delete or rewrite (`ON DELETE SET NULL`) that record; the ledger is listed above as unchanged. The check runs through the `SECURITY DEFINER` function of migration 0019, since the worker role cannot see the evaluation rows. Such sessions are counted as `retained_sessions` in every preview and run, so history kept past 3 days is visible.
- "Must not remove a session or run updated after the cutoff was calculated" is enforced per batch: sessions are locked (`FOR UPDATE SKIP LOCKED`) and re-checked under the lock, their runs are locked and the sessions re-checked again before any run or session is deleted; a visitor update or a new query run for a locked session waits and cannot commit against a deleted session. A visitor request whose session a batch deletes while it waits is refused as an invalid session (its activity update matches no row, and the row count is checked): no research run starts and nothing is stored for it. A request whose activity update commits first keeps its session.
- A session and its UI history are deleted in one transaction or not at all. Batches take whole sessions, so a session that is kept (it became active or protected before its batch, or the run stopped part-way) never has part of its history deleted.
- Each deletion batch and its audit event are one transaction.
- Implemented and tested on disposable PostgreSQL only. Not merged, not deployed, never run against production data.
