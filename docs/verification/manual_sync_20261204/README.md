# Manual production data sync, 4 December 2026: evidence package

Status: **NOT EXECUTED** (the owner withheld authorization at the gate). This operation made no production write.

| File | Content |
|---|---|
| `manual-sync-execution-report.md` | outcome, metrics (all marked not executed), findings, recommendation |
| `manual-sync-summary.json` | machine-readable summary |
| `manual-sync-preflight-report.md` | the read-only preflight and the authorization gate |
| `manual-sync-write-set.md` | actual writes (none), read-only channels used, the declared write set of the approved path |
| `manual-sync-validation-results.md` | no-write verification, production integrity checks, offline test results |
| `snapshot_preflight_20261204T1346Z.json`, `snapshot_closing_20261204T1408Z.json` | read-only snapshots (`tools/availability_refresh_evidence.py snapshot --supabase-project`) |
| `compare_preflight_to_closing.md` | snapshot comparison (safety PASS, every table +0) |
| `preflight_readonly_queries_20261204T1350Z.jsonl`, `integrity_readonly_queries_20261204T1415Z.jsonl` | raw read-only query results |
| `events_schedule_run_47344067866.txt` | inputs and monitor events of the 13:28 UTC `schedule` run (skipped, `already_done`) |
| `tests/` | pytest outputs (offline, simulated SEC; disposable local PostgreSQL 16) |
| `MANIFEST.sha256.json` | SHA-256 of every other file in this folder |

No file contains a secret. The job-log excerpt has no secret lines; GitHub masks secrets as `***`.
