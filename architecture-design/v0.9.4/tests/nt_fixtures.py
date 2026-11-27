"""SYNTHETIC Form 12b-25 fixtures for parser tests (labelled synthetic; not SEC filings).

The Part II wording follows the official Form 12b-25 structure recorded in evidence E-32 (one
"Check box if appropriate" box governing statements (a), (b) and (c)). Real recorded NT fixtures
are captured at M4 with the CII User-Agent (A-27, A-28); this environment cannot reach sec.gov.
"""

COVER = (
    "SYNTHETIC FIXTURE — NOT AN SEC FILING\n"
    "UNITED STATES SECURITIES AND EXCHANGE COMMISSION\nFORM 12b-25\nNOTIFICATION OF LATE FILING\n"
    "(Check one): {cover_10k} Form 10-K ☐ Form 20-F ☐ Form 11-K {cover_10q} Form 10-Q ☐ Form 10-D ☐ Form N-CEN ☐ Form N-CSR\n"
    "For Period Ended: December 31, 2025\n"
    "PART I — REGISTRANT INFORMATION\nExample Synthetic Chemicals Inc.\n100 Example Way, Example City, DE 19999\n"
)
PART2_HEAD = "PART II — RULES 12b-25(b) AND (c)\n"
PREAMBLE = ("If the subject report could not be filed without unreasonable effort or expense and the registrant "
            "seeks relief pursuant to Rule 12b-25(b), the following should be completed. (Check box if appropriate)\n")
STMT_A = ("(a) The reason described in reasonable detail in Part III of this form could not be eliminated "
          "without unreasonable effort or expense;\n")
STMT_B = ("(b) The subject annual report, semi-annual report, transition report on Form 10-K, Form 20-F, Form 11-K, "
          "Form N-CEN, or Form N-CSR, or portion thereof, will be filed on or before the fifteenth calendar day "
          "following the prescribed due date; or the subject quarterly report or transition report on Form 10-Q or "
          "subject distribution report on Form 10-D, or portion thereof, will be filed on or before the fifth "
          "calendar day following the prescribed due date; and\n")
STMT_C = ("(c) The accountant's statement or other exhibit required by Rule 12b-25(c) has been attached if applicable.\n")
PART3 = ("PART III — NARRATIVE\nState below in reasonable detail why Forms 10-K, 20-F, 11-K, 10-Q, 10-D, N-CEN, N-CSR, "
         "or the transition report or portion thereof, could not be filed within the prescribed time period.\n"
         "The registrant requires additional time to complete its year-end close.\n")
PART4 = ("PART IV — OTHER INFORMATION\n(1) Name and telephone number of person to contact: Example Person (555) 555-0100\n"
         "(2) Have all other periodic reports required under Section 13 or 15(d) been filed? {p4a} Yes ☐ No\n"
         "(3) Is it anticipated that any significant change in results of operations will be reflected? ☐ Yes {p4b} No\n")


def document(*, box="", a="", b="", c="", a_after="", b_after="", part2_body=None, cover_10k="☒", cover_10q="☐",
             p4a="☒", p4b="☒", part2_head=PART2_HEAD, part3=PART3, preamble=PREAMBLE) -> str:
    """Assemble a synthetic NT 10-K. `box` is the single Part II box placed after the preamble (official layout);
    `a`/`b`/`c` are per-statement markers placed before each label; `a_after`/`b_after` after the label."""
    def stmt(text: str, before: str, after: str) -> str:
        label, rest = text[:3], text[3:]
        return (before + " " if before else "") + label + (" " + after if after else "") + rest
    body = part2_body if part2_body is not None else (
        preamble + (box + " " if box else "") + stmt(STMT_A, a, a_after) + stmt(STMT_B, b, b_after) + stmt(STMT_C, c, ""))
    return (COVER.format(cover_10k=cover_10k, cover_10q=cover_10q) + part2_head + body + part3
            + PART4.format(p4a=p4a, p4b=p4b))
