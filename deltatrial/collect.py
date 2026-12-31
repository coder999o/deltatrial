"""Collect v1 evidence from two trusted synchronous Python functions."""

from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Iterator
from concurrent.futures import Future
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import platform
from time import perf_counter_ns
from typing import TypeVar
from uuid import uuid4

from .confirmation import read_eligible_initial
from .validation import MAX_INT, plan_fingerprint, validate_plan

Output = TypeVar("Output")


def build_plan(
    *,
    name: str,
    baseline: str,
    candidate: str,
    reference_bytes: bytes,
    records: int,
    evaluator: str,
    timing: str,
    min_improvement_bps: int,
    dataset_bytes: bytes | None = None,
    dataset_chunks: Iterable[bytes] | None = None,
    pairs: int = 4,
    warmup: int = 2,
    source_bytes: bytes | None = None,
    environment_bytes: bytes | None = None,
) -> dict:
    """Build a validated v1 plan without running a benchmark or writing files.

    Supply either dataset_bytes or a finite dataset_chunks iterable of bytes.
    Chunks are hashed in order with no separators and must contain data.
    Pass the independent expected output as reference_bytes.
    Use the same output encoder for collect(). Rebuild before confirmation
    to compare the current input, reference and runtime with the saved plan.
    To track one source snapshot, pass its nonempty bytes on both calls.
    Its digest is appended to the baseline, candidate and evaluator IDs.
    To include extra runtime settings, pass a nonempty environment_bytes
    snapshot each time. It supplements the built-in runtime fingerprint.
    """
    if (dataset_bytes is None) == (dataset_chunks is None):
        raise TypeError("supply exactly one of dataset_bytes or dataset_chunks")
    if dataset_bytes is not None and not isinstance(dataset_bytes, bytes):
        raise TypeError("dataset_bytes must be bytes")
    if isinstance(dataset_chunks, (str, bytes, bytearray, memoryview)):
        raise TypeError("dataset_chunks must be an iterable of byte chunks")
    if not isinstance(reference_bytes, bytes):
        raise TypeError("reference_bytes must be bytes")
    if source_bytes is not None:
        if not isinstance(source_bytes, bytes):
            raise TypeError("source_bytes must be bytes")
        if not source_bytes:
            raise ValueError("source_bytes cannot be empty")
        # Reserve 65 characters of each v1 ID for a hyphen and the full digest.
        for label in (baseline, candidate, evaluator):
            if not isinstance(label, str) or len(label) > 63:
                raise ValueError(
                    "source_bytes requires baseline, candidate and evaluator IDs of at most 63 characters"
                )
        suffix = "-" + sha256(source_bytes).hexdigest()
        baseline += suffix
        candidate += suffix
        evaluator += suffix

    runtime = [
        platform.system(), platform.release(), platform.machine(),
        platform.python_implementation(), platform.python_version(),
    ]
    if environment_bytes is not None:
        if not isinstance(environment_bytes, bytes):
            raise TypeError("environment_bytes must be bytes")
        if not environment_bytes:
            raise ValueError("environment_bytes cannot be empty")
        runtime.append(sha256(environment_bytes).hexdigest())
    runtime_bytes = json.dumps(runtime, separators=(",", ":")).encode("ascii")
    dataset = sha256(dataset_bytes if dataset_bytes is not None else b"")
    plan = {
        "schema_version": 1,
        "name": name,
        "baseline": baseline,
        "candidate": candidate,
        "context": {
            "dataset": dataset.hexdigest(),
            "environment": sha256(runtime_bytes).hexdigest(),
            "evaluator": evaluator,
            "timing": timing,
            "warmup": warmup,
        },
        "expected": {
            "records": records,
            "output_sha256": sha256(reference_bytes).hexdigest(),
        },
        "pairs": pairs,
        "min_improvement_bps": min_improvement_bps,
    }
    # Validate the plan settings before consuming a one-shot input.
    validate_plan(plan)
    if dataset_chunks is not None:
        has_data = False
        for chunk in dataset_chunks:
            if not isinstance(chunk, bytes):
                raise TypeError("each dataset chunk must be bytes")
            dataset.update(chunk)
            if chunk:
                has_data = True
        if not has_data:
            raise ValueError("dataset_chunks yielded no data")
        plan["context"]["dataset"] = dataset.hexdigest()
    return plan


def _pending_run(version, context):
    return {
        "id": uuid4().hex,
        "version": version,
        "context": context,
        "elapsed_ns": None,
        "records": None,
        "output_sha256": None,
    }


def _measure(run, function, encode):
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
    if isinstance(output, (Iterator, AsyncIterator, Awaitable, Future)):
        # Timing setup alone would count work deferred to the encoder as savings.
        run["elapsed_ns"] = None
        raise TypeError("materialize the iterator or resolve the async result inside the timed function")
    encoded = encode(output)
    if not isinstance(encoded, bytes):
        raise TypeError("encode must return bytes")
    run["output_sha256"] = sha256(encoded).hexdigest()


def _collect_phase(runs, plan, baseline, candidate, encode):
    pair = ((plan["baseline"], baseline), (plan["candidate"], candidate))
    context = plan["context"]
    for index in range(plan["pairs"]):
        for version, function in (pair if index % 2 == 0 else reversed(pair)):
            # Reserve the first slot before warmup. An empty confirmation
            # would make an interrupted phase look like an initial-only trial.
            run = _pending_run(version, context)
            runs.append(run)
            if len(runs) == 1:
                for _ in range(context["warmup"]):
                    baseline()
                    candidate()
            _measure(run, function, encode)


def collect(
    plan: dict,
    *,
    baseline: Callable[[], tuple[int, Output]],
    candidate: Callable[[], tuple[int, Output]],
    encode: Callable[[Output], bytes],
    out: str | Path,
    initial_only: bool = False,
    confirm_from: str | Path | None = None,
    max_calls: int | None = None,
) -> None:
    """Save a frozen plan and paired observations in a new directory.

    Each function returns (processed record count, materialized output).
    Only its call is timed. Encoding and hashing happen afterwards.
    Measured outputs that are iterators, async iterators, awaitables or
    futures raise TypeError. The caller remains responsible for cleanup.
    Callbacks run in this process with its privileges. Exceptions propagate
    after an attempt to save partial evidence. No failed calls are retried.

    Set initial_only for a first batch. To confirm an ELIGIBLE batch later,
    pass its directory as confirm_from with the same plan and a new out.
    Only the confirmation phase runs. The source files stay unchanged.

    max_calls caps the total baseline and candidate calls for this invocation,
    including warmups. If the whole schedule cannot fit, raise ValueError
    before creating output or invoking callbacks. None imposes no extra cap.
    """
    validate_plan(plan)
    plan = deepcopy(plan)
    if not all(callable(f) for f in (baseline, candidate, encode)):
        raise TypeError("baseline, candidate and encode must be callable")
    if type(initial_only) is not bool:
        raise TypeError("initial_only must be a boolean")

    directory = Path(out)
    if confirm_from is not None:
        if initial_only:
            raise ValueError("initial_only and confirm_from are mutually exclusive")
        # Path("") would silently select a trial in the working directory.
        if confirm_from == "":
            raise ValueError("confirmation source cannot be empty")
        source = Path(confirm_from)
        evidence = read_eligible_initial(plan, source)
        # Compare actual directories, including symlinks and case aliases.
        parent = directory.parent.resolve(strict=True)
        if any(source.samefile(path) for path in (parent, *parent.parents)):
            raise ValueError("confirmation output must be outside the initial directory")
        phases = ("confirmation",)
    else:
        evidence = {
            "schema_version": 1,
            "plan_sha256": plan_fingerprint(plan),
            "initial": [],
            "confirmation": [],
        }
        phases = ("initial",) if initial_only else ("initial", "confirmation")

    if max_calls is not None:
        if type(max_calls) is not int or max_calls < 0:
            raise ValueError("max_calls must be a nonnegative integer")
        required = 2 * len(phases) * (plan["context"]["warmup"] + plan["pairs"])
        if required > max_calls:
            raise ValueError(f"collection requires {required} calls including warmups, limit is {max_calls}")

    directory.mkdir(mode=0o700)
    with (directory / "plan.json").open("x", encoding="utf-8") as stream:
        json.dump(plan, stream, indent=2)
        stream.write("\n")

    with (directory / "evidence.json").open("x", encoding="utf-8") as stream:
        try:
            for phase in phases:
                _collect_phase(evidence[phase], plan, baseline, candidate, encode)
        finally:
            json.dump(evidence, stream, indent=2)
            stream.write("\n")
