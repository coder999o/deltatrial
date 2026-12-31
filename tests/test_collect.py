"""Check collection through recorded callbacks and replayable v1 artifacts."""

import asyncio
from concurrent.futures import Future
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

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

    def test_max_calls_counts_both_versions_and_warmups_but_not_encoding(self):
        self.plan["context"]["warmup"] = 1
        for initial_only, limit, per_version, measured in (
            (True, 6, 3, 4), (False, 12, 6, 8), (False, 13, 6, 8), (False, None, 6, 8),
        ):
            with self.subTest(initial_only=initial_only, limit=limit):
                self.out = self.out.with_name(f"limit-{limit}")
                baseline, candidate = Mock(wraps=batch), Mock(wraps=batch)
                encode = Mock(wraps=str.encode)
                with patch("deltatrial.collect.perf_counter_ns", side_effect=range(2 * measured)):
                    self.collect(baseline, candidate, encode, initial_only=initial_only, max_calls=limit)
                self.assertEqual(baseline.call_count, per_version)
                self.assertEqual(candidate.call_count, per_version)
                self.assertEqual(encode.call_count, measured)
                self.assertEqual(self.load("plan.json"), self.plan)

    def test_insufficient_max_calls_blocks_the_entire_schedule(self):
        self.plan["context"]["warmup"] = 1
        for initial_only, required, limit in ((False, 12, 11), (True, 6, 5), (True, 6, 0)):
            with self.subTest(initial_only=initial_only, limit=limit):
                with self.assertRaisesRegex(ValueError, f"requires {required} calls.*limit is {limit}"):
                    self.collect(self.fail, self.fail, self.fail, initial_only=initial_only, max_calls=limit)
                self.assertFalse(self.out.exists())

    def test_invalid_max_calls_blocks_execution(self):
        for limit in (True, False, -1, 8.0, "8"):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "max_calls"):
                    self.collect(self.fail, self.fail, self.fail, max_calls=limit)
                self.assertFalse(self.out.exists())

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

    def test_interrupted_serialization_does_not_publish_a_complete_trial(self):
        original = json.JSONEncoder.iterencode

        def interrupted(encoder, value, *args, **kwargs):
            yield from original(encoder, value, *args, **kwargs)
            if "confirmation" in value:
                raise KeyboardInterrupt

        ticks = [0, 100, 100, 180, 180, 260, 260, 360]
        with patch("deltatrial.collect.perf_counter_ns", side_effect=ticks * 2):
            with patch.object(json.JSONEncoder, "iterencode", interrupted):
                with self.assertRaises(KeyboardInterrupt):
                    self.collect()
        self.assertEqual(self.load("plan.json"), self.plan)
        self.assertEqual((self.out / "evidence.json").read_bytes(), b"")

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

    def test_deferred_work_cannot_pass_as_a_fast_candidate(self):
        now = 0
        consumed = []

        def eager():
            nonlocal now
            now += 100
            count, output = batch()
            return count, [output]

        def deferred():
            consumed.append(True)
            yield from eager()[1]

        def candidate():
            nonlocal now
            now += 1
            return 1000, deferred()

        encode = Mock(side_effect=lambda parts: "".join(parts).encode())
        with patch("deltatrial.collect.perf_counter_ns", side_effect=lambda: now):
            with self.assertRaisesRegex(TypeError, "iterator"):
                self.collect(eager, candidate, encode)
            self.assertEqual(consumed, [])
            self.assertEqual(encode.call_count, 1)
            evidence = self.load("evidence.json")
            self.assertEqual(len(evidence["initial"]), 2)
            failed = evidence["initial"][-1]
            self.assertEqual(failed["records"], 1000)
            self.assertIsNone(failed["elapsed_ns"])
            self.assertIsNone(failed["output_sha256"])
            result = review(self.plan, evidence)
            self.assertEqual(result["decision"], "INCONCLUSIVE")
            self.assertIsNone(result["initial"]["pairs"][0]["threshold_met"])
            self.assertIsNone(result["initial"]["median_pct"])

            self.out = self.out.with_name("materialized")
            self.collect(eager, eager, encode)
            self.assertEqual(review(self.plan, self.load("evidence.json"))["decision"],
                             "BELOW_THRESHOLD")

    def test_baseline_iterator_stops_before_encoding_or_running_the_candidate(self):
        with patch("deltatrial.collect.perf_counter_ns", side_effect=[0, 100]):
            with self.assertRaisesRegex(TypeError, "iterator"):
                self.collect(lambda: (1000, iter(["answer"])), self.fail, self.fail)
        evidence = self.load("evidence.json")
        self.assertEqual(review(self.plan, evidence)["decision"], "INCONCLUSIVE")
        self.assertIsNone(evidence["initial"][0]["elapsed_ns"])

    def test_deferred_async_outputs_remain_owned_by_the_caller(self):
        async def compute():
            return batch()[1]

        async def generate():
            yield batch()[1]

        class Deferred:
            def __await__(self):
                raise AssertionError("the collector awaited the result")

        coroutine = compute()
        self.addCleanup(coroutine.close)
        stream = generate()
        pending, completed = Future(), Future()
        self.enterContext(patch.object(pending, "result", side_effect=self.fail))
        completed.set_result(batch()[1])
        for label, output in (
            ("coroutine", coroutine), ("stream", stream), ("awaitable", Deferred()),
            ("pending", pending), ("completed", completed),
        ):
            with self.subTest(label=label):
                self.out = self.out.with_name(label)
                encode = Mock(wraps=str.encode)
                candidate = Mock(return_value=(1000, output))
                with patch("deltatrial.collect.perf_counter_ns", side_effect=[0, 100, 100, 101]):
                    with self.assertRaisesRegex(TypeError, "timed function"):
                        self.collect(candidate=candidate, encode=encode)
                candidate.assert_called_once_with()
                encode.assert_called_once_with(batch()[1])
                evidence = self.load("evidence.json")
                failed = evidence["initial"][-1]
                self.assertEqual(failed["records"], 1000)
                self.assertIsNone(failed["elapsed_ns"])
                self.assertIsNone(failed["output_sha256"])
                result = review(self.plan, evidence)
                self.assertEqual(result["decision"], "INCONCLUSIVE")
                self.assertIsNone(result["initial"]["pairs"][0]["threshold_met"])

        async def consume():
            self.assertEqual(await coroutine, batch()[1])
            self.assertEqual([item async for item in stream], [batch()[1]])

        asyncio.run(consume())
        self.assertFalse(pending.done())
        self.assertEqual(completed.result(), batch()[1])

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
