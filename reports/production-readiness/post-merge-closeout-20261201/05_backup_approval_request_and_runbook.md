# 05. Backup approval request and runbook (revision 0018)

**APPROVAL REQUIRED. Not executed.** A production export handles production data, including visitor history, even
through a read-only role. Nothing below runs until the owner approves the exact operation, destination and retention
arrangement.

## 1. The operation

| Item | Specification |
|---|---|
| Source | Supabase project `cii-production` (`pkysnwtvyhkrfmlwdxoc`), database `postgres`, schemas `cii` and `cii_meta` (46 tables) |
| Source revision | `0018`, re-verified by the pre-check (§5 step 1). The run aborts if the revision is anything else |
| Mechanism | `tools/supabase_logical_backup.py export --project-ref pkysnwtvyhkrfmlwdxoc --out <DIR>` at `main` `3b8d7f4c` (tool SHA-256 `e07f8ab4d927badb65c07d42a95ebe94d9b9022729d30084c6789f365e7c54fb`). It uses only the Management API **read-only** SQL endpoint. `pg_dump` is not possible: no direct PostgreSQL credential exists in the operator environment |
| Role | `supabase_read_only_user` (`transaction_read_only = on`; `BYPASSRLS` + `pg_read_all_data`, so the export is complete) |
| Source impact | about 350–450 read-only queries over roughly 30–50 minutes. The 2026-11-29 run took 10.5 min for 215 requests at about a fifth of today's rows (110,033 vs 516,832). Sequential reads of every table; no locks beyond `AccessShare`; no writes |
| Consistency | Accepted only if `ok: true` and `consistent_snapshot: true`, meaning every table's count and checksum are unchanged from start to end. A visitor write during the run fails this check. Then the export is discarded and re-run in a quiet window; it is never "fixed up" |
| Never overwrites | `--out` must be a new directory (the tool refuses an existing one: `mkdir(exist_ok=False)`). The 2026-11-29 exports are not touched |

## 2. Destination (owner chooses one)

| Option | Description | Assessment |
|---|---|---|
| **A (recommended)** | Export into this cloud session's private scratchpad, verify and restore-verify there (§5–6), encrypt to an **owner-provided public key** (`age` or `gpg`), then the owner transfers the encrypted file to owner-controlled storage. After the owner confirms receipt, delete the plaintext (that deletion is part of this approval) | Data never enters Git or a public location. Plaintext lives only in a private, ephemeral, root-owned sandbox for the length of the operation. Durable storage is the owner's choice |
| B | A private Supabase Storage bucket in the same project | Same failure domain as the database: not a disaster-recovery copy |
| C | Export directly on an owner machine with `SUPABASE_ACCESS_TOKEN` | Valid; the owner then runs §5–6 themselves |

Never: the repository, a public bucket, an Artifact page, or an unencrypted shared drive.

## 3. Encryption and access

- At rest: `age -r <owner public key>` (or `gpg --encrypt -r <key>`) over a `tar` of `<DIR>`. The private key never
  enters the sandbox.
- Access: the sandbox runs as root, private to this session. The owner holds the only decryption key.
- Integrity: `SHA256SUMS` covers every data file, the raw `manifest.json` and the encrypted archive. It is published
  in the repository with a **reduced** manifest (counts, server checksums, file digests: no visitor content), as in
  2026-11-29.

## 4. Capacity and expected size

- Compressed export: about **50 MB** (estimate: the 0017 per-row compressed size × today's counts; `financial_fact`
  about 32 MB, `document_chunk` about 7.5 MB). Range 40–75 MB.
- Restore verification target: a disposable local PostgreSQL 17.12. The restored size is roughly production's 430 MB
  of relations. The sandbox needs about 1 GB free.
- Supabase egress: uncompressed JSON transfer of a few hundred MB, inside the Free plan's monthly egress.

## 5. Procedure (after approval)

1. **Pre-check (read-only):** revision = `0018`, `pg_database_size`, PostgreSQL version, row counts per table
   (`evidence/production_readonly/` queries). Abort if the revision changed.
2. `uv run --locked python tools/supabase_logical_backup.py export --project-ref pkysnwtvyhkrfmlwdxoc --out "$SCRATCH/backup_prod_0018_$(date -u +%Y%m%dT%H%M%SZ)"`
3. Accept only if the output shows `"ok": true` and the manifest has `consistent_snapshot: true`,
   `source.alembic_revision = "0018"` and `source.read_only = "on"`.
4. **Independent integrity:** recompute the SHA-256 and size of each file and compare with the manifest. `gzip -t`
   every file, and count lines against `server_count` (scripted in `rehearse_backup_restore_pg17.py`).
5. Restore-verify (06). The export is accepted only if that passes.
6. Write `SHA256SUMS`. Encrypt (§3). Hand over (§2). Commit only the reduced manifest, `SHA256SUMS` and the restore
   report.
7. Record the export ID, location, digests, retention end date and access holder in the inventory.

**Manifest:** `cii-logical-backup/1`, keeping `format`, `project_ref`, `source` (`role`, `read_only`,
`server_version`, `database_bytes`, `alembic_revision`, `server_time`), `schemas`, `started/finished_at_unix`,
`requests`, `consistent_snapshot`, `changed_during_export`, `ok`, and per table `schema`, `table`, `order_by`, `rows`,
`server_count`, `server_checksum` (MD5 of sorted row MD5s, UTC/ISO), `stable_during_export`, `file`, `file_sha256`
and `file_bytes`.

## 6. Retention (ADR-0020): choose one

- **R-a (default if nothing else is decided):** the full export contains visitor history, so it is kept for **no more
  than 3 days after its snapshot**. After that it is deleted, or replaced by a newer export. Records already older
  than 3 days at the snapshot (production has never run retention) are covered only by an explicit owner exception
  for this one backup.
- **R-b:** keep the full export longer under a written owner exception to ADR-0020 (place, encryption, holder, end
  date).
- **R-c (follow-up):** a non-visitor backup variant, which needs a separately approved tool change, kept longer, plus
  visitor tables on 3-day rotation.

## 7. Approval wording requested

> Approve: export `cii-production` (`pkysnwtvyhkrfmlwdxoc`) at revision 0018 with `tools/supabase_logical_backup.py`
> via the read-only Management API endpoint; destination option **A/B/C**; encrypted to key **<fingerprint>**;
> retention **R-a/R-b (end date)**; restore-verify in disposable PostgreSQL 17.12; delete sandbox plaintext after
> hand-over.
