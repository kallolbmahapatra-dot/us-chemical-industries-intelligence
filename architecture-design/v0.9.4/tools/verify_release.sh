#!/usr/bin/env bash
# Seal and verify the 0.9.4 release: manifest -> ZIP -> checks -> release/VERIFICATION.txt (outside the manifest).
set -u
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
find . -name __pycache__ -type d -prune -exec rm -rf {} +
python3 tools/build_release.py manifest
python3 tools/build_release.py zip
OUT=release/VERIFICATION.txt
{
  echo "# CII architecture package 0.9.4 — release verification"
  echo "## manifest"
  echo "MANIFEST.sha256.json sha256: $(python3 -c "import hashlib;print(hashlib.sha256(open('MANIFEST.sha256.json','rb').read()).hexdigest())")"
  python3 tools/build_release.py verify
  echo "## release ZIP (portability, manifest equality, extraction to nested paths)"
  python3 tools/zip_portability.py release/architecture-design-0.9.4.zip --manifest MANIFEST.sha256.json --extract-check
  echo "## checksum file"
  cat release/architecture-design-0.9.4.zip.sha256
  (cd release && sha256sum -c architecture-design-0.9.4.zip.sha256)
  echo "## determinism: rebuilding the ZIP from the same tree gives the same bytes"
  A=$(sha256sum release/architecture-design-0.9.4.zip | cut -d' ' -f1)
  python3 tools/build_release.py zip >/dev/null
  B=$(sha256sum release/architecture-design-0.9.4.zip | cut -d' ' -f1)
  [ "$A" = "$B" ] && echo "identical: $A" || echo "DIFFERENT: $A vs $B"
  if [ -f ../../architecture-design-0.9.2.zip ]; then
    echo "## reproduction: the same checks on the historical 0.9.2 ZIP (expected FAIL; file not modified)"
    python3 tools/zip_portability.py ../../architecture-design-0.9.2.zip --manifest ../v0.9.2/MANIFEST.sha256.json --extract-check | sed -n '1,4p;/RESULT/p'
  fi
} > "$OUT" 2>&1
cat "$OUT"
