"""Logical backup of the CII application schemas through the Supabase Management API (read-only).

Why this exists: the production project is on the Supabase Free plan, which has no managed backups
and no point-in-time recovery (``GET /v1/projects/{ref}/database/backups`` returns ``backups: []``,
``pitr_enabled: false``), and the operator environment has no direct PostgreSQL connection, so
``pg_dump`` / ``supabase db dump`` cannot run. This tool exports every table of the application
schemas (``cii``, ``cii_meta``) through the read-only SQL endpoint
(``POST /v1/projects/{ref}/database/query/read-only``, role ``supabase_read_only_user``,
``transaction_read_only = on``), page by page, into one gzip-compressed JSON-lines file per table.

Integrity: for every table the server computes ``count(*)`` and an order-independent content
checksum, ``md5(string_agg(md5(row::text), '' ORDER BY md5(row::text)))`` with ``TimeZone = UTC``
and ``DateStyle = ISO``, both BEFORE and AFTER the export. The export is accepted only if the two
agree (no write happened in between) and the number of exported rows equals the count. The restore
check (``--verify-restore``) loads the files into a disposable PostgreSQL whose schema was built by
the repository's own migrations at the same revision and recomputes the same checksum per table.

Restore format: each line is ``row_to_json(t)`` of one row; it is loaded back with
``json_populate_record(NULL::<schema>.<table>, line)``, which round-trips every column type CII
uses (text, numeric, timestamptz, date, uuid, jsonb, arrays, bytea as ``\\x`` hex).

Nothing here writes to the source database. Authentication: ``SUPABASE_ACCESS_TOKEN`` if set,
otherwise none (an egress proxy that injects the credential). The token is never printed.

Usage::

    python tools/supabase_logical_backup.py export --project-ref REF --out DIR
    python tools/supabase_logical_backup.py verify-restore --backup DIR --database-url URL
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

API = "https://api.supabase.com/v1/projects/{ref}/database/query/read-only"
SCHEMAS = ("cii", "cii_meta")
SESSION = "SET LOCAL TimeZone = 'UTC'; SET LOCAL DateStyle = 'ISO, YMD'; SET LOCAL IntervalStyle = 'postgres'; "
CHECKSUM_SQL = (
    "SELECT count(*)::bigint AS n, "
    "coalesce(md5(string_agg(h, '' ORDER BY h)), md5('')) AS checksum "
    "FROM (SELECT md5(t::text) AS h FROM {table} t) s"
)
_PAGE_BYTES_TARGET = 4_000_000


@dataclass(frozen=True)
class Table:
    schema: str
    name: str
    order_by: str  # primary-key columns, or every column when there is no primary key

    @property
    def qualified(self) -> str:
        return f'"{self.schema}"."{self.name}"'

    @property
    def file_name(self) -> str:
        return f"{self.schema}.{self.name}.jsonl.gz"


def checksum_sql(table: str) -> str:
    return SESSION + CHECKSUM_SQL.format(table=table)


def page_sql(table: Table, limit: int, offset: int) -> str:
    return (
        SESSION
        # Each row is returned as its exact JSON text and written verbatim: parsing it in Python
        # would turn high-precision numeric values into floats and silently round them.
        + "SELECT coalesce(json_agg(row_to_json(t)::text), '[]'::json)::text AS rows FROM "
        + f"(SELECT * FROM {table.qualified} ORDER BY {table.order_by} LIMIT {int(limit)} OFFSET {int(offset)}) t"
    )


class ReadOnlySql:
    def __init__(self, ref: str, *, timeout: float = 120.0) -> None:
        self._url = API.format(ref=ref)
        self._timeout = timeout
        self._token = os.environ.get("SUPABASE_ACCESS_TOKEN", "").strip()
        self.requests = 0

    def query(self, sql: str) -> list[dict[str, Any]]:
        body = json.dumps({"query": sql}).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "cii-logical-backup/1"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        last: Exception | None = None
        for attempt in range(5):
            request = urllib.request.Request(self._url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self._timeout) as response:
                    self.requests += 1
                    result = json.loads(response.read())
                    if isinstance(result, dict) and "message" in result:
                        raise RuntimeError(f"query refused: {str(result['message'])[:200]}")
                    return result  # type: ignore[no-any-return]
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code < 500 and exc.code != 429:
                    detail = exc.read()[:300].decode("utf-8", "replace")
                    raise RuntimeError(f"HTTP {exc.code}: {detail}") from None
            except (urllib.error.URLError, TimeoutError) as exc:
                last = exc
            time.sleep(2 ** attempt)
        raise RuntimeError(f"query failed after retries: {type(last).__name__}")


def list_tables(sql: ReadOnlySql) -> list[Table]:
    schemas = ", ".join(f"'{s}'" for s in SCHEMAS)
    rows = sql.query(
        "SELECT n.nspname AS schema, c.relname AS name, "
        "coalesce((SELECT string_agg(format('%I', a.attname), ', ' ORDER BY k.ord) "
        "  FROM pg_index i CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord) "
        "  JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum "
        "  WHERE i.indrelid = c.oid AND i.indisprimary), "
        " (SELECT string_agg(format('%I', a.attname), ', ' ORDER BY a.attnum) FROM pg_attribute a "
        "  WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped)) AS order_by "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        f"WHERE c.relkind IN ('r', 'p') AND n.nspname IN ({schemas}) ORDER BY 1, 2"
    )
    return [Table(r["schema"], r["name"], r["order_by"]) for r in rows]


def export(ref: str, out: Path) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=False)
    sql = ReadOnlySql(ref)
    started = time.time()
    meta = sql.query(
        SESSION + "SELECT current_user AS role, current_setting('transaction_read_only') AS read_only, "
        "version() AS server_version, pg_database_size(current_database())::bigint AS database_bytes, "
        "(SELECT version_num FROM cii_meta.alembic_version) AS alembic_revision, now()::text AS server_time"
    )[0]
    tables = list_tables(sql)
    # Checksums of EVERY table before anything is exported: the backup is accepted only if all of
    # them are unchanged at the end, i.e. nothing was written anywhere while it ran, so it is one
    # consistent moment, not a mix of tables taken at different times (review finding 2026-11-30).
    at_start = {t.qualified: sql.query(checksum_sql(t.qualified))[0] for t in tables}
    manifest: dict[str, Any] = {
        "format": "cii-logical-backup/1",
        "project_ref": ref,
        "source": meta,
        "schemas": list(SCHEMAS),
        "started_at_unix": started,
        "tables": [],
    }
    for table in tables:
        before = sql.query(checksum_sql(table.qualified))[0]
        expected = int(before["n"])
        path = out / table.file_name
        digest = hashlib.sha256()
        written = 0
        limit = 2000
        with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as handle:
            offset = 0
            while offset < expected or (expected == 0 and offset == 0):
                text = sql.query(page_sql(table, limit, offset))[0]["rows"]
                rows = json.loads(text)  # a list of strings: each the server's own row_to_json text
                for row in rows:
                    if not isinstance(row, str) or "\n" in row:
                        raise RuntimeError(f"unexpected row encoding in {table.qualified}")
                    handle.write(row + "\n")
                written += len(rows)
                offset += limit
                if not rows:
                    break
                # adapt the page size to keep responses near the target size
                per_row = max(1, len(text) // max(1, len(rows)))
                limit = max(50, min(20000, _PAGE_BYTES_TARGET // per_row))
        after = sql.query(checksum_sql(table.qualified))[0]
        digest.update(path.read_bytes())
        entry = {
            "schema": table.schema,
            "table": table.name,
            "order_by": table.order_by,
            "rows": written,
            "server_count": expected,
            "server_checksum": before["checksum"],
            "stable_during_export": before == after,
            "file": table.file_name,
            "file_sha256": digest.hexdigest(),
            "file_bytes": path.stat().st_size,
        }
        manifest["tables"].append(entry)
        status = "ok" if entry["stable_during_export"] and written == expected else "MISMATCH"
        print(json.dumps({"table": f"{table.schema}.{table.name}", "rows": written, "status": status}), flush=True)
    manifest["finished_at_unix"] = time.time()
    manifest["requests"] = sql.requests
    at_end = {t.qualified: sql.query(checksum_sql(t.qualified))[0] for t in tables}
    changed = sorted(name for name in at_start if at_start[name] != at_end.get(name))
    manifest["changed_during_export"] = changed
    manifest["consistent_snapshot"] = not changed
    manifest["ok"] = not changed and all(
        t["stable_during_export"] and t["rows"] == t["server_count"] for t in manifest["tables"]
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify_restore(backup: Path, database_url: str, *, disposable_target: bool = False) -> dict[str, Any]:
    """Load the backup into a database at the same migration revision and compare checksums.

    DESTRUCTIVE for the target: every table of the backup is emptied first. It refuses to run unless
    the caller declares the target disposable (``--disposable-target``)."""
    if not disposable_target:
        raise SystemExit("refusing: verify-restore empties every table of the target; pass --disposable-target")
    import psycopg

    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    started = time.time()
    results = []
    with psycopg.connect(database_url, autocommit=False) as conn, conn.cursor() as cur:
        cur.execute("SET session_replication_role = replica")  # load order independent of FKs
        cur.execute("SET TimeZone = 'UTC'")
        revision = None
        for entry in manifest["tables"]:
            qualified = f'"{entry["schema"]}"."{entry["table"]}"'
            columns = _insertable_columns(cur, entry["schema"], entry["table"])
            cur.execute(f"DELETE FROM {qualified}")
            with gzip.open(backup / entry["file"], "rt", encoding="utf-8") as handle:
                batch: list[str] = []
                for line in handle:
                    batch.append(line.rstrip("\n"))
                    if len(batch) >= 1000:
                        _insert(cur, qualified, columns, batch)
                        batch = []
                if batch:
                    _insert(cur, qualified, columns, batch)
        _resync_sequences(cur, manifest["schemas"])
        conn.commit()
        cur.execute("SET session_replication_role = origin")
        cur.execute("SET DateStyle = 'ISO, YMD'")
        cur.execute("SET IntervalStyle = 'postgres'")
        for entry in manifest["tables"]:
            qualified = f'"{entry["schema"]}"."{entry["table"]}"'
            cur.execute(CHECKSUM_SQL.format(table=qualified))
            n, checksum = cur.fetchone()  # type: ignore[misc]
            results.append(
                {
                    "table": f'{entry["schema"]}.{entry["table"]}',
                    "rows": n,
                    "matches": n == entry["server_count"] and checksum == entry["server_checksum"],
                }
            )
        cur.execute("SELECT version_num FROM cii_meta.alembic_version")
        row = cur.fetchone()
        revision = row[0] if row else None
    report = {
        "restore_seconds": round(time.time() - started, 1),
        "tables": len(results),
        "tables_matching": sum(1 for r in results if r["matches"]),
        "mismatches": [r for r in results if not r["matches"]],
        "restored_revision": revision,
        "source_revision": manifest["source"]["alembic_revision"],
        "ok": all(r["matches"] for r in results) and revision == manifest["source"]["alembic_revision"],
    }
    return report


def _insertable_columns(cur: Any, schema: str, table: str) -> str:
    """Quoted column list without generated columns (PostgreSQL computes those itself)."""
    cur.execute(
        "SELECT string_agg(format('%%I', a.attname), ', ' ORDER BY a.attnum) FROM pg_attribute a "
        "WHERE a.attrelid = format('%%I.%%I', %s::text, %s::text)::regclass AND a.attnum > 0 "
        "AND NOT a.attisdropped AND a.attgenerated = ''",
        (schema, table),
    )
    return str(cur.fetchone()[0])


def _insert(cur: Any, qualified: str, columns: str, lines: list[str]) -> None:
    cur.execute(
        f"INSERT INTO {qualified} ({columns}) OVERRIDING SYSTEM VALUE SELECT {columns} "
        f"FROM unnest(%s::text[]) AS x, LATERAL json_populate_record(NULL::{qualified}, x::json) AS r",
        (lines,),
    )


def _resync_sequences(cur: Any, schemas: list[str]) -> None:
    """Set every sequence owned by a restored column to the column's maximum (identity and serial)."""
    cur.execute(
        "SELECT s.oid::regclass::text, format('%%I.%%I', n.nspname, c.relname), format('%%I', a.attname) "
        "FROM pg_class s JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i') "
        "JOIN pg_class c ON c.oid = d.refobjid JOIN pg_namespace n ON n.oid = c.relnamespace "
        "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = d.refobjsubid "
        "WHERE s.relkind = 'S' AND n.nspname = ANY(%s)",
        (list(schemas),),
    )
    for sequence, table, column in cur.fetchall():
        cur.execute(
            f"SELECT setval(%s, coalesce((SELECT max({column}) FROM {table}), 1), "
            f"(SELECT max({column}) IS NOT NULL FROM {table}))",
            (sequence,),
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export")
    exp.add_argument("--project-ref", required=True)
    exp.add_argument("--out", required=True, type=Path)
    ver = sub.add_parser("verify-restore")
    ver.add_argument("--backup", required=True, type=Path)
    ver.add_argument("--database-url", required=True)
    ver.add_argument(
        "--disposable-target",
        action="store_true",
        help="confirm that the target database is disposable (every backed-up table is emptied first)",
    )
    args = parser.parse_args(argv)
    if args.command == "export":
        manifest = export(args.project_ref, args.out)
        print(json.dumps({"ok": manifest["ok"], "tables": len(manifest["tables"]), "requests": manifest["requests"]}))
        return 0 if manifest["ok"] else 1
    report = verify_restore(args.backup, args.database_url, disposable_target=args.disposable_target)
    print(json.dumps(report, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
