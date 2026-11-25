#!/bin/sh
# Start the CII API for local development. The public API refuses to start without a session HMAC
# key. Use the one from the untracked .env when it is set; otherwise generate a random key for this
# container run only (it is never written to disk or logged; anonymous sessions end on restart).
set -eu
if [ -z "${CII_SESSION_HMAC_KEY:-}" ]; then
  CII_SESSION_HMAC_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  export CII_SESSION_HMAC_KEY
fi
exec python -m cii.api.main
