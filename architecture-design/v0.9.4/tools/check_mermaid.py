#!/usr/bin/env python3
"""Render every Mermaid block of the package with mermaid-cli (real parser), if available.

    MMDC=/path/to/mmdc PUPPETEER_CONFIG=/path/to/puppeteer.json python tools/check_mermaid.py
Install once (outside the package): npm install @mermaid-js/mermaid-cli@11.4.2 (PUPPETEER_SKIP_DOWNLOAD=1 and a
puppeteer.json with "executablePath" of a local Chromium and "args": ["--no-sandbox"]). Exit 0 if all blocks render,
2 if mmdc is unavailable (reported as NOT RUN, never as a pass).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    mmdc = os.environ.get("MMDC") or shutil.which("mmdc")
    if not mmdc:
        print("NOT RUN: mmdc not found (set MMDC)")
        return 2
    cfg = os.environ.get("PUPPETEER_CONFIG")
    failures = total = 0
    with tempfile.TemporaryDirectory() as d:
        for p in sorted(ROOT.rglob("*.md")):
            if "release" in p.parts:
                continue
            for i, block in enumerate(re.findall(r"```mermaid\n(.*?)```", p.read_text(encoding="utf-8"), re.S), 1):
                total += 1
                src = Path(d) / f"{p.stem}_{i}.mmd"
                src.write_text(block, encoding="utf-8")
                cmd = [mmdc, "-q", "-i", str(src), "-o", str(src.with_suffix(".svg"))] + (["-p", cfg] if cfg else [])
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                ok = r.returncode == 0
                failures += 0 if ok else 1
                print(f"[{'PASS' if ok else 'FAIL'}] {p.relative_to(ROOT)} block {i}")
                if not ok:
                    print("       " + " ".join(r.stderr.split())[:300])
    print(f"RESULT {'PASS' if failures == 0 else 'FAIL'}: {total - failures}/{total} Mermaid blocks render")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
