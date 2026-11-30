"""Run CII's PostgreSQL health check against a throwaway, loopback-only PostgreSQL server.

Run by hand, never by pytest or CI (the unit suite blocks all sockets and ``psycopg.connect``).
PostgreSQL refuses to run as root, so run it as an ordinary user that can read the repository::

    python tests/tools/check_db_health_local_postgres.py --pg-bin /usr/lib/postgresql/16/bin

What it does, entirely inside a new temporary directory and on 127.0.0.1:

1. Generates a throwaway CA and a server certificate whose only subject name is ``localhost``,
   plus an unrelated second CA (``openssl``).
2. ``initdb`` a scratch cluster; ``pg_hba.conf`` allows only ``hostssl`` with SCRAM and rejects
   every non-TLS TCP connection; ``log_statement = all`` records every statement the server runs.
3. Runs ``SqlAlchemyDatabase.health_check()`` (the real adapter, the real SQLAlchemy engine and the
   pinned libpq) with ``sslmode=verify-full`` against that CA, then reads the server log and checks
   the statement sequence of CII's session: the transaction starts with ``SET TRANSACTION READ
   ONLY``, ends with ``ROLLBACK``, and contains no write or DDL statement.
4. Probes the failure classes through the same adapter: unrelated CA and host-name mismatch
   (``tls``), wrong password (``authentication``), missing database (``database_missing``).
5. Stops the server and deletes the directory.

What this proves: the adapter's behaviour against a genuine PostgreSQL 16 server over TLS
(read-only ordering, rollback, client-side TLS detection, server-applied statement timeout,
``verify-full`` host-name checking, and the error classes above). What it does NOT prove:
anything about Supabase (its server version, pooler, CA chain or messages) or about the network
between the owner and Supabase. The owner-run ``cii.live_checks postgres`` remains the evidence
for those.

Output: a JSON report on stdout; exit code 0 only if every expectation held.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from cii.contracts.errors import StorageError
from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase

_ROLE = "cii_probe"
_STATEMENT_TIMEOUT_MS = 4321  # distinctive, so the check proves the configured value was applied
_WRITE_OR_DDL = re.compile(
    r"\b(insert|update|delete|merge|create|alter|drop|truncate|grant|revoke|copy|vacuum)\b",
    re.IGNORECASE,
)


def _run(*args: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    subprocess.run(args, check=True, cwd=cwd, env=env, capture_output=True)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _make_ca(directory: Path, name: str) -> tuple[Path, Path]:
    key, cert = directory / f"{name}.key", directory / f"{name}.crt"
    _run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
         "-subj", f"/CN={name}", "-keyout", str(key), "-out", str(cert),
         "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign")
    return key, cert


def _make_server_cert(directory: Path, ca_key: Path, ca_cert: Path) -> tuple[Path, Path]:
    key, csr, cert = directory / "server.key", directory / "server.csr", directory / "server.crt"
    extensions = directory / "server.ext"
    # Only the DNS name "localhost": connecting to 127.0.0.1 must then fail verify-full.
    extensions.write_text("subjectAltName=DNS:localhost\nextendedKeyUsage=serverAuth\n")
    _run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
         "-keyout", str(key), "-out", str(csr))
    _run("openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca_cert), "-CAkey", str(ca_key),
         "-CAcreateserial", "-days", "2", "-extfile", str(extensions), "-out", str(cert))
    key.chmod(0o600)
    return key, cert


def _configure(data: Path, port: int, key: Path, cert: Path, sockets: Path) -> None:
    with (data / "postgresql.conf").open("a", encoding="utf-8") as conf:
        conf.write(
            "\n# check_db_health_local_postgres.py\n"
            f"listen_addresses = '127.0.0.1'\nport = {port}\n"
            f"unix_socket_directories = '{sockets}'\n"
            f"ssl = on\nssl_cert_file = '{cert}'\nssl_key_file = '{key}'\n"
            "log_statement = 'all'\nlog_connections = on\n"
            "log_line_prefix = '%m [%p] app=%a '\n"
        )
    (data / "pg_hba.conf").write_text(
        "local all all trust\n"
        "hostssl all all 127.0.0.1/32 scram-sha-256\n"
        "hostnossl all all 0.0.0.0/0 reject\n"
    )


def _config(port: int, password: str, ca: Path, *, host: str = "localhost",
            database: str = "postgres") -> DatabaseConfig:
    return DatabaseConfig(
        url=f"postgresql://{_ROLE}:{quote(password, safe='')}@{host}:{port}/{database}",
        ssl_root_cert=str(ca),
        connect_timeout_s=5,
        statement_timeout_ms=_STATEMENT_TIMEOUT_MS,
    )


def _failure_of(config: DatabaseConfig) -> dict[str, Any]:
    database = SqlAlchemyDatabase(config)
    try:
        database.health_check()
    except StorageError as exc:
        return {"code": exc.code.value, "retryable": exc.retryable, **exc.details}
    finally:
        database.dispose()
    return {"code": None}


def _cii_statements(log: str) -> list[str]:
    statements = []
    for line in log.splitlines():
        if " app=cii " in line and "LOG:  statement: " in line:
            statements.append(line.split("LOG:  statement: ", 1)[1].strip())
    return statements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pg-bin", type=Path, required=True, help="directory with initdb, pg_ctl")
    args = parser.parse_args(argv)
    if os.geteuid() == 0:
        sys.stderr.write("PostgreSQL refuses to run as root; run this as an ordinary user\n")
        return 2
    for tool in ("initdb", "pg_ctl", "psql"):
        if not (args.pg_bin / tool).exists():
            sys.stderr.write(f"{tool} not found in {args.pg_bin}\n")
            return 2

    root = Path(tempfile.mkdtemp(prefix="cii-pg-health-"))
    data, sockets, log_file = root / "data", root / "sock", root / "server.log"
    sockets.mkdir()
    port, password = _free_port(), secrets.token_urlsafe(18)
    report: dict[str, Any] = {"port": port}
    started = False
    try:
        ca_key, ca_cert = _make_ca(root, "cii-probe-ca")
        _, other_ca = _make_ca(root, "unrelated-ca")
        server_key, server_cert = _make_server_cert(root, ca_key, ca_cert)
        _run(str(args.pg_bin / "initdb"), "-D", str(data), "-U", "postgres", "--auth=trust",
             "--no-instructions")
        _configure(data, port, server_key, server_cert, sockets)
        _run(str(args.pg_bin / "pg_ctl"), "-D", str(data), "-l", str(log_file), "-w", "start")
        started = True
        psql = (str(args.pg_bin / "psql"), "-h", str(sockets), "-p", str(port), "-U", "postgres",
                "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-q", "-c")
        _run(*psql, f"CREATE ROLE {_ROLE} LOGIN PASSWORD '{password}'")
        report["server_version"] = subprocess.run(
            (*psql[:-1], "-At", "-c", "SHOW server_version"), check=True, capture_output=True,
            text=True).stdout.strip()

        offset = log_file.stat().st_size
        database = SqlAlchemyDatabase(_config(port, password, ca_cert))
        try:
            health = database.health_check()
        finally:
            database.dispose()
        report["health"] = {
            "ok": health.ok,
            "server_version_num": health.server_version_num,
            "tls_in_use": health.tls_in_use,
            "read_only_transaction": health.read_only_transaction,
            "statement_timeout_ms": health.statement_timeout_ms,
            "statement_timeout_applied": health.statement_timeout_applied,
        }
        with log_file.open(encoding="utf-8", errors="replace") as handle:
            handle.seek(offset)
            session_log = handle.read()
        statements = _cii_statements(session_log)
        report["cii_session_statements"] = statements
        report["write_or_ddl_statements"] = [s for s in statements if _WRITE_OR_DDL.search(s)]

        report["probes"] = {
            "unrelated_ca": _failure_of(_config(port, password, other_ca)),
            "host_name_mismatch_127_0_0_1": _failure_of(
                _config(port, password, ca_cert, host="127.0.0.1")
            ),
            "wrong_password": _failure_of(_config(port, password + "x", ca_cert)),
            "missing_database": _failure_of(
                _config(port, password, ca_cert, database="cii_no_such_db")
            ),
        }
    finally:
        if started:
            subprocess.run((str(args.pg_bin / "pg_ctl"), "-D", str(data), "-m", "fast", "-w",
                            "stop"), capture_output=True, check=False)
        shutil.rmtree(root, ignore_errors=True)

    begin = [i for i, s in enumerate(statements) if s.upper() == "BEGIN"]
    last_begin = begin[-1] if begin else None
    expectations = {
        "health_ok": report["health"]["ok"] is True,
        "tls_in_use": report["health"]["tls_in_use"] is True,
        "statement_timeout_applied": report["health"]["statement_timeout_ms"]
        == _STATEMENT_TIMEOUT_MS,
        "transaction_starts_read_only": last_begin is not None
        and statements[last_begin + 1].upper() == "SET TRANSACTION READ ONLY",
        "transaction_rolled_back": bool(statements) and statements[-1].upper() == "ROLLBACK",
        "no_write_or_ddl": not report["write_or_ddl_statements"],
        "unrelated_ca_is_tls": report["probes"]["unrelated_ca"].get("failure") == "tls",
        "host_mismatch_is_tls": report["probes"]["host_name_mismatch_127_0_0_1"].get("failure")
        == "tls",
        "wrong_password_is_authentication": report["probes"]["wrong_password"].get("failure")
        == "authentication",
        "missing_database_is_database_missing": report["probes"]["missing_database"].get(
            "failure") == "database_missing",
    }
    report["expectations"] = expectations
    print(json.dumps(report, indent=2))
    return 0 if all(expectations.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
