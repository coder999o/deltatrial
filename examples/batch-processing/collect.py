"""Collect paired observations on a synthetic ledger using only local resources."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import perf_counter_ns
from uuid import uuid4

import ledger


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


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--candidate", required=True, choices=CANDIDATES)
    parser.add_argument("--out", type=Path, required=True, help="New directory in an existing parent")
    parser.add_argument("--initial-only", action="store_true", help="Omit the confirmation phase")
    args = parser.parse_args()
    try:
        collect(args.out, args.candidate, args.initial_only)
    except FileExistsError:
        parser.error("output exists, choose a new directory")
    except OSError as exc:
        sys.exit(f"Collection failed ({exc.strerror}). Check the output parent and permissions.")
    print(f"Collected plan.json and evidence.json in {args.out}")


if __name__ == "__main__":
    main()
