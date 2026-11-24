"""Scratch-free mutation audit: inject one deliberate fault at a time into a TEMP COPY of a module,
run that module's UNMODIFIED tests, and report which faults the tests catch.

Targets:
  python -B mutation_audit.py self                  # this directory's oracle vs test_d06_oracle.py
  python -B mutation_audit.py pr13 <harness-dir>    # PR #13 harness (experiments/d06-option-b-offline)

Nothing in the source directory is modified (all work happens in temporary directories). Stdlib only,
offline. A SURVIVED mutant means the tests cannot tell right from wrong for that behaviour (or, rarely,
that the mutation is behaviourally equivalent - judge each survivor).
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile

# (name, exact text to replace [must occur once], replacement)
PR13_MUTANTS = [
 ("M1 per-query-row max -> min",
  "return sum(max(cosine(q, d) for d in document_rows) for q in query_rows)",
  "return sum(min(cosine(q, d) for d in document_rows) for q in query_rows)"),
 ("M2 multi-row sum -> mean",
  "return sum(max(cosine(q, d) for d in document_rows) for q in query_rows)",
  "return sum(max(cosine(q, d) for d in document_rows) for q in query_rows) / len(query_rows)"),
 ("M3 maxsim over query rows -> max (not sum)",
  "return sum(max(cosine(q, d) for d in document_rows) for q in query_rows)",
  "return max(max(cosine(q, d) for d in document_rows) for q in query_rows)"),
 ("M4 B2 ignores prefetch_k",
  "    )[:prefetch_k]\n", "    )[:len(all_points)]\n"),
 ("M5 B2 prefetch sorted ascending (worst-first)",
  "key=lambda p: (-cosine(query, p.prefetch_vector), p.point_id),",
  "key=lambda p: (cosine(query, p.prefetch_vector), p.point_id),"),
 ("M6 Option A reads all slots (no K bound)",
  "slots = point.dense_units[:k_slots]", "slots = point.dense_units"),
 ("M7 Option A uses LAST K slots",
  "slots = point.dense_units[:k_slots]", "slots = point.dense_units[-k_slots:]"),
 ("M8 cosine -> raw dot product (no normalisation)",
  "return sum(x * y for x, y in zip(a, b)) / (na * nb)", "return sum(x * y for x, y in zip(a, b))"),
 ("M9 B1 ranking tie-break reversed",
  "key=lambda item: (-item[1], item[0]),\n    )\n\n\ndef b2_prefetch_rerank",
  "key=lambda item: (-item[1], tuple(-ord(c) for c in item[0])),\n    )\n\n\ndef b2_prefetch_rerank"),
 ("M10 recall divides by k instead of |relevant|",
  "return len(set(ranked_ids[:k]) & relevant_ids) / len(relevant_ids)",
  "return len(set(ranked_ids[:k]) & relevant_ids) / k"),
 ("M11 one-row maxsim sums doc rows instead of max",
  "return maxsim((query,), document_rows)", "return sum(cosine(query, d) for d in document_rows)"),
 ("M12 dimension check removed",
  "    if any(len(row) != dim for row in query_rows + document_rows):\n        raise ValueError(\"all vectors must have a common dimension\")\n", ""),
 ("M13 zero-norm check removed",
  "    if na == 0 or nb == 0:\n        raise ValueError(\"zero vectors are not valid cosine inputs\")\n", ""),
 ("M14 B2 candidates chosen by MaxSim instead of prefetch vector (leaks B1 into B2)",
  "key=lambda p: (-cosine(query, p.prefetch_vector), p.point_id),",
  "key=lambda p: (-one_row_maxsim(query, p.dense_units), p.point_id),"),
]

SELF_MUTANTS = [
 ("O1 maxsim: per-query max -> min", "best = max(sims)", "best = min(sims)"),
 ("O2 maxsim: query-row sum -> mean", "return MaxSimResult(math.fsum(per_row), tuple(per_row), tuple(winners))", "return MaxSimResult(math.fsum(per_row)/len(per_row), tuple(per_row), tuple(winners))"),
 ("O3 maxsim: skips normalisation of query", "q = store_rows(query_rows)\n    d = store_rows(doc_rows)", "q = tuple(tuple(r) for r in query_rows)\n    d = store_rows(doc_rows)"),
 ("O4 normalize: no f32 rounding", "return tuple(f32(x / n) for x in row)", "return tuple(x / n for x in row)"),
 ("O5 f32 identity", "return struct.unpack(\"<f\", struct.pack(\"<f\", x))[0]", "return x"),
 ("O6 max_rows off-by-one (<=)", "return (SUBVECTOR_PRODUCT_LIMIT - 1) // dim", "return SUBVECTOR_PRODUCT_LIMIT // dim"),
 ("O7 limit check non-strict", "if len(rows) * dim >= SUBVECTOR_PRODUCT_LIMIT:", "if len(rows) * dim > SUBVECTOR_PRODUCT_LIMIT:"),
 ("O8 zero-row check removed", "if any(l2_norm(r) == 0.0 for r in rows):\n            found.add(\"ZERO_ROW\")", "pass"),
 ("O9 b1: max -> sum over rows", "return {pid: max(d) for pid, d in dots.items()}", "return {pid: sum(d) for pid, d in dots.items()}"),
 ("O10 b2: depth ignored", "cand = [pid for pid, _ in rank(prefetch_dots)[:depth]]", "cand = [pid for pid, _ in rank(prefetch_dots)]"),
 ("O11 b2: candidates chosen by worst prefetch", "cand = [pid for pid, _ in rank(prefetch_dots)[:depth]]", "cand = [pid for pid, _ in rank(prefetch_dots)[::-1][:depth]]"),
 ("O12 A: slot max -> sum", "if pid not in merged or s > merged[pid]:\n                merged[pid] = s", "merged[pid] = merged.get(pid, 0.0) + s"),
 ("O13 A: fail_closed does not exclude", "if overflow == \"truncate\" or len(d) <= k_slots", "if True"),
 ("O14 A: truncate reports excluded", "return rank(merged), (excluded if overflow == \"fail_closed\" else [])", "return rank(merged), excluded"),
 ("O15 A: slot_limit ignored", "if slot_limit is not None:\n            entries = entries[:slot_limit]", "pass"),
 ("O16 rank: tie-break reversed", "return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))", "return sorted(scores.items(), key=lambda kv: (-kv[1], tuple(-ord(c) for c in kv[0])))"),
 ("O17 recall: denominator k", "return len(set(ranked_ids[:k]) & relevant) / len(relevant)", "return len(set(ranked_ids[:k]) & relevant) / k"),
 ("O18 RR: 0-based rank", "enumerate(ranked_ids, start=1):\n        if pid in relevant:\n            return 1.0 / i", "enumerate(ranked_ids, start=0):\n        if pid in relevant:\n            return 1.0 / max(i,1)"),
 ("O19 ndcg: ideal uses all relevant (ignores k)", "min(len(relevant), k) + 1", "len(relevant) + 1"),
 ("O20 topk: omission check removed", "if best_out > worst_in + tol:\n            issues.append(\"OMITTED_BETTER_POINT\")", "pass"),
 ("O21 topk: order check removed", "if any(oracle[b] > oracle[a] + tol for a, b in zip(obs, obs[1:])):\n            issues.append(\"ORDER_VIOLATION\")", "pass"),
 ("O22 topk: tolerance ignored (tol=0)", "if best_out > worst_in + tol:", "if best_out > worst_in:"),
 ("O23 unit mapping: missing-rows check removed", "if len(rows) < len(expected_unit_ids):\n        found.add(\"MISSING_ROWS\")\n    elif", "if False:\n        found.add(\"MISSING_ROWS\")\n    elif"),
 ("O24 unit mapping: dup-row-vector check removed", "if len(set(stored)) != len(stored):\n        found.add(\"DUPLICATE_ROW_VECTOR\")", "pass"),
 ("O25 candidate_recall: denominator", "return len(set(candidate_ids) & relevant) / len(relevant)", "return len(set(candidate_ids) & relevant) / max(1, len(candidate_ids))"),
 ("O26 max_abs_score_diff: unknown id -> skipped", "if pid not in oracle:\n            raise KeyError(f\"observed point id not in oracle: {pid}\")", "if pid not in oracle:\n            continue"),
 ("O27 dot: no dimension check", "if len(a) != len(b):\n        raise ValueError(f\"dimension mismatch: {len(a)} != {len(b)}\")", "pass"),
]

TARGETS = {
    "pr13": ("d06_semantics.py", ("d06_semantics.py", "test_d06_semantics.py"), PR13_MUTANTS),
    "self": ("d06_oracle.py", ("d06_oracle.py", "d06_fixture.py", "test_d06_oracle.py"), SELF_MUTANTS),
}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in TARGETS or (argv[0] == "pr13" and len(argv) != 2):
        print(__doc__)
        return 2
    mutated_file, files, mutants = TARGETS[argv[0]]
    src = pathlib.Path(argv[1]) if argv[0] == "pr13" else pathlib.Path(__file__).resolve().parent
    killed = 0
    for name, old, new in mutants:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            for f in files:
                shutil.copy(src / f, d / f)
            text = (d / mutated_file).read_text()
            if text.count(old) != 1:
                print(f"PATTERN-NOT-UNIQUE({text.count(old)})  {name}")
                continue
            (d / mutated_file).write_text(text.replace(old, new))
            r = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover"], cwd=d,
                               capture_output=True, text=True)
            tail = " | ".join(l for l in r.stderr.strip().splitlines() if l.startswith(("FAILED", "OK", "Ran")))
            dead = r.returncode != 0
            killed += dead
            print(f"{'KILLED  ' if dead else 'SURVIVED'}  {name:<80} {tail}")
    print(f"\n{killed}/{len(mutants)} mutants killed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
