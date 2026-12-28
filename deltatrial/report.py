"""Render the same decision used by the JSON interface."""


def _pct(value):
    return "—" if value is None else f"{value:.2f}%"


def markdown(result: dict) -> str:
    lines = [
        f"## {result['decision']} · {result['name']}", "",
        f"Compare `{result['candidate']}` against `{result['baseline']}`. "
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
            "| Pair | Order | Baseline (ns) | Candidate (ns) | Reduction | Threshold |",
            "| ---: | :---: | ---: | ---: | ---: | :--- |",
        ])
        for pair in data["pairs"]:
            status = {True: "Met", False: "Missed", None: "Unknown"}[pair["threshold_met"]]
            lines.append(
                f"| {pair['pair']} | {pair['order']} | {pair['baseline_ns'] or '—'} "
                f"| {pair['candidate_ns'] or '—'} | {_pct(pair['reduction_pct'])} | {status} |"
            )
    lines.extend(["", f"Plan SHA-256: `{result['plan_sha256']}`", "",
                  "Only the supplied evidence was checked. Percentages are rounded for display."])
    return "\n".join(lines)
