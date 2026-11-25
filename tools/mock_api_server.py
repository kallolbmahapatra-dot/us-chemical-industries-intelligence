"""Reference CII API v1 server backed by the synthetic mock data (loopback only; development aid).

    python tools/mock_api_server.py [--port 8000]

Then run the UI against it:

    CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 uv run streamlit run app/main.py

This lets the UI's real HTTP client be exercised end to end before the product backend exists. It binds to
127.0.0.1 only, serves synthetic data only, and implements exactly the routes in docs/api/cii-api-v1.yaml.
It is not the CII backend and must never be deployed.
"""

from __future__ import annotations

import argparse
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.mock import MockBackend
from app.api.mock.http_adapter import handle_request

BACKEND = MockBackend(queries_per_minute=30, progress_polls=3)


class Handler(BaseHTTPRequestHandler):
    server_version = "cii-mock-api/1"

    def _serve(self) -> None:
        length = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
        body = self.rfile.read(length) if length else b""
        status, headers, payload = handle_request(BACKEND, self.command, self.path, dict(self.headers), body)
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = _serve

    def log_message(self, fmt: str, *args: object) -> None:  # request line only: no headers, no bodies
        sys.stderr.write(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"CII mock API (synthetic data) on http://127.0.0.1:{args.port}/api/v1  - Ctrl+C to stop")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
