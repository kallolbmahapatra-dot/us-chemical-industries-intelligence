#!/usr/bin/env python3
"""Portable-ZIP checks for CII release archives (package 0.9.3, PKG-V-05).

Checks every entry name against the PKWARE APPNOTE (forward slashes only) and Windows/macOS/Linux extraction hazards,
recurses into nested archives, and compares contents with a SHA-256 manifest. Exit 0 only if no problem is found.

    python tools/zip_portability.py ARCHIVE.zip [--manifest MANIFEST.sha256.json] [--extract-check]

--extract-check extracts the archive with Python's zipfile into a temporary directory and requires every manifest path to
appear at its nested location with the listed SHA-256 (the behaviour a POSIX extractor shows for backslash entries).
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path
from pathlib import PurePosixPath

RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
MAX_PATH = 240                      # headroom below Windows MAX_PATH (260) for a typical extraction directory
NESTED = (".zip", ".jar", ".7z", ".tar", ".gz", ".tgz", ".rar")
FORBIDDEN_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')


def name_problems(name: str) -> list[str]:
    p: list[str] = []
    if "\\" in name:
        p.append("backslash path separator (APPNOTE 4.4.17 requires '/'; POSIX extractors create flat files)")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        p.append("absolute path or drive letter")
    parts = name.replace("\\", "/").split("/")
    if any(s == ".." for s in parts):
        p.append("parent-directory segment '..' (path traversal)")
    for seg in parts:
        if not seg:
            continue
        stem = seg.split(".")[0].upper()
        if stem in RESERVED:
            p.append(f"Windows reserved name {seg!r}")
        if seg.endswith((".", " ")):
            p.append(f"segment {seg!r} ends with a dot or space (Windows strips it)")
        if FORBIDDEN_CHARS.search(seg):
            p.append(f"segment {seg!r} contains a character invalid on Windows")
    if len(name) > MAX_PATH:
        p.append(f"path longer than {MAX_PATH} characters")
    if not name.isascii():
        p.append("non-ASCII name (encoding depends on the extractor unless the UTF-8 flag is set)")
    return p


def check_archive(data: bytes, label: str, depth: int = 0) -> tuple[list[str], dict[str, str]]:
    problems: list[str] = []
    contents: dict[str, str] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        seen_ci: dict[str, str] = {}
        for info in z.infolist():
            n = info.filename
            for prob in name_problems(n):
                problems.append(f"{label}:{n}: {prob}")
            key = n.lower()
            if key in seen_ci and seen_ci[key] != n:
                problems.append(f"{label}:{n}: collides case-insensitively with {seen_ci[key]!r}")
            elif key in seen_ci:
                problems.append(f"{label}:{n}: duplicate entry")
            seen_ci[key] = n
            if info.flag_bits & 0x1:
                problems.append(f"{label}:{n}: encrypted entry")
            if info.is_dir():
                continue
            body = z.read(info)
            if n.lower().endswith(NESTED):
                problems.append(f"{label}:{n}: nested archive (not allowed in a CII release)")
                if n.lower().endswith(".zip") and depth < 3:
                    sub, _ = check_archive(body, f"{label}!{n}", depth + 1)
                    problems += sub
            contents[n.replace("\\", "/")] = hashlib.sha256(body).hexdigest()
    return problems, contents


def compare_manifest(contents: dict[str, str], manifest: dict) -> list[str]:
    files = manifest["files"]
    problems = []
    for rel, h in files.items():
        if rel not in contents:
            problems.append(f"manifest file missing from archive: {rel}")
        elif contents[rel] != h:
            problems.append(f"hash mismatch: {rel}")
    allowed_extra = set(manifest.get("convention", {}).get("excluded_from_listing_but_in_archive", []))
    for rel in contents:
        if rel not in files and rel not in allowed_extra:
            problems.append(f"archive entry not in manifest: {rel}")
    return problems


def extract_check(path: str, manifest: dict) -> list[str]:
    problems = []
    with tempfile.TemporaryDirectory() as d:
        with zipfile.ZipFile(path) as z:
            z.extractall(d)
        root = Path(d)
        for rel, h in manifest["files"].items():
            target = root.joinpath(*rel.split("/"))
            if not target.is_file():
                problems.append(f"after extraction, {rel} is not at its nested location")
            elif hashlib.sha256(target.read_bytes()).hexdigest() != h:
                problems.append(f"after extraction, {rel} has a different hash")
        flat = [p.name for p in root.iterdir() if "\\" in p.name]
        if flat:
            problems.append(f"{len(flat)} extracted file names contain a backslash (flat extraction)")
    return problems


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    path = argv[0]
    data = open(path, "rb").read()
    problems, contents = check_archive(data, PurePosixPath(path).name)
    if "--manifest" in argv:
        manifest = json.load(open(argv[argv.index("--manifest") + 1], encoding="utf-8"))
        problems += compare_manifest(contents, manifest)
        if "--extract-check" in argv:
            problems += extract_check(path, manifest)
    print(f"archive: {path}")
    print(f"sha256:  {hashlib.sha256(data).hexdigest()}")
    print(f"entries: {len(contents)} files")
    for p in problems:
        print(f"PROBLEM  {p}")
    print("RESULT   " + ("PASS" if not problems else f"FAIL ({len(problems)} problems)"))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
