"""Exercise the offline example without relying on a particular machine speed."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from deltatrial import ledger

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "batch-processing"


class LedgerTests(unittest.TestCase):
    def test_preserving_totals_does_not_preserve_balances(self):
        rows = ledger.transactions()
        expected = ledger.reference(rows)
        self.assertEqual((len(rows), len(expected), sum(expected.values())), (10000, 100, -10590))
        for name in ("scan", "indexed"):
            with self.subTest(name=name):
                self.assertEqual(getattr(ledger, name)(rows), (len(rows), expected))
        count, wrong = ledger.wrong(rows)
        self.assertEqual(count, len(rows))
        self.assertEqual(wrong.keys(), expected.keys())
        self.assertEqual(sum(wrong.values()), sum(expected.values()))
        self.assertEqual((wrong[0], expected[0]), (1372, -2385))


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory())) / "trial"

    def collect(self, candidate, *flags, cwd=None):
        return subprocess.run(
            [sys.executable, EXAMPLE / "collect.py", "--candidate", candidate,
             "--out", self.out, *flags],
            cwd=cwd, capture_output=True, text=True, timeout=30,
        )

    def review(self):
        return subprocess.run(
            [sys.executable, "-m", "deltatrial", "verify",
             "--plan", self.out / "plan.json", "--evidence", self.out / "evidence.json"],
            cwd=EXAMPLE.parents[1], capture_output=True, text=True, timeout=10,
        )

    def test_both_phases_have_fresh_alternating_observations(self):
        result = self.collect("indexed")
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads((self.out / "plan.json").read_text(encoding="utf-8"))
        evidence = json.loads((self.out / "evidence.json").read_text(encoding="utf-8"))
        a, b = plan["baseline"], plan["candidate"]
        revision = sha256(Path(ledger.__file__).read_bytes()).hexdigest()
        self.assertEqual((a, b, plan["context"]["evaluator"]),
                         (f"scan-{revision}", f"indexed-{revision}", f"reference-{revision}"))
        # Compute the verdict from raw integer times, without assuming a fast host.
        batches = []
        for phase in ("initial", "confirmation"):
            runs = evidence[phase]
            times = [{r["version"]: r["elapsed_ns"] for r in runs[i:i + 2]}
                     for i in range(0, len(runs), 2)]
            batches.append([5 * t[b] <= 4 * t[a] for t in times])
        expected = "INCONCLUSIVE"
        if not any(batches[0]):
            expected = "BELOW_THRESHOLD"
        elif all(batches[0]) and all(batches[1]):
            expected = "VERIFIED"
        result = self.review()
        self.assertEqual(result.returncode, 0 if expected == "VERIFIED" else 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["decision"], expected)
        ids = set()
        for phase in ("initial", "confirmation"):
            runs = evidence[phase]
            self.assertEqual([r["version"] for r in runs], [a, b, b, a] * 2)
            for run in runs:
                self.assertNotIn(run["id"], ids)
                ids.add(run["id"])
                self.assertGreater(run["elapsed_ns"], 0)
                self.assertEqual(run["context"], plan["context"])
                self.assertEqual(run["records"], plan["expected"]["records"])
                self.assertEqual(run["output_sha256"], plan["expected"]["output_sha256"])

    def test_first_review_exposes_wrong_outputs_and_refuses_overwrite(self):
        result = self.collect("wrong", "--initial-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.out / "evidence.json"
        original = path.read_bytes()
        evidence = json.loads(original)
        self.assertEqual(evidence["confirmation"], [])
        baseline, wrong = evidence["initial"][:2]
        self.assertEqual(baseline["records"], wrong["records"])
        self.assertNotEqual(baseline["output_sha256"], wrong["output_sha256"])
        review = self.review()
        self.assertEqual(review.returncode, 1, review.stderr)
        self.assertEqual(json.loads(review.stdout)["decision"], "REJECTED")
        retry = self.collect("indexed")
        self.assertEqual(retry.returncode, 2)
        self.assertIn("output exists", retry.stderr)
        self.assertEqual(original, path.read_bytes())

    def test_confirm_from_requires_the_same_candidate_and_a_new_directory(self):
        first = self.collect("indexed", "--initial-only")
        self.assertEqual(first.returncode, 0, first.stderr)
        initial = self.out
        path = initial / "evidence.json"
        # Make eligibility deterministic without assuming any speed on this host.
        plan = json.loads((initial / "plan.json").read_text(encoding="utf-8"))
        evidence = json.loads(path.read_text(encoding="utf-8"))
        for run in evidence["initial"]:
            run["elapsed_ns"] = 100 if run["version"] == plan["baseline"] else 80
        path.write_text(json.dumps(evidence), encoding="utf-8")
        original = path.read_bytes()

        self.out = self.out.with_name("combined")
        for name, flags in (("wrong", []), ("indexed", ["--initial-only"])):
            denied = self.collect(name, "--confirm-from", initial, *flags)
            self.assertEqual(denied.returncode, 2, denied.stderr)
            self.assertNotIn("Traceback", denied.stderr)
            self.assertFalse(self.out.exists())

        # A shell variable may expand to an empty string inside an eligible trial.
        empty = self.collect("indexed", "--confirm-from", "", cwd=initial)
        self.assertEqual(empty.returncode, 2, empty.stderr)
        self.assertEqual(empty.stdout, "")
        self.assertIn("confirmation source cannot be empty", empty.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(path.read_bytes(), original)

        result = self.collect("indexed", "--confirm-from", initial)
        self.assertEqual(result.returncode, 0, result.stderr)
        combined = json.loads((self.out / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(combined["initial"], evidence["initial"])
        self.assertEqual(len(combined["confirmation"]), 2 * plan["pairs"])
        self.assertEqual(path.read_bytes(), original)

    def test_call_limit_refuses_the_whole_trial_before_writing(self):
        result = self.collect("indexed", "--max-calls", "12")
        self.assertEqual(result.returncode, 2)
        self.assertIn("24 calls", result.stderr)
        self.assertFalse(self.out.exists())
        result = self.collect("indexed", "--initial-only", "--max-calls", "12")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.out / "evidence.json").is_file())

    def test_repeated_options_cannot_redirect_collection(self):
        other = self.out.with_name("replacement")
        for flags in (("--candidate=indexed",), ("--out", other),
                      ("--max-calls", "0", "--max-calls=24"),
                      ("--confirm-from", "first", "--confirm-from", "second")):
            with self.subTest(flags=flags):
                result = self.collect("wrong", *flags)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("only once", result.stderr)
                self.assertEqual(list(self.out.parent.iterdir()), [])

    def test_missing_confirmation_source_identifies_the_input(self):
        result = self.collect("indexed", "--confirm-from", self.out.with_name("missing"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("confirmation source", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.out.exists())
