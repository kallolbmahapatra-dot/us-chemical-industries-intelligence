"""Writes the SYNTHETIC filing fixtures of this directory (run by hand; never by pytest).

    .venv/bin/python -m tests.fixtures.ingestion.make_synthetic_fixtures          # rewrite
    .venv/bin/python -m tests.fixtures.ingestion.make_synthetic_fixtures --check  # compare

Every company, number and sentence is invented. The documents imitate the layout features the
normalizer and sectioners must handle (inline-XBRL hidden header, hidden elements, scripts,
comments, no-break spaces, TOC hyperlinks, one-row heading tables, page breaks with page numbers,
data tables, notes headings, an incorporated-by-reference stub, a duplicate heading).
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).parent
COMPANY = "Synthetic Polymers Corp."
TOPICS = (
    ("resin", "specialty resins", "coatings customers"),
    ("catalyst", "polymerization catalysts", "packaging converters"),
    ("additive", "performance additives", "automotive suppliers"),
    ("solvent", "recovered solvents", "industrial cleaners"),
    ("pigment", "inorganic pigments", "paint manufacturers"),
)


def sentences(seed: int, count: int) -> str:
    words = []
    for index in range(count):
        noun, product, buyer = TOPICS[(seed + index) % len(TOPICS)]
        variant = (seed * 7 + index * 3) % 5
        if variant == 0:
            words.append(
                f"The company produces {product} at its fictional plant number {seed + index} "
                f"and sells them to {buyer} under multi-year supply agreements."
            )
        elif variant == 1:
            words.append(
                f"Demand for {product} depends on construction activity, regional inventory "
                f"levels and the pricing of {noun} feedstocks."
            )
        elif variant == 2:
            words.append(
                f"Management reviews the {noun} business each quarter and compares results with "
                f"the internal plan for segment {seed % 4 + 1}."
            )
        elif variant == 3:
            words.append(
                f"Environmental permits for the {noun} units require monitoring of emissions, "
                f"waste water and stored raw materials."
            )
        else:
            words.append(
                f"No assurance can be given that {buyer} will continue to purchase {product} at "
                f"historical volumes or prices."
            )
    return " ".join(words)


def para(seed: int, count: int = 6) -> str:
    return f'<p style="margin:0">{sentences(seed, count)}</p>\n'


def page_break(number: int) -> str:
    return f'<p style="text-align:center">{number}</p>\n<hr style="page-break-after:always"/>\n'


def data_table(caption_seed: int, rows: int) -> str:
    lines = [
        "<table>",
        "<tr><td></td><td><b>2025</b></td><td></td><td><b>2024</b></td></tr>",
    ]
    for index in range(rows):
        value_a = 1000 + caption_seed * 37 + index * 113
        value_b = 900 + caption_seed * 29 + index * 97
        label = (
            "Net sales",
            "Cost of sales",
            "Selling expenses",
            "Research costs",
            "Interest expense",
            "Income taxes",
        )[index % 6]
        lines.append(
            f"<tr><td>{label} {index + 1}</td><td>$</td><td>{value_a:,}</td><td>$</td>"
            f"<td>({value_b:,}</td><td>)</td></tr>"
        )
    lines.append("</table>")
    return "\n".join(lines) + "\n"


def ten_k() -> str:
    toc_items = [
        ("item1", "Item 1.", "Business"),
        ("item1a", "Item 1A.", "Risk Factors"),
        ("item1b", "Item 1B.", "Unresolved Staff Comments"),
        ("item1c", "Item 1C.", "Cybersecurity"),
        ("item2", "Item 2.", "Properties"),
        ("item3", "Item 3.", "Legal Proceedings"),
        ("item4", "Item 4.", "Mine Safety Disclosures"),
        ("item5", "Item 5.", "Market for Registrant's Common Equity"),
        ("item7", "Item 7.", "Management's Discussion and Analysis"),
        ("item7a", "Item 7A.", "Quantitative and Qualitative Disclosures About Market Risk"),
        ("item8", "Item 8.", "Financial Statements and Supplementary Data"),
        ("item9a", "Item 9A.", "Controls and Procedures"),
        ("item10", "Item 10.", "Directors, Executive Officers and Corporate Governance"),
    ]
    out = [
        '<?xml version="1.0" encoding="utf-8"?>\n',
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">\n',
        "<head><title>SYNTHETIC 10-K</title><style>p { font-size: 10pt }</style>\n",
        '<meta http-equiv="Content-Type" content="text/html; charset=utf-8"/></head>\n<body>\n',
        (
            '<div style="display:none"><ix:header><ix:hidden>'
            '<ix:nonNumeric name="dei:EntityRegistrantName" contextRef="c1">'
            "HIDDEN REGISTRANT</ix:nonNumeric></ix:hidden></ix:header></div>\n"
        ),
        "<script>window.hidden = 'never visible';</script>\n",
        "<!-- a comment that must not appear -->\n",
        '<p style="text-align:center"><b>UNITED STATES SECURITIES AND EXCHANGE COMMISSION</b></p>\n',
        '<p style="text-align:center"><b>FORM 10-K</b></p>\n',
        f"<p>{COMPANY} (SYNTHETIC FIXTURE)&#160;&#160;&#160;Commission file number 001-00000</p>\n",
        (
            "<p>Annual report for the fiscal year ended December&#160;31, 2025. Registrant name: "
            '<ix:nonNumeric name="dei:EntityRegistrantName" contextRef="c1">'
            f"{COMPANY}</ix:nonNumeric>.</p>\n"
        ),
        '<p style="display:none">This paragraph is hidden and must not appear.</p>\n',
        para(1, 4),
        page_break(1),
        "<p><b>TABLE OF CONTENTS</b></p>\n",
    ]
    for anchor, label, title in toc_items:
        out.append(f'<p><b><a href="#{anchor}">{label} {title}</a></b></p>\n')
    out.append(page_break(2))
    # Item 1 with an <a name> anchor and a bold heading paragraph.
    out.append('<p><a name="item1"></a><b>Item 1. Business</b></p>\n')
    for seed in range(10, 18):
        out.append(para(seed, 7))
    out.append("<p><b>Raw Materials</b></p>\n")
    out.append(para(19, 6))
    out.append(page_break(3))
    # Item 1A laid out as a one-row, two-cell table.
    out.append(
        '<table id="item1a"><tr><td><b>Item 1A.</b></td><td><b>Risk Factors</b></td></tr></table>\n'
    )
    for seed in range(20, 30):
        out.append(para(seed, 7))
    out.append(page_break(4))
    out.append("<p><b>Item 1A. Risk Factors (continued)</b></p>\n")
    out.append(para(31, 5))
    out.append('<p id="item1b"><b>Item 1B. Unresolved Staff Comments</b></p>\n<p>None.</p>\n')
    out.append('<p id="item1c"><b>Item 1C. Cybersecurity</b></p>\n')
    out.append(para(33, 6))
    out.append('<h2 id="item2">Item 2. Properties</h2>\n')
    out.append(para(34, 5))
    out.append('<p id="item3"><b>ITEM 3. LEGAL PROCEEDINGS</b></p>\n')
    out.append(para(35, 4))
    out.append('<p id="item4"><b>Item 4. Mine Safety Disclosures</b></p>\n<p>Not applicable.</p>\n')
    out.append(page_break(5))
    out.append('<p id="item5"><b>Item 5. Market for Registrant\'s Common Equity</b></p>\n')
    out.append(para(36, 5))
    out.append('<p id="item7"><b>Item 7. Management\'s Discussion and Analysis</b></p>\n')
    for seed in range(40, 48):
        out.append(para(seed, 7))
    out.append("<p><b>Results of Operations</b></p>\n")
    out.append(data_table(1, 6))
    out.append(para(48, 6))
    out.append(page_break(6))
    out.append(
        '<p id="item7a"><b>Item 7A. Quantitative and Qualitative Disclosures About Market Risk'
        "</b></p>\n"
    )
    out.append(para(50, 6))
    out.append('<p id="item8"><b>Item 8. Financial Statements and Supplementary Data</b></p>\n')
    out.append("<p><b>Consolidated Statements of Income</b></p>\n")
    out.append(data_table(2, 12))
    out.append("<p><b>Notes to Consolidated Financial Statements</b></p>\n")
    out.append("<p><b>Note 1 — Summary of Significant Accounting Policies</b></p>\n")
    for seed in range(60, 66):
        out.append(para(seed, 7))
    out.append("<p><b>Note 12 — Debt</b></p>\n")
    out.append(para(67, 6))
    out.append(data_table(3, 4))
    out.append(page_break(7))
    out.append('<p id="item9a"><b>Item 9A. Controls and Procedures</b></p>\n')
    out.append(para(70, 6))
    out.append(
        '<p id="item10"><b>Item 10. Directors, Executive Officers and Corporate Governance</b></p>\n'
        "<p>The information required by this item is incorporated by reference to the "
        "registrant's definitive proxy statement for the 2026 annual meeting.</p>\n"
    )
    out.append("<p><b>Item 15. Exhibits and Financial Statement Schedules</b></p>\n")
    out.append(para(80, 4))
    out.append("<p><b>SIGNATURES</b></p>\n")
    out.append(
        "<p>Pursuant to the requirements of the Securities Exchange Act of 1934, the registrant "
        "has duly caused this report to be signed on its behalf. (Synthetic signature.)</p>\n"
    )
    out.append("</body></html>\n")
    return "".join(out)


def ten_q() -> str:
    out = [
        "<html><head><title>SYNTHETIC 10-Q</title></head><body>\n",
        '<p style="text-align:center"><b>FORM 10-Q</b></p>\n',
        (
            f"<p>{COMPANY} (SYNTHETIC FIXTURE) quarterly report for the period ended "
            "September 30, 2025.</p>\n"
        ),
        para(100, 4),
        "<p><b>PART I — FINANCIAL INFORMATION</b></p>\n",
        "<p><b>Item 1. Financial Statements</b></p>\n",
        "<p><b>Condensed Consolidated Statements of Income</b></p>\n",
        data_table(4, 8),
        para(101, 6),
        "<p><b>Item 2. Management's Discussion and Analysis of Financial Condition</b></p>\n",
    ]
    for seed in range(102, 110):
        out.append(para(seed, 7))
    out += [
        "<p><b>Item 3. Quantitative and Qualitative Disclosures About Market Risk</b></p>\n",
        para(111, 5),
        "<p><b>Item 4. Controls and Procedures</b></p>\n",
        para(112, 5),
        "<p><b>PART II — OTHER INFORMATION</b></p>\n",
        "<p><b>Item 1. Legal Proceedings</b></p>\n",
        para(113, 5),
        "<p><b>Item 1A. Risk Factors</b></p>\n",
        para(114, 6),
        "<p><b>Item 2. Unregistered Sales of Equity Securities</b></p>\n<p>None.</p>\n",
        "<p><b>Item 6. Exhibits</b></p>\n",
        para(115, 3),
        "<p><b>SIGNATURES</b></p>\n<p>Signed on behalf of the registrant (synthetic).</p>\n",
        "</body></html>\n",
    ]
    return "".join(out)


def eight_k() -> str:
    return "".join(
        [
            "<html><head><title>SYNTHETIC 8-K</title></head><body>\n",
            '<p style="text-align:center"><b>FORM 8-K</b></p>\n',
            '<p style="text-align:center"><b>CURRENT REPORT</b></p>\n',
            f"<p>{COMPANY} (SYNTHETIC FIXTURE). Date of report: October 30, 2025.</p>\n",
            para(200, 3),
            "<p><b>Item 2.02 Results of Operations and Financial Condition.</b></p>\n",
            para(201, 6),
            "<p>A copy of the press release is furnished as Exhibit 99.1.</p>\n",
            "<p><b>Item 9.01 Financial Statements and Exhibits.</b></p>\n",
            "<p>(d) Exhibits. 99.1 Press release dated October 30, 2025 (synthetic).</p>\n",
            "<p><b>SIGNATURE</b></p>\n<p>Signed on behalf of the registrant (synthetic).</p>\n",
            "</body></html>\n",
        ]
    )


def ex99() -> str:
    return "".join(
        [
            "<html><body>\n",
            f"<p><b>{COMPANY.upper()} REPORTS THIRD QUARTER RESULTS (SYNTHETIC)</b></p>\n",
            para(300, 7),
            para(301, 7),
            "<p><b>Segment Results</b></p>\n",
            data_table(5, 5),
            para(302, 6),
            "<p><b>About the Company</b></p>\n",
            para(303, 4),
            "</body></html>\n",
        ]
    )


def ex13() -> str:
    return "".join(
        [
            "<html><body>\n",
            "<p><b>2025 ANNUAL REPORT TO SHAREHOLDERS (SYNTHETIC)</b></p>\n",
            para(400, 4),
            "<p><b>Management's Discussion and Analysis of Financial Condition</b></p>\n",
            para(401, 7),
            para(402, 7),
            "<p><b>Consolidated Statements of Income</b></p>\n",
            data_table(6, 6),
            "<p><b>Consolidated Statements of Cash Flows</b></p>\n",
            data_table(7, 4),
            "<p><b>Notes to the Consolidated Financial Statements</b></p>\n",
            para(403, 7),
            "</body></html>\n",
        ]
    )


FIXTURES = {
    "synthetic_10k.htm": ten_k,
    "synthetic_10q.htm": ten_q,
    "synthetic_8k.htm": eight_k,
    "synthetic_ex99.htm": ex99,
    "synthetic_ex13.htm": ex13,
}


def main(argv: list[str]) -> int:
    check = "--check" in argv
    stale = []
    for name, build in FIXTURES.items():
        content = build().encode("utf-8")
        path = HERE / name
        if check:
            if not path.exists() or path.read_bytes() != content:
                stale.append(name)
        else:
            path.write_bytes(content)
    if stale:
        print("stale fixtures: " + ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
