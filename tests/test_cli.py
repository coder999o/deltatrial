"""Exercise the public commands with independently constructed v1 evidence."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def plan_digest(plan):
    payload = json.dumps(plan, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def experiment():
    plan = {
        "schema_version": 1,
        "name": "ledger",
        "baseline": "A",
        "candidate": "B",
        "context": {
            "dataset": "demo",
            "environment": "local",
            "evaluator": "reference",
            "timing": "aggregate",
            "warmup": 0,
        },
        "expected": {"records": 50, "output_sha256": "a" * 64},
        "pairs": 2,
        "min_improvement_bps": 2000,
    }
    evidence = {"schema_version": 1, "plan_sha256": plan_digest(plan)}
    for phase in ("initial", "confirmation"):
        evidence[phase] = [
            {
                "id": f"{phase}-{index}",
                "version": version,
                "context": plan["context"].copy(),
                "elapsed_ns": 100 if version == "A" else 80,
                **plan["expected"],
            }
            for index, version in enumerate("ABBA")
        ]
    return plan, evidence


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def invoke(self, plan, evidence, command="verify", *options, encoding="utf-8"):
        paths = []
        for name, obj in (("plan", plan), ("evidence", evidence)):
            path = self.folder / f"{name}.json"
            path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
            paths.extend([f"--{name}", path])
        return subprocess.run(
            [sys.executable, "-m", "deltatrial", command, *paths, *options],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "PYTHONIOENCODING": encoding},
            capture_output=True, encoding=encoding, timeout=10,
        )

    def check_decision(self, plan, evidence, expected):
        result = self.invoke(plan, evidence)
        if expected == "INVALID":
            self.assertEqual(result.returncode, 2, result)
            self.assertEqual(result.stdout, "")
            self.assertIn("INVALID", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return
        self.assertEqual(result.returncode, 0 if expected == "VERIFIED" else 1, result)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertEqual(report["decision"], expected)
        self.assertIsInstance(report["reasons"], list)
        if expected != "VERIFIED":
            self.assertTrue(report["reasons"])

    def test_threshold_equality_and_replay_in_both_formats(self):
        plan, evidence = experiment()
        self.check_decision(plan, evidence, "VERIFIED")
        verified = self.invoke(plan, evidence)
        report = self.invoke(plan, evidence, "report", "--format", "json")
        self.assertEqual(report.returncode, 0)
        self.assertEqual(json.loads(report.stdout), json.loads(verified.stdout))
        self.assertEqual((self.folder / "plan.json").read_text(), json.dumps(plan))
        self.assertEqual((self.folder / "evidence.json").read_text(), json.dumps(evidence))
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"plan.json", "evidence.json"})
        markdown = self.invoke(plan, evidence, "report")
        self.assertIn("VERIFIED", markdown.stdout)
        self.assertEqual(markdown.returncode, 0)
        self.assertEqual(
            markdown.stdout, self.invoke(plan, evidence, "verify", "--format", "markdown").stdout
        )

    def test_elapsed_medians_expose_a_shift_hidden_by_equal_reductions(self):
        plan, evidence = experiment()
        for phase, scale in (("initial", 10_000), ("confirmation", 10_000_000)):
            for run in evidence[phase]:
                run["elapsed_ns"] *= scale

        result = self.invoke(plan, evidence, "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = result.stdout.split("### Initial")[0]
        self.assertIn("## VERIFIED", summary)
        self.assertIn("| Batch | Timed pairs | Baseline median (ns) | Candidate median (ns) |", summary)
        self.assertIn("| Initial | 2 | 1,000,000 | 800,000 |", summary)
        self.assertIn("| Confirmation | 2 | 1,000,000,000 | 800,000,000 |", summary)
        self.assertEqual(result.stdout.count("Median reduction 20.00%"), 2)
        self.assertEqual(result.stdout, self.invoke(plan, evidence, "verify", "--format", "markdown").stdout)

    def test_elapsed_medians_use_only_pairs_with_both_times_even_on_rejection(self):
        plan, evidence = experiment()
        evidence["initial"][1]["elapsed_ns"] = None
        evidence["initial"][2].update(records=49, elapsed_ns=37)
        evidence["initial"][3]["elapsed_ns"] = 90
        evidence["confirmation"][0]["elapsed_ns"] = None
        evidence["confirmation"][2]["elapsed_ns"] = 41
        result = self.invoke(plan, evidence, "report", encoding="ascii")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("## REJECTED", result.stdout)
        self.assertIn("| Initial | 1 | 90 | 37 |", result.stdout)
        self.assertIn("| Confirmation | 1 | 100 | 41 |", result.stdout)

    def test_no_batch_comparison_without_timed_pairs_in_both_phases(self):
        for phase in ("initial", "confirmation"):
            for remaining in (0, 1, 4):
                with self.subTest(phase=phase, remaining=remaining):
                    plan, evidence = experiment()
                    del evidence[phase][remaining:]
                    for run in evidence[phase]:
                        if run["version"] == "A":
                            run["elapsed_ns"] = None
                    result = self.invoke(plan, evidence, "report")
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertNotIn("Timed pairs", result.stdout)

    def test_elapsed_medians_keep_half_nanoseconds_above_float_precision(self):
        plan, evidence = experiment()
        for run, elapsed in zip(evidence["initial"], (2**63 - 1, 1, 2, 2**63 - 2), strict=True):
            run["elapsed_ns"] = elapsed
        result = self.invoke(plan, evidence, "report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| Initial | 2 | 9,223,372,036,854,775,806.5 | 1.5 |", result.stdout)

    def test_one_nanosecond_short_of_threshold_even_beyond_float_precision(self):
        plan, evidence = experiment()
        for run in evidence["initial"]:
            run["elapsed_ns"] = 5 * 10**18 if run["version"] == "A" else 4 * 10**18 + 1
        evidence["confirmation"] = []
        self.check_decision(plan, evidence, "BELOW_THRESHOLD")
        md = self.invoke(plan, evidence, "report")
        self.assertEqual(md.returncode, 1)
        self.assertEqual(md.stdout.count("| 20.00% | Pass | Missed by 1 ns |"), 2)

    def test_report_shows_whole_nanoseconds_over_the_limit_in_each_order(self):
        plan, evidence = experiment()
        # At 20%, 101 ns allows up to 80.8 ns. The last passing integer is 80.
        for run, elapsed in zip(evidence["confirmation"], (101, 80, 87, 101), strict=True):
            run["elapsed_ns"] = elapsed

        self.check_decision(plan, evidence, "INCONCLUSIVE")
        md = self.invoke(plan, evidence, "report")
        self.assertEqual(md.returncode, 1)
        self.assertIn("| 1 | AB | 101 | 80 | 20.79% | Pass | Met |", md.stdout)
        self.assertIn("| 2 | BA | 101 | 87 | 13.86% | Pass | Missed by 7 ns |", md.stdout)
        self.assertEqual(md.stdout, self.invoke(plan, evidence, "verify", "--format", "markdown").stdout)

    def test_report_distinguishes_impossible_target_from_missing_time(self):
        plan, evidence = experiment()
        evidence["initial"][0]["elapsed_ns"] = 1
        evidence["initial"][1]["elapsed_ns"] = 1
        evidence["initial"][2]["elapsed_ns"] = None
        md = self.invoke(plan, evidence, "report", encoding="ascii")
        self.assertEqual(md.returncode, 1)
        self.assertIn("| 0.00% | Pass | Missed (limit below 1 ns) |", md.stdout)
        self.assertIn("| 2 | BA | 100 | N/A | N/A | Pass | Unknown |", md.stdout)

    def test_pair_statistics_respect_order_and_do_not_pool_phases(self):
        plan, evidence = experiment()
        evidence["initial"][1]["elapsed_ns"] = 50
        evidence["initial"][3]["elapsed_ns"] = 200
        result = json.loads(self.invoke(plan, evidence).stdout)
        initial = result["initial"]
        self.assertEqual(initial["min_pct"], 50)
        self.assertEqual(initial["median_pct"], 55)
        self.assertEqual(initial["max_pct"], 60)
        self.assertEqual(result["confirmation"]["median_pct"], 20)

    def test_a_single_slow_pair_blocks_verification(self):
        for phase in ("initial", "confirmation"):
            with self.subTest(phase=phase):
                plan, evidence = experiment()
                evidence[phase][1]["elapsed_ns"] = 10
                evidence[phase][2]["elapsed_ns"] = 81
                self.check_decision(plan, evidence, "INCONCLUSIVE")

    def test_confirmation_required_and_must_repeat_the_improvement(self):
        plan, evidence = experiment()
        confirmation = evidence["confirmation"]
        evidence["confirmation"] = []
        self.check_decision(plan, evidence, "ELIGIBLE")
        evidence["confirmation"] = confirmation[:2]
        self.check_decision(plan, evidence, "INCONCLUSIVE")
        evidence["confirmation"] = confirmation
        for run in confirmation:
            run["elapsed_ns"] = 100
        self.check_decision(plan, evidence, "INCONCLUSIVE")

    def test_missing_measurement_or_check_in_either_version(self):
        for index in (0, 1):
            for field in ("elapsed_ns", "records", "output_sha256"):
                with self.subTest(index=index, field=field):
                    plan, evidence = experiment()
                    evidence["initial"][index][field] = None
                    self.check_decision(plan, evidence, "INCONCLUSIVE")

    def test_wrong_candidate_is_rejected_even_after_interruption(self):
        for field, value in (("records", 49), ("output_sha256", "b" * 64)):
            with self.subTest(field=field):
                plan, evidence = experiment()
                evidence["confirmation"] = evidence["confirmation"][:2]
                evidence["confirmation"][1][field] = value
                self.check_decision(plan, evidence, "REJECTED")

    def test_matching_wrong_outputs_do_not_validate_each_other(self):
        plan, evidence = experiment()
        for run in evidence["initial"] + evidence["confirmation"]:
            run["output_sha256"] = "b" * 64
        self.check_decision(plan, evidence, "INVALID")

    def test_rejects_drift_reused_ids_and_invalid_run_values(self):
        plan, _ = experiment()
        for field, value in (
            ("id", "initial-0"),
            ("version", "A"),
            ("elapsed_ns", 0),
            ("elapsed_ns", 2**63),
            ("elapsed_ns", True),
            ("output_sha256", "A" * 64),
            ("context", {**plan["context"], "dataset": "other"}),
            ("unrecognized", 1),
        ):
            with self.subTest(field=field, value=value):
                plan, evidence = experiment()
                evidence["confirmation"][2][field] = value
                self.check_decision(plan, evidence, "INVALID")

    def test_altered_plan_and_invalid_plans_with_matching_digest(self):
        plan, evidence = experiment()
        plan["min_improvement_bps"] = 100
        self.check_decision(plan, evidence, "INVALID")
        for field, value in (
            ("schema_version", True),
            ("pairs", 3),
            ("min_improvement_bps", 0),
            ("name", "invalid/name"),
        ):
            with self.subTest(field=field):
                plan, evidence = experiment()
                plan[field] = value
                evidence["plan_sha256"] = plan_digest(plan)
                self.check_decision(plan, evidence, "INVALID")

    def test_interrupted_diagnostic_cannot_pass_as_complete_evidence(self):
        plan, evidence = experiment()
        for value in (True, False, None, "private"):
            evidence["interrupted"] = value
            for action in ("verify", "report"):
                with self.subTest(marker=value, action=action):
                    result = self.invoke(plan, evidence, action)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("INVALID", result.stderr)
                    self.assertNotIn("private", result.stderr)
                    if value is True:
                        self.assertIn("interrupted", result.stderr)

    def test_ambiguous_malformed_or_oversized_json(self):
        plan, evidence = experiment()
        valid = json.dumps(evidence)
        for name, payload in (
            ("duplicate", '{"initial":[],' + valid[1:]),
            ("truncated", valid[:-1]),
            ("oversized", valid + " " * (2 * 1024**2)),
        ):
            with self.subTest(name=name):
                self.check_decision(plan, payload, "INVALID")

    def test_report_distinguishes_correctness_from_speed_per_pair(self):
        plan, evidence = experiment()
        for run in evidence["initial"] + evidence["confirmation"]:
            if run["version"] == "B":
                run["output_sha256"] = "c" * 64
        report = json.loads(self.invoke(plan, evidence).stdout)
        self.assertEqual(report["decision"], "REJECTED")
        for phase in ("initial", "confirmation"):
            for pair in report[phase]["pairs"]:
                self.assertIs(pair["threshold_met"], True)
                self.assertIs(pair["correct"], False)
        md = self.invoke(plan, evidence, "report").stdout
        self.assertEqual(md.count("| Fail | Met |"), 4)
        self.assertIn("initial-1", md)
        self.assertEqual(md.count("output_sha256"), 2)

    def test_missing_output_and_missing_elapsed_are_separate(self):
        plan, evidence = experiment()
        evidence["initial"][0]["output_sha256"] = None
        evidence["initial"][3]["elapsed_ns"] = None
        report = json.loads(self.invoke(plan, evidence).stdout)
        first, second = report["initial"]["pairs"]
        self.assertIsNone(first["correct"])
        self.assertIs(first["threshold_met"], True)
        self.assertIs(second["correct"], True)
        self.assertIsNone(second["threshold_met"])

    def test_ascii_report_preserves_decision_and_uses_readable_fallbacks(self):
        for decision, status in (("VERIFIED", 0), ("REJECTED", 1), ("INCONCLUSIVE", 1)):
            with self.subTest(decision=decision):
                plan, evidence = experiment()
                if decision == "REJECTED":
                    evidence["initial"][1]["records"] -= 1
                if decision == "INCONCLUSIVE":
                    evidence["initial"][1]["elapsed_ns"] = None
                regular = self.invoke(plan, evidence, "report")
                self.assertIn(f"## {decision} · ledger", regular.stdout)
                ascii_result = self.invoke(plan, evidence, "report", encoding="ascii")
                self.assertEqual(ascii_result.stderr, "")
                self.assertEqual(ascii_result.returncode, status)
                expected = regular.stdout.replace("·", "-").replace("—", "N/A")
                self.assertEqual(ascii_result.stdout, expected)
                if decision == "INCONCLUSIVE":
                    self.assertIn("N/A", ascii_result.stdout)
                self.assertEqual(self.invoke(plan, evidence, encoding="ascii").stdout,
                                 self.invoke(plan, evidence).stdout)
