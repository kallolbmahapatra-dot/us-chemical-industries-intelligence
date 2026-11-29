"""Add the SEC filing-header conformed names (all filers, header order) to ``corpus_selection.json``.

Production builds the chunk context from the filing header filers (``filing_header_filer``), not
from the submissions API name, so the contextual header of ``embed_text`` needs the header names.
Read from ``<accession>-index-headers.html`` on sec.gov."""

from __future__ import annotations

import html
import json
import re

from common import EVIDENCE, sec_get, write_json

_NAME = re.compile(r"COMPANY CONFORMED NAME:\s*(.+)")


def main() -> None:
    path = EVIDENCE / "corpus_selection.json"
    selection = json.loads(path.read_text(encoding="utf-8"))
    changed = 0
    for meta in selection["filings"]:
        acc = meta["accession"]
        url = f"https://www.sec.gov/Archives/edgar/data/{int(meta['cik'])}/{acc.replace('-', '')}/{acc}-index-headers.html"
        text = html.unescape(sec_get(url).decode("utf-8", "replace"))
        names = [m.strip() for m in _NAME.findall(text)]
        # the header repeats filer blocks; keep first occurrence order
        names = list(dict.fromkeys(names))
        if names != [meta["name"]]:
            changed += 1
        meta["header_names"] = names
    write_json(path, selection)
    print(json.dumps({"filings": len(selection["filings"]), "differs_from_submissions_name": changed}))


if __name__ == "__main__":
    main()
