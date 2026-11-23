"""C-06 — Form 12b-25 Part II evidence parser nt_part2@3.0.0 (AV-U-07, AV-U-08, AV-U-09).

Every test name maps to a case required by the 0.9.3 corrective scope; see N §3 (availability row).
"""

import re

import pytest

from cii_ref.nt_part2_parser import normalize, parse_part2, parser_spec
from nt_fixtures import PART2_HEAD, PART3, PREAMBLE, STMT_A, STMT_B, STMT_C, document


def statuses(ev):
    return ev.statements["REP_EFFORT"].status, ev.statements["REP_FILING_WITHIN"].status


# 1. both required representations present ------------------------------------------------------
def test_01_both_representations_marked_per_statement():
    ev = parse_part2(document(a="☒", b="☒", c="☐"))
    assert ev.layout == "per_statement"
    assert statuses(ev) == ("marked", "marked")
    assert ev.joint_status == "both_marked"


# 2./3. only one representation ----------------------------------------------------------------
def test_02_only_first_representation_marked():
    ev = parse_part2(document(a="[X]", b="[ ]", c="[ ]"))
    assert statuses(ev) == ("marked", "unmarked")
    assert ev.joint_status == "partial"


def test_03_only_second_representation_marked():
    ev = parse_part2(document(a="☐", b="☒", c="☐"))
    assert statuses(ev) == ("unmarked", "marked")
    assert ev.joint_status == "partial"


# 4. neither ------------------------------------------------------------------------------------
def test_04a_neither_representation_marked_per_statement():
    ev = parse_part2(document(a="☐", b="☐", c="☐"))
    assert ev.joint_status == "neither"


def test_04b_single_box_unchecked_means_neither():
    ev = parse_part2(document(box="☐"))
    assert ev.layout == "single_box"
    assert statuses(ev) == ("group_unmarked", "group_unmarked")
    assert ev.joint_status == "neither"


# 5. unrelated checked checkbox ----------------------------------------------------------------
def test_05a_only_accountant_statement_checked_is_unrelated():
    ev = parse_part2(document(a="☐", b="☐", c="☒"))
    assert ev.statements["STMT_ACCOUNTANT"].status == "marked"
    assert ev.joint_status == "neither"           # (c) is not a Rule 12b-25(b)(2) representation


def test_05b_checked_boxes_outside_part2_are_ignored():
    # cover "Check one" box and Part IV Yes/No boxes are checked; Part II per-statement boxes unchecked
    ev = parse_part2(document(a="☐", b="☐", c="☐", cover_10k="☒", p4a="☒", p4b="☒"))
    assert ev.joint_status == "neither"
    assert [m.glyph for m in ev.markers] == ["☐", "☐", "☐"]   # only the three Part II markers are in scope
    both = parse_part2(document(a="☒", b="☒", c="☐", cover_10k="☒", p4a="☒", p4b="☒"))
    assert both.joint_status == "both_marked" and len(both.markers) == 3


def test_05c_stray_checked_marker_in_part2_does_not_count():
    # a checked marker inside the preamble, far from every label, with no statement markers at all
    body = PREAMBLE.replace("the following should be completed.", "the following ☒ should be completed.") \
        + STMT_A + STMT_B + STMT_C
    ev = parse_part2(document(part2_body=body))
    assert ev.unassociated_markers and ev.layout == "unrecognized"
    assert ev.joint_status == "undetermined"      # never treated as sufficient evidence


# 6. ambiguous association -----------------------------------------------------------------------
def test_06a_two_same_state_markers_on_one_statement_are_ambiguous():
    ev = parse_part2(document(a="☒", a_after="☒", b="☒"))
    assert ev.statements["REP_EFFORT"].status == "ambiguous"
    assert ev.joint_status == "undetermined"


def test_06b_repeated_statement_label_is_ambiguous():
    body = PREAMBLE + "☒ " + STMT_A + "☒ " + STMT_B + "☐ " + STMT_B + STMT_C
    ev = parse_part2(document(part2_body=body))
    assert ev.statements["REP_FILING_WITHIN"].status == "ambiguous"
    assert ev.joint_status == "undetermined"


def test_06c_extra_unassociated_marker_with_per_statement_marks():
    body = PREAMBLE + "☒ " + STMT_A + "☒ " + STMT_B.replace("following the prescribed due date; or",
                                                          "following the prescribed due date ☒; or") + STMT_C
    ev = parse_part2(document(part2_body=body))
    assert ev.layout == "unrecognized"
    assert ev.joint_status == "undetermined"


# 7. contradictory evidence ----------------------------------------------------------------------
def test_07_checked_and_unchecked_marker_on_same_statement():
    ev = parse_part2(document(a="☒", a_after="☐", b="☒"))
    assert ev.statements["REP_EFFORT"].status == "contradictory"
    assert ev.joint_status == "contradictory"


# 8. missing or malformed markers ----------------------------------------------------------------
def test_08a_second_statement_marker_missing():
    ev = parse_part2(document(a="☒", c="☒"))
    assert ev.statements["REP_FILING_WITHIN"].status == "marker_missing"
    assert ev.joint_status == "undetermined"      # one checked box never establishes both


def test_08b_malformed_marker():
    ev = parse_part2(document(a="☒", b="[v]"))
    assert ev.statements["REP_FILING_WITHIN"].status == "malformed_marker"
    assert ev.joint_status == "undetermined"


@pytest.mark.parametrize("tok", ["(x)", "( )", "[xx]", "[?]"])
def test_08c_other_malformed_tokens(tok):
    ev = parse_part2(document(a=tok, b="☒"))
    assert ev.statements["REP_EFFORT"].status == "malformed_marker"
    assert ev.joint_status == "undetermined"


def test_08d_no_markers_at_all():
    ev = parse_part2(document())
    assert statuses(ev) == ("marker_missing", "marker_missing")
    assert ev.joint_status == "undetermined"


def test_08e_part3_heading_missing_scope_not_bounded():
    ev = parse_part2(document(a="☒", b="☒", part3="Narrative follows.\n"))
    assert ev.layout == "scope_not_found" and ev.joint_status == "undetermined"


def test_08f_part2_heading_missing_or_repeated():
    assert parse_part2(document(a="☒", b="☒", part2_head="PART II\n")).joint_status == "undetermined"
    twice = document(a="☒", b="☒").replace(PART2_HEAD, PART2_HEAD + PART2_HEAD)
    ev = parse_part2(twice)
    assert ev.scope_status == "ambiguous" and ev.joint_status == "undetermined"


def test_08g_statement_text_not_recognised():
    body = PREAMBLE + "☒ (a) Reasons are described in Part III;\n" + "☒ " + STMT_B + STMT_C
    ev = parse_part2(document(part2_body=body))
    assert ev.statements["REP_EFFORT"].status == "statement_not_found"
    assert ev.joint_status == "undetermined"


# 9. multiple nearby statements --------------------------------------------------------------------
def test_09a_compact_inline_statements():
    body = (PREAMBLE + "☒ " + STMT_A.strip() + " ☐ " + STMT_B.strip() + " ☐ " + STMT_C.strip() + "\n")
    ev = parse_part2(document(part2_body=body))
    assert ev.layout == "per_statement"
    assert statuses(ev) == ("marked", "unmarked")
    assert ev.joint_status == "partial"


def test_09b_marker_at_end_of_statement_a_belongs_to_b_only():
    # marker trails statement (a) but sits within the gap before label (b): it governs (b), never (a)
    body = PREAMBLE + STMT_A.strip() + " ☒ " + STMT_B + STMT_C
    ev = parse_part2(document(part2_body=body))
    assert ev.statements["REP_EFFORT"].status == "marker_missing"
    assert ev.statements["REP_FILING_WITHIN"].status == "marked"
    assert ev.joint_status == "undetermined"


def test_09c_preamble_phrase_and_rule_references_are_not_statements():
    ev = parse_part2(document(a="☒", b="☒"))
    a = ev.statements["REP_EFFORT"]
    scope_text = normalize(document(a="☒", b="☒"))[ev.scope[0]:ev.scope[1]]
    assert scope_text.index("unreasonable effort or expense") < a.label_start   # preamble occurrence precedes (a)
    assert "12b-25(b)" in scope_text and ev.joint_status == "both_marked"


# 10. boundary of the positional association rule ---------------------------------------------------
GAP = parser_spec()["association"]["max_marker_gap_chars"]


@pytest.mark.parametrize("gap,expected", [(1, "both_marked"), (GAP, "both_marked"), (GAP + 1, "undetermined")])
def test_10_gap_boundary_before_label(gap, expected):
    pad = "~" * (gap - 1)                       # marker end -> label start distance == gap characters
    body = PREAMBLE + "☒ " + STMT_A + "☒" + " " + pad + STMT_B + STMT_C
    ev = parse_part2(document(part2_body=body))
    b = ev.statements["REP_FILING_WITHIN"]
    text = normalize(document(part2_body=body))[ev.scope[0]:ev.scope[1]]
    marker = [m for m in ev.markers if m.start < b.label_start][-1]
    assert b.label_start - marker.end == gap
    assert ev.joint_status == expected


@pytest.mark.parametrize("gap,expected", [(GAP, "both_marked"), (GAP + 1, "undetermined")])
def test_10b_gap_boundary_after_label(gap, expected):
    pad = "~" * (gap - 1)
    stmt_b = STMT_B[:3] + " " + pad + "☒" + STMT_B[3:]
    body = PREAMBLE + "☒ " + STMT_A + stmt_b + STMT_C
    ev = parse_part2(document(part2_body=body))
    assert ev.joint_status == expected


# single box (official form layout, E-32) ----------------------------------------------------------
def test_11_single_checked_box_is_group_marked_and_needs_review():
    ev = parse_part2(document(box="☒"))
    assert ev.layout == "single_box"
    assert statuses(ev) == ("group_marked", "group_marked")
    assert ev.joint_status == "group_marked"      # never 'both_marked'
    assert "single_box_requires_review" in ev.notes


def test_12_single_box_never_inferred_when_extra_marker_present():
    ev = parse_part2(document(box="☒", c="☐"))
    assert ev.layout != "single_box" and ev.joint_status == "undetermined"


def test_13_determinism_and_whitespace_invariance():
    doc = document(a="☒", b="☐", c="☐")
    first = parse_part2(doc)
    for _ in range(5):
        assert parse_part2(doc).detail() == first.detail()
    spaced = re.sub(r" ", "  \n ", doc)
    assert parse_part2(spaced).joint_status == first.joint_status == "partial"


def test_14_regression_v092_nearest_marker_rule_would_accept_single_box():
    """Documents the 0.9.2 defect: the nearest-marker rule associates one box with both anchors."""
    doc = normalize(document(box="☒"))
    scope = doc[doc.index("PART II"):doc.index("PART III")]
    markers = [m.start() for m in re.finditer("☒|☐", scope)]
    nearest = {}
    for rep, anchor in (("REP_EFFORT", "unreasonable effort"), ("REP_FILING_WITHIN", "will be filed")):
        pos = re.search(anchor, scope).start()
        nearest[rep] = min(markers, key=lambda m: abs(m - pos))
    assert nearest["REP_EFFORT"] == nearest["REP_FILING_WITHIN"]          # v2 => 'all_checked' from ONE box
    assert parse_part2(document(box="☒")).joint_status != "both_marked"   # v3 does not
