"""Write ``config/sec_registrants.v1.json`` from SEC's ``company_tickers_exchange.json``.

The snapshot lets the research agent tell a company that is an SEC registrant outside CII's US
chemical-industry catalogue ("What was Apple's revenue?") from an industry-wide question, without a
request to SEC per question. ``config/sec_access_policy.v1.1.yaml`` lists the file as an optional
cross-check (``tickers_exchange``); SEC does not guarantee its accuracy, so it is used only to recognise
names, never as a source of financial data or of the CII catalogue.

Usage (an operator step, contacts SEC once, honours the declared User-Agent)::

    python tools/refresh_sec_registrants.py --user-agent "Org contact@example.org" [--input FILE]

``--input`` reads an already downloaded copy instead of fetching it. One row per CIK:
``[cik, name, tickers, exchanges]``, sorted by CIK.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

SOURCE = "https://www.sec.gov/files/company_tickers_exchange.json"
OUTPUT = Path(__file__).resolve().parents[1] / "config" / "sec_registrants.v1.json"


def build(raw: dict[str, object], *, retrieved_at: str) -> dict[str, object]:
    fields = raw["fields"]
    assert fields == ["cik", "name", "ticker", "exchange"], fields
    rows: dict[int, dict[str, object]] = {}
    for cik, name, ticker, exchange in raw["data"]:  # type: ignore[union-attr]
        row = rows.setdefault(int(cik), {"name": str(name), "tickers": [], "exchanges": []})
        if ticker and ticker not in row["tickers"]:  # type: ignore[operator]
            row["tickers"].append(str(ticker))  # type: ignore[union-attr]
        if exchange and exchange not in row["exchanges"]:  # type: ignore[operator]
            row["exchanges"].append(str(exchange))  # type: ignore[union-attr]
    return {
        "id": "sec_registrants",
        "version": "1",
        "source": SOURCE,
        "retrieved_at": retrieved_at,
        "purpose": "Recognise SEC registrants named in a question that are outside the CII catalogue. "
        "Names only: never a source of financial data or of catalogue membership.",
        "fields": ["cik", "name", "tickers", "exchanges"],
        "count": len(rows),
        "data": [[cik, row["name"], row["tickers"], row["exchanges"]] for cik, row in sorted(rows.items())],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--user-agent", help="SEC fair-access User-Agent: organisation and contact email")
    parser.add_argument("--input", type=Path, help="a downloaded company_tickers_exchange.json")
    parser.add_argument("--retrieved-at", default=datetime.now(UTC).date().isoformat())
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    if args.input is not None:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
    else:
        if not args.user_agent:
            print("--user-agent is required to contact SEC", file=sys.stderr)
            return 2
        request = urllib.request.Request(SOURCE, headers={"User-Agent": args.user_agent})
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = json.load(response)
    snapshot = build(raw, retrieved_at=args.retrieved_at)
    rows = snapshot.pop("data")
    head = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))[:-1]
    # one registrant per line keeps diffs of a refresh readable
    body = ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows)  # type: ignore[union-attr]
    args.output.write_text(f'{head},"data":[\n{body}\n]}}\n', encoding="utf-8")
    snapshot["data"] = rows
    print(f"wrote {args.output} ({snapshot['count']} registrants)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
