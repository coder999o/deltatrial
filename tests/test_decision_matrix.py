"""Exercise competing outcomes across both pair orders and both phases."""

from itertools import product
import unittest

from deltatrial.decision import review
from deltatrial.validation import Invalid
from tests.test_cli import experiment


class DecisionMatrixTests(unittest.TestCase):
    def test_pair_outcomes_in_every_position(self):
        # Each phase in the fixture has two 100 ns vs 80 ns pairs, AB then BA.
        outcomes = ("pass", "slow", "missing", "wrong", "invalid")
        for cases in product(outcomes, repeat=4):
            with self.subTest(cases=cases):
                plan, evidence = experiment()
                runs = evidence["initial"] + evidence["confirmation"]
                for case, a, b in zip(cases, (0, 3, 4, 7), (1, 2, 5, 6), strict=True):
                    if case == "slow":
                        runs[b]["elapsed_ns"] = 81
                    elif case == "missing":
                        runs[b]["elapsed_ns"] = None
                    elif case == "wrong":
                        runs[b]["records"] -= 1
                    elif case == "invalid":
                        runs[a]["records"] -= 1

                if "invalid" in cases:
                    with self.assertRaises(Invalid):
                        review(plan, evidence)
                    continue
                if "wrong" in cases:
                    expected = "REJECTED"
                elif "missing" in cases:
                    expected = "INCONCLUSIVE"
                elif cases[:2] == ("slow", "slow"):
                    expected = "BELOW_THRESHOLD"
                elif "slow" in cases:
                    expected = "INCONCLUSIVE"
                else:
                    expected = "VERIFIED"
                self.assertEqual(review(plan, evidence)["decision"], expected)

    def test_every_prefix_of_both_batches(self):
        complete = {(4, 0): "ELIGIBLE", (4, 4): "VERIFIED"}
        for initial, confirmation in product(range(5), repeat=2):
            with self.subTest(initial=initial, confirmation=confirmation):
                plan, evidence = experiment()
                del evidence["initial"][initial:]
                del evidence["confirmation"][confirmation:]
                expected = complete.get((initial, confirmation), "INCONCLUSIVE")
                self.assertEqual(review(plan, evidence)["decision"], expected)
