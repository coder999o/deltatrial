"""Apply the strict paired policy using exact integer comparisons."""

from statistics import median

from .validation import Invalid, validate_evidence, validate_plan


def _summarize(plan, runs):
    pairs = []
    reductions = []
    for i in range(0, len(runs) - 1, 2):
        a, b = runs[i:i + 2]
        if a["version"] != plan["baseline"]:
            a, b = b, a
        base, candidate = a["elapsed_ns"], b["elapsed_ns"]
        met = reduction = None
        if base is not None and candidate is not None:
            delta = base - candidate
            met = delta * 10000 >= base * plan["min_improvement_bps"]
            reduction = delta * 100 / base
            reductions.append(reduction)
        pairs.append({
            "pair": i // 2 + 1, "order": "AB" if i % 4 == 0 else "BA",
            "baseline_id": a["id"], "candidate_id": b["id"],
            "baseline_ns": base, "candidate_ns": candidate,
            "reduction_pct": reduction, "threshold_met": met,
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
        for run in runs:
            for key in ("elapsed_ns", "records", "output_sha256"):
                if run[key] is None:
                    missing.append(f"{phase} {run['id']}: missing {key}")
                elif key in plan["expected"] and run[key] != plan["expected"][key]:
                    mismatch = f"{phase} {run['id']}: {key} differs from reference"
                    if run["version"] == plan["baseline"]:
                        raise Invalid(f"baseline {mismatch}")
                    failures.append(mismatch)
        phases[phase] = _summarize(plan, runs)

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
