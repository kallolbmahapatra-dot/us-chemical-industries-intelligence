"""Record what the real libpq -> psycopg -> SQLAlchemy stack raises when a connection fails.

Run by hand, never by pytest or CI (the unit suite blocks all sockets and ``psycopg.connect``):

    uv run python tests/tools/record_libpq_connect_errors.py            # rewrite the fixture
    uv run python tests/tools/record_libpq_connect_errors.py --check    # compare, change nothing

Everything happens on the loopback interface of the machine running the script. A tiny
PostgreSQL wire-protocol stand-in (``FakePostgres``) answers the real driver with the bytes a
real server or pooler sends: an ``ErrorResponse`` carrying a severity, an SQLSTATE and a message,
a dropped connection, or silence. The driver code that parses those bytes and builds the
exception is the genuine pinned code (libpq 18 bundled in ``psycopg[binary]``), so what is
recorded is the exception class, the ``sqlstate`` attribute and the message text exactly as the
driver produces them. No provider, DNS name or remote address is contacted.

What this does NOT prove: that Supabase's server or pooler sends these exact server messages
(the server message texts are those documented in the PostgreSQL source and by PgBouncer), and
anything about TLS handshakes (the stand-in speaks no TLS; the one TLS case stops before the
handshake). The live checks (``cii.live_checks``) remain the evidence for those.

Output: ``tests/fixtures/postgres/libpq_connect_errors.json``.
"""

from __future__ import annotations

import argparse
import json
import socket
import struct
import sys
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

import psycopg
import sqlalchemy
from sqlalchemy import create_engine, text

from cii.platform.db import DatabaseConfig

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "postgres" / "libpq_connect_errors.json"
_NORMALISED_PORT = "5432"
_SSL_REQUEST, _GSS_REQUEST = 80877103, 80877104
_HANG_SECONDS = 6.0


def _error_response(sqlstate: str, message: str, severity: str = "FATAL") -> bytes:
    fields = (("S", severity), ("V", severity), ("C", sqlstate), ("M", message))
    body = b"".join(code.encode() + value.encode() + b"\x00" for code, value in fields) + b"\x00"
    return b"E" + struct.pack("!I", len(body) + 4) + body


def _read_exact(conn: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            raise EOFError
        data += chunk
    return data


def _startup_parameters(payload: bytes) -> dict[str, str]:
    parts = payload[4:].split(b"\x00")
    return {
        parts[i].decode(): parts[i + 1].decode()
        for i in range(0, len(parts) - 1, 2)
        if parts[i]
    }


class FakePostgres:
    """Loopback-only server that misbehaves in one chosen way (see ``mode``)."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self._socket = socket.socket()
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(5)
        self.port: int = self._socket.getsockname()[1]
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def close(self) -> None:
        self._socket.close()

    def _accept_loop(self) -> None:
        while True:
            try:
                conn, _ = self._socket.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        try:
            if self.mode == "hang":  # accepts the TCP connection, never answers
                threading.Event().wait(_HANG_SECONDS)
                return
            if self.mode == "drop_before_startup":
                return
            while True:
                length = struct.unpack("!I", _read_exact(conn, 4))[0]
                payload = _read_exact(conn, length - 4)
                code = struct.unpack("!I", payload[:4])[0]
                if code == _SSL_REQUEST and self.mode == "tls_offered_then_closed":
                    conn.sendall(b"S")  # libpq now loads its TLS settings, before any handshake
                    return
                if code in (_SSL_REQUEST, _GSS_REQUEST):
                    conn.sendall(b"N")
                    continue
                break
            params = _startup_parameters(payload)
            user, database = params.get("user", ""), params.get("database", "")
            if self.mode == "database_missing":
                conn.sendall(_error_response("3D000", f'database "{database}" does not exist'))
            elif self.mode == "role_missing":
                conn.sendall(_error_response("28000", f'role "{user}" does not exist'))
            elif self.mode == "bad_password":
                conn.sendall(b"R" + struct.pack("!II", 8, 3))  # AuthenticationCleartextPassword
                _read_exact(conn, 1)
                _read_exact(conn, struct.unpack("!I", _read_exact(conn, 4))[0] - 4)
                conn.sendall(
                    _error_response("28P01", f'password authentication failed for user "{user}"')
                )
            elif self.mode == "pooler_rejects_startup_parameter":
                # PgBouncer-style: SQLSTATE 08P01, refuses the ``options`` startup parameter.
                conn.sendall(_error_response("08P01", "unsupported startup parameter: options"))
            elif self.mode == "too_many_connections":
                conn.sendall(_error_response("53300", "sorry, too many clients already"))
            elif self.mode == "starting_up":
                conn.sendall(_error_response("57P03", "the database system is starting up"))
            # "drop_after_startup": read the startup packet, then close without answering.
        except (EOFError, OSError):
            pass
        finally:
            conn.close()


def _closed_loopback_port() -> int:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port: int = probe.getsockname()[1]
    probe.close()
    return port


def _qualified(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


def _record(
    name: str, description: str, *, mode: str | None, user: str = "cii_app",
    database: str = "postgres", sslmode: str = "disable", connect_timeout_s: int = 2,
) -> dict[str, Any]:
    server = FakePostgres(mode) if mode else None
    port = server.port if server else _closed_loopback_port()
    config = DatabaseConfig(
        url=f"postgresql://{quote(user, safe='')}:placeholder-password@127.0.0.1:{port}/{database}",
        connect_timeout_s=connect_timeout_s,
    )
    connect_args = {**config.connect_args(), "sslmode": sslmode}
    if sslmode == "disable":
        # libpq refuses sslmode=disable together with sslrootcert=system before connecting.
        del connect_args["sslrootcert"]
    if mode == "tls_offered_then_closed":
        connect_args["sslrootcert"] = "/nonexistent/ca.crt"  # DatabaseConfig would refuse this
    engine = create_engine(config.sqlalchemy_url(), connect_args=connect_args)
    outcome: dict[str, Any] | None = None
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - the whole point is to capture what is raised
        orig = getattr(exc, "orig", None)
        outcome = {
            "wrapper": _qualified(type(exc)),
            "driver_class": _qualified(type(orig)) if orig is not None else None,
            "sqlstate": getattr(orig, "sqlstate", None) if orig is not None else None,
            "message": str(orig if orig is not None else exc).replace(
                f"port {port}", f"port {_NORMALISED_PORT}"
            ),
        }
    finally:
        engine.dispose()
        if server:
            server.close()
    if outcome is None:
        raise SystemExit(f"{name}: the connection unexpectedly succeeded")
    return {"name": name, "description": description, "sslmode": sslmode, **outcome}


CASES: list[dict[str, Any]] = [
    {"name": "nonexistent_database", "mode": "database_missing", "database": "cii_missing",
     "description": "Server replies FATAL 3D000 'database ... does not exist' during startup."},
    {"name": "nonexistent_database_named_like_a_marker", "mode": "database_missing",
     "database": "certificate",
     "description": "As above, but the database NAME is a word the classifier looks for."},
    {"name": "bad_credentials", "mode": "bad_password",
     "description": "Server asks for a password, then FATAL 28P01."},
    {"name": "bad_credentials_role_named_like_a_marker", "mode": "bad_password",
     "user": "ssl error", "description": "As above, with a role name that looks like a TLS error."},
    {"name": "role_missing", "mode": "role_missing", "user": "cii_nobody",
     "description": "Server replies FATAL 28000 'role ... does not exist'."},
    {"name": "connection_refused", "mode": None,
     "description": "Nothing listens on the port (a loopback port that was just released)."},
    {"name": "connect_timeout", "mode": "hang", "connect_timeout_s": 2,
     "description": "The TCP connection is accepted but the server never answers; libpq's "
                    "connect_timeout (minimum 2 s) expires."},
    {"name": "transient_drop_before_startup", "mode": "drop_before_startup",
     "description": "The server closes the connection as soon as it accepts it."},
    {"name": "transient_drop_during_startup", "mode": "drop_after_startup",
     "description": "The server reads the startup packet and closes without answering."},
    {"name": "server_starting_up", "mode": "starting_up",
     "description": "Server replies FATAL 57P03 'the database system is starting up'."},
    {"name": "too_many_connections", "mode": "too_many_connections",
     "description": "Server replies FATAL 53300 'sorry, too many clients already'."},
    {"name": "permanent_pooler_rejects_startup_parameter",
     "mode": "pooler_rejects_startup_parameter",
     "description": "A PgBouncer-style pooler refuses the 'options' startup parameter that "
                    "carries statement_timeout (SQLSTATE 08P01)."},
    {"name": "permanent_unusable_root_certificate", "mode": "tls_offered_then_closed",
     "sslmode": "verify-full",
     "description": "TLS is required, the server offers it, and libpq cannot load the root "
                    "certificate file it was configured with."},
    {"name": "permanent_server_has_no_tls", "mode": "database_missing", "sslmode": "verify-full",
     "description": "TLS is required but the server answers 'N' (no TLS)."},
]


def record_all() -> dict[str, Any]:
    cases = [
        _record(c["name"], c["description"], mode=c["mode"], user=c.get("user", "cii_app"),
                database=c.get("database", "postgres"), sslmode=c.get("sslmode", "disable"),
                connect_timeout_s=c.get("connect_timeout_s", 2))
        for c in CASES
    ]
    return {
        "provenance": {
            "recorder": "tests/tools/record_libpq_connect_errors.py",
            "psycopg": psycopg.__version__,
            "libpq": psycopg.pq.version(),
            "sqlalchemy": sqlalchemy.__version__,
            "server": "loopback wire-protocol stand-in (no PostgreSQL server, no provider)",
            "port_normalised_to": _NORMALISED_PORT,
        },
        "cases": cases,
    }


def _measure_timeouts() -> int:
    """Observed wall-clock wait for a server that accepts the TCP connection and never answers.

    Documented libpq behaviour: values of ``connect_timeout`` below 2 are interpreted as 2.
    """
    import time

    sys.stdout.write("configured connect_timeout -> observed wait (silent server, loopback)\n")
    for seconds in (1, 2, 3):
        server = FakePostgres("hang")
        config = DatabaseConfig(
            url=f"postgresql://cii_app:placeholder-password@127.0.0.1:{server.port}/postgres",
            connect_timeout_s=seconds,
        )
        engine = create_engine(
            config.sqlalchemy_url(),
            connect_args={**config.connect_args(), "sslmode": "disable", "sslrootcert": None},
        )
        started = time.monotonic()
        try:
            engine.connect()
        except Exception as exc:  # noqa: BLE001 - only the elapsed time matters here
            outcome = type(getattr(exc, "orig", exc)).__name__
        elapsed = time.monotonic() - started
        engine.dispose()
        server.close()
        sys.stdout.write(f"  {seconds} s -> {elapsed:.2f} s ({outcome})\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare with the fixture; write nothing")
    parser.add_argument("--measure-timeouts", action="store_true",
                        help="print how long libpq really waits for a silent server; write nothing")
    args = parser.parse_args(argv)
    if args.measure_timeouts:
        return _measure_timeouts()
    recorded = record_all()
    rendered = json.dumps(recorded, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        current = FIXTURE.read_text(encoding="utf-8") if FIXTURE.exists() else ""
        if current != rendered:
            sys.stderr.write("fixture differs from a fresh recording\n")
            return 1
        sys.stdout.write("fixture matches a fresh recording\n")
        return 0
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(rendered, encoding="utf-8")
    sys.stdout.write(f"wrote {FIXTURE}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
