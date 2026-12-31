"""Run a standalone benchmark without changing its script between phases."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from deltatrial.arguments import parse_collection_args
from deltatrial.collect import build_plan, collect
from deltatrial.confirmation import review_with_initial


class CollectionArgumentTests(unittest.TestCase):
    def test_defaults_and_explicit_zero(self):
        with patch.object(sys, "argv", ["bench.py", "--out", "new trial"]):
            self.assertEqual(parse_collection_args(), {
                "out": "new trial", "initial_only": False, "confirm_from": None, "max_calls": None,
            })
        self.assertEqual(parse_collection_args(["--out=trial", "--max-calls=0"])["max_calls"], 0)

    def test_invalid_arguments_exit_before_collection(self):
        for args in (
            [], ["--out", ""], ["--out", "one", "--out=two"],
            ["--out", "one", "--confirm-from="],
            ["--out", "one", "--initial-only", "--confirm-from", "two"],
            ["--out", "one", "--confirm-from=first", "--confirm-from", "other"],
            ["--out", "one", "--max-calls", "0", "--max-calls=12"],
            ["--out", "one", "--max-calls=-1"], ["--out", "one", "--max-calls", "1.5"],
            ["--out", "one", "--initial"], ["--out", "one", "--candidate=other"],
        ):
            with self.subTest(args=args):
                stdout, stderr = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as exc:
                    parse_collection_args(args)
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn("error:", stderr.getvalue())

    def test_help_lists_phase_and_limit_options(self):
        with redirect_stdout(io.StringIO()) as stdout, self.assertRaises(SystemExit) as exc:
            parse_collection_args(["--help"])
        self.assertEqual(exc.exception.code, 0)
        for option in ("--out", "--initial-only", "--confirm-from", "--max-calls"):
            self.assertIn(option, stdout.getvalue())

    def test_options_drive_both_phases_and_enforce_each_budget(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        first, final = root / "first batch", root / "combined"
        plan = build_plan(name="sum", baseline="scan", candidate="index",
                          dataset_bytes=b"12", reference_bytes=b"3", records=2,
                          evaluator="sum", timing="batch", min_improvement_bps=2000,
                          pairs=2, warmup=1)
        calls = []
        now = 0

        def run(version):
            nonlocal now
            calls.append(version)
            now += 100 if version == "A" else 80
            return 2, b"3"

        def benchmark(out, *args):
            options = parse_collection_args(["--out", str(out), *args])
            collect(plan, baseline=lambda: run("A"), candidate=lambda: run("B"),
                    encode=bytes, **options)

        with patch("deltatrial.collect.perf_counter_ns", side_effect=lambda: now):
            with self.assertRaisesRegex(ValueError, "12 calls"):
                benchmark(first, "--max-calls", "6")
            self.assertFalse(first.exists())
            self.assertFalse(calls)
            benchmark(first, "--initial-only", "--max-calls", "6")
            self.assertEqual("".join(calls), "ABABBA")
            before = (first / "evidence.json").read_bytes()
            self.assertEqual(json.loads(before)["confirmation"], [])
            benchmark(final, "--confirm-from", str(first), "--max-calls=6")
            self.assertEqual("".join(calls), "ABABBA" * 2)

        self.assertEqual((first / "evidence.json").read_bytes(), before)
        evidence = json.loads((final / "evidence.json").read_bytes())
        self.assertEqual(review_with_initial(plan, evidence, first)["decision"], "VERIFIED")
