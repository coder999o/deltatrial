# Collect your own Python benchmark

Suppose an event processor must preserve the first occurrence of every ID.
A list scan and a dictionary can both do the job. Before comparing them,
define the expected order independently. Here the first 200 events are
distinct and the remaining nine batches are exact repeats.

Use Python 3.11+ from the root of a trusted checkout, or an environment
with DeltaTrial installed. Save this example as `compare_events.py` in that
directory. Use a fresh output directory each time.

```python
from hashlib import sha256
import json

from deltatrial.collect import collect

expected = tuple(range(200))
events = expected * 10


def encode(ids):
    return json.dumps(ids, separators=(",", ":")).encode("ascii")


def scan():
    unique = []
    processed = 0
    for event in events:
        if event not in unique:
            unique.append(event)
        processed += 1
    return processed, unique


def indexed():
    unique = {}
    processed = 0
    for event in events:
        unique[event] = None
        processed += 1
    return processed, list(unique)


plan = {
    "schema_version": 1,
    "name": "event-order",
    "baseline": "list-v1",
    "candidate": "dict-v1",
    "context": {
        "dataset": sha256(encode(events)).hexdigest(),
        "environment": "local-1",
        "evaluator": "ordered-ids-v1",
        "timing": "deduplicate-and-materialize",
        "warmup": 2,
    },
    "expected": {
        "records": len(events),
        "output_sha256": sha256(encode(expected)).hexdigest(),
    },
    "pairs": 4,
    "min_improvement_bps": 2000,
}

collect(plan, baseline=scan, candidate=indexed, encode=encode, out="trial-1")
```

```sh
python3 compare_events.py &&
python3 -m deltatrial report --plan trial-1/plan.json --evidence trial-1/evidence.json
```

Inspect the correctness and speed columns separately. The input contains
2,000 events and the output contains 200 IDs. Returning the number of unique
IDs as the processed count would fail the reference check. To try another
failure, reverse the candidate's list and collect in a new directory. The
record count will still match, but the changed order will yield **REJECTED**.

## Confirm a saved first batch

If you want to review the first batch before spending time on confirmation,
replace the final `collect(...)` call in the example with the following call.

```python
collect(plan, baseline=scan, candidate=indexed, encode=encode,
        initial_only=True, out="first")
```

Run the script and inspect the result. An **ELIGIBLE** report exits with
code 1 because the change still needs fresh measurements.

```sh
python3 compare_events.py &&
python3 -m deltatrial report --plan first/plan.json --evidence first/evidence.json
```

Only for **ELIGIBLE**, replace the call with the one below. Use the same
trusted implementations and plan. Check the runtime, input, reference and
timing conditions again before collecting.

```python
collect(plan, baseline=scan, candidate=indexed, encode=encode,
        confirm_from="first", out="combined")
```

```sh
python3 compare_events.py &&
python3 -m deltatrial report --plan combined/plan.json --evidence combined/evidence.json
```

The collector checks the saved plan against the supplied plan and recomputes
the initial decision before creating the output directory or invoking any
callbacks. It copies the original observations into the new evidence and
runs only the confirmation warmups and pairs. Review the combined files.
Choose a new output directory outside the source tree. The original files
remain unchanged. A plan mismatch, an incomplete first
batch or any existing confirmation observations block collection. You
cannot combine `initial_only=True` and `confirm_from`.

The check compares declared IDs and evidence. It cannot detect a changed
function behind the same ID or another confirmation stored elsewhere.
Retain all attempts. Never repeat confirmation until a favorable result
appears. If conditions change, start a new comparison.

## Adapt the measurement

- **Freeze the task.** Use the [v1 plan](experiment-format.md), including
  accurate version and environment IDs. Replace the example's 20% target
  with a threshold meaningful for your workload. The collector validates
  and copies the plan, then writes it before calling either implementation.
- **Time the same work.** Each synchronous, zero-argument function returns
  a tuple of the actual processed count and fully computed result. Finish
  lazy work inside the timed call. Use immutable inputs or reset state fairly.
  Use a batch large enough to measure on your system. A zero clock delta
  stops collection with a ValueError. The collector never rounds it up.
- **Define equality.** Supply a deterministic encoder returning bytes. Encode
  the independent answer and both outputs the same way. Keep all fields and
  ordering that matter. Encoding and hashing happen after timing. Only the
  count and digest enter the observation alongside its timing and metadata.
- **Budget calls.** Each implementation runs `warmup + pairs` times per
  phase. Warmups are untimed. The default runs two phases in one process.
  Pass `initial_only=True` for one phase. This can yield ELIGIBLE but cannot
  yield VERIFIED. Use `confirm_from` for a later confirmation phase.
- **Handle failure.** Use a new directory under a trusted existing parent.
  A collision fails before executing the workload. Callback errors abort
  collection and propagate without retry. The collector attempts to save
  partial evidence including an incomplete timed run. Warmups have no timed
  entry. Discard any acceptance claim from an interrupted collection. A hard
  process stop or storage failure can leave missing or unreadable files.

Use only trusted local callbacks. They run with your process permissions,
without a sandbox, timeout or rollback. Collection returns `None` and does
not decide whether to adopt a change. Review the saved files with
[`verify` or `report`](decision-rules.md#verify-and-report).
