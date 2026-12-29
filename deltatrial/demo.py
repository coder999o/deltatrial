"""Collect paired observations on a synthetic ledger using only local resources."""

from hashlib import sha256
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

from . import ledger
from .collect import collect as collect_pairs
from .decision import review
from .validation import Invalid, read_json


CANDIDATES = {"indexed": ledger.indexed, "wrong": ledger.wrong}


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    return sha256(data).hexdigest()


def encode_balances(balances):
    return json.dumps(sorted(balances.items()), separators=(",", ":")).encode("ascii")


def make_plan(rows, candidate):
    revision = sha256(Path(ledger.__file__).read_bytes()).hexdigest()
    environment = digest([
        platform.system(), platform.release(), platform.machine(),
        platform.python_implementation(), platform.python_version(),
    ])
    return {
        "schema_version": 1,
        "name": "balances",
        "baseline": f"scan-{revision}",
        "candidate": f"{candidate}-{revision}",
        "context": {
            "dataset": digest(rows),
            "environment": environment,
            "evaluator": f"reference-{revision}",
            "timing": "aggregation-only",
            "warmup": 2,
        },
        "expected": {
            "records": len(rows),
            "output_sha256": sha256(encode_balances(ledger.reference(rows))).hexdigest(),
        },
        "pairs": 4,
        "min_improvement_bps": 2000,
    }


def collect(out, candidate, initial_only, *, confirm_from=None):
    rows = ledger.transactions()
    function = CANDIDATES[candidate]
    collect_pairs(
        make_plan(rows, candidate),
        baseline=lambda: ledger.scan(rows),
        candidate=lambda: function(rows),
        encode=encode_balances,
        out=out,
        initial_only=initial_only,
        confirm_from=confirm_from,
    )


def run_demo(out: Path | None = None) -> str:
    """Use temporary files by default, or preserve both trials under a new directory."""
    if out is None:
        with TemporaryDirectory(prefix="deltatrial-") as temp:
            return _compare(Path(temp))
    out.mkdir(mode=0o700)
    return _compare(out)


def _compare(directory: Path) -> str:
    results = {}
    for name in ("wrong", "indexed"):
        trial = directory / name
        collect(trial, name, initial_only=False)
        results[name] = review(read_json(trial / "plan.json"), read_json(trial / "evidence.json"))

    if results["wrong"]["decision"] != "REJECTED":
        raise Invalid("demo failed to detect the incorrect account mapping")
    if results["indexed"]["decision"] not in {"VERIFIED", "BELOW_THRESHOLD", "INCONCLUSIVE"}:
        raise Invalid("unexpected result for the indexed implementation")

    lines = [
        "DeltaTrial | 10,000 transactions, 100 accounts",
        "Target: at least 20% less time in every pair, with identical balances.",
        "",
        "Candidate   Initial   Confirmation   Decision",
    ]
    for name, result in results.items():
        initial = result["initial"]["median_pct"]
        confirmation = result["confirmation"]["median_pct"]
        if initial is None or confirmation is None:
            raise Invalid("incomplete demo measurements")
        lines.append(f"{name:<11} {initial:6.2f}%   {confirmation:11.2f}%   {result['decision']}")
    lines.extend([
        "",
        "Percentages show median time saved against the baseline scan.",
        "wrong: The grand total matches, but balances went to the wrong accounts.",
        "indexed: " + " ".join(results["indexed"]["reasons"]),
    ])
    return "\n".join(lines)
