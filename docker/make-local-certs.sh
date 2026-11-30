#!/bin/sh
# Local-only TLS material for the compose PostgreSQL: a throwaway CA and a server certificate for the
# host names the containers use. The backend always connects with sslmode=verify-full, so the local
# database needs a certificate the API can verify. Never use these files outside local development.
set -eu
OUT="${1:-/certs}"
if [ -s "$OUT/ca.crt" ] && [ -s "$OUT/server.crt" ] && [ -s "$OUT/server.key" ]; then
  echo "local certificates already present"
  exit 0
fi
umask 077
TMP="$(mktemp -d)"
openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=CII local development CA" \
  -keyout "$TMP/ca.key" -out "$TMP/ca.crt" >/dev/null 2>&1
openssl req -newkey rsa:2048 -nodes -subj "/CN=postgres" \
  -keyout "$TMP/server.key" -out "$TMP/server.csr" >/dev/null 2>&1
printf 'subjectAltName=DNS:postgres,DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n' > "$TMP/ext.cnf"
openssl x509 -req -in "$TMP/server.csr" -CA "$TMP/ca.crt" -CAkey "$TMP/ca.key" -CAcreateserial \
  -days 30 -extfile "$TMP/ext.cnf" -out "$TMP/server.crt" >/dev/null 2>&1
cp "$TMP/ca.crt" "$TMP/server.crt" "$TMP/server.key" "$OUT/"
chmod 0644 "$OUT/ca.crt" "$OUT/server.crt"
chmod 0600 "$OUT/server.key"
# The postgres:16-alpine server runs as uid/gid 70 and refuses a key readable by others.
chown 70:70 "$OUT/server.key" "$OUT/server.crt"
rm -rf "$TMP"
echo "local certificates created"
