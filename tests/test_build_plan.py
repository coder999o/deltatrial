"""Check v1 plan compatibility and confirmation across runtime changes."""

from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deltatrial.collect import build_plan, collect
from deltatrial.decision import review


class BuildPlanTests(unittest.TestCase):
    def setUp(self):
        self.inputs = {
            "name": "sum", "baseline": "scan", "candidate": "index",
            "dataset_bytes": b"\x00\xff", "reference_bytes": b"255", "records": 2,
            "evaluator": "total-v1", "timing": "full-batch", "min_improvement_bps": 1500,
        }
        for field, value in (
            ("system", "Linux"), ("release", "6.8"), ("machine", "x86_64"),
            ("python_implementation", "CPython"), ("python_version", "3.11.1"),
        ):
            self.enterContext(patch(f"platform.{field}", return_value=value))

    def test_exact_plan_uses_demo_runtime_format_and_only_digests_of_inputs(self):
        runtime = b'["Linux","6.8","x86_64","CPython","3.11.1"]'
        self.assertEqual(build_plan(**self.inputs), {
            "schema_version": 1,
            "name": "sum",
            "baseline": "scan",
            "candidate": "index",
            "context": {
                "dataset": sha256(b"\x00\xff").hexdigest(),
                "environment": sha256(runtime).hexdigest(),
                "evaluator": "total-v1",
                "timing": "full-batch",
                "warmup": 2,
            },
            "expected": {"records": 2, "output_sha256": sha256(b"255").hexdigest()},
            "pairs": 4,
            "min_improvement_bps": 1500,
        })

    def test_source_snapshot_binds_all_three_ids_without_storing_the_source(self):
        source = b"private source snapshot"
        suffix = "-" + sha256(source).hexdigest()
        expected = build_plan(**self.inputs)
        self.assertEqual(build_plan(**self.inputs, source_bytes=None), expected)
        expected["baseline"] += suffix
        expected["candidate"] += suffix
        expected["context"]["evaluator"] += suffix
        plan = build_plan(**self.inputs, source_bytes=source)
        self.assertEqual(plan, expected)
        self.assertNotIn(source.decode(), json.dumps(plan))

    def test_source_snapshot_and_label_boundaries(self):
        for source in ("code", bytearray(b"code"), memoryview(b"code")):
            with self.subTest(source=source), self.assertRaises(TypeError):
                build_plan(**self.inputs, source_bytes=source)
        with self.assertRaises(ValueError):
            build_plan(**self.inputs, source_bytes=b"")
        for field in ("baseline", "candidate", "evaluator"):
            with self.subTest(field=field):
                plan = build_plan(**{**self.inputs, field: "x" * 63}, source_bytes=b"code")
                owner = plan["context"] if field == "evaluator" else plan
                self.assertEqual(len(owner[field]), 128)
            for label in ("x" * 64, "", "bad label", 1):
                with self.subTest(field=field, label=label), self.assertRaises(ValueError):
                    build_plan(**{**self.inputs, field: label}, source_bytes=b"code")

    def test_environment_snapshot_supplements_the_default_runtime(self):
        settings = b"private-worker-setting"
        options = {**self.inputs, "source_bytes": b"source"}
        original = build_plan(**options)
        self.assertEqual(build_plan(**options, environment_bytes=None), original)
        runtime = ["Linux", "6.8", "x86_64", "CPython", "3.11.1", sha256(settings).hexdigest()]
        extended = build_plan(**options, environment_bytes=settings)
        original["context"]["environment"] = sha256(
            json.dumps(runtime, separators=(",", ":")).encode("ascii")
        ).hexdigest()
        self.assertEqual(extended, original)
        self.assertNotIn(settings.decode(), json.dumps(extended))
        with patch("platform.python_version", return_value="3.11.2"):
            upgraded = build_plan(**options, environment_bytes=settings)
        self.assertNotEqual(extended["context"]["environment"], upgraded["context"]["environment"])

    def test_invalid_environment_does_not_consume_input(self):
        chunks = iter([b"untouched"])
        options = {**self.inputs, "dataset_bytes": None, "dataset_chunks": chunks}
        for invalid in ("setting", bytearray(b"setting"), memoryview(b"setting"), 0):
            with self.subTest(invalid=invalid), self.assertRaises(TypeError):
                build_plan(**options, environment_bytes=invalid)
        with self.assertRaises(ValueError):
            build_plan(**options, environment_bytes=b"")
        self.assertEqual(next(chunks), b"untouched")

    def test_environment_changes_block_confirmation_before_warmups(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        first, out = root / "first", root / "confirmed"
        options = {**self.inputs, "pairs": 2, "warmup": 1}
        plan = build_plan(**options, environment_bytes=b"threads=2")

        def batch():
            return 2, "255"

        ticks = [0, 100, 100, 180, 180, 260, 260, 360]
        with patch("deltatrial.collect.perf_counter_ns", side_effect=ticks * 2):
            collect(plan, baseline=batch, candidate=batch, encode=str.encode,
                    initial_only=True, out=first)
            before = {p.name: p.read_bytes() for p in first.iterdir()}
            for settings in (b"threads=4", None):
                with self.subTest(settings=settings):
                    changed = build_plan(**options, environment_bytes=settings)
                    with self.assertRaisesRegex(ValueError, "context[.]environment"):
                        collect(changed, baseline=self.fail, candidate=self.fail,
                                encode=self.fail, confirm_from=first, out=out)
                    self.assertFalse(out.exists())

            matching = build_plan(**options, environment_bytes=b"threads=2")
            collect(matching, baseline=batch, candidate=batch, encode=str.encode,
                    confirm_from=first, out=out)
        self.assertEqual(before, {p.name: p.read_bytes() for p in first.iterdir()})
        evidence = json.loads((out / "evidence.json").read_bytes())
        self.assertEqual(review(plan, evidence)["decision"], "VERIFIED")

    def test_chunk_boundaries_do_not_change_plan_identity(self):
        data = b"\x00\xff\na,b\r\n"
        options = {**self.inputs, "source_bytes": b"reader"}
        del options["dataset_bytes"]
        expected = build_plan(**options, dataset_bytes=data)
        for split in range(len(data) + 1):
            with self.subTest(split=split):
                chunks = iter([data[:split], b"", data[split:]])
                self.assertEqual(build_plan(**options, dataset_chunks=chunks), expected)
                with self.assertRaises(ValueError):
                    build_plan(**options, dataset_chunks=chunks)
        self.assertEqual(build_plan(**options, dataset_bytes=b"")["context"]["dataset"],
                         sha256(b"").hexdigest())

    def test_chunk_source_errors_stop_before_returning_a_plan(self):
        options = self.inputs.copy()
        del options["dataset_bytes"]
        with self.assertRaises(TypeError):
            build_plan(**options)
        chunks = iter([b"untouched"])
        with self.assertRaises(TypeError):
            build_plan(**options, dataset_bytes=b"", dataset_chunks=chunks)
        with self.assertRaises(ValueError):
            build_plan(**options, pairs=3, dataset_chunks=chunks)
        self.assertEqual(next(chunks), b"untouched")
        for invalid in (b"", "", bytearray(), memoryview(b""), 1):
            with self.subTest(invalid=invalid), self.assertRaises(TypeError):
                build_plan(**options, dataset_chunks=invalid)
        for empty in ([], [b"", b""]):
            with self.subTest(empty=empty), self.assertRaises(ValueError):
                build_plan(**options, dataset_chunks=empty)

    def test_chunk_read_failure_does_not_hash_a_partial_dataset(self):
        options = self.inputs.copy()
        del options["dataset_bytes"]

        def interrupted():
            yield b"partial"
            raise OSError("read failed")

        with self.assertRaisesRegex(OSError, "read failed"):
            build_plan(**options, dataset_chunks=interrupted())
        for invalid in ("text", bytearray(), memoryview(b"data"), None):
            chunks = iter([b"first", invalid, b"last"])
            with self.subTest(invalid=invalid), self.assertRaises(TypeError):
                build_plan(**options, dataset_chunks=chunks)
            self.assertEqual(next(chunks), b"last")

    def test_rejects_text_and_mutable_buffers(self):
        for field in ("dataset_bytes", "reference_bytes"):
            for value in ("text", bytearray(b"data")):
                with self.subTest(field=field, value=value), self.assertRaises(TypeError):
                    build_plan(**{**self.inputs, field: value})

    def test_invalid_v1_fields_fail_during_construction(self):
        for field, value in (
            ("candidate", "scan"), ("timing", "two words"), ("records", 0),
            ("min_improvement_bps", 10000), ("pairs", 3), ("warmup", True),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                build_plan(**{**self.inputs, field: value})

    def test_chunked_confirmation_requires_the_same_dataset_bytes(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        first, out = root / "first", root / "combined"
        options = {**self.inputs, "pairs": 2, "warmup": 0}
        plan = build_plan(**options)
        del options["dataset_bytes"]

        def batch():
            return 2, "255"

        ticks = [0, 100, 100, 180, 180, 260, 260, 360]
        with patch("deltatrial.collect.perf_counter_ns", side_effect=ticks * 2):
            collect(plan, baseline=batch, candidate=batch, encode=str.encode,
                    initial_only=True, out=first)
            changed = build_plan(**options, dataset_chunks=[b"\xff", b"\x00"])
            with self.assertRaisesRegex(ValueError, "same plan"):
                collect(changed, baseline=self.fail, candidate=self.fail, encode=self.fail,
                        confirm_from=first, out=out)
            self.assertFalse(out.exists())
            matching = build_plan(**options, dataset_chunks=[b"\x00", b"\xff"])
            collect(matching, baseline=batch, candidate=batch, encode=str.encode,
                    confirm_from=first, out=out)
        evidence = json.loads((out / "evidence.json").read_bytes())
        self.assertEqual(review(plan, evidence)["decision"], "VERIFIED")

    def test_rebuilt_plan_blocks_confirmation_after_python_upgrade(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source, out = root / "initial", root / "confirmed"
        plan = build_plan(**self.inputs, pairs=2, warmup=0)
        self.assertEqual(plan["pairs"], 2)
        self.assertEqual(plan["context"]["warmup"], 0)

        def batch():
            return 2, "255"

        ticks = [0, 100, 100, 180, 180, 260, 260, 360]
        with patch("deltatrial.collect.perf_counter_ns", side_effect=ticks):
            collect(plan, baseline=batch, candidate=batch, encode=str.encode,
                    initial_only=True, out=source)
        evidence = json.loads((source / "evidence.json").read_bytes())
        self.assertEqual(review(plan, evidence)["decision"], "ELIGIBLE")

        with patch("platform.python_version", return_value="3.11.2"):
            rebuilt = build_plan(**self.inputs, pairs=2, warmup=0)
        self.assertNotEqual(rebuilt["context"]["environment"], plan["context"]["environment"])
        with self.assertRaisesRegex(ValueError, "same plan"):
            collect(rebuilt, baseline=self.fail, candidate=self.fail, encode=self.fail,
                    confirm_from=source, out=out)
        self.assertFalse(out.exists())
