# Recorded libpq connect-time errors

`libpq_connect_errors.json` holds what the **real** libpq 18 → psycopg 3.3.9 → SQLAlchemy 2.0.58
stack raised when a connection failed, so the unit tests can replay driver-shaped errors without a
socket. It is a recording, not hand-written text.

## How it was produced

`tests/tools/record_libpq_connect_errors.py` (run by hand; never by pytest or CI) starts a tiny
PostgreSQL wire-protocol stand-in on `127.0.0.1` that answers the driver with the bytes a server
or pooler sends: an `ErrorResponse` with a severity, SQLSTATE and message; a dropped connection; or
silence. It then connects through a real SQLAlchemy engine built from CII's own `DatabaseConfig`
and records the wrapper class, the driver class, the `sqlstate` attribute and the message.
`--check` compares a fresh recording with this file; `--measure-timeouts` prints observed waits.

No provider, DNS name or remote address is contacted, and no PostgreSQL server is involved.

## What it proves, and what it does not

| Proves | Does not prove |
|---|---|
| The exception classes, the `sqlstate` attribute (**always `None` for a failure while connecting**) and the message layout (`connection failed: connection to server at "…", port N failed: FATAL:  …`) exactly as the pinned driver produces them | That Supabase's server or pooler sends these server messages. The texts come from the PostgreSQL source and PgBouncer's documented behaviour; the live check (`cii.live_checks postgres`) is the evidence for the real service |
| `psycopg.errors.ConnectionTimeout` is what a silent server produces; libpq's `connect_timeout` has a 2 s floor | TLS handshake failures. The stand-in speaks no TLS; the two TLS cases stop before any handshake (libpq cannot load its root certificate; the server answers "no TLS") |
| A failure *after* the connection exists is different: psycopg raises the class for the SQLSTATE and `sqlstate` is set (those cases remain in `tests/unit/platform/test_db.py`) | Multi-address behaviour. In this container `localhost` resolves to one address, so libpq's concatenated per-address message was not observed; the combined-message test is constructed |

The port in each recorded message is normalised to `5432`. Messages are English because libpq and
the stand-in run with the default locale.
