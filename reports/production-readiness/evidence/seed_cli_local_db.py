"""Create a DISPOSABLE local database at head (0019) and seed a known visitor-history shape.

Loopback only (127.0.0.1:54329). Prints the database name. Run from the repository root:
    PYTHONPATH=. uv run python <this file>

Seed (relative to the real clock, because the CLI uses the system clock):
  A  anon session, last active 4 days ago, 1 completed UI run (+1 step)      -> eligible
  B  anon session, last active 5 days ago, 2 completed UI runs              -> eligible
  C  anon session, last active 4 days ago, 1 UI run still 'running'         -> retained (protected)
  D  anon session, last active 4 days ago, 1 UI run + 1 CLI run             -> retained (protected)
  E  anon session, last active 1 day ago, 1 old UI run                      -> not past cutoff
  F  user: session, last active 30 days ago                                 -> out of scope
  O  orphan UI run (no session), 10 days old                                -> out of scope
Expected preview: sessions=2, runs=3, steps=1, evidence=0, retained_sessions=2.
"""

from __future__ import annotations

import uuid

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from tests.integration.pg import clone, create_template, drop

SUPER = make_url("postgresql+psycopg://postgres@127.0.0.1:54329/postgres")
assert SUPER.host == "127.0.0.1"

template = create_template(SUPER)
db = clone(SUPER, template)
drop(SUPER, template)
engine = create_engine(SUPER.set(database=db.name), poolclass=NullPool)
SHA = "0" * 64


def session(c, sid, days_ago, ref=None):
    c.execute(text(
        "INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
        "VALUES (:s, :r, now() - make_interval(days => :d + 1), now() - make_interval(days => :d))"),
        {"s": sid, "r": ref or f"anon:{uuid.uuid4().hex}", "d": days_ago})


def run(c, sid, days_ago, origin="ui", status="completed"):
    rid = uuid.uuid4()
    c.execute(text(
        "INSERT INTO cii.query_run (query_run_id, session_id, origin, query_sha256, graph_version, "
        "status, created_at, completed_at) VALUES (:q, :s, :o, :h, 'g1', :st, "
        "now() - make_interval(days => :d), CASE WHEN :st = 'running' THEN NULL "
        "ELSE now() - make_interval(days => :d) + interval '1 minute' END)"),
        {"q": rid, "s": sid, "o": origin, "h": SHA, "st": status, "d": days_ago})
    return rid


try:
    with engine.begin() as c:
        a, b, cc, d, e, f = (uuid.uuid4() for _ in range(6))
        session(c, a, 4); ra = run(c, a, 4)
        c.execute(text(
            "INSERT INTO cii.query_step (query_run_id, step_no, node, status, started_at, "
            "duration_ms, input_digest) VALUES (:q, 1, 'ingress', 'succeeded', now() - interval '4 days', 5, :h)"),
            {"q": ra, "h": SHA})
        session(c, b, 5); run(c, b, 5); run(c, b, 5)
        session(c, cc, 4); run(c, cc, 4, status="running")
        session(c, d, 4); run(c, d, 4); run(c, d, 4, origin="cli")
        session(c, e, 1); run(c, e, 4)
        session(c, f, 30, ref="user:assessment"); run(c, f, 30)
        run(c, None, 10)
finally:
    engine.dispose()
print(db.name)
