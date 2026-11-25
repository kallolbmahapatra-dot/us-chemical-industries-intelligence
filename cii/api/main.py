"""Process entry point of the HTTP API.

Run with an ASGI server, for example::

    uvicorn --factory cii.api.main:create_app_from_environment --host 127.0.0.1 --port 8000

or ``python -m cii.api.main`` (binds to ``CII_API_HOST``/``CII_API_PORT``, default
127.0.0.1:8000). Configuration comes from the environment (``Settings.from_env``); the process
refuses to start without the session HMAC key. Logs are redacted JSON on stderr, with every
configured secret value registered with the redactor. Interactive API documentation is served
outside production only.
"""

from __future__ import annotations

import os
import sys

from fastapi import FastAPI

from cii.api.app import create_app
from cii.app_services.composition import build_application, build_container, secret_values
from cii.config import Settings
from cii.observability.logging import configure_logging


def create_app_from_environment() -> FastAPI:
    settings = Settings.from_env()
    production = settings.environment == "production"
    configure_logging(
        settings.log_level,
        secret_values=secret_values(settings),
        production=production,
        stream=sys.stderr,
    )
    application = build_application(settings)
    try:
        container = build_container(application, expose_docs=not production)
    except Exception:
        application.close()
        raise
    return create_app(container)


def main() -> None:  # pragma: no cover - process entry point
    import uvicorn

    uvicorn.run(
        "cii.api.main:create_app_from_environment",
        factory=True,
        host=os.environ.get("CII_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("CII_API_PORT", "8000")),
        proxy_headers=False,  # client addresses come from the configured proxy hops only
        server_header=False,
        access_log=False,  # the server access log would record client addresses and query strings
    )


if __name__ == "__main__":  # pragma: no cover
    main()
