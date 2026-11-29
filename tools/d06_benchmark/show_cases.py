"""List evaluation cases with their partition (dev / held-out / supplemental), query and binding."""

from __future__ import annotations

import json
import sys

from common import REPO

base = json.loads((REPO / "docs/evaluation/evaluation_dataset.json").read_text(encoding="utf-8"))
errata = json.loads((REPO / "docs/evaluation/evaluation_errata.v1.0.2.json").read_text(encoding="utf-8"))
dev = set(errata["dev_subset"])
cases = {c["case_id"]: c for c in errata["cases"]}
which = sys.argv[1] if len(sys.argv) > 1 else "dev"
for q in base["queries"]:
    case = cases[q["id"]]
    is_dev = q["id"] in dev
    if (which == "dev") != is_dev:
        continue
    if case.get("expected_policy_outcome") != "answer" and which != "all":
        continue
    print(q["id"], q["category"], "|", q["query"], "|", json.dumps(case.get("binding_requirements")), "|", case.get("scoring_profile"))
