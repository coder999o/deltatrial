"""Collect paired observations on a synthetic ledger using only local resources."""

from hashlib import sha256
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from uuid import uuid4

from . import ledger
from .decision import review
from .validation import Invalid, read_json


CANDIDATES = {"indexed": ledger.indexed, "wrong": ledger.wrong}


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    return sha256(data).hexdigest()


def output_digest(balances):
    return digest(sorted(balances.items()))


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
            "output_sha256": output_digest(ledger.reference(rows)),
        },
        "pairs": 4,
        "min_improvement_bps": 2000,
    }


def observe(runs, version, context, function, rows):
    # Leave an incomplete observation in the evidence if the call fails.
    run = {
        "id": uuid4().hex,
        "version": version,
        "context": context,
        "elapsed_ns": None,
        "records": None,
        "output_sha256": None,
    }
    runs.append(run)
    start = perf_counter_ns()
    count, balances = function(rows)
    run["elapsed_ns"] = perf_counter_ns() - start
    run["records"] = count
    run["output_sha256"] = output_digest(balances)


def collect_phase(runs, plan, rows, baseline, candidate):
    pair = ((plan["baseline"], baseline), (plan["candidate"], candidate))
    context = plan["context"]
    for _ in range(context["warmup"]):
        for _, function in pair:
            function(rows)
    for index in range(plan["pairs"]):
        for version, function in (pair if index % 2 == 0 else reversed(pair)):
            observe(runs, version, context, function, rows)


def write_json(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, indent=2)
        f.write("\n")


def collect(out, candidate, initial_only):
    rows = ledger.transactions()
    plan = make_plan(rows, candidate)
    out.mkdir(mode=0o700)
    write_json(out / "plan.json", plan)
    evidence = {
        "schema_version": 1,
        "plan_sha256": digest(plan),
        "initial": [],
        "confirmation": [],
    }
    try:
        for phase in ("initial", "confirmation"):
            collect_phase(evidence[phase], plan, rows, ledger.scan, CANDIDATES[candidate])
            if initial_only:
                break
    finally:
        write_json(out / "evidence.json", evidence)


def run_demo() -> str:
    """Run the same file-based comparison a reviewer would run."""
    results = {}
    with TemporaryDirectory(prefix="deltatrial-") as temp:
        for name in ("wrong", "indexed"):
            out = Path(temp) / name
            collect(out, name, initial_only=False)
            results[name] = review(read_json(out / "plan.json"), read_json(out / "evidence.json"))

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
