import unittest

from d06_semantics import (
    Point, b1_direct_maxsim, b2_prefetch_rerank, maxsim,
    one_row_maxsim, option_a_named_slots, recall_at_k,
)


class D06SemanticsTests(unittest.TestCase):
    def setUp(self):
        self.q = (1.0, 0.0)
        # p-b is relevant by a later dense unit, but its prefetch vector is
        # deliberately poor: B2 cannot retrieve it unless prefetch_k includes it.
        self.points = [
            Point("p-a", ((0.8, 0.6),), (0.8, 0.6)),
            Point("p-b", ((0.0, 1.0), (1.0, 0.0)), (0.0, 1.0)),
            Point("p-c", ((0.2, 0.98),), (0.2, 0.98)),
        ]

    def test_one_row_maxsim_is_max_cosine_over_document_rows(self):
        self.assertAlmostEqual(one_row_maxsim(self.q, self.points[1].dense_units), 1.0)

    def test_multirow_maxsim_is_sum_of_per_query_row_maxima(self):
        score = maxsim(((1.0, 0.0), (0.0, 1.0)), ((1.0, 0.0), (0.0, 1.0)))
        self.assertAlmostEqual(score, 2.0)

    def test_b1_can_find_match_outside_prefetch_top_k(self):
        b1 = b1_direct_maxsim(self.q, self.points)
        b2 = b2_prefetch_rerank(self.q, self.points, prefetch_k=1)
        self.assertEqual(b1[0][0], "p-b")
        self.assertNotIn("p-b", [point_id for point_id, _ in b2])

    def test_b2_converges_when_prefetch_includes_all_points(self):
        b1 = b1_direct_maxsim(self.q, self.points)
        b2 = b2_prefetch_rerank(self.q, self.points, prefetch_k=len(self.points))
        self.assertEqual([point_id for point_id, _ in b1], [point_id for point_id, _ in b2])

    def test_option_a_fixed_slots_can_omit_overflow_unit(self):
        a_k1 = option_a_named_slots(self.q, self.points, k_slots=1)
        b1 = b1_direct_maxsim(self.q, self.points)
        self.assertNotEqual(a_k1[0][0], b1[0][0])

    def test_recall_metric(self):
        self.assertEqual(recall_at_k(["a", "b", "c"], {"b", "c"}, 2), 0.5)

    def test_empty_document_rows_rejected(self):
        with self.assertRaises(ValueError):
            one_row_maxsim(self.q, ())

    def test_list_inputs_are_supported(self):
        score = maxsim([[1.0, 0.0]], [[0.0, 1.0], [1.0, 0.0]])
        self.assertAlmostEqual(score, 1.0)

    def test_dimension_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            one_row_maxsim(self.q, ((1.0, 0.0, 0.0),))


if __name__ == "__main__":
    unittest.main(verbosity=2)
