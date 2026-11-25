"""Start Streamlit hardened for production: ``python -m cii.deploy.streamlit_launcher run app/main.py ...``.

Two things are changed, nothing else (the Streamlit command line and behaviour are otherwise as
shipped): the public-IP lookup described below is disabled, and security headers are added to every
HTTP response (``cii.deploy.ui_headers``).

In headless mode Streamlit asks ``http://checkip.amazonaws.com`` (plain http, then https) for the
host's public address at every start, to print an "External URL" banner and as a fallback entry in
its origin allow-list. For a production service that is an unexpected outbound request to a third
party that reveals the host's address and adds up to two seconds of start-up delay.

This launcher replaces that one function with a stub that answers "unknown" and then runs
Streamlit's own command line unchanged. Nothing else is altered: WebSocket origins are still
checked (same-origin as the Host header, plus any ``server.corsAllowedOrigins``), and the
Streamlit version is pinned in ``pyproject.toml``/``uv.lock``, so the patched attribute cannot move
silently. A unit test fails if the attribute disappears or the lookup makes a request again.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence


def disable_external_ip_lookup() -> None:
    from streamlit import net_util

    if not hasattr(net_util, "get_external_ip"):  # a Streamlit upgrade changed the module
        raise RuntimeError("streamlit.net_util.get_external_ip not found; review the launcher")
    net_util.get_external_ip = lambda: None


def main(argv: Sequence[str] | None = None) -> int:
    from cii.deploy import ui_headers

    disable_external_ip_lookup()
    ui_headers.install()  # security headers on every HTTP response (see ui_headers.py)
    from streamlit.web import cli

    sys.argv = ["streamlit", *(sys.argv[1:] if argv is None else argv)]
    cli.main()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
