"""Exercise the bundled demo and its isolation from file-based review."""

from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from deltatrial import cli, demo


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "deltatrial", *args],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "TMPDIR": str(self.temp), "PYTHONIOENCODING": "ascii"},
            capture_output=True, encoding="ascii", timeout=30,
        )

    def test_demo_compares_both_candidates_and_cleans_up(self):
        result = self.invoke("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertRegex(result.stdout, r"(?m)^wrong\s+[-.\d]+%\s+[-.\d]+%\s+REJECTED$")
        self.assertRegex(
            result.stdout,
            r"(?m)^indexed\s+[-.\d]+%\s+[-.\d]+%\s+(VERIFIED|BELOW_THRESHOLD|INCONCLUSIVE)$",
        )
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_failure_removes_interrupted_trial_without_printing_a_verdict(self):
        def interrupted(out, *args, **kwargs):
            self.assertEqual(out.parent.parent, self.temp)
            out.mkdir()
            (out / "plan.json").write_text("{}")
            raise OSError("private filesystem details")

        stdout, stderr = io.StringIO(), io.StringIO()
        with (patch.object(tempfile, "tempdir", str(self.temp)),
              patch.object(sys, "argv", ["deltatrial", "demo"]),
              patch.object(demo, "collect", side_effect=interrupted),
              redirect_stdout(stdout), redirect_stderr(stderr)):
            self.assertEqual(cli.main(), 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("Demo failed", stderr.getvalue())
        self.assertNotIn("private filesystem details", stderr.getvalue())
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_demo_and_review_arguments_do_not_mix(self):
        for args in (("demo", "--format", "json"), ("demo", "--plan", "p"),
                     ("--evidence", "e", "demo"), ("verify",), ("report", "--plan", "p")):
            with self.subTest(args=args):
                result = self.invoke(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("error:", result.stderr)
