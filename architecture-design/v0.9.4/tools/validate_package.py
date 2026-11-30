#!/usr/bin/env python3
"""Structural and consistency validation of the CII architecture package 0.9.4 (PKG-V-01 … PKG-V-06, N §3).

    python tools/validate_package.py            # all checks; exit 1 if any check fails

Checks: required inventory; JSON/YAML parse; markdown links and package path references; letter-section references
(e.g. "G §5.3.1", "E §3.14"); referenced spec files exist; enumeration consistency between conventions §3, the DDL,
the YAML specs, the F contracts and the reference models; retired enum values absent outside historical context;
sql/ equals a fresh extraction of E §3; version labels (README, Q, A, manifest); Mermaid block sanity.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import extract_sql  # noqa: E402

VERSION = "0.9.4"
HISTORICAL = {"REVISION_NOTES_0.9.1.md", "REVISION_NOTES_0.9.2.md"}
LETTER_FILES = {
    "A": "A_EXECUTIVE_SUMMARY.md", "C": "C_C4_DIAGRAMS.md", "D": "D_SEQUENCE_DIAGRAMS.md", "E": "E_DATA_MODEL.md",
    "F": "F_MODULES_AND_CONTRACTS.md", "G": "G_INGESTION_AND_SOURCE_LIFECYCLE.md", "H": "H_RETRIEVAL_AND_FINANCIAL_ENGINE.md",
    "I": "I_LANGGRAPH_WORKFLOW.md", "J": "J_UI_INFORMATION_ARCHITECTURE.md", "K": "K_SECURITY_AND_THREAT_MODEL.md",
    "L": "L_EVALUATION_AND_OBSERVABILITY.md", "M": "M_REPOSITORY_STRUCTURE.md", "N": "N_TEST_STRATEGY_AND_ACCEPTANCE.md",
    "O": "O_MILESTONE_PLAN.md", "Q": "Q_ARCHITECTURE_APPROVAL_CHECKLIST.md",
}
REQUIRED = ["README.md", "00_CONVENTIONS_AND_GLOSSARY.md", "00_SPECIFICATION_VALIDATION_REPORT.md", "P_RISKS_ASSUMPTIONS_DECISIONS.md",
            "REVISION_NOTES_0.9.3.md", "VALIDATION_REPORT_0.9.3.md", "REVISION_NOTES_0.9.4.md", "VALIDATION_REPORT_0.9.4.md", "MANIFEST.sha256.json",
            "registers/REVIEW_DEFECT_LEDGER.md", "registers/UNRESOLVED_DECISIONS_REGISTER.md", "registers/RISK_REGISTER.md",
            "registers/ASSUMPTIONS_REGISTER.md", "B_ADRS/README.md", "specs/availability_rules.v1.1.yaml",
            "specs/sec_access_policy.v1.1.yaml", "specs/integration_preflight.v1.1.yaml", "sql/0014_evaluation_freeze_enforcement.sql",
            "sql/0014_evaluation_freeze_enforcement.down.sql", "reference/cii_ref/rule_12b25.py",
            "reference/cii_ref/nt_part2_parser.py", "reference/cii_ref/archive_cik.py", "tests/db/test_evaluation_freeze_db.py",
            "tools/build_release.py", "tools/zip_portability.py", "tools/verify_release.sh", "evidence/BASELINE_IDENTITY.json"] + list(LETTER_FILES.values())
RETIRED = ["all_checked", "partial_checked", "none_checked", "manual_all_checked", "manual_not_all_checked", "manual_checked",
           "manual_not_checked", "not_checked", "valid_extension", "representation_partial", "representation_not_made",
           "representation_undetermined", "LateNoticeReason", "nt_part2@2.0.0"]

failures: list[str] = []
passes: list[str] = []


def check(name: str, problems: list[str]) -> None:
    (failures if problems else passes).append(name)
    print(f"[{'FAIL' if problems else 'PASS'}] {name}")
    for p in problems[:40]:
        print(f"         - {p}")
    if len(problems) > 40:
        print(f"         … {len(problems) - 40} more")


def md_files() -> list[Path]:
    return sorted(p for p in ROOT.rglob("*.md") if "release" not in p.parts)


def conv_enum(name: str) -> list[str]:
    text = (ROOT / "00_CONVENTIONS_AND_GLOSSARY.md").read_text(encoding="utf-8")
    row = next(l for l in text.splitlines() if l.startswith(f"| `{name}` |"))
    cell = row.split("|")[2]
    cell = cell.split(" — ")[0].split(" (")[0]
    return re.findall(r"`([^`]+)`", cell)


def ddl_check(table: str, column: str) -> list[str]:
    text = (ROOT / "E_DATA_MODEL.md").read_text(encoding="utf-8")
    start = text.index(f"CREATE TABLE cii.{table} (")
    body = text[start:text.index("\n);", start)]
    m = re.search(rf"\b{column}\b[^\n]*?(?:\n[^\n]*?)??CHECK \({column} IN \(([^)]*)\)", body, re.S)
    if not m:
        m = re.search(rf"CHECK \({column} IN \(([^)]*)\)\)", body, re.S)
    return re.findall(r"'([^']+)'", m.group(1)) if m else []


def same(label: str, ref: list[str], **others: list[str]) -> list[str]:
    out = []
    for k, v in others.items():
        if sorted(set(v)) != sorted(set(ref)):
            out.append(f"{label}: {k} {sorted(set(v) ^ set(ref))} differs from conventions")
    return out


def main() -> int:
    # 1. inventory
    check("inventory: required files present", [f"missing {r}" for r in REQUIRED if not (ROOT / r).exists()])

    # 2. JSON / YAML parse
    probs = []
    for p in sorted(ROOT.rglob("*.json")):
        if "release" in p.parts:
            continue
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            probs.append(f"{p.relative_to(ROOT)}: {e}")
    for p in sorted(ROOT.rglob("*.yaml")):
        try:
            yaml.safe_load(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            probs.append(f"{p.relative_to(ROOT)}: {e}")
    check("JSON and YAML files parse", probs)

    # 3. links and path references
    probs = []
    path_ref = re.compile(r"`((?:specs|registers|reference|tests|tools|sql|evidence|B_ADRS|release)/[A-Za-z0-9_./\-]+)`")
    # paths of the future implementation repository (M §2), not of this package
    impl_repo = ("tests/fixtures/", "tests/fakes/", "tests/security/", "tools/check_public_api.py")
    for p in md_files():
        if p.name in HISTORICAL:
            continue
        text = p.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if not (p.parent / target).resolve().exists():
                probs.append(f"{p.relative_to(ROOT)}: broken link {target}")
        for line in text.splitlines():
            for ref in path_ref.findall(line):
                ref = ref.rstrip(".")
                if "*" in ref or "<" in ref or ref.startswith(impl_repo):
                    continue
                if "→" in line and line.find(ref) < line.find("→"):
                    continue                                   # old name in a rename row ("old → new")
                if not (ROOT / ref).exists():
                    probs.append(f"{p.relative_to(ROOT)}: missing path {ref}")
    check("markdown links and package path references resolve", probs)

    # 4. letter-section references
    heads: dict[str, set[str]] = {}
    for letter, fname in LETTER_FILES.items():
        nums = set()
        for line in (ROOT / fname).read_text(encoding="utf-8").splitlines():
            m = re.match(r"^#{2,4}\s+(?:[A-Z]\.)?(\d+(?:\.\d+)*[a-z]?)[.\s]", line)
            if m:
                nums.add(m.group(1))
            m = re.match(r"^#{2,4}\s+([A-Z])\.(\d+(?:\.\d+)*)", line)
            if m:
                nums.add(m.group(2))
        heads[letter] = nums
    probs = []
    ref_re = re.compile(r"(?<![A-Za-z0-9-])([ACDEFGHIJKLMNOQ]) §(\d+(?:\.\d+)*[a-z]?)")
    for p in md_files():
        if p.name in HISTORICAL or p.parent.name == "registers" and p.name == "REVIEW_DEFECT_LEDGER.md":
            continue
        for letter, num in ref_re.findall(p.read_text(encoding="utf-8")):
            if num not in heads[letter]:
                probs.append(f"{p.relative_to(ROOT)}: {letter} §{num} has no heading")
    check("letter-section references resolve to headings", sorted(set(probs)))

    # 5. spec files referenced exist
    probs = []
    spec_ref = re.compile(r"\b([a-z_]+\.v\d+\.\d+(?:\.\d+)?(?:\.proposed)?\.(?:yaml|json))\b")
    known = {p.name for p in (ROOT / "specs").iterdir()}
    for p in md_files() + sorted((ROOT / "specs").glob("*.yaml")):
        if p.name in HISTORICAL:
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if "renamed from" in line or "0.9.2" in line and "v1.0.yaml" in line:
                continue
            for name in spec_ref.findall(line):
                if "→" in line and line.find(name) < line.find("→"):
                    continue                                   # old name in a rename row
                if f"config/{name}" in line and name not in known:
                    continue                                   # deployment target name in M §5, not a spec reference
                if name not in known and not name.startswith(("runtime_", "evaluation_dataset")):
                    probs.append(f"{p.relative_to(ROOT)}: {name}")
    check("referenced spec files exist in specs/", sorted(set(probs)))

    # 6. enumeration consistency (PKG-V-01)
    spec = yaml.safe_load((ROOT / "specs/availability_rules.v1.1.yaml").read_text(encoding="utf-8"))
    lfn = spec["late_filing_notices"]
    cls = lfn["classification"]
    parser = lfn["representation_parser"]
    e_text = (ROOT / "E_DATA_MODEL.md").read_text(encoding="utf-8")
    f_text = (ROOT / "F_MODULES_AND_CONTRACTS.md").read_text(encoding="utf-8")
    ref_rule = (ROOT / "reference/cii_ref/rule_12b25.py").read_text(encoding="utf-8")
    ref_arch = (ROOT / "reference/cii_ref/archive_cik.py").read_text(encoding="utf-8")
    probs = []
    nt = conv_enum("NtRepresentationStatus")
    probs += same("NtRepresentationStatus", nt, ddl=ddl_check("late_filing_notice", "representation_status"),
                  spec_classes=[s for g in cls["representation_classes"].values() for s in g])
    probs += same("Part2Layout", conv_enum("Part2Layout"), ddl=ddl_check("late_filing_notice", "part2_layout"),
                  spec=list(parser["layouts"]))
    probs += same("RepresentationEvidenceStatus", conv_enum("RepresentationEvidenceStatus"), spec=list(parser["statement_status"]))
    outcomes = [r["outcome"] for r in cls["precedence"] if r["outcome"]]
    probs += same("LateNoticeOutcome", conv_enum("LateNoticeOutcome"), spec=outcomes,
                  reference=re.findall(r'result\("([a-z_]+)"', ref_rule) + re.findall(r'"([a-z_]+)"}\[report_outcome\]', ref_rule)
                  + re.findall(r'"(extension_[a-z_]+)"', ref_rule))
    probs += same("ReportFilingOutcome", conv_enum("ReportFilingOutcome"), spec=cls["dimensions"]["report_outcome"])
    probs += same("NoticePresence", conv_enum("NoticePresence"), spec=cls["dimensions"]["notice_presence"])
    joint = {row["status"] for row in parser["joint_status"]}
    if not joint <= set(nt):
        probs.append(f"parser joint statuses {sorted(joint - set(nt))} not in NtRepresentationStatus")
    if set(parser["manual_review"]["values"]) - set(nt):
        probs.append("manual review values not in NtRepresentationStatus")
    m = re.search(r"failure_reasons\s+text\[\][^\n]*\n\s*CHECK \(failure_reasons <@ ARRAY\[(.*?)\]::text\[\]\)", e_text, re.S)
    probs += same("AvailabilityReason", conv_enum("AvailabilityReason"), ddl=re.findall(r"'([A-Z_]+)'", m.group(1)),
                  spec=list(spec["failure_reason_codes"]))
    if set(cls["availability_reason"].values()) - set(conv_enum("AvailabilityReason")):
        probs.append("classification.availability_reason uses unknown AvailabilityReason codes")
    probe_lit = re.search(r'outcome: Literal\[([^\]]+)\]; at: datetime', f_text).group(1)
    probs += same("ArchiveProbeOutcome", conv_enum("ArchiveProbeOutcome"), contract=re.findall(r'"([a-z_]+)"', probe_lit),
                  reference=["accepted"] + sorted({*re.findall(r'return "([a-z_]+)"', ref_arch)}))
    src_lit = re.search(r'source: Literal\[([^\]]+)\]\s+# ArchiveCandidateSource', f_text).group(1)
    probs += same("ArchiveCandidateSource", conv_enum("ArchiveCandidateSource"), contract=re.findall(r'"([a-z_]+)"', src_lit),
                  reference=re.findall(r'"(submitter_linked|catalogued_link|submitter_unlinked_probe)"', ref_arch))
    probs += same("ArchiveCikStatus", conv_enum("ArchiveCikStatus"), ddl=ddl_check("filing", "archive_cik_status"))
    probs += same("EvaluationFreezeKind", conv_enum("EvaluationFreezeKind"), ddl=ddl_check("evaluation_freeze", "freeze_kind"))
    probs += same("CaseSelection", conv_enum("CaseSelection"), ddl=ddl_check("evaluation_run", "case_selection"))
    probs += same("EvaluationProtocol", conv_enum("EvaluationProtocol"), ddl=ddl_check("evaluation_run", "protocol"))
    conv_text = (ROOT / "00_CONVENTIONS_AND_GLOSSARY.md").read_text(encoding="utf-8")
    eval_row = next(l for l in conv_text.splitlines() if l.startswith("| Evaluation | `EVAL_"))
    conv_codes: dict[str, str | None] = {}
    for mm in re.finditer(r"`(EVAL_[A-Z_]+)`(.*?)(?=`EVAL_|$)", eval_row):
        st = re.search(r"`(CIE\d\d)`", mm.group(2))
        conv_codes[mm.group(1)] = st.group(1) if st else None
    sql14 = (ROOT / "sql/0014_evaluation_freeze_enforcement.sql").read_text(encoding="utf-8")
    raised = set(re.findall(r"RAISE EXCEPTION '(EVAL_[A-Z_]+):.*?USING ERRCODE = '(CIE\d\d)'", sql14, re.S))
    for code, state in raised:
        if conv_codes.get(code) != state:
            probs.append(f"0014 raises {code} with {state}; conventions say {conv_codes.get(code)}")
    if {c for c, _ in raised} != set(conv_codes):
        probs.append(f"EVAL codes in conventions {sorted(conv_codes)} vs raised in 0014 {sorted({c for c, _ in raised})}")
    check("enumeration consistency: conventions = DDL = specs = contracts = reference models", probs)

    # 7. retired values only in historical context
    probs = []
    for p in md_files() + sorted((ROOT / "specs").glob("*.yaml")) + sorted((ROOT / "sql").glob("*.sql")):
        if p.name in HISTORICAL or p.name in ("REVISION_NOTES_0.9.3.md", "VALIDATION_REPORT_0.9.3.md", "REVISION_NOTES_0.9.4.md", "VALIDATION_REPORT_0.9.4.md", "REVIEW_DEFECT_LEDGER.md"):
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "0.9.2" in line or re.search(r"[Rr]eplac(es|ing)|withdrawn", line):
                continue
            for word in RETIRED:
                if re.search(rf"(?<![A-Za-z_]){re.escape(word)}(?![A-Za-z_])", line):
                    probs.append(f"{p.relative_to(ROOT)}:{i}: {word}")
    check("retired Rule 12b-25 values absent outside historical context", probs)

    # 8. sql/ in sync with E (PKG-V-02)
    files = extract_sql.migrations(e_text)
    stale = [n for n, s in files.items() if not (ROOT / "sql" / n).exists() or (ROOT / "sql" / n).read_text(encoding="utf-8") != s]
    extra = [p.name for p in (ROOT / "sql").glob("*.sql") if p.name not in files]
    check("sql/ equals a fresh extraction of E §3 (15 files)", [f"stale {n}" for n in stale] + [f"extra {n}" for n in extra]
          + ([] if len(files) == 15 else [f"expected 15 migration files, found {len(files)}"]))

    # 9. version labels (PKG-V-06)
    probs = []
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    q = (ROOT / "Q_ARCHITECTURE_APPROVAL_CHECKLIST.md").read_text(encoding="utf-8")
    a = (ROOT / "A_EXECUTIVE_SUMMARY.md").read_text(encoding="utf-8")
    if f"**Package version:** {VERSION}" not in readme:
        probs.append("README does not state the package version 0.9.4")
    if f"package version ({VERSION})" not in q or "REVISION_NOTES_0.9.4.md" not in q:
        probs.append("Q does not name package version 0.9.4 and its revision notes")
    if re.search(r"package version \((0\.9\.[0-2])\)", q):
        probs.append("Q still names an older package version")
    if f"Package {VERSION}" not in a.split("\n", 3)[2]:
        probs.append("A status line does not name package 0.9.4")
    mpath = ROOT / "MANIFEST.sha256.json"
    if mpath.exists() and json.loads(mpath.read_text(encoding="utf-8")).get("version") != VERSION:
        probs.append("manifest version is not 0.9.4")
    check("version labels name package 0.9.4 (README, Q, A, manifest)", probs)

    # 10. Mermaid sanity
    probs = []
    kinds = ("flowchart", "graph", "sequenceDiagram", "stateDiagram-v2", "erDiagram", "classDiagram")
    n_blocks = 0
    for p in md_files():
        for i, block in enumerate(re.findall(r"```mermaid\n(.*?)```", p.read_text(encoding="utf-8"), re.S), 1):
            n_blocks += 1
            first = block.strip().splitlines()[0].strip()
            if not first.startswith(kinds):
                probs.append(f"{p.relative_to(ROOT)} block {i}: unknown diagram type {first!r}")
            body = re.sub(r"[|}o]{1,2}(--|\.\.)[|{o]{1,2}", " ", block) if first.startswith("erDiagram") else block
            if body.count("[") != body.count("]") or body.count("(") != body.count(")") or body.count("{") != body.count("}"):
                probs.append(f"{p.relative_to(ROOT)} block {i}: unbalanced brackets")
            if first.startswith("sequenceDiagram"):
                opens = len(re.findall(r"^\s*(alt|opt|loop|par|critical|break|rect)\b", block, re.M))
                ends = len(re.findall(r"^\s*end\s*$", block, re.M))
                if opens != ends:
                    probs.append(f"{p.relative_to(ROOT)} block {i}: {opens} blocks opened, {ends} closed")
    check(f"Mermaid blocks well-formed ({n_blocks} blocks; static check)", probs)

    print(f"\nSUMMARY: {len(passes)} passed, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
