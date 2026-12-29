"""Exercise saved demo runs and directory reviews through the public CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tests.test_cli import experiment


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

    def test_review_matches_explicit_files_and_leaves_inputs_untouched(self):
        plan, evidence = experiment()
        for name, data in (("plan", plan), ("evidence", evidence)):
            (self.root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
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
        source.mkdir()
        plan, evidence = experiment()
        (source / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (source / "evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
        self.invalid("report", source / "plan.json")
        try:
            self.out.symlink_to(source, target_is_directory=True)
        except OSError as exc:
            if os.name == "nt" and exc.winerror == 1314:  # Missing symlink privilege.
                return
            raise
        self.invalid("verify", self.out)
        self.out.unlink()
        self.out.mkdir()
        (self.out / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.out / "evidence.json").symlink_to(source / "evidence.json")
        self.invalid("report", self.out)
