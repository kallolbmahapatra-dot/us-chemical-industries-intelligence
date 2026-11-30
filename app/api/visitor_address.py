"""The visitor's network address, carried from the browser connection to the backend API.

Why this exists. The Streamlit server calls the API on behalf of every visitor, so the API sees one
client (the UI). Without this module the API's per-client rate limit would be one bucket shared by
all visitors: one scripted visitor could lock everyone else out, and a limit generous enough for
everyone would not stop that visitor.

How it works. When ``CII_UI_TRUSTED_PROXY_HOPS`` is a positive number, ``bind_from_headers`` reads
``X-Forwarded-For`` from the browser's connection once per script run and keeps the entry that many
positions from the right: the address appended by the last proxy the deployment controls (client
supplied entries to the left of it are never trusted). The value is stored in a context variable,
which Streamlit gives each script run, so concurrent visitors never see each other's address.
``HttpBackend`` adds it as ``X-Forwarded-For`` to the calls that run during that script run.

Safety.
* Only a syntactically valid IP address is ever forwarded, never arbitrary header text.
* It is trustworthy only because, in the supported deployment, the API listens on loopback inside
  the same container and nobody else can reach it. The API must then be told to trust exactly one
  hop (``CII_API_TRUSTED_PROXY_HOPS=1``). Do not enable this for an API that is reachable from the
  internet: a caller could forge the header.
* Nothing here logs an address, and the address is not shown in the interface.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping
from contextvars import ContextVar

FORWARDED_FOR = "X-Forwarded-For"
_current: ContextVar[str | None] = ContextVar("cii_visitor_address", default=None)


def visitor_address(forwarded_for: str | None, hops: int) -> str | None:
    """The address ``hops`` entries from the right of an ``X-Forwarded-For`` value, if valid."""
    if hops <= 0 or not forwarded_for:
        return None
    chain = [part.strip() for part in forwarded_for.split(",") if part.strip()]
    if len(chain) < hops:
        return None
    try:
        return str(ipaddress.ip_address(chain[-hops]))
    except ValueError:
        return None


def _header(headers: Mapping[str, str], name: str) -> str | None:
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return value
    return None


def forwarded_entry_count(headers: Mapping[str, str]) -> int:
    """How many ``X-Forwarded-For`` entries the connection carried. Counts only: never the addresses."""
    raw = _header(headers, FORWARDED_FOR)
    return len([part for part in raw.split(",") if part.strip()]) if raw else 0


def bind(address: str | None) -> None:
    """Remember ``address`` for the rest of this script run (``None`` clears it)."""
    _current.set(address)


def current() -> str | None:
    return _current.get()


def bind_from_headers(headers: Mapping[str, str], hops: int) -> str | None:
    address = visitor_address(_header(headers, FORWARDED_FOR), hops)
    bind(address)
    return address
