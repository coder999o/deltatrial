"""Exercise saved demo runs and directory reviews through the public CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tests.test_cli import experiment, plan_digest


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = self.root / "private trial"

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", "deltatrial", *args],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=30,
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                 "PYTHONIOENCODING": "utf-8"},
        )

    def invalid(self, *args):
        result = self.invoke(*args)
        self.assertEqual(result.returncode, 2, result)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn(self.out.name, result.stderr)
        return result.stderr

    def test_saved_demo_replays_matching_decisions_without_overwrite(self):
        summary = self.invoke("demo", "--out", self.out)
        self.assertEqual(summary.returncode, 0, summary.stderr)
        self.assertEqual(summary.stderr, "")
        self.assertEqual({p.name for p in self.out.iterdir()}, {"wrong", "indexed"})
        for name in ("wrong", "indexed"):
            directory = self.out / name
            for file in ("plan.json", "evidence.json"):
                self.assertEqual(json.loads((directory / file).read_bytes())["schema_version"], 1)
            result = self.invoke("verify", directory)
            decision = json.loads(result.stdout)["decision"]
            if name == "wrong":
                self.assertEqual(decision, "REJECTED")
            else:
                self.assertIn(decision, {"VERIFIED", "INCONCLUSIVE", "BELOW_THRESHOLD"})
            self.assertEqual(result.returncode, 0 if decision == "VERIFIED" else 1)
            self.assertRegex(summary.stdout, rf"(?m)^{name}\s+.*\s{decision}$")
        self.invalid("report", self.out)
        before = self.snapshot()
        self.invalid("demo", "--out", self.out)
        self.assertEqual(self.snapshot(), before)

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes() if p.is_file() else None
                for p in self.root.rglob("*")}

    def write_trial(self, directory, plan, evidence, **formatting):
        directory.mkdir(exist_ok=True)
        for name, data in (("plan", plan), ("evidence", evidence)):
            path = directory / f"{name}.json"
            path.write_text(json.dumps(data, **formatting), encoding="utf-8")

    def test_repeated_options_cannot_replace_the_reviewed_evidence(self):
        plan, evidence = experiment()
        self.write_trial(self.root, plan, evidence)
        evidence["confirmation"][1]["records"] -= 1
        self.write_trial(self.out, plan, evidence)
        for directory, decision, status in ((self.out, "REJECTED", 1), (".", "VERIFIED", 0)):
            result = self.invoke("verify", directory)
            self.assertEqual(result.returncode, status)
            self.assertEqual(json.loads(result.stdout)["decision"], decision)
        before = self.snapshot()
        for args in (
            ("--evidence", self.out / "evidence.json", "verify", "--plan", "plan.json",
             "--evidence=evidence.json"),
            ("report", "--plan", self.out / "plan.json", "--plan", "plan.json",
             "--evidence", "evidence.json"),
            ("verify", ".", "--format=json", "--format", "markdown"),
            ("demo", "--out", self.out, "--out", "replacement"),
        ):
            with self.subTest(args=args):
                self.invalid(*args)
                self.assertEqual(self.snapshot(), before)

    def test_matching_initial_only_appends_a_reason(self):
        plan, evidence = experiment()
        self.write_trial(self.root, plan, dict(evidence, confirmation=[]), indent=2, sort_keys=True)
        note = "Initial observations match the supplied first batch."
        for count, decision, code in ((4, "VERIFIED", 0), (2, "INCONCLUSIVE", 1), (0, "ELIGIBLE", 1)):
            with self.subTest(decision=decision):
                trial = dict(evidence, confirmation=evidence["confirmation"][:count])
                self.write_trial(self.out, plan, trial)
                before = self.snapshot()
                plain = self.invoke("verify", self.out)
                self.assertEqual(plain.returncode, code, plain.stderr)
                expected = json.loads(plain.stdout)
                self.assertEqual(expected["decision"], decision)
                self.assertNotIn(note, expected["reasons"])
                expected["reasons"].append(note)
                checked = self.invoke("verify", self.out, "--initial", ".")
                self.assertEqual(checked.returncode, code, checked.stderr)
                self.assertEqual(json.loads(checked.stdout), expected)
                report = self.invoke("report", "--initial", ".", "--plan", self.out / "plan.json",
                                     "--evidence", self.out / "evidence.json")
                self.assertEqual(report.returncode, code, report.stderr)
                self.assertIn(f"## {decision}", report.stdout)
                self.assertEqual(report.stdout.count(note), 1)
                self.assertEqual(self.snapshot(), before)

    def test_changed_initial_runs_still_pass_without_comparison(self):
        for field, value in (("elapsed_ns", 79), ("id", "replacement")):
            with self.subTest(field=field):
                plan, evidence = experiment()
                self.write_trial(self.root, plan, dict(evidence, confirmation=[]))
                evidence["initial"][1][field] = value
                self.write_trial(self.out, plan, evidence)
                before = self.snapshot()
                plain = self.invoke("verify", self.out)
                self.assertEqual(plain.returncode, 0, plain.stderr)
                for action in ("verify", "report"):
                    diagnostic = self.invalid(action, self.out, "--initial", ".")
                    self.assertIn(f"run 2, mismatch in {field}", diagnostic)
                    self.assertNotIn(str(value), diagnostic)
                self.assertEqual(self.snapshot(), before)

    def test_initial_comparison_locates_the_first_changed_run_or_a_short_batch(self):
        plan, evidence = experiment()
        self.write_trial(self.root, plan, dict(evidence, confirmation=[]))
        evidence["initial"][0].update(id="private-id", elapsed_ns=1234567)
        evidence["initial"][2]["records"] = 42
        self.write_trial(self.out, plan, evidence)
        diagnostic = self.invalid("report", self.out, "--initial", ".")
        self.assertIn("run 1, mismatch in elapsed_ns, id", diagnostic)
        for value in ("private-id", "1234567", "initial-0", "records"):
            self.assertNotIn(value, diagnostic)

        self.write_trial(self.out, plan, dict(evidence, initial=evidence["initial"][:2]))
        diagnostic = self.invalid("verify", self.out, "--initial", ".")
        self.assertIn("expected 4 runs, found 2", diagnostic)

    def test_initial_requires_valid_eligible_evidence_and_same_plan(self):
        plan, evidence = experiment()
        self.write_trial(self.out, plan, evidence)
        other = dict(plan, name="other")
        first = dict(evidence, confirmation=[])
        for case, saved, original in (
            ("already confirmed", plan, evidence),
            ("invalid digest", plan, dict(first, plan_sha256="0" * 64)),
            ("different plan", other, dict(first, plan_sha256=plan_digest(other))),
        ):
            with self.subTest(case=case):
                self.write_trial(self.root, saved, original)
                self.invalid("verify", self.out, "--initial", ".")

    def test_initial_requires_one_nonempty_directory_and_a_review_command(self):
        plan, evidence = experiment()
        self.write_trial(self.root, plan, dict(evidence, confirmation=[]))
        self.write_trial(self.out, plan, evidence)
        self.invalid("demo", "--initial", ".")
        self.invalid("verify", self.out, "--initial", "")
        self.invalid("report", self.out, "--initial", ".", "--initial", ".")

    def test_review_matches_explicit_files_and_leaves_inputs_untouched(self):
        self.write_trial(self.root, *experiment())
        before = self.snapshot()
        for action, fmt in (("verify", "json"), ("report", "markdown")):
            with self.subTest(action=action):
                result = self.invoke(action, ".")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("VERIFIED", result.stdout)
                explicit = self.invoke(action, "--plan", "plan.json", "--evidence", "evidence.json")
                other = self.invoke("report" if action == "verify" else "verify", "--format", fmt, ".")
                for alternate in (explicit, other):
                    self.assertEqual(alternate.returncode, 0, alternate.stderr)
                    self.assertEqual(alternate.stdout, result.stdout)
        for flag, file in (("--plan", "plan.json"), ("--evidence", "evidence.json")):
            self.invalid("verify", ".", flag, file)
        self.invalid("report", ".", "--plan", "plan.json", "--evidence", "evidence.json")
        self.invalid("verify", "")
        self.assertEqual(self.snapshot(), before)

    def test_missing_files_or_conflicting_modes_do_not_create_outputs(self):
        self.invalid("verify", self.out)
        self.invalid("demo", "--out", self.out / "missing-parent")
        self.invalid("demo", ".", "--out", self.out)
        self.invalid("demo", "--format", "json", "--out", self.out)
        self.invalid("report", ".", "--out", self.out)
        self.assertEqual(list(self.root.iterdir()), [])
        self.out.mkdir()
        self.invalid("demo", "--out", self.out)
        self.assertEqual(list(self.out.iterdir()), [])
        (self.out / "plan.json").write_text(json.dumps(experiment()[0]), encoding="utf-8")
        before = self.snapshot()
        self.invalid("report", self.out)
        self.assertEqual(self.snapshot(), before)

    def test_non_directory_and_symlink_inputs_are_refused(self):
        source = self.root / "source"
        plan, evidence = experiment()
        self.write_trial(self.root, plan, evidence)
        self.write_trial(source, plan, dict(evidence, confirmation=[]))
        self.invalid("report", source / "plan.json")
        try:
            self.out.symlink_to(source, target_is_directory=True)
        except OSError as exc:
            if os.name == "nt" and exc.winerror == 1314:  # Missing symlink privilege.
                return
            raise
        self.invalid("verify", self.out)
        self.invalid("verify", ".", "--initial", self.out)
        self.out.unlink()
        self.out.mkdir()
        (self.out / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.out / "evidence.json").symlink_to(source / "evidence.json")
        self.invalid("report", self.out)
