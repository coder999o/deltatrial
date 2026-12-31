"""Exercise confirmation from a saved first batch without rerunning it."""

from contextlib import chdir
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deltatrial.collect import collect
from deltatrial.decision import review
from tests.test_cli import experiment, plan_digest


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source, self.out = root / "initial", root / "confirmed"
        self.source.mkdir()
        self.plan, self.evidence = experiment()
        self.plan["context"]["warmup"] = 1
        self.plan["expected"]["output_sha256"] = sha256(b"answer").hexdigest()
        self.evidence["plan_sha256"] = plan_digest(self.plan)
        for phase in ("initial", "confirmation"):
            for run in self.evidence[phase]:
                run["context"] = self.plan["context"].copy()
                run.update(self.plan["expected"])
        self.previous = self.evidence["confirmation"]
        self.evidence["confirmation"] = []
        self.save(self.plan, self.evidence)

    def save(self, plan, evidence):
        for name, obj in (("plan", plan), ("evidence", evidence)):
            (self.source / f"{name}.json").write_text(json.dumps(obj), encoding="utf-8")

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.source.iterdir()}

    def confirm(self, baseline, candidate, **kwargs):
        before = self.snapshot()
        try:
            collect(self.plan, baseline=baseline, candidate=candidate, encode=str.encode,
                    confirm_from=self.source, out=self.out, **kwargs)
        finally:
            self.assertEqual(self.snapshot(), before)

    def test_insufficient_max_calls_preserves_source_and_skips_confirmation(self):
        with self.assertRaisesRegex(ValueError, "requires 6 calls.*limit is 5"):
            self.confirm(self.fail, self.fail, max_calls=5)
        self.assertFalse(self.out.exists())

    def test_only_confirmation_is_measured_after_fresh_warmups(self):
        calls = []
        now = 0

        def run(version):
            nonlocal now
            calls.append(version)
            now += 100 if version == "A" else 80
            return 50, "answer"

        with patch("deltatrial.collect.perf_counter_ns", side_effect=lambda: now):
            self.confirm(lambda: run("A"), lambda: run("B"), max_calls=6)
        self.assertEqual("".join(calls), "ABABBA")
        self.assertEqual(json.loads((self.out / "plan.json").read_bytes()), self.plan)
        saved = json.loads((self.out / "evidence.json").read_bytes())
        self.assertEqual(saved["initial"], self.evidence["initial"])
        self.assertEqual([r["version"] for r in saved["confirmation"]], list("ABBA"))
        self.assertEqual(len({r["id"] for r in saved["initial"] + saved["confirmation"]}), 8)
        self.assertEqual(review(self.plan, saved)["decision"], "VERIFIED")

    def test_only_an_eligible_batch_can_be_confirmed(self):
        for label, updated in (
            ("wrong count", {"records": 49}),
            ("missing time", {"elapsed_ns": None}),
            ("mixed gains", {"elapsed_ns": 81}),
            ("duplicate id", {"id": "initial-0"}),
        ):
            with self.subTest(label=label):
                saved = deepcopy(self.evidence)
                saved["initial"][1].update(updated)
                self.save(self.plan, saved)
                with self.assertRaises(ValueError):
                    self.confirm(self.fail, self.fail)
                self.assertFalse(self.out.exists())
        slow = deepcopy(self.evidence)
        for run in slow["initial"]:
            run["elapsed_ns"] = 100
        self.save(self.plan, slow)
        with self.assertRaises(ValueError):
            self.confirm(self.fail, self.fail)
        self.assertFalse(self.out.exists())

        for size in (1, 4):
            with self.subTest(prior_confirmation_runs=size):
                self.save(self.plan, {**self.evidence, "confirmation": self.previous[:size]})
                with self.assertRaises(ValueError):
                    self.confirm(self.fail, self.fail)
                self.assertFalse(self.out.exists())

    def test_source_and_caller_plans_must_match_before_collection(self):
        # True compares equal to 1 in Python but is invalid as a warmup count.
        malformed = deepcopy(self.plan)
        malformed["context"]["warmup"] = True
        self.save(malformed, self.evidence)
        with self.assertRaises(ValueError):
            self.confirm(self.fail, self.fail)
        self.assertFalse(self.out.exists())

        changed = {**self.plan, "min_improvement_bps": 1000}
        for fingerprint in (plan_digest(changed), plan_digest(self.plan)):
            with self.subTest(fingerprint=fingerprint):
                self.save(changed, {**self.evidence, "plan_sha256": fingerprint})
                with self.assertRaises(ValueError):
                    self.confirm(self.fail, self.fail)
                self.assertFalse(self.out.exists())

    def test_plan_mismatch_names_changed_fields_without_exposing_values(self):
        plan = deepcopy(self.plan)
        plan["candidate"] = "private-build"
        plan["expected"]["output_sha256"] = "f" * 64
        plan["context"].update(environment="private-host", dataset="private-input")
        before = self.snapshot()
        with self.assertRaises(ValueError) as caught:
            collect(plan, baseline=self.fail, candidate=self.fail, encode=self.fail,
                    confirm_from=self.source, out=self.out)
        message = str(caught.exception)
        self.assertIn("candidate, context.dataset, context.environment, expected.output_sha256", message)
        for value in ("private-build", "private-host", "private-input", "f" * 64,
                      self.plan["expected"]["output_sha256"], "context.timing"):
            self.assertNotIn(value, message)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.snapshot(), before)

    def test_empty_source_does_not_confirm_the_current_directory(self):
        before = self.snapshot()
        with chdir(self.source), self.assertRaisesRegex(ValueError, "confirmation source cannot be empty"):
            collect(self.plan, baseline=self.fail, candidate=self.fail, encode=self.fail,
                    confirm_from="", out=self.out)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.snapshot(), before)

    def test_conflicting_mode_and_existing_output_prevent_callbacks(self):
        with self.assertRaises(ValueError):
            self.confirm(self.fail, self.fail, initial_only=True)
        self.assertFalse(self.out.exists())
        self.out.mkdir()
        previous = self.out / "evidence.json"
        previous.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.confirm(self.fail, self.fail)
        self.assertEqual(previous.read_bytes(), b"keep")
        self.assertFalse((self.out / "plan.json").exists())

    def test_failure_before_first_confirmation_id_cannot_create_an_eligible_copy(self):
        with patch("deltatrial.collect.uuid4", side_effect=OSError("private error")):
            with self.assertRaisesRegex(OSError, "private error"):
                self.confirm(self.fail, self.fail)
        raw = (self.out / "evidence.json").read_bytes()
        self.assertNotIn(b"private error", raw)
        saved = json.loads(raw)
        self.assertEqual(saved["initial"], self.evidence["initial"])
        self.assertEqual(saved["confirmation"], [])
        with self.assertRaisesRegex(ValueError, "interrupted"):
            review(self.plan, saved)
        retry = self.out.with_name("retry")
        with self.assertRaisesRegex(ValueError, "interrupted"):
            collect(self.plan, baseline=self.fail, candidate=self.fail, encode=self.fail,
                    out=retry, confirm_from=self.out)
        self.assertFalse(retry.exists())

    def test_interrupt_after_last_observation_preserves_runs_without_a_verdict(self):
        def interrupted(runs, *_):
            runs.extend(self.previous)
            raise KeyboardInterrupt

        # Simulate an interrupt at the phase boundary after all four runs were recorded.
        with patch("deltatrial.collect._collect_phase", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.confirm(self.fail, self.fail)
        saved = json.loads((self.out / "evidence.json").read_bytes())
        self.assertEqual(saved["initial"], self.evidence["initial"])
        self.assertEqual(saved["confirmation"], self.previous)
        with self.assertRaisesRegex(ValueError, "interrupted"):
            review(self.plan, saved)

    def test_failed_confirmation_warmup_cannot_be_reused_as_a_first_batch(self):
        calls = []

        def baseline():
            calls.append("A")
            return 50, "answer"

        def candidate():
            calls.append("B")
            raise RuntimeError("private warmup error")

        with patch("deltatrial.collect.perf_counter_ns", side_effect=self.fail):
            with self.assertRaisesRegex(RuntimeError, "private warmup error"):
                self.confirm(baseline, candidate)
        self.assertEqual(calls, ["A", "B"])
        raw = (self.out / "evidence.json").read_bytes()
        self.assertNotIn(b"private warmup error", raw)
        saved = json.loads(raw)
        self.assertEqual(saved["initial"], self.evidence["initial"])
        result = review(self.plan, saved)
        self.assertEqual(result["decision"], "INCONCLUSIVE")
        self.assertEqual(result["confirmation"]["pairs"], [])
        self.assertIsNone(result["confirmation"]["median_pct"])
        pending, = saved["confirmation"]
        self.assertEqual(pending["version"], self.plan["baseline"])
        for field in ("elapsed_ns", "records", "output_sha256"):
            self.assertIsNone(pending[field])

        retry = self.out.with_name("retry")
        with self.assertRaisesRegex(ValueError, "INCONCLUSIVE"):
            collect(self.plan, baseline=self.fail, candidate=self.fail, encode=self.fail,
                    confirm_from=self.out, out=retry)
        self.assertFalse(retry.exists())
        self.assertEqual((self.out / "evidence.json").read_bytes(), raw)

    def test_failure_after_warmup_preserves_first_batch_and_failed_attempt(self):
        calls = 0

        def run():
            nonlocal calls
            calls += 1
            if calls == 4:
                raise RuntimeError("stopped")
            return 50, "answer"

        with patch("deltatrial.collect.perf_counter_ns", side_effect=[0, 100, 200]):
            with self.assertRaisesRegex(RuntimeError, "stopped"):
                self.confirm(run, run)
        self.assertEqual(calls, 4)
        saved = json.loads((self.out / "evidence.json").read_bytes())
        self.assertEqual(saved["initial"], self.evidence["initial"])
        self.assertEqual(len(saved["confirmation"]), 2)
        self.assertIsNone(saved["confirmation"][1]["elapsed_ns"])
        self.assertEqual(review(self.plan, saved)["decision"], "INCONCLUSIVE")

    def test_cannot_write_inside_initial_directory(self):
        nested = self.source / "nested"
        nested.mkdir()
        targets = [self.source, nested]
        alias = self.source.parent / "alias"
        try:
            alias.symlink_to(nested, target_is_directory=True)
        except OSError:
            # Windows may require elevated privileges to create symlinks.
            pass
        else:
            targets.append(alias)
        for target in targets:
            with self.subTest(target=target):
                self.out = target / "combined"
                with self.assertRaisesRegex(ValueError, "outside"):
                    collect(self.plan, baseline=self.fail, candidate=self.fail,
                            encode=str.encode, confirm_from=self.source, out=self.out)
                self.assertFalse(self.out.exists())
                self.assertEqual(list(nested.iterdir()), [])
