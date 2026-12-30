"""Exercise the event-order example through its documented module command."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from deltatrial.decision import review
from examples import compare_events


def digest(ids):
    return sha256(json.dumps(ids, separators=(",", ":")).encode("ascii")).hexdigest()


class EventTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def invoke(self, *args, status=0, script=None):
        command = [script] if script else ["-m", "examples.compare_events"]
        result = subprocess.run(
            [sys.executable, *command, *args],
            cwd=self.root, env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def test_reversing_the_same_ids_fails_review_despite_matching_counts(self):
        ids = [n % 200 for n in range(11, 11 + 200 * 37, 37)]
        for name, flags, output in (("ordered", [], ids), ("reversed", ["--reverse"], ids[::-1])):
            with self.subTest(name=name):
                out = self.root / name
                self.invoke("--out", out, *flags)
                plan = json.loads((out / "plan.json").read_bytes())
                evidence = json.loads((out / "evidence.json").read_bytes())
                self.assertEqual(plan["context"]["dataset"], digest(ids * 10))
                self.assertEqual(plan["expected"], {"records": 2000, "output_sha256": digest(ids)})
                expected = {plan["baseline"]: digest(ids), plan["candidate"]: digest(output)}
                for phase in ("initial", "confirmation"):
                    self.assertEqual(len(evidence[phase]), 2 * plan["pairs"])
                    for run in evidence[phase]:
                        self.assertEqual(run["records"], 2000)
                        self.assertEqual(run["output_sha256"], expected[run["version"]])
                decision = review(plan, evidence)["decision"]
                if flags:
                    self.assertEqual(decision, "REJECTED")
                else:
                    self.assertIn(decision, ("VERIFIED", "BELOW_THRESHOLD", "INCONCLUSIVE"))

    def test_confirmation_preserves_first_batch_and_refuses_overwrite(self):
        source, out = self.root / "first", self.root / "combined"
        self.invoke("--initial-only", "--out", source)
        plan = json.loads((source / "plan.json").read_bytes())
        path = source / "evidence.json"
        first = json.loads(path.read_bytes())
        self.assertEqual(first["confirmation"], [])
        # Make the temporary fixture eligible regardless of machine speed.
        for run in first["initial"]:
            run["elapsed_ns"] = 100 if run["version"] == plan["baseline"] else 80
        path.write_text(json.dumps(first), encoding="utf-8")
        before = {p.name: p.read_bytes() for p in source.iterdir()}
        self.invoke("--confirm-from", source, "--out", out, "--reverse", status=2)
        self.assertFalse(out.exists())
        script = Path(compare_events.__file__)
        original = script.read_bytes()
        copy = self.root / "compare_events.py"
        copy.write_bytes(original + b"\n# local edit\n")
        changed = self.invoke("--confirm-from", source, "--out", out, status=2, script=copy)
        self.assertIn("same plan", changed.stderr)
        self.assertIn("baseline, candidate, context.evaluator", changed.stderr)
        self.assertNotIn(sha256(original).hexdigest(), changed.stderr)
        self.assertFalse(out.exists())
        copy.write_bytes(original)
        self.invoke("--confirm-from", source, "--out", "copied", script=copy)
        self.invoke("--confirm-from", source, "--out", out)
        combined = json.loads((out / "evidence.json").read_bytes())
        self.assertEqual(combined["initial"], first["initial"])
        self.assertEqual(len(combined["confirmation"]), 2 * plan["pairs"])
        retry = self.invoke("--out", source, "--reverse", status=2)
        self.assertIn("output exists", retry.stderr)
        self.assertEqual({p.name: p.read_bytes() for p in source.iterdir()}, before)

    def test_call_limit_covers_both_implementations_and_warmups(self):
        out = self.root / "limited"
        refusal = self.invoke("--out", out, "--max-calls", "23", status=2)
        self.assertIn("24 calls", refusal.stderr)
        self.assertFalse(out.exists())
        self.invoke("--out", out, "--initial-only", "--max-calls", "12")
        self.assertEqual(json.loads((out / "evidence.json").read_bytes())["confirmation"], [])

    def test_diagnosis_finds_the_first_mismatch_without_writing_files(self):
        self.assertIn("200 IDs", self.invoke("--diagnose").stdout)
        result = self.invoke("--diagnose", "--reverse", status=1)
        self.assertEqual(result.stdout.strip(), "First mismatch at index 0: expected 11, got 174.")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_empty_values_cannot_hide_repeated_options(self):
        for args in (("--out", "", "--out=trial"),
                     ("--out", "trial", "--confirm-from", "", "--confirm-from", "first")):
            with self.subTest(args=args):
                result = self.invoke(*args, status=2)
                self.assertIn("only once", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_modes_do_not_start_a_collection(self):
        for args in ((), ("--out", ""), ("--diagnose", "--out", "trial"),
                     ("--diagnose", "--initial-only"), ("--diagnose", "--max-calls", "0"),
                     ("--out", "trial", "--max-calls", "1", "--max-calls", "24"),
                     ("--diagnose", "--confirm-from", "first"),
                     ("--out", "trial", "--initial-only", "--confirm-from", "first")):
            with self.subTest(args=args):
                result = self.invoke(*args, status=2)
                self.assertIn("error:", result.stderr)
                self.assertEqual(list(self.root.iterdir()), [])
