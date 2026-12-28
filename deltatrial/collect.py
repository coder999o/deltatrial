"""Collect v1 evidence from two trusted synchronous Python functions."""

from collections.abc import Callable
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns
from typing import TypeVar
from uuid import uuid4

from .validation import MAX_INT, plan_fingerprint, validate_plan

Output = TypeVar("Output")


def _measure(runs, version, context, function, encode):
    # Record the attempt first. If the callback raises, the run stays incomplete.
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
    result = function()
    elapsed = perf_counter_ns() - start
    if not 0 < elapsed <= MAX_INT:
        raise ValueError("elapsed time out of range; time a larger batch")
    run["elapsed_ns"] = elapsed

    if not isinstance(result, tuple) or len(result) != 2:
        raise TypeError("each function must return (records, output)")
    count, output = result
    if type(count) is not int or not 0 <= count <= MAX_INT:
        raise ValueError("records must be a nonnegative signed 64-bit integer")
    run["records"] = count
    encoded = encode(output)
    if not isinstance(encoded, bytes):
        raise TypeError("encode must return bytes")
    run["output_sha256"] = sha256(encoded).hexdigest()


def collect(
    plan: dict,
    *,
    baseline: Callable[[], tuple[int, Output]],
    candidate: Callable[[], tuple[int, Output]],
    encode: Callable[[Output], bytes],
    out: str | Path,
    initial_only: bool = False,
) -> None:
    """Save a frozen plan and paired observations in a new directory.

    Each function returns (processed record count, materialized output).
    Only its call is timed. Encoding and hashing happen afterwards.
    Callbacks run in this process with its privileges. Exceptions propagate
    after an attempt to save partial evidence. No failed calls are retried.
    """
    validate_plan(plan)
    plan = deepcopy(plan)
    if not all(callable(f) for f in (baseline, candidate, encode)):
        raise TypeError("baseline, candidate and encode must be callable")
    if type(initial_only) is not bool:
        raise TypeError("initial_only must be a boolean")

    evidence = {
        "schema_version": 1,
        "plan_sha256": plan_fingerprint(plan),
        "initial": [],
        "confirmation": [],
    }
    directory = Path(out)
    directory.mkdir(mode=0o700)
    with (directory / "plan.json").open("x", encoding="utf-8") as stream:
        json.dump(plan, stream, indent=2)
        stream.write("\n")

    pair = ((plan["baseline"], baseline), (plan["candidate"], candidate))
    context = plan["context"]
    phases = ("initial",) if initial_only else ("initial", "confirmation")
    with (directory / "evidence.json").open("x", encoding="utf-8") as stream:
        try:
            for phase in phases:
                for _ in range(context["warmup"]):
                    baseline()
                    candidate()
                for index in range(plan["pairs"]):
                    for version, function in (pair if index % 2 == 0 else reversed(pair)):
                        _measure(evidence[phase], version, context, function, encode)
        finally:
            json.dump(evidence, stream, indent=2)
            stream.write("\n")
