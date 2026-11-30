"""Reference model of the Form 12b-25 Part II evidence parser `nt_part2@3.0.0` (C-06, package 0.9.3).

Normative source: specs/availability_rules.v1.1.yaml -> late_filing_notices.representation_parser
and G §5.3.1. The parser EXTRACTS AND CLASSIFIES EVIDENCE for later review; it never decides
whether a registrant complied with Rule 12b-25.

Key properties (asserted by tests/test_nt_part2_parser.py):
* The two Rule 12b-25(b)(2) representations — REP_EFFORT (statement (a)) and REP_FILING_WITHIN
  (statement (b)) — are located and evaluated independently, then combined by a fixed table.
* A checked marker anywhere in Part II is never sufficient: a marker counts for a statement only
  under the bounded positional rule (max_marker_gap_chars before or after the statement label).
* One marker never establishes both representations: the official form's single Part II box is
  recognised as layout `single_box` and yields joint status `group_marked`, which needs review
  unless the owner approves automatic acceptance (D-39; default false).
* Missing, malformed, ambiguous, unassociated or contradictory markers yield `undetermined` or
  `contradictory`; the scope is bounded by the Part II and Part III headings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from . import SPECS

SPEC_FILE = "availability_rules.v1.1.yaml"


@lru_cache(maxsize=1)
def parser_spec() -> dict:
    spec = yaml.safe_load((SPECS / SPEC_FILE).read_text(encoding="utf-8"))
    return spec["late_filing_notices"]["representation_parser"]


@dataclass(frozen=True)
class Marker:
    start: int
    end: int
    glyph: str
    state: str                      # checked | unchecked | malformed


@dataclass
class StatementEvidence:
    rep_id: str                     # REP_EFFORT | REP_FILING_WITHIN | STMT_ACCOUNTANT
    label: str                      # a | b | c
    status: str                     # RepresentationEvidenceStatus
    label_start: int | None = None
    label_end: int | None = None
    span_end: int | None = None
    markers: list[Marker] = field(default_factory=list)


@dataclass
class Part2Evidence:
    parser_version: str
    scope_status: str               # found | not_found | ambiguous
    scope: tuple[int, int] | None
    layout: str                     # per_statement | single_box | unrecognized | scope_not_found
    statements: dict[str, StatementEvidence]
    markers: list[Marker]
    unassociated_markers: list[Marker]
    joint_status: str               # NtRepresentationStatus (parser values)
    notes: list[str]

    def detail(self) -> list[dict]:
        """Shape of late_filing_notice.representation_detail (E §3.5) / RepresentationCheck (F §4.4)."""
        out = []
        for rep_id in ("REP_EFFORT", "REP_FILING_WITHIN"):
            s = self.statements[rep_id]
            m = s.markers[0] if len(s.markers) == 1 else None
            out.append({"rep_id": rep_id, "statement": s.label, "status": s.status, "layout": self.layout,
                        "label_offset": s.label_start, "marker_offset": m.start if m else None,
                        "marker_glyph": m.glyph if m else None, "marker_count": len(s.markers)})
        return out


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _marker_regex(spec: dict) -> re.Pattern:
    singles = [g for g in spec["markers"]["checked"] + spec["markers"]["unchecked"] if not g.startswith("[")]
    return re.compile(r"\(\s*[xX✓✔]?\s*\)|\[[^\[\]]{0,5}\]|[" + "".join(re.escape(g) for g in singles) + "]")


def _classify_marker(tok: str, spec: dict) -> str:
    checked, unchecked = spec["markers"]["checked"], spec["markers"]["unchecked"]
    if tok.startswith("("):
        return "malformed"
    if tok.startswith("["):
        inner = tok[1:-1].strip()
        if inner == "":
            return "unchecked"
        if inner in ("x", "X"):
            return "checked"
        return "malformed"
    if tok in checked:
        return "checked"
    if tok in unchecked:
        return "unchecked"
    return "malformed"  # pragma: no cover


def parse_part2(raw_text: str, *, single_box_auto_accept: bool | None = None) -> Part2Evidence:
    spec = parser_spec()
    if single_box_auto_accept is None:
        single_box_auto_accept = bool(spec["single_box_auto_accept"])
    text = normalize(raw_text)
    version = spec["version"]
    reps = spec["statements"]["required_keywords"]
    empty = {v["id"]: StatementEvidence(v["id"], k, "statement_not_found") for k, v in reps.items()}

    # 1. Scope: exactly one Part II heading; the first Part III heading after it closes the scope.
    flags = re.IGNORECASE
    starts = list(re.finditer(spec["scope"]["start_heading"], text, flags))
    if len(starts) != 1:
        status = "not_found" if not starts else "ambiguous"
        return Part2Evidence(version, status, None, "scope_not_found", empty, [], [], "undetermined",
                             [f"scope_{status}"])
    s0 = starts[0].end()
    end = re.search(spec["scope"]["end_heading"], text[s0:], flags)
    if not end:
        return Part2Evidence(version, "not_found", None, "scope_not_found", empty, [], [], "undetermined",
                             ["scope_end_not_found"])
    s1 = s0 + end.start()
    scope = text[s0:s1]

    # 2. Statement labels (a), (b), (c); references such as "Rule 12b-25(b)" are not labels.
    excl = re.compile(spec["statements"]["label_excluded_if_preceded_by"], flags)
    labels: dict[str, list[re.Match]] = {"a": [], "b": [], "c": []}
    for m in re.finditer(spec["statements"]["label_pattern"], scope):
        if excl.search(scope[max(0, m.start() - 12):m.start()]):
            continue
        labels[m.group(1).lower()].append(m)

    notes: list[str] = []
    statements: dict[str, StatementEvidence] = {}
    located: list[tuple[str, re.Match]] = []
    for key, conf in reps.items():
        found = labels[key]
        if len(found) == 1:
            located.append((key, found[0]))
        elif len(found) > 1:
            statements[conf["id"]] = StatementEvidence(conf["id"], key, "ambiguous")
            notes.append(f"label_{key}_repeated")
    located.sort(key=lambda kv: kv[1].start())
    if [k for k, _ in located] != sorted(k for k, _ in located):
        notes.append("labels_out_of_order")
    for i, (key, m) in enumerate(located):
        conf = reps[key]
        span_end = located[i + 1][1].start() if i + 1 < len(located) else len(scope)
        span = scope[m.start():span_end]
        ok = all(re.search(p, span, flags) for p in conf["all_of"])
        statements[conf["id"]] = StatementEvidence(conf["id"], key, "pending" if ok else "statement_not_found",
                                                   m.start(), m.end(), span_end)
    for key, conf in reps.items():
        statements.setdefault(conf["id"], StatementEvidence(conf["id"], key, "statement_not_found"))

    # 3. Markers in scope and bounded association.
    gap = int(spec["association"]["max_marker_gap_chars"])
    markers = [Marker(m.start(), m.end(), m.group(0), _classify_marker(m.group(0), spec))
               for m in _marker_regex(spec).finditer(scope)]
    assoc: dict[Marker, list[str]] = {mk: [] for mk in markers}
    for mk in markers:
        for st in statements.values():
            if st.label_start is None or st.status == "statement_not_found":
                continue
            before = mk.end <= st.label_start and st.label_start - mk.end <= gap
            after = mk.start >= st.label_end and mk.start - st.label_end <= gap
            if before or after:
                assoc[mk].append(st.rep_id)
    unassociated = [mk for mk, ids in assoc.items() if len(ids) == 0]
    doubly = {mk for mk, ids in assoc.items() if len(ids) > 1}
    for mk, ids in assoc.items():
        if len(ids) == 1:
            statements[ids[0]].markers.append(mk)

    for st in statements.values():
        if st.status != "pending":
            continue
        if any(mk in doubly for mk in markers if st.rep_id in assoc[mk]):
            st.status = "ambiguous"
        elif not st.markers:
            st.status = "marker_missing"
        elif len(st.markers) == 1:
            state = st.markers[0].state
            st.status = {"checked": "marked", "unchecked": "unmarked", "malformed": "malformed_marker"}[state]
        else:
            states = {mk.state for mk in st.markers}
            st.status = "contradictory" if {"checked", "unchecked"} <= states else "ambiguous"

    a, b = statements["REP_EFFORT"], statements["REP_FILING_WITHIN"]
    c = statements["STMT_ACCOUNTANT"]
    if unassociated:
        notes.append("unassociated_marker_in_scope")
    if doubly:
        notes.append("marker_associated_with_two_statements")

    # 4. Layout.
    layout = "unrecognized"
    located_ab = a.label_start is not None and b.label_start is not None and \
        a.status != "statement_not_found" and b.status != "statement_not_found"
    if "labels_out_of_order" not in notes and located_ab and not unassociated and not doubly:
        if len(markers) == 1 and len(a.markers) == 1 and not b.markers and not c.markers:
            layout = "single_box"
        elif len(a.markers) == 1 and len(b.markers) == 1:
            layout = "per_statement"

    if layout == "single_box":
        box = a.markers[0]
        group = {"checked": "group_marked", "unchecked": "group_unmarked", "malformed": "malformed_marker"}[box.state]
        a.status = b.status = group
        if c.status in ("marker_missing", "pending"):
            c.status = group

    # 5. Joint status (fixed precedence table; G §5.3.1).
    pair = {a.status, b.status}
    if "contradictory" in pair:
        joint = "contradictory"
    elif layout == "single_box":
        joint = {"group_marked": "group_marked", "group_unmarked": "neither"}.get(a.status, "undetermined")
        if joint == "group_marked" and not single_box_auto_accept:
            notes.append("single_box_requires_review")
    elif layout == "per_statement" and pair <= {"marked", "unmarked"}:
        joint = {frozenset({"marked"}): "both_marked", frozenset({"unmarked"}): "neither"}.get(frozenset(pair), "partial")
    else:
        joint = "undetermined"
    return Part2Evidence(version, "found", (s0, s1), layout, statements, markers, unassociated, joint, notes)
