"""``tools/supabase_logical_backup.py``: an export restores exactly (disposable PostgreSQL only).

The production export runs over the Supabase Management API; this test exercises the same SQL and
the restore path on a local server. It pins the two defects found while proving the 2026-11-30
backup: numeric values must not pass through a float, and generated / identity columns must load.
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import psycopg
import pytest

from tests.integration import pg

pytestmark = pytest.mark.skipif(not pg.available(), reason="CII_TEST_DATABASE_URL is not set")

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import supabase_logical_backup as backup

DDL = """
CREATE SCHEMA cii;
CREATE SCHEMA cii_meta;
CREATE TABLE cii_meta.alembic_version (version_num varchar(32) PRIMARY KEY);
CREATE TABLE cii.sample (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  value numeric,
  doubled numeric GENERATED ALWAYS AS (value * 2) STORED,
  note text,
  tags text[],
  doc jsonb,
  at timestamptz
);
"""


def _psycopg_url(db: pg.PgDatabase) -> str:
    return db.superuser_url.set(drivername="postgresql", database=db.name).render_as_string(hide_password=False)


def test_export_rows_restore_with_identical_checksums(tmp_path: Path) -> None:
    source, target = pg.empty_database(pg.configured_url()), pg.empty_database(pg.configured_url())  # type: ignore[arg-type]
    try:
        for db in (source, target):
            with psycopg.connect(_psycopg_url(db), autocommit=True) as conn:
                conn.execute(DDL)
        with psycopg.connect(_psycopg_url(source), autocommit=True) as conn:
            conn.execute("INSERT INTO cii_meta.alembic_version VALUES ('0017')")
            conn.execute(
                "INSERT INTO cii.sample (value, note, tags, doc, at) VALUES "
                "(0.2705590124031136550555357098352621, 'line\nbreak \"quoted\"', ARRAY['a','b'], "
                "'{\"k\": [1, 2.50]}', '2026-11-30 01:02:03.456789+00'), (NULL, NULL, NULL, NULL, NULL)"
            )
            tables = [backup.Table("cii", "sample", "id"), backup.Table("cii_meta", "alembic_version", "version_num")]
            entries = []
            for table in tables:
                n, checksum = conn.execute(backup.CHECKSUM_SQL.format(table=table.qualified)).fetchone()  # type: ignore[misc]
                sql = backup.page_sql(table, 1000, 0).replace(backup.SESSION, "")
                rows = json.loads(conn.execute(sql).fetchone()[0])  # type: ignore[index]
                assert all(isinstance(row, str) for row in rows)  # exact server text, never re-encoded
                with gzip.open(tmp_path / table.file_name, "wt", encoding="utf-8") as handle:
                    handle.writelines(row + "\n" for row in rows)
                entries.append(
                    {"schema": table.schema, "table": table.name, "file": table.file_name,
                     "server_count": n, "server_checksum": checksum}
                )
        (tmp_path / "manifest.json").write_text(
            json.dumps({"schemas": ["cii", "cii_meta"], "tables": entries, "source": {"alembic_revision": "0017"}}),
            encoding="utf-8",
        )
        with pytest.raises(SystemExit):
            backup.verify_restore(tmp_path, _psycopg_url(target))  # not declared disposable: refused
        report = backup.verify_restore(tmp_path, _psycopg_url(target), disposable_target=True)
        assert report["ok"] and report["tables_matching"] == 2 and report["restored_revision"] == "0017"
        with psycopg.connect(_psycopg_url(target)) as conn:
            value = conn.execute("SELECT value::text FROM cii.sample WHERE value IS NOT NULL").fetchone()[0]  # type: ignore[index]
            assert value == "0.2705590124031136550555357098352621"
            assert conn.execute("SELECT nextval('cii.sample_id_seq')").fetchone()[0] == 3  # type: ignore[index]
    finally:
        pg.drop(pg.configured_url(), source.name)  # type: ignore[arg-type]
        pg.drop(pg.configured_url(), target.name)  # type: ignore[arg-type]
