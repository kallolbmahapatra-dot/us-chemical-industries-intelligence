#!/usr/bin/env python3
"""Build MANIFEST.sha256.json and the deterministic, portable release ZIP for package 0.9.4.

Manifest convention (recorded inside the manifest): every regular file of the package directory is listed with its
SHA-256, except MANIFEST.sha256.json itself and the release/ directory (the archive and its checksum, which contain or
depend on the manifest). The release ZIP contains every listed file plus MANIFEST.sha256.json, with forward-slash entry
names relative to the package root, sorted, fixed timestamps and Unix permissions, so the same tree always yields the
same bytes.

    python tools/build_release.py manifest     # (re)write MANIFEST.sha256.json
    python tools/build_release.py zip          # write release/architecture-design-0.9.4.zip (+ .sha256)
    python tools/build_release.py verify       # verify the manifest against the tree (exit 1 on any difference)
"""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.9.4"
MANIFEST = "MANIFEST.sha256.json"
RELEASE_DIR = "release"
ZIP_NAME = f"architecture-design-{VERSION}.zip"
EPOCH = (2026, 11, 23, 0, 0, 0)
FORBIDDEN_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def package_files() -> list[str]:
    out = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel == MANIFEST or rel.startswith(RELEASE_DIR + "/"):
            continue
        if FORBIDDEN_PARTS & set(rel.split("/")) or rel.endswith((".pyc", ".pyo")):
            raise SystemExit(f"refusing to seal a build artefact: {rel} (remove caches first)")
        out.append(rel)
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_manifest() -> dict:
    files = {rel: sha256(ROOT / rel) for rel in package_files()}
    manifest = {
        "package": "CII architecture design",
        "version": VERSION,
        "status": "PROPOSED - NOT APPROVED",
        "generated": "2026-11-27",
        "revises": "0.9.3 (see REVISION_NOTES_0.9.4.md)",
        "baseline_reference": "../v0.9.3/MANIFEST.sha256.json (read-only parent package; parent SHA-256 e08a8bd1996b115fff880857f06ddab6e5cbda6711d71aa8937cb7508dc79938)",
        "convention": {
            "listed": "every regular file under architecture-design/v0.9.4/ with its SHA-256 (lowercase hex) and a forward-slash path",
            "excluded_from_listing": [MANIFEST, f"{RELEASE_DIR}/*"],
            "excluded_from_listing_but_in_archive": [MANIFEST],
            "archive": f"{RELEASE_DIR}/{ZIP_NAME}: listed files + {MANIFEST}; checksum in {RELEASE_DIR}/{ZIP_NAME}.sha256",
            "verify": "python tools/build_release.py verify && python tools/zip_portability.py "
                      f"{RELEASE_DIR}/{ZIP_NAME} --manifest {MANIFEST}",
        },
        "file_count": len(files),
        "files": files,
    }
    (ROOT / MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return manifest


def verify_manifest() -> list[str]:
    m = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
    problems = []
    if m.get("version") != VERSION:
        problems.append(f"manifest version {m.get('version')!r} != {VERSION}")
    actual = set(package_files())
    for rel, h in m["files"].items():
        if rel not in actual:
            problems.append(f"listed but missing: {rel}")
        elif sha256(ROOT / rel) != h:
            problems.append(f"hash mismatch: {rel}")
    for rel in sorted(actual - set(m["files"])):
        problems.append(f"present but not listed: {rel}")
    if m.get("file_count") != len(m["files"]):
        problems.append("file_count differs from the number of listed files")
    return problems


def build_zip() -> Path:
    m = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
    out_dir = ROOT / RELEASE_DIR
    out_dir.mkdir(exist_ok=True)
    out = out_dir / ZIP_NAME
    names = sorted(list(m["files"]) + [MANIFEST])
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in names:
            info = zipfile.ZipInfo(rel, date_time=EPOCH)
            info.create_system = 3                      # Unix
            info.external_attr = (0o100644 & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, (ROOT / rel).read_bytes())
    digest = sha256(out)
    (out_dir / (ZIP_NAME + ".sha256")).write_text(f"{digest}  {ZIP_NAME}\n", encoding="utf-8", newline="\n")
    return out


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "verify"
    if cmd == "manifest":
        m = build_manifest()
        print(f"wrote {MANIFEST}: {m['file_count']} files")
    elif cmd == "zip":
        out = build_zip()
        print(f"wrote {out.relative_to(ROOT)} sha256={sha256(out)}")
    elif cmd == "verify":
        problems = verify_manifest()
        for p in problems:
            print("PROBLEM", p)
        print("manifest:", "PASS" if not problems else f"FAIL ({len(problems)})")
        return 1 if problems else 0
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
