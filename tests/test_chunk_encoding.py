"""Exercise incremental encoding through the v1 collector and reviewer."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deltatrial.collect import build_plan, collect
from deltatrial.decision import review


class ChunkEncodingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.options = dict(name="rows", baseline="scan", candidate="index",
                            dataset_bytes=b"21", records=2, evaluator="lines",
                            timing="sort", min_improvement_bps=2000, warmup=0, pairs=2)
        self.plan = build_plan(**self.options, reference_bytes=b"1\n2\n")
        self.now = 0
        self.enterContext(patch("deltatrial.collect.perf_counter_ns", side_effect=lambda: self.now))

    def baseline(self):
        self.now += 100
        return 2, [1, 2]

    def candidate(self):
        self.now += 80
        return 2, [1, 2]

    def lines(self, rows):
        for value in rows:
            self.now += 1000
            yield f"{value}\n".encode()

    def test_explicit_empty_bytes_remain_valid(self):
        plan = build_plan(**self.options, reference_bytes=b"")
        out = self.root / "empty"
        collect(plan, baseline=self.baseline, candidate=self.candidate,
                encode=lambda rows: b"", out=out)
        saved = json.loads((out / "evidence.json").read_bytes())
        self.assertEqual(review(plan, saved)["decision"], "VERIFIED")

    def test_same_bytes_can_change_chunk_boundaries_and_encoder_between_phases(self):
        first, out = self.root / "first", self.root / "combined"
        collect(self.plan, baseline=self.baseline, candidate=self.candidate,
                encode=lambda rows: b"".join(self.lines(rows)), initial_only=True, out=first)
        options = {**self.options, "dataset_bytes": None, "dataset_chunks": iter([b"2", b"1"])}
        plan = build_plan(**options, reference_chunks=iter([b"1", b"", b"\n2\n"]))
        self.assertEqual(plan, self.plan)

        def encode(rows):
            self.now += 500
            return self.lines(rows)

        collect(plan, baseline=self.baseline, candidate=self.candidate,
                encode_chunks=encode, confirm_from=first, out=out)
        saved = json.loads((out / "evidence.json").read_bytes())
        self.assertEqual([r["elapsed_ns"] for r in saved["confirmation"]], [100, 80, 80, 100])
        self.assertEqual(review(self.plan, saved)["decision"], "VERIFIED")

    def test_wrong_last_chunk_cannot_pass(self):
        def wrong():
            self.now += 1
            return 2, [1, 3]

        out = self.root / "wrong"
        collect(self.plan, baseline=self.baseline, candidate=wrong, encode_chunks=self.lines, out=out)
        saved = json.loads((out / "evidence.json").read_bytes())
        self.assertEqual(review(self.plan, saved)["decision"], "REJECTED")

    def test_invalid_reference_does_not_create_a_plan(self):
        chunks = iter([b"untouched"])
        with self.assertRaises(TypeError):
            build_plan(**self.options, reference_bytes=b"", reference_chunks=chunks)
        with self.assertRaises(TypeError):
            build_plan(**self.options)
        with self.assertRaises(ValueError):
            build_plan(**{**self.options, "pairs": 3}, reference_chunks=chunks)
        with self.assertRaises(TypeError):
            build_plan(**{**self.options, "dataset_bytes": None}, dataset_chunks=chunks,
                       reference_chunks=42)
        self.assertEqual(next(chunks), b"untouched")
        for invalid, error in ((chunks, ValueError), ([b""], ValueError),
                               (b"scalar", TypeError), ([b"1", "2"], TypeError)):
            with self.subTest(invalid=invalid), self.assertRaises(error):
                build_plan(**self.options, reference_chunks=invalid)

    def test_interrupted_reference_cannot_return_a_partial_plan(self):
        def stream():
            yield b"1\n2\n"
            raise OSError("read failed")

        with self.assertRaisesRegex(OSError, "read failed"):
            build_plan(**self.options, reference_chunks=stream())

    def test_encoder_choice_is_checked_before_output_or_calls(self):
        out = self.root / "unused"
        for kwargs in ({}, {"encode_chunks": 1}, {"encode": bytes, "encode_chunks": self.lines}):
            with self.subTest(kwargs=kwargs), self.assertRaises(TypeError):
                collect(self.plan, baseline=self.fail, candidate=self.fail, out=out, **kwargs)
            self.assertFalse(out.exists())

    def test_existing_encoder_still_requires_bytes(self):
        out = self.root / "bytes-only"
        with self.assertRaisesRegex(TypeError, "encode must return bytes"):
            collect(self.plan, baseline=self.baseline, candidate=self.fail, encode=self.lines, out=out)
        saved = json.loads((out / "evidence.json").read_bytes())
        self.assertIsNone(saved["initial"][0]["output_sha256"])

    def test_invalid_or_interrupted_encoding_cannot_commit_a_prefix_digest(self):
        def interrupted():
            yield b"1\n2\n"
            raise OSError("read failed")

        for label, chunks, error in (("exhausted", iter([]), ValueError),
                                     ("empty", [b""], ValueError),
                                     ("empty-scalar", b"", TypeError),
                                     ("scalar", b"1\n2\n", TypeError),
                                     ("mutable", [b"1\n2\n", bytearray()], TypeError),
                                     ("interrupted", interrupted(), OSError)):
            with self.subTest(label=label):
                out = self.root / label
                calls = 0

                def encode(rows):
                    nonlocal calls
                    calls += 1
                    return chunks if calls == 8 else self.lines(rows)

                with self.assertRaises(error):
                    collect(self.plan, baseline=self.baseline, candidate=self.candidate,
                            encode_chunks=encode, out=out)
                self.assertEqual(calls, 8)
                saved = json.loads((out / "evidence.json").read_bytes())
                last = saved["confirmation"][-1]
                self.assertEqual((last["elapsed_ns"], last["records"]), (100, 2))
                self.assertIsNone(last["output_sha256"])
                self.assertEqual(review(self.plan, saved)["decision"], "INCONCLUSIVE")

    def test_reusing_an_exhausted_encoder_stops_on_the_second_run(self):
        out = self.root / "reused"
        chunks = iter([b"1\n2\n"])
        with self.assertRaises(ValueError):
            collect(self.plan, baseline=self.baseline, candidate=self.candidate,
                    encode_chunks=lambda rows: chunks, out=out)
        saved = json.loads((out / "evidence.json").read_bytes())
        first, second = saved["initial"]
        self.assertEqual(first["output_sha256"], self.plan["expected"]["output_sha256"])
        self.assertIsNone(second["output_sha256"])
        self.assertEqual(self.now, 180)
        self.assertEqual(review(self.plan, saved)["decision"], "INCONCLUSIVE")

    def test_chunk_encoding_does_not_permit_a_lazy_measured_output(self):
        def lazy():
            self.now += 1
            return 2, iter([1, 2])

        out = self.root / "lazy"
        with self.assertRaisesRegex(TypeError, "iterator"):
            collect(self.plan, baseline=lazy, candidate=self.fail, encode_chunks=self.fail, out=out)
        saved = json.loads((out / "evidence.json").read_bytes())
        self.assertIsNone(saved["initial"][0]["elapsed_ns"])
        self.assertEqual(review(self.plan, saved)["decision"], "INCONCLUSIVE")
