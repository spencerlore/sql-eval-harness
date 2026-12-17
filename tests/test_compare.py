import random
import unittest

from sql_eval_harness import Options, compare

CITIES = (["city", "revenue"], [("Athens", 120.5), ("Corinth", 80), ("Delos", 80), ("Thebes", 15.25)])


def got(rows, columns=("a", "b"), trusted=CITIES, **opt):
    return compare(trusted, (list(columns), rows), Options(**opt))


class Match(unittest.TestCase):
    def test_same(self):
        v = got(list(CITIES[1]))
        self.assertTrue(v.ok)
        self.assertEqual(v.reason, "same rows")

    def test_row_order_is_ignored(self):
        v = got(list(reversed(CITIES[1])))
        self.assertEqual((v.code, v.reason), ("match", "same rows, in another order"))

    def test_names_and_column_order_are_ignored(self):
        v = got([(r, c) for c, r in CITIES[1]], columns=("total", "town"))
        self.assertEqual(v.code, "match")
        self.assertEqual(v.detail["mapping"], [1, 0])

    def test_one_and_one_point_oh(self):
        self.assertTrue(got([("Athens", 120.5), ("Corinth", 80.0), ("Delos", 80), ("Thebes", 15.25)]).ok)

    def test_float_noise(self):
        v = compare((["n"], [(0.3,), (1.1,)]), (["n"], [(0.1 + 0.2,), (1.1,)]))
        self.assertEqual((v.code, v.reason), ("match", "same rows, within rounding"))

    def test_tolerance_has_an_edge(self):
        self.assertFalse(compare((["n"], [(100.0,)]), (["n"], [(100.01,)])).ok)
        self.assertTrue(compare((["n"], [(100.0,)]), (["n"], [(100.01,)]), Options(rel_tol=1e-3)).ok)

    def test_null_only_equals_null(self):
        t = (["a", "b"], [("x", None), ("y", 0)])
        self.assertTrue(compare(t, (["a", "b"], [("y", 0), ("x", None)])).ok)
        self.assertFalse(compare(t, (["a", "b"], [("x", 0), ("y", 0)])).ok)
        self.assertFalse(compare(t, (["a", "b"], [("x", ""), ("y", 0)])).ok)

    def test_text_is_exact_unless_loose(self):
        t = (["a"], [("Athens",)])
        self.assertFalse(compare(t, (["a"], [(" athens ",)])).ok)
        self.assertTrue(compare(t, (["a"], [(" athens ",)]), Options(loose_text=True)).ok)

    def test_a_number_is_not_its_text(self):
        self.assertFalse(compare((["a"], [(1,)]), (["a"], [("1",)])).ok)

    def test_columns_with_the_same_values_are_told_apart_by_rows(self):
        # both number columns hold 1, 2, 3; only one way round makes the rows equal
        t = (["k", "lo", "hi"], [("a", 1, 3), ("b", 2, 1), ("c", 3, 2)])
        c = (["hi", "k", "lo"], [(3, "a", 1), (1, "b", 2), (2, "c", 3)])
        v = compare(t, c)
        self.assertTrue(v.ok)
        self.assertEqual(v.detail["mapping"], [1, 2, 0])
        self.assertEqual(compare(t, (["k", "lo", "hi"], [("a", 3, 1), ("b", 2, 1), ("c", 3, 2)])).code, "wrong_values")

    def test_both_empty(self):
        self.assertTrue(compare((["a"], []), (["x"], [])).ok)

    def test_duplicates_count(self):
        t = (["a"], [("x",), ("x",), ("y",)])
        self.assertTrue(compare(t, (["a"], [("x",), ("y",), ("x",)])).ok)
        self.assertFalse(compare(t, (["a"], [("x",), ("y",), ("y",)])).ok)


class Order(unittest.TestCase):
    def test_wrong_order(self):
        v = got(list(reversed(CITIES[1])), ordered=True)
        self.assertEqual(v.code, "wrong_order")
        self.assertEqual(v.detail["row"], 0)
        self.assertIn("row 1", v.reason)

    def test_right_order(self):
        self.assertTrue(got(list(CITIES[1]), ordered=True).ok)

    def test_ties_may_swap_when_the_order_is_judged_on_one_column(self):
        swapped = [("Athens", 120.5), ("Delos", 80), ("Corinth", 80), ("Thebes", 15.25)]
        self.assertEqual(got(swapped, ordered=True).code, "wrong_order")
        self.assertTrue(got(swapped, ordered=True, order_by=(1,)).ok)

    def test_order_survives_swapped_columns(self):
        self.assertTrue(got([(r, c) for c, r in CITIES[1]], ordered=True).ok)


class Mismatch(unittest.TestCase):
    def test_missing_rows(self):
        v = got(CITIES[1][:2])
        self.assertEqual(v.code, "missing_rows")
        self.assertEqual(v.detail["missing"], [2, 3])
        self.assertEqual(v.reason, "2 rows missing, for example (Delos, 80), (Thebes, 15.25)")

    def test_extra_rows(self):
        v = got(CITIES[1] + [("Sparta", 1)])
        self.assertEqual((v.code, v.detail["extra"]), ("extra_rows", [4]))
        self.assertEqual(v.reason, "1 row too many, for example (Sparta, 1)")

    def test_missing_and_extra(self):
        v = got([("Athens", 120.5), ("Corinth", 80), ("Sparta", 1), ("Argos", 2)])
        self.assertEqual(v.code, "wrong_rows")
        self.assertEqual((v.detail["missing"], v.detail["extra"]), ([2, 3], [2, 3]))

    def test_wrong_values_names_the_column(self):
        v = got([("Athens", 120.5), ("Corinth", 81), ("Delos", 80), ("Thebes", 15.25)])
        self.assertEqual(v.code, "wrong_values")
        self.assertEqual(v.detail["columns"], [1])
        self.assertEqual(v.detail["cells"], [[1, 1]])
        self.assertEqual(v.reason, "wrong values in column revenue: 1 of 4 rows differ, for example Corinth should be 80, not 81")

    def test_wrong_values_through_swapped_columns(self):
        v = got([(120.5, "Athens"), (99, "Corinth"), (80, "Delos"), (15.25, "Thebes")])
        self.assertEqual((v.code, v.detail["cells"]), ("wrong_values", [[1, 0]]))

    def test_wrong_single_value(self):
        v = compare((["customers"], [(10,)]), (["n"], [(74,)]))
        self.assertEqual((v.code, v.reason), ("wrong_values", "the value should be 10, not 74"))

    def test_fan_out(self):
        for k in (2, 3):
            v = got(CITIES[1] * k)
            self.assertEqual((v.code, v.detail["factor"]), ("fan_out", k))
            self.assertIn(f"{k} times", v.reason)

    def test_uneven_repeats_are_not_fan_out(self):
        self.assertEqual(got(CITIES[1] + CITIES[1][:2]).code, "extra_rows")

    def test_fan_out_of_a_result_with_duplicates(self):
        t = (["a"], [("x",), ("x",), ("y",)])
        self.assertEqual(compare(t, (["a"], t[1] * 2)).code, "fan_out")

    def test_collapsed_duplicates(self):
        t = (["a"], [("x",), ("x",), ("y",), ("x",)])
        v = compare(t, (["a"], [("y",), ("x",)]))
        self.assertEqual(v.code, "collapsed_duplicates")
        self.assertIn("2 rows where there should be 4", v.reason)

    def test_empty_result(self):
        v = got([])
        self.assertEqual((v.code, v.reason), ("empty_result", "returned no rows, the trusted query returns 4"))

    def test_rows_where_none_are_wanted(self):
        self.assertEqual(compare((["a"], []), (["a"], [(1,)])).code, "extra_rows")


class Shape(unittest.TestCase):
    def test_too_few_columns(self):
        v = got([(c,) for c, _ in CITIES[1]], columns=("city",))
        self.assertEqual((v.code, v.reason), ("wrong_shape", "returned 1 column, the trusted query returns 2"))

    def test_extra_column_fails_and_says_which(self):
        v = got([(c, "x", r) for c, r in CITIES[1]], columns=("city", "note", "revenue"))
        self.assertEqual(v.code, "wrong_shape")
        self.assertEqual(v.reason, "returned 3 columns, the trusted query returns 2; the rows match once note is ignored")
        self.assertEqual(v.detail["spare"], [1])

    def test_extra_column_allowed(self):
        v = got([(c, "x", r) for c, r in CITIES[1]], columns=("city", "note", "revenue"), allow_extra_columns=True)
        self.assertTrue(v.ok)
        self.assertEqual(v.detail["mapping"], [0, 2])

    def test_extra_column_allowed_still_needs_the_right_rows(self):
        v = got([(c, "x", r + 1) for c, r in CITIES[1]], columns=("city", "note", "revenue"), allow_extra_columns=True)
        self.assertFalse(v.ok)


class Property(unittest.TestCase):
    def table(self, r):
        cols = r.randint(1, 5)
        makers = [r.choice([lambda: r.randint(0, 50), lambda: r.choice("abcdefg") * r.randint(1, 3),
                            lambda: r.choice([None, 1.5, 2.25, 7]), lambda: round(r.random() * 100, 2)]) for _ in range(cols)]
        return [f"c{i}" for i in range(cols)], [tuple(m() for m in makers) for _ in range(r.randint(1, 30))]

    def test_a_shuffle_still_matches_and_one_changed_cell_does_not(self):
        r = random.Random(20260301)
        for _ in range(300):
            columns, rows = self.table(r)
            order = list(range(len(columns)))
            r.shuffle(order)
            shuffled = [tuple(row[c] for c in order) for row in rows]
            r.shuffle(shuffled)
            self.assertTrue(compare((columns, rows), ([f"x{c}" for c in order], shuffled)).ok)

            i, j = r.randrange(len(shuffled)), r.randrange(len(columns))
            cell = shuffled[i][j]
            changed = "changed" if cell is None else cell + "!" if isinstance(cell, str) else cell + 1
            shuffled[i] = shuffled[i][:j] + (changed,) + shuffled[i][j + 1:]
            self.assertFalse(compare((columns, rows), (columns, shuffled)).ok, (rows, shuffled))


if __name__ == "__main__":
    unittest.main()
