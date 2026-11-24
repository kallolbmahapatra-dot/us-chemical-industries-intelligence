"""Offline tests for the D06 conformance oracle and fixture. stdlib unittest; pytest-compatible.

These tests validate the ORACLE and FIXTURE only. They make no network call and import no
Qdrant/IIT/SEC/Supabase client. Passing them says nothing about Qdrant server/client behaviour.

Optional cross-check against the PR #13 harness (separate branch, not part of this tree):
  D06_PR13_HARNESS_DIR=/path/to/experiments/d06-option-b-offline python -m unittest ...
The cross-check class is skipped when that variable is unset.
"""
from __future__ import annotations

import importlib.util
import math
import os
import sys
import unittest
import uuid
from pathlib import Path

import d06_fixture as fx
import d06_oracle as o

TOL = 1e-6
SMALL = dict(n_points=60, n_queries=20)  # 384-dim, small enough to keep the suite fast
GOLDEN_SMALL_DIGEST = "79a0e4fdf85f01f9ec141b1d801234bf8bfce421af56e2cd849841a958d58543"


class AnalyticCaseTests(unittest.TestCase):
    def test_oracle_matches_hand_derived_scores(self):
        for c in fx.analytic_cases():
            with self.subTest(c.case_id):
                got = o.maxsim(c.query_rows, c.doc_rows).score
                self.assertAlmostEqual(got, c.expected_score, delta=TOL, msg=c.note)

    def test_cases_are_384_dimensional_and_cover_variable_row_counts(self):
        cases = fx.analytic_cases()
        self.assertEqual([c.case_id for c in cases], [f"A{i:02d}" for i in range(1, 15)])
        self.assertTrue(all(len(r) == 384 for c in cases for r in c.doc_rows + c.query_rows))
        self.assertGreaterEqual({len(c.doc_rows) for c in cases}, {1, 2, 3})
        self.assertIn(1, {len(c.query_rows) for c in cases})
        self.assertTrue(any(len(c.query_rows) > 1 for c in cases))

    def test_winner_diagnostic_is_lowest_index_and_last_row_case(self):
        a02 = next(c for c in fx.analytic_cases() if c.case_id == "A02")
        self.assertEqual(o.maxsim(a02.query_rows, a02.doc_rows).winners, (2,))

    def test_analytic_suite_discriminates_wrong_semantics(self):
        """Each plausible WRONG aggregation must be caught by at least one analytic case."""
        def sims(c):
            q, d = o.store_rows(c.query_rows), o.store_rows(c.doc_rows)
            return [[o.dot(qr, dr) for dr in d] for qr in q]

        mutants = {
            "sum_over_doc_rows": lambda m: math.fsum(math.fsum(r) for r in m),
            "mean_over_doc_rows": lambda m: math.fsum(math.fsum(r) / len(r) for r in m),
            "max_over_query_rows": lambda m: max(max(r) for r in m),
            "mean_over_query_rows": lambda m: math.fsum(max(r) for r in m) / len(m),
            "clamp_negative_to_zero": lambda m: math.fsum(max(0.0, max(r)) for r in m),
        }
        for name, fn in mutants.items():
            with self.subTest(name):
                caught = [c.case_id for c in fx.analytic_cases() if abs(fn(sims(c)) - c.expected_score) > 1e-3]
                self.assertTrue(caught, f"{name} is not distinguished by any analytic case")

        def raw_dot(c):  # no normalisation
            return math.fsum(max(o.dot(qr, dr) for dr in c.doc_rows) for qr in c.query_rows)

        self.assertTrue([c for c in fx.analytic_cases() if abs(raw_dot(c) - c.expected_score) > 1e-3])


class MatrixValidationTests(unittest.TestCase):
    def test_documented_row_limit_arithmetic(self):
        self.assertEqual(o.max_rows_for_dim(384), 2730)
        self.assertEqual(o.max_rows_for_dim(4096), 255)  # the vendor's own worked example
        self.assertLess(2730 * 384, o.SUBVECTOR_PRODUCT_LIMIT)
        self.assertGreaterEqual(2731 * 384, o.SUBVECTOR_PRODUCT_LIMIT)

    def test_limit_boundary_is_strict(self):
        row = tuple(1.0 if i == 0 else 0.0 for i in range(384))
        self.assertEqual(o.matrix_defects([row] * 2730, 384), [])  # 2730 * 384 = 1,048,320 < 1,048,576
        self.assertEqual(o.matrix_defects([row] * 2731, 384), ["ROW_LIMIT_EXCEEDED"])

    def test_limit_equality_is_rejected_at_the_vendors_4096d_example(self):
        row = tuple(1.0 if i == 0 else 0.0 for i in range(4096))
        self.assertEqual(o.matrix_defects([row] * 255, 4096), [])  # 255 * 4096 = 1,044,480 < 1,048,576
        self.assertEqual(o.matrix_defects([row] * 256, 4096), ["ROW_LIMIT_EXCEEDED"])  # == 1,048,576

    def test_defect_codes(self):
        good = (1.0, 0.0, 0.0)
        cases = {
            "EMPTY_MATRIX": ([], 3),
            "EMPTY_ROW": ([good, ()], 3),
            "WRONG_DIM": ([good, (1.0, 0.0)], 3),
            "NON_FINITE": ([good, (1.0, math.nan, 0.0)], 3),
            "ZERO_ROW": ([good, (0.0, 0.0, 0.0)], 3),
        }
        for code, (rows, dim) in cases.items():
            with self.subTest(code):
                self.assertIn(code, o.matrix_defects(rows, dim))
        self.assertEqual(o.matrix_defects([good, (0.0, 1.0, 0.0)], 3), [])
        self.assertIn("NON_FINITE", o.matrix_defects([(1.0, math.inf, 0.0)], 3))


class UnitMappingTests(unittest.TestCase):
    A, B = (1.0, 0.0), (0.0, 1.0)

    def test_clean(self):
        self.assertEqual(o.unit_mapping_defects(["u0", "u1"], [self.A, self.B], ["u0", "u1"]), [])

    def test_missing_extra_duplicate_reorder(self):
        self.assertEqual(o.unit_mapping_defects(["u0", "u1"], [self.A]), ["MISSING_ROWS"])
        self.assertEqual(o.unit_mapping_defects(["u0"], [self.A, self.B]), ["EXTRA_ROWS"])
        self.assertIn("DUPLICATE_EXPECTED_UNIT_ID", o.unit_mapping_defects(["u0", "u0"], [self.A, self.B]))
        self.assertIn("DUPLICATE_OBSERVED_UNIT_ID",
                      o.unit_mapping_defects(["u0", "u1"], [self.A, self.B], ["u0", "u0"]))
        self.assertEqual(o.unit_mapping_defects(["u0", "u1"], [self.A, self.B], ["u1", "u0"]), ["ROW_ORDER_MISMATCH"])
        self.assertEqual(o.unit_mapping_defects(["u0", "u1"], [self.A, self.B], ["u0", "u9"]), ["UNIT_ID_SET_MISMATCH"])

    def test_identical_rows_under_different_unit_ids_are_flagged_even_when_scaled(self):
        self.assertIn("DUPLICATE_ROW_VECTOR", o.unit_mapping_defects(["u0", "u1"], [self.A, (3.0, 0.0)]))


class B2Tests(unittest.TestCase):
    def setUp(self):
        # p-late is the true best match only through its LAST row; its first row (the 'head') is poor.
        self.points = {
            "p-head": [(0.9, 0.436)],
            "p-late": [(0.0, 1.0), (1.0, 0.0)],
            "p-mid": [(0.5, 0.866)],
        }
        self.stored = o.store_points(self.points)
        self.q = o.normalize_f32((1.0, 0.0))
        self.dots = o.row_dots(self.stored, self.q)
        self.b1 = o.b1_scores(self.dots)
        self.pf_first = {pid: d[0] for pid, d in self.dots.items()}

    def test_b1_is_max_over_rows_not_sum_or_mean(self):
        self.assertEqual(o.b1_scores({"p": (0.5, 0.5), "q": (0.9, 0.1, 0.2)}), {"p": 0.5, "q": 0.9})

    def test_b1_finds_late_unit(self):
        self.assertEqual(o.rank(self.b1)[0][0], "p-late")
        self.assertAlmostEqual(self.b1["p-late"], 1.0, delta=TOL)

    def test_candidate_ceiling_and_convergence(self):
        ranked, cand = o.b2_ranking(self.b1, self.pf_first, depth=1)
        self.assertNotIn("p-late", cand)
        self.assertNotIn("p-late", [p for p, _ in ranked])
        self.assertEqual(o.candidate_recall(cand, {"p-late"}), 0.0)
        full, cand_all = o.b2_ranking(self.b1, self.pf_first, depth=len(self.points))
        self.assertEqual([p for p, _ in full], [p for p, _ in o.rank(self.b1)])
        self.assertEqual(o.candidate_recall(cand_all, {"p-late"}), 1.0)

    def test_candidate_sets_are_nested_and_scores_are_b1_scores(self):
        prev: list[str] = []
        for depth in (1, 2, 3):
            ranked, cand = o.b2_ranking(self.b1, self.pf_first, depth)
            self.assertEqual(cand[: len(prev)], prev)
            prev = cand
            for pid, s in ranked:
                self.assertEqual(s, self.b1[pid])  # rerank score IS the MaxSim score, unchanged

    def test_depth_must_be_positive(self):
        with self.assertRaises(ValueError):
            o.b2_ranking(self.b1, self.pf_first, 0)


class OptionATests(unittest.TestCase):
    # point -> per-slot dot products (slot 0, slot 1, ...)
    DOTS = {"p1": (0.9, 0.1), "p2": (0.8, 0.2), "p3": (0.1, 0.85), "p4": (0.3, 0.2, 0.99)}

    def test_fail_closed_excludes_and_reports_overflow(self):
        ranked, excluded = o.option_a_ranking(self.DOTS, 2, overflow="fail_closed")
        self.assertEqual(excluded, ["p4"])
        self.assertNotIn("p4", [p for p, _ in ranked])

    def test_truncate_silently_drops_the_late_unit(self):
        ranked, excluded = o.option_a_ranking(self.DOTS, 2, overflow="truncate")
        self.assertEqual(excluded, [])  # nothing is reported: that is the failure mode
        self.assertEqual(dict(ranked)["p4"], 0.3)  # best unit (0.99) is invisible
        full, _ = o.option_a_ranking(self.DOTS, 3, overflow="truncate")
        self.assertEqual(dict(full)["p4"], 0.99)

    def test_per_slot_candidate_limit_can_drop_a_point(self):
        unlimited, _ = o.option_a_ranking(self.DOTS, 2, overflow="fail_closed")
        limited, _ = o.option_a_ranking(self.DOTS, 2, overflow="fail_closed", slot_limit=1)
        self.assertIn("p2", [p for p, _ in unlimited])
        self.assertNotIn("p2", [p for p, _ in limited])

    def test_max_not_sum_over_slots(self):
        ranked, _ = o.option_a_ranking({"p": (0.5, 0.5)}, 2, overflow="fail_closed")
        self.assertEqual(ranked, [("p", 0.5)])

    def test_validation(self):
        with self.assertRaises(ValueError):
            o.option_a_ranking(self.DOTS, 0, overflow="truncate")
        with self.assertRaises(ValueError):
            o.option_a_ranking(self.DOTS, 1, overflow="drop")


class MetricTests(unittest.TestCase):
    def test_recall_rr_ndcg_candidate_recall(self):
        ranked = ["a", "b", "c", "d"]
        self.assertEqual(o.recall_at_k(ranked, {"b", "d"}, 3), 0.5)  # top-3 holds 1 of 2 relevant (k != |relevant|)
        self.assertEqual(o.recall_at_k(ranked, {"a"}, 3), 1.0)
        self.assertEqual(o.reciprocal_rank(ranked, {"c", "d"}), 1 / 3)
        self.assertEqual(o.reciprocal_rank(ranked, {"z"}), 0.0)
        self.assertAlmostEqual(o.ndcg_at_k(ranked, {"b"}, 4), 1 / math.log2(3), places=12)
        self.assertEqual(o.ndcg_at_k(ranked, {"a"}, 4), 1.0)
        self.assertAlmostEqual(o.ndcg_at_k(ranked, {"a", "b", "c"}, 2), 1.0, places=12)  # ideal capped at k
        self.assertEqual(o.candidate_recall(["a", "b"], {"b", "z"}), 0.5)

    def test_empty_relevant_set_rejected(self):
        for fn in (lambda: o.recall_at_k(["a"], set(), 1), lambda: o.ndcg_at_k(["a"], set(), 1),
                   lambda: o.candidate_recall(["a"], set())):
            with self.assertRaises(ValueError):
                fn()

    def test_ranking_tie_break_is_by_point_id(self):
        self.assertEqual(o.rank({"b": 1.0, "a": 1.0, "c": 2.0}), [("c", 2.0), ("a", 1.0), ("b", 1.0)])


class ComparatorTests(unittest.TestCase):
    ORACLE = {"a": 0.90, "b": 0.8999999, "c": 0.50, "d": 0.10}

    def test_near_tie_swap_is_accepted_within_tolerance(self):
        ok, issues = o.topk_equivalent(self.ORACLE, ["b", "a"], 2, 1e-5)
        self.assertTrue(ok, issues)

    def test_omitted_near_tie_is_accepted_only_within_tolerance(self):
        self.assertTrue(o.topk_equivalent(self.ORACLE, ["b"], 1, 1e-5)[0])  # a omitted, but a - b < tol
        self.assertEqual(o.topk_equivalent(self.ORACLE, ["b"], 1, 1e-9), (False, ["OMITTED_BETTER_POINT"]))

    def test_real_order_violation_and_omission_are_rejected(self):
        ok, issues = o.topk_equivalent(self.ORACLE, ["c", "a"], 2, 1e-5)
        self.assertFalse(ok)
        self.assertIn("OMITTED_BETTER_POINT", issues)
        self.assertIn("ORDER_VIOLATION", issues)

    def test_structural_failures(self):
        self.assertIn("TOO_FEW_RESULTS", o.topk_equivalent(self.ORACLE, ["a"], 2, 1e-5)[1])
        self.assertIn("DUPLICATE_RESULT_ID", o.topk_equivalent(self.ORACLE, ["a", "a"], 2, 1e-5)[1])
        self.assertEqual(o.topk_equivalent(self.ORACLE, ["a", "zz"], 2, 1e-5), (False, ["UNKNOWN_ID"]))

    def test_score_diff(self):
        self.assertAlmostEqual(o.max_abs_score_diff(self.ORACLE, [("a", 0.9000004), ("c", 0.5)]), 4e-7, places=9)
        with self.assertRaises(KeyError):
            o.max_abs_score_diff(self.ORACLE, [("nope", 0.1)])


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = fx.build_fixture(**SMALL)

    def test_is_deterministic_and_matches_golden_digest(self):
        self.assertEqual(fx.fixture_digest(fx.build_fixture(**SMALL)), fx.fixture_digest(self.fx))
        self.assertEqual(fx.fixture_digest(self.fx), GOLDEN_SMALL_DIGEST)

    def test_seed_changes_digest(self):
        self.assertNotEqual(fx.fixture_digest(fx.build_fixture(seed=1, **SMALL)), GOLDEN_SMALL_DIGEST)

    def test_point_identity(self):
        ids = [p.point_id for p in self.fx.points]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertTrue(all(str(uuid.UUID(i)) == i for i in ids))  # canonical lowercase hyphenated text
        for p in self.fx.points:
            self.assertEqual(len(p.unit_ids), len(p.rows))
            self.assertEqual(len(set(p.unit_ids)), len(p.unit_ids))

    def test_every_point_is_valid_384d_and_maps_cleanly(self):
        for p in self.fx.points:
            self.assertEqual(o.matrix_defects(p.rows, 384), [], p.point_id)
            self.assertEqual(o.unit_mapping_defects(p.unit_ids, p.rows, p.unit_ids), [], p.point_id)

    def test_rows_are_float32_representable_and_not_unit_norm(self):
        norms = []
        for p in self.fx.points:
            for r in p.rows:
                self.assertTrue(all(o.f32(x) == x for x in r))
                norms.append(o.l2_norm(r))
        self.assertGreater(max(norms), 1.5)
        self.assertLess(min(norms), 0.9)

    def test_variable_row_counts_present(self):
        counts = {len(p.rows) for p in self.fx.points}
        self.assertIn(1, counts)
        self.assertTrue(any(c > 1 for c in counts))

    def test_queries_are_planted_needles(self):
        by_id = {p.point_id: p for p in self.fx.points}
        kinds = {q.kind for q in self.fx.queries}
        self.assertEqual(kinds, {"head", "tail"})
        for q in self.fx.queries:
            p = by_id[q.target_point_id]
            self.assertEqual(len(q.row), 384)
            if q.kind == "tail":
                self.assertGreaterEqual(q.target_row_index, 1)
                self.assertGreater(len(p.rows), 1)
            else:
                self.assertEqual(q.target_row_index, 0)

    def test_one_row_query_matrix_scores_equal_max_row_dot(self):
        stored = o.store_points({p.point_id: p.rows for p in self.fx.points})
        q = self.fx.queries[0]
        qs = o.normalize_f32(q.row)
        for p in self.fx.points[:15]:
            via_maxsim = o.maxsim([q.row], p.rows).score
            via_b1 = o.b1_scores(o.row_dots({p.point_id: stored[p.point_id]}, qs))[p.point_id]
            self.assertAlmostEqual(via_maxsim, via_b1, delta=1e-12)


class NormalizationTests(unittest.TestCase):
    def test_positive_scaling_does_not_change_stored_rows(self):
        p = fx.build_fixture(**SMALL).points[3]
        scaled = [tuple(o.f32(x * 7.0) for x in r) for r in p.rows]
        for a, b in zip(o.store_rows(p.rows), o.store_rows(scaled)):
            self.assertLess(max(abs(x - y) for x, y in zip(a, b)), 5e-7)

    def test_stored_dot_equals_raw_cosine(self):
        p = fx.build_fixture(**SMALL).points[3]
        a, b = p.rows[0], p.rows[-1]
        raw_cos = math.fsum(x * y for x, y in zip(a, b)) / (o.l2_norm(a) * o.l2_norm(b))
        self.assertAlmostEqual(o.dot(o.normalize_f32(a), o.normalize_f32(b)), raw_cos, delta=TOL)

    def test_stored_rows_are_unit_length_float32_values(self):
        p = fx.build_fixture(**SMALL).points[3]
        for r in o.store_rows(p.rows):
            self.assertTrue(all(o.f32(x) == x for x in r))
            self.assertAlmostEqual(o.l2_norm(r), 1.0, delta=1e-6)

    def test_dimension_mismatch_is_an_error_not_a_silent_truncation(self):
        with self.assertRaises(ValueError):
            o.dot((1.0, 0.0), (1.0, 0.0, 0.0))
        with self.assertRaises(ValueError):
            o.maxsim([(1.0, 0.0)], [(1.0, 0.0, 0.0)])

    def test_zero_and_nonfinite_rows_are_rejected(self):
        for bad in ((0.0, 0.0), (math.nan, 1.0), (math.inf, 1.0)):
            with self.assertRaises(ValueError):
                o.normalize_f32(bad)

    def test_float32_sequential_accumulation_noise_floor(self):
        built = fx.build_fixture(**SMALL)
        q = o.normalize_f32(built.queries[0].row)
        worst = max(abs(o.dot_f32_sequential(q, o.normalize_f32(r)) - o.dot(q, o.normalize_f32(r)))
                    for p in built.points[:20] for r in p.rows)
        self.assertLess(worst, 1e-5)  # naive float32 sequential sum over 384 dims


@unittest.skipUnless(os.environ.get("D06_PR13_HARNESS_DIR"), "set D06_PR13_HARNESS_DIR to cross-check PR #13")
class CrossCheckPR13Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(os.environ["D06_PR13_HARNESS_DIR"]) / "d06_semantics.py"
        spec = importlib.util.spec_from_file_location("pr13_d06_semantics", path)
        cls.pr13 = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.pr13  # @dataclass + `from __future__ import annotations` needs this
        spec.loader.exec_module(cls.pr13)  # reads the PR #13 file; does not modify it
        cls.fx = fx.build_fixture(**SMALL)
        cls.stored = o.store_points({p.point_id: p.rows for p in cls.fx.points})
        cls.points = [cls.pr13.Point(p.point_id, p.rows, p.rows[0]) for p in cls.fx.points]

    def test_analytic_cases_agree(self):
        for c in fx.analytic_cases():
            with self.subTest(c.case_id):
                self.assertAlmostEqual(self.pr13.maxsim(c.query_rows, c.doc_rows), c.expected_score, delta=TOL)

    def test_b1_b2_and_option_a_truncate_agree_with_oracle(self):
        for q in self.fx.queries[:8]:
            qs = o.normalize_f32(q.row)
            dots = o.row_dots(self.stored, qs)
            b1 = o.b1_scores(dots)
            theirs = self.pr13.b1_direct_maxsim(q.row, self.points)
            self.assertLess(o.max_abs_score_diff(b1, theirs), TOL)
            self.assertTrue(o.topk_equivalent(b1, [p for p, _ in theirs], 10, TOL)[0])
            pf = {pid: d[0] for pid, d in dots.items()}
            for depth in (5, 20, len(self.points)):
                ours, cand = o.b2_ranking(b1, pf, depth)
                theirs_b2 = self.pr13.b2_prefetch_rerank(q.row, self.points, depth)
                self.assertEqual(set(cand), {p for p, _ in theirs_b2})
                self.assertLess(o.max_abs_score_diff(dict(ours), theirs_b2), TOL)
            ours_a, _ = o.option_a_ranking(dots, 2, overflow="truncate")
            theirs_a = self.pr13.option_a_named_slots(q.row, self.points, 2)
            self.assertLess(o.max_abs_score_diff(dict(ours_a), theirs_a), TOL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
