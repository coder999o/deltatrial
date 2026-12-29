"""Check collection through recorded callbacks and replayable v1 artifacts."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deltatrial.collect import collect
from deltatrial.decision import review


def batch():
    # Use a nontrivial workload even on clocks with coarse resolution.
    rows = list(range(1000))
    return len(rows), f"private-output-{sum(rows)}"


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory())) / "trial"
        self.plan = {
            "schema_version": 1,
            "name": "sum",
            "baseline": "A",
            "candidate": "B",
            "context": {
                "dataset": "integers", "environment": "local", "evaluator": "sum",
                "timing": "full-batch", "warmup": 0,
            },
            "expected": {
                "records": 1000,
                "output_sha256": sha256(b"private-output-499500").hexdigest(),
            },
            "pairs": 2,
            "min_improvement_bps": 2000,
        }

    def collect(self, baseline=batch, candidate=batch, encode=str.encode, **kwargs):
        return collect(self.plan, baseline=baseline, candidate=candidate,
                       encode=encode, out=self.out, **kwargs)

    def load(self, name):
        text = (self.out / name).read_text(encoding="utf-8")
        self.assertNotIn("private-output", text)
        return json.loads(text)

    def test_alternates_after_warmups_and_repeats_from_frozen_plan(self):
        calls = []
        self.plan["context"]["warmup"] = 1
        original = deepcopy(self.plan)

        def observe(version):
            if not calls:
                self.assertEqual(self.load("plan.json"), original)
                self.plan["context"]["dataset"] = "changed"
                self.plan["pairs"] = 6
            calls.append(version)
            return batch()

        self.assertIsNone(self.collect(lambda: observe("A"), lambda: observe("B")))
        self.assertEqual("".join(calls), "ABABBA" * 2)
        self.assertEqual(self.load("plan.json"), original)
        evidence = self.load("evidence.json")
        ids = set()
        for phase in ("initial", "confirmation"):
            self.assertEqual([r["version"] for r in evidence[phase]], list("ABBA"))
            for run in evidence[phase]:
                ids.add(run["id"])
                self.assertEqual(run["context"], original["context"])
                self.assertEqual(run["records"], 1000)
                self.assertEqual(run["output_sha256"], original["expected"]["output_sha256"])
        self.assertEqual(len(ids), 8)
        result = review(original, evidence)
        self.assertTrue(all(pair["correct"] for pair in result["confirmation"]["pairs"]))

    def test_initial_only_preserves_a_wrong_output_for_review(self):
        def wrong():
            count, output = batch()
            return count, output[::-1]

        self.collect(candidate=wrong, initial_only=True)
        evidence = self.load("evidence.json")
        self.assertEqual(len(evidence["initial"]), 4)
        self.assertEqual(evidence["confirmation"], [])
        self.assertEqual(review(self.plan, evidence)["decision"], "REJECTED")

    def test_invalid_plan_and_existing_output_block_execution(self):
        self.plan["pairs"] = 3
        with self.assertRaises(ValueError):
            self.collect(self.fail, self.fail)
        self.assertFalse(self.out.exists())

        self.plan["pairs"] = 2
        self.out.mkdir()
        existing = self.out / "plan.json"
        existing.write_bytes(b"previous trial")
        with self.assertRaises(FileExistsError):
            self.collect(self.fail, self.fail)
        self.assertEqual(existing.read_bytes(), b"previous trial")
        self.assertFalse((self.out / "evidence.json").exists())

    def test_baseline_warmup_failure_leaves_the_current_phase_incomplete(self):
        self.plan["context"]["warmup"] = 1
        for phase, expected_calls in (("initial", 1), ("confirmation", 4)):
            with self.subTest(phase=phase):
                self.out = self.out.with_name(phase)
                calls = 0

                def baseline():
                    nonlocal calls
                    calls += 1
                    if calls == expected_calls:
                        raise KeyboardInterrupt
                    return batch()

                ticks = [] if phase == "initial" else [0, 100, 100, 180, 180, 260, 260, 360]
                encoded = []

                def encode(value):
                    encoded.append(value)
                    return value.encode()

                with patch("deltatrial.collect.perf_counter_ns", side_effect=ticks) as clock:
                    with self.assertRaises(KeyboardInterrupt):
                        self.collect(baseline=baseline, encode=encode, initial_only=phase == "initial")
                self.assertEqual(calls, expected_calls)
                self.assertEqual(clock.call_count, len(ticks))
                self.assertEqual(len(encoded), len(ticks) // 2)
                evidence = self.load("evidence.json")
                self.assertEqual(review(self.plan, evidence)["decision"], "INCONCLUSIVE")
                self.assertEqual(len(evidence[phase]), 1)
                if phase == "initial":
                    self.assertEqual(evidence["confirmation"], [])
                else:
                    self.assertEqual(len(evidence["initial"]), 4)

    def test_raised_exception_aborts_confirmation_without_retries(self):
        attempts = 0

        def interrupt():
            nonlocal attempts
            attempts += 1
            if attempts == 3:
                raise RuntimeError("private-output")
            return batch()

        with self.assertRaisesRegex(RuntimeError, "private-output"):
            self.collect(candidate=interrupt)
        self.assertEqual(attempts, 3)
        evidence = self.load("evidence.json")
        self.assertEqual(len(evidence["initial"]), 4)
        self.assertEqual(len(evidence["confirmation"]), 2)
        failed = evidence["confirmation"][-1]
        self.assertEqual(failed["version"], "B")
        self.assertIsNone(failed["elapsed_ns"])
        self.assertIsNone(failed["output_sha256"])
        self.assertEqual(review(self.plan, evidence)["decision"], "INCONCLUSIVE")

    def test_malformed_results_leave_incomplete_evidence(self):
        for label, count, encoder, error in (
            ("boolean", True, str.encode, ValueError),
            ("negative", -1, str.encode, ValueError),
            ("overflow", 2**63, str.encode, ValueError),
            ("text", 1000, str, TypeError),
        ):
            with self.subTest(label=label):
                self.out = self.out.with_name(label)
                with self.assertRaises(error):
                    self.collect(candidate=lambda: (count, batch()[1]), encode=encoder)
                evidence = self.load("evidence.json")
                self.assertIsNone(evidence["initial"][-1]["output_sha256"])
                self.assertEqual(review(self.plan, evidence)["decision"], "INCONCLUSIVE")

    def test_only_callback_time_counts_toward_threshold(self):
        now = 0

        def produce(duration):
            nonlocal now
            now += duration
            return batch()

        def encode(output):
            nonlocal now
            now += 1000
            return output.encode()

        with patch("deltatrial.collect.perf_counter_ns", side_effect=lambda: now):
            self.collect(lambda: produce(100), lambda: produce(80), encode)
        evidence = self.load("evidence.json")
        self.assertEqual([r["elapsed_ns"] for r in evidence["initial"]], [100, 80, 80, 100])
        self.assertEqual(review(self.plan, evidence)["decision"], "VERIFIED")

    def test_zero_elapsed_time_stops_without_fabricating_a_measurement(self):
        with patch("deltatrial.collect.perf_counter_ns", return_value=99):
            with self.assertRaisesRegex(ValueError, "larger batch"):
                self.collect()
        evidence = self.load("evidence.json")
        self.assertEqual(len(evidence["initial"]), 1)
        self.assertIsNone(evidence["initial"][0]["elapsed_ns"])
        self.assertEqual(review(self.plan, evidence)["decision"], "INCONCLUSIVE")
