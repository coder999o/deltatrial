"""Apply the strict paired policy using exact integer comparisons."""

from statistics import median

from .validation import Invalid, validate_evidence, validate_plan


def _check_outputs(plan, phase, runs, failures, missing):
    by_issue = {}
    correct = [True] * plan["pairs"]
    for i, run in enumerate(runs):
        for key in ("elapsed_ns", "records", "output_sha256"):
            if run[key] is None:
                if key != "elapsed_ns" and correct[i // 2] is True:
                    correct[i // 2] = None
                issue = f"missing {key}"
                failed = False
            elif key in plan["expected"] and run[key] != plan["expected"][key]:
                issue = f"{key} differs from reference"
                if run["version"] == plan["baseline"]:
                    raise Invalid(f"baseline {phase} {run['id']}: {issue}")
                correct[i // 2] = False
                failed = True
            else:
                continue
            by_issue.setdefault((failed, issue), []).append(run["id"])
    for (failed, issue), ids in by_issue.items():
        target = failures if failed else missing
        target.append(f"{phase}: {issue} ({len(ids)} affected, first run {ids[0]})")
    return correct


def candidate_limit_ns(baseline_ns: int, min_improvement_bps: int) -> int:
    """Largest whole number of nanoseconds that meets the requested reduction."""
    return baseline_ns * (10000 - min_improvement_bps) // 10000


def _summarize(plan, runs, correct):
    pairs = []
    reductions = []
    for i in range(0, len(runs) - 1, 2):
        a, b = runs[i:i + 2]
        if a["version"] != plan["baseline"]:
            a, b = b, a
        base, candidate = a["elapsed_ns"], b["elapsed_ns"]
        met = reduction = None
        if base is not None and candidate is not None:
            met = candidate <= candidate_limit_ns(base, plan["min_improvement_bps"])
            reduction = (base - candidate) * 100 / base
            reductions.append(reduction)
        pairs.append({
            "pair": i // 2 + 1, "order": "AB" if i % 4 == 0 else "BA",
            "baseline_id": a["id"], "candidate_id": b["id"],
            "baseline_ns": base, "candidate_ns": candidate,
            "correct": correct[i // 2], "reduction_pct": reduction, "threshold_met": met,
        })
    return {
        "pairs": pairs,
        "median_pct": median(reductions) if reductions else None,
        "min_pct": min(reductions, default=None),
        "max_pct": max(reductions, default=None),
    }


def review(plan: dict, evidence: dict) -> dict:
    validate_plan(plan)
    validate_evidence(plan, evidence)
    missing, failures = [], []
    phases = {}
    for phase in ("initial", "confirmation"):
        runs = evidence[phase]
        if len(runs) != plan["pairs"] * 2 and (runs or phase == "initial"):
            missing.append(f"{phase}: {len(runs)} of {plan['pairs'] * 2} runs recorded")
        correct = _check_outputs(plan, phase, runs, failures, missing)
        phases[phase] = _summarize(plan, runs, correct)

    decision, reasons = _decide(phases, failures, missing)
    return {
        "schema_version": 1, "name": plan["name"],
        "plan_sha256": evidence["plan_sha256"],
        "baseline": plan["baseline"], "candidate": plan["candidate"],
        "min_improvement_bps": plan["min_improvement_bps"],
        "decision": decision, "reasons": reasons, **phases,
    }


def _decide(phases, failures, missing):
    if failures:
        return "REJECTED", failures + missing
    if missing:
        return "INCONCLUSIVE", missing
    for phase, summary in phases.items():
        pairs = summary["pairs"]
        if not pairs:
            return "ELIGIBLE", ["Initial checks passed. Collect a fresh confirmation batch."]
        misses = [str(p["pair"]) for p in pairs if not p["threshold_met"]]
        if misses:
            reasons = [f"{phase}: below threshold in pairs {', '.join(misses)}"]
            if phase == "initial" and len(misses) == len(pairs):
                return "BELOW_THRESHOLD", reasons
            return "INCONCLUSIVE", reasons
    return "VERIFIED", ["Both batches match the reference and every pair meets the threshold."]
