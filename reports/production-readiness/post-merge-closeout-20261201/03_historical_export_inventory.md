# 03. Historical production export inventory (2026-11-29)

Machine-readable version: `evidence/historical_exports/historical_export_inventory.json`. Nothing was deleted, moved or
modified.

## Summary

- Both exports were written **only** to the scratchpad of the ephemeral cloud container of Claude Code session
  `session_01KroAiiXog9RUEFzBZkntxk`:
  `/tmp/claude-0/-home-user-us-chemical-industries-intelligence/a1e28186-227c-5810-a983-f9180dd58e7a/scratchpad/`.
  This is DOCUMENTED, from a read-only scan of that session's full transcript (about 3,950 events).
- That session has been idle since 2026-11-30 05:13Z, and its container reports `disconnected`. The files cannot be
  reached from this closeout, so they are **UNLOCATED**: their present existence is **UNKNOWN**. They are not reported
  as deleted.
- GitHub holds only reduced manifests and restore reports. That is VERIFIED: an unshallowed clone (590 commits, all
  branches) contains no `.jsonl.gz` or `.dump` file, and the repository has 0 releases and 0 Actions artifacts.
- Copies were also made: five restored local PostgreSQL 16.15 databases in the same container (DOCUMENTED). They also
  contain the visitor-history tables.
- **Correction:** the "manifest SHA-256" `70011ceff3e80e2780b49a6fc67bc18797f3436a` quoted earlier is the **git blob
  object ID** of the committed manifest (`git hash-object`), not a SHA-256. The values are below.

## Inventory

| Field | `backup_prod_0017` | `backup_prod_pre0018` |
|---|---|---|
| Export ID | `backup_prod_0017` | `backup_prod_pre0018` |
| Source revision | `0017` (VERIFIED, manifest) | `0017` (VERIFIED, manifest) |
| Source server | PostgreSQL 17.12 aarch64; role `supabase_read_only_user`; `read_only: on`; 106,682,035 bytes (VERIFIED, manifest) | same |
| Creation time (UTC) | start 21:01:48.869; server_time 21:01:51.085; finish 21:09:13.941 (VERIFIED, decoded from `started_at_unix` and `finished_at_unix`) | start 23:12:41.122; server_time 23:12:43.025; finish 23:21:34.571; `consistent_snapshot: true` (VERIFIED) |
| File location | `…/a1e28186-…/scratchpad/backup_prod_0017/`, 46 × `cii.<table>.jsonl.gz` plus `manifest.json`. Last seen 2026-11-30 02:53:20Z (`ls` in transcript). DOCUMENTED; now UNLOCATED | `…/scratchpad/backup_prod_pre0018/`. Last seen 2026-11-30 03:59:25Z. DOCUMENTED; now UNLOCATED |
| SHA-256 of the raw `manifest.json` | `9c96cdef3055add42b92f292c29f226fd7e7ca319092f88af79924e682f72487` (DOCUMENTED: `sha256sum` output in transcript; not recomputable here) | `5456d436d707bf3dda040dc9b616286eccdc534014bb343dbddd25746aa7e375` (DOCUMENTED) |
| SHA-256 of the committed reduced manifest | `77359126d62a5488de0756701f023b9374c3ed3e37f7bca3665bc77bec2c87e0` (VERIFIED) | `353e16eb990083a2e61c1f8185759c78eea5bfbe0b3d4adaba445802aadce611` (VERIFIED) |
| Git blob of the committed manifest | `70011ceff3e80e2780b49a6fc67bc18797f3436a` (VERIFIED) | `79b468f714fabb705c116dc2e0db14f85defa3e3` (VERIFIED) |
| Data file SHA-256 | 46 per-file values in the committed manifest (`file_sha256`). The files are not accessible, so none was recomputed | same |
| Size | `du -sb` 12,566,531 (DOCUMENTED); sum of `file_bytes` 12,548,865 (VERIFIED, manifest) | `du -sb` 12,566,589 (DOCUMENTED); sum 12,548,865 (VERIFIED) |
| Visitor-history content | `chat_session` 29, `query_run` 58, `query_step` 396, `answer_evidence` 365 rows; `evaluation_result` 0 and `model_usage_ledger` 0 (VERIFIED, manifest table inventory) | identical counts and server checksums (VERIFIED) |
| Restore check | 46/46 tables, revision 0017, into **PostgreSQL 16.15** (committed JSON; target version DOCUMENTED) | 46/46, revision 0017, PostgreSQL 16.15 |
| Additional copies | Restored DBs `cii_restore_0017`, `cii_census_proj`, `cii_census_lean`, `cii_mig_dryrun` on that container's local PostgreSQL (127.0.0.1:54329, `/var/lib/cii-pgtest/data`). Read by the D06 benchmark from the same path; `$D06_CACHE` was not overridden. Committed D06 outputs hold aggregates only (VERIFIED). All DOCUMENTED, now UNLOCATED | Restored DB `cii_restore_pre0018` in the same container (DOCUMENTED). Re-read on 2026-11-30 at 02:16Z and 02:29Z to remap chunk IDs into `config/acceptance/retrieval_probe_queries.v1.json` (chunk IDs only, no visitor data) |
| Not present in | GitHub: any branch, release or artifact (VERIFIED). This closeout container: a filesystem search found nothing (VERIFIED) | same |
| Access permissions | Container-local files of a root-owned session sandbox (INFERRED). No sharing, upload or transfer appears in the transcript (DOCUMENTED) | same |
| Retention status | **UNRESOLVED.** No retention, encryption or storage arrangement is recorded in the repository or the transcript | **UNRESOLVED** |
| Recommended action | **PRESERVE** (no deletion authorized). **Request an owner decision** (below) | **PRESERVE.** **Request an owner decision** |

A third export, a successful run started 2026-11-29 20:51:41Z, was removed by the creating session itself: an
`rm -rf` of the same `--out` directory ran before the 21:01:48Z export (DOCUMENTED). It is listed for completeness; no
action is possible.

The committed manifests were reduced by an inline `python3 -c` step (DOCUMENTED). It dropped the per-table `file` and
`order_by` fields. The 0017 copy also lacks `consistent_snapshot`, because that file was produced by an earlier tool
version.

## ADR-0020 retention conflict

**Clock** (computed 2026-12-01 22:31Z). A copy taken at time T holds no visitor record newer than T. Each record may be
kept until its `last_active_at` + 3 days.

| Copy | Every visitor record past the 3-day limit no later than | Time left at 22:31Z |
|---|---|---|
| `backup_prod_0017` (+ the restored DBs derived from it) | **2026-12-02 21:09:13Z** (export finish; only per-table stability was checked) | about 22.6 h |
| `backup_prod_pre0018` (+ `cii_restore_pre0018`) | **2026-12-02 23:12:43Z** (consistent snapshot: nothing newer than its start) | about 24.7 h |

Records with older `last_active_at` values are **already** past the limit. F-09 of the final report quoted
21:01 / 23:12 UTC, using the start times. For the pre-0018 export, 23:12:43 is exact. For the 0017 export, 21:09:13 is
the strict upper bound.

**Considerations**
- **Policy and legal.** ADR-0020 §"Backups and copies" makes copies subject to the same 3-day limit. The visitor
  records are pseudonymous: redacted query text, a keyed session hash and evidence identities. They are not raw
  questions. The production database itself also still holds visitor history, because retention has never run
  there. So the conflict is not limited to the copies. Whether any external legal obligation applies beyond ADR-0020
  is a question for the owner or legal counsel; this closeout does not decide it.
- **Operational.** No current tool can reach that container. Deleting the files is therefore neither possible from
  here nor authorized. If the container was reclaimed, which is likely for a session idle more than 40 hours but not
  verifiable, the files and databases no longer exist.
- **Recovery.** These are the **only** production backups ever verified. They are at revision 0017 and hold 110,033
  rows, against 516,832 today, so a restore would bring back about 21% of the current rows, at an older revision.
  Their recovery value is low, but it is not zero until a revision-0018 backup is restore-verified.

**Recommendation** (owner decision, no action taken)
1. The owner states whether any copy of either export, or of the restored databases, was ever taken off that
   container. Only the owner can know this.
2. If none was: record both exports as *unlocated, last known only inside an ephemeral container, presumed
   unrecoverable*, and close the item with that statement. Do **not** resume the old session to look for them. A
   resumed session gets a fresh container, and any search there would only expand the trail.
3. If a copy exists: after a revision-0018 backup has been restore-verified (05/06), the owner authorizes its
   deletion, or keeps it under a written exception to ADR-0020 that states the place, encryption, access and an end
   date.
4. For all future backups, choose one of these in the backup approval (05):
   - (a) rotate full exports so that none outlives 3 days after its snapshot; or
   - (b) a backup variant that excludes the visitor-history tables. This needs a small, separately justified tool
     change; a restore would then hold no visitor history, which is acceptable under ADR-0020.
