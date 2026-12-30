"""Render the same decision used by the JSON interface."""

from .decision import candidate_limit_ns


def _pct(value):
    return "—" if value is None else f"{value:.2f}%"


def _speed_target(pair, min_improvement_bps):
    if pair["threshold_met"] is None:
        return "Unknown"
    if pair["threshold_met"]:
        return "Met"
    limit = candidate_limit_ns(pair["baseline_ns"], min_improvement_bps)
    if limit == 0:
        return "Missed (limit below 1 ns)"
    return f"Missed by {pair['candidate_ns'] - limit} ns"


def markdown(result: dict) -> str:
    lines = [
        f"## {result['decision']} · {result['name']}", "",
        f"Required time reduction per pair: {_pct(result['min_improvement_bps'] / 100)}.",
        "",
        *(f"- {reason}" for reason in result["reasons"]),
    ]
    for phase in ("initial", "confirmation"):
        data = result[phase]
        lines.extend(["", f"### {phase.capitalize()}", ""])
        if not data["pairs"]:
            lines.append("No complete pairs recorded.")
            continue
        lines.extend([
            f"Median reduction {_pct(data['median_pct'])} "
            f"(range {_pct(data['min_pct'])} to {_pct(data['max_pct'])}).", "",
            "| Pair | Order | Baseline (ns) | Candidate (ns) | Reduction | Correct | Speed target |",
            "| ---: | :---: | ---: | ---: | ---: | :--- | :--- |",
        ])
        for pair in data["pairs"]:
            correctness = {True: "Pass", False: "Fail", None: "Unknown"}[pair["correct"]]
            status = _speed_target(pair, result["min_improvement_bps"])
            lines.append(
                f"| {pair['pair']} | {pair['order']} | {pair['baseline_ns'] or '—'} "
                f"| {pair['candidate_ns'] or '—'} | {_pct(pair['reduction_pct'])} | {correctness} | {status} |"
            )
    lines.extend(["", f"Baseline (A): `{result['baseline']}`",
                  "", f"Candidate (B): `{result['candidate']}`",
                  "", f"Plan SHA-256: `{result['plan_sha256']}`", "",
                  "Only the supplied evidence was checked. Percentages are rounded for display."])
    return "\n".join(lines)
