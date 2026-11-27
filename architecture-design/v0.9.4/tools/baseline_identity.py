#!/usr/bin/env python3
"""Record the identity of the read-only baselines next to this package (evidence for VALIDATION_REPORT_0.9.4.md; first recorded for VALIDATION_REPORT_0.9.3.md §7).

Reads ../v0.9.1, ../v0.9.2, ../../architecture-design-0.9.2.zip and ../../SHA256SUMS.json (never writes to them) and
writes evidence/BASELINE_IDENTITY.json. Skips (and says so) whatever is not present.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import zip_portability  # noqa: E402


def tree(d: Path) -> dict[str, str]:
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*")) if p.is_file()}


def main() -> int:
    out: dict = {"generated_by": "tools/baseline_identity.py", "package": "0.9.4"}
    v091, v092 = ROOT.parent / "v0.9.1", ROOT.parent / "v0.9.2"
    if v091.exists() and v092.exists():
        a, b = tree(v091), tree(v092)
        m1 = json.loads((v091 / "MANIFEST.sha256.json").read_text(encoding="utf-8"))
        m2 = json.loads((v092 / "MANIFEST.sha256.json").read_text(encoding="utf-8"))
        out["v0.9.1_vs_v0.9.2"] = {
            "file_count": [len(a), len(b)],
            "byte_identical": a == b,
            "differing_files": sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k)),
            "manifest_version_field": [m1.get("version"), m2.get("version")],
            "manifest_sha256": [hashlib.sha256((v091 / "MANIFEST.sha256.json").read_bytes()).hexdigest(),
                                hashlib.sha256((v092 / "MANIFEST.sha256.json").read_bytes()).hexdigest()],
            "v0.9.1_contains_REVISION_NOTES_0.9.2": (v091 / "REVISION_NOTES_0.9.2.md").exists(),
            "v0.9.2_manifest_self_check": all(b.get(k) == h for k, h in m2["files"].items()) and
                                          set(b) - set(m2["files"]) == {"MANIFEST.sha256.json"},
            "conclusion": "architecture-design/v0.9.1/ is a byte copy of v0.9.2 (README, manifest and revision notes say 0.9.2); "
                          "the canonical 0.9.1 package is not in the repository (decision D-41)",
        }
    z = REPO / "architecture-design-0.9.2.zip"
    if z.exists():
        data = z.read_bytes()
        problems, contents = zip_portability.check_archive(data, z.name)
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
        same = v092.exists() and all((v092 / n).exists() and hashlib.sha256((v092 / n).read_bytes()).hexdigest() == h
                                     for n, h in contents.items()) and len(contents) == len(tree(v092))
        out["architecture-design-0.9.2.zip"] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "entries": len(names),
            "entries_with_backslash": sum("\\" in n for n in names),
            "create_system_values": sorted({i.create_system for i in zipfile.ZipFile(z).infolist()}),
            "content_equals_v0.9.2_after_separator_normalisation": same,
            "portability_problems": len(problems),
            "example_problem": problems[0] if problems else None,
            "python_zipfile_on_posix": "extracts 29 files with literal backslashes in their names into one flat directory",
        }
    sums = REPO / "SHA256SUMS.json"
    if sums.exists():
        s = json.loads(sums.read_text(encoding="utf-8"))
        mism = [k for k, h in s.items() if not (REPO / k).exists() or hashlib.sha256((REPO / k).read_bytes()).hexdigest() != h]
        out["root_SHA256SUMS.json"] = {"listed": len(s), "matching": len(s) - len(mism), "mismatching": mism,
                                       "note": "known since 0.9.1: master prompt replaced by the owner; re-seal is D-38"}
    try:
        out["git"] = {"main": subprocess.run(["git", "-C", str(REPO), "rev-parse", "main"], capture_output=True, text=True,
                                             check=True).stdout.strip()}
    except Exception:  # noqa: BLE001
        out["git"] = "unavailable"
    target = ROOT / "evidence" / "BASELINE_IDENTITY.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
