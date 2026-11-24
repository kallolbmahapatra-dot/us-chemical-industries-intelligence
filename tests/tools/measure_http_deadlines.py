"""Measure how long the real httpx stack lets a misbehaving peer hold a request open.

Run by hand, never by pytest or CI (loopback sockets are blocked in the unit suite):

    uv run python tests/tools/measure_http_deadlines.py            # prints a table
    uv run python tests/tools/measure_http_deadlines.py --json     # machine-readable

``cii.platform.httpx_guards`` adds a deadline check on top of httpx's per-operation
timeouts, and the unit tests prove it with a fake clock and an in-memory transport. They cannot
show what real sockets do, because a hook only runs when httpx calls it. This script puts the
same hooks on an ``httpx.Client`` built the way the adapters build theirs (explicit ``Timeout``,
no redirects, request and response hooks) and points it at loopback peers that stall in each
phase of a request. Every number printed is an observation of one run on the machine that ran
it, not a guarantee; the documents quote them with that caveat.

Only 127.0.0.1 is contacted. Plain HTTP is used for the header and body phases (the hooks and
the read timeouts are identical to the HTTPS case); the TLS case offers a TCP connection that
never answers the handshake.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx

from cii.platform.httpx_guards import response_guard, stamp_deadline

TIMEOUT_S = 1.0  # read/write/connect timeout and, therefore, the checked-deadline budget
EXPERIMENT_CAP_S = 12.0  # how long a peer keeps misbehaving before the experiment ends it


def _listen() -> tuple[socket.socket, int]:
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    return server, server.getsockname()[1]


def _serve(server: socket.socket, behaviour: Callable[[socket.socket], None]) -> None:
    def loop() -> None:
        try:
            conn, _ = server.accept()
        except OSError:
            return
        try:
            behaviour(conn)
        except OSError:
            pass
        finally:
            conn.close()

    threading.Thread(target=loop, daemon=True).start()


def _read_request(conn: socket.socket) -> None:
    conn.settimeout(5)
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        chunk = conn.recv(4096)
        if not chunk:
            return
        buffer += chunk


def _silent(conn: socket.socket) -> None:
    _read_request(conn)
    time.sleep(EXPERIMENT_CAP_S)


def _trickle_headers(interval_s: float) -> Callable[[socket.socket], None]:
    def behaviour(conn: socket.socket) -> None:
        _read_request(conn)
        end = time.monotonic() + EXPERIMENT_CAP_S
        for byte in b"HTTP/1.1 200 OK\r\nX-Slow: " + b"a" * 4000:
            if time.monotonic() > end:
                return
            conn.sendall(bytes([byte]))
            time.sleep(interval_s)

    return behaviour


def _trickle_body(interval_s: float) -> Callable[[socket.socket], None]:
    def behaviour(conn: socket.socket) -> None:
        _read_request(conn)
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
        end = time.monotonic() + EXPERIMENT_CAP_S
        while time.monotonic() < end:
            conn.sendall(b"x")
            time.sleep(interval_s)

    return behaviour


def _no_tls_answer(conn: socket.socket) -> None:
    time.sleep(EXPERIMENT_CAP_S)  # accepts the TCP connection, never answers the TLS ClientHello


def _client() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(TIMEOUT_S),
        follow_redirects=False,
        event_hooks={"request": [stamp_deadline], "response": [response_guard()]},
    )


def _measure(name: str, behaviour: Callable[[socket.socket], None], scheme: str = "http") -> dict[str, Any]:
    server, port = _listen()
    _serve(server, behaviour)
    started = time.monotonic()
    outcome = "returned"
    try:
        with _client() as client:
            client.get(f"{scheme}://127.0.0.1:{port}/")
    except httpx.HTTPError as exc:
        outcome = f"{type(exc).__name__}: {exc}"[:80]
    elapsed = time.monotonic() - started
    server.close()
    ended_by_experiment = elapsed >= EXPERIMENT_CAP_S - 0.5
    return {
        "scenario": name,
        "elapsed_s": round(elapsed, 2),
        "multiple_of_timeout": round(elapsed / TIMEOUT_S, 2),
        "outcome": outcome,
        "ended_by_experiment_cap": ended_by_experiment,
    }


SCENARIOS: list[tuple[str, Callable[[socket.socket], None], str]] = [
    ("peer accepts, then never answers (silent)", _silent, "http"),
    ("headers trickle: 1 byte every 0.5 s", _trickle_headers(0.5), "http"),
    ("headers trickle: 1 byte every 0.9 s", _trickle_headers(0.9), "http"),
    ("body trickle: 1 byte every 0.5 s", _trickle_body(0.5), "http"),
    ("body trickle: 1 byte every 0.9 s", _trickle_body(0.9), "http"),
    ("TLS: TCP accepted, handshake never answered", _no_tls_answer, "https"),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    results = [_measure(name, behaviour, scheme) for name, behaviour, scheme in SCENARIOS]
    if args.json:
        sys.stdout.write(json.dumps({"timeout_s": TIMEOUT_S, "results": results}, indent=2) + "\n")
        return 0
    sys.stdout.write(f"read timeout = deadline budget = {TIMEOUT_S} s; experiment cap = "
                     f"{EXPERIMENT_CAP_S} s\n")
    for row in results:
        cap = "  <-- stopped by the experiment, not by the client" if row[
            "ended_by_experiment_cap"] else ""
        sys.stdout.write(f"{row['elapsed_s']:>6.2f} s  {row['multiple_of_timeout']:>5.2f}x  "
                         f"{row['scenario']:<46} {row['outcome']}{cap}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
