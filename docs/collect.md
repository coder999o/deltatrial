# Collect your own Python benchmark

Suppose an event processor must preserve the first occurrence of every ID.
A list scan and a dictionary can both do the job. Before comparing them,
define the expected order independently. Here the first 200 events are
distinct and the remaining nine batches are exact repeats.

Use Python 3.11+ from the root of a trusted checkout, or an environment
with DeltaTrial installed. Save this example as `compare_events.py` in that
directory. Use a fresh output directory each time.

```python
import json

from deltatrial.collect import build_plan, collect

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


plan = build_plan(
    name="event-order", baseline="list-v1", candidate="dict-v1",
    dataset_bytes=encode(events), reference_bytes=encode(expected),
    records=len(events), evaluator="ordered-ids-v1",
    timing="deduplicate-and-materialize", min_improvement_bps=2000,
)

collect(plan, baseline=scan, candidate=indexed, encode=encode, out="trial-1")
```

```sh
python3 compare_events.py &&
python3 -m deltatrial report trial-1
```

Inspect the correctness and speed columns separately. The input contains
2,000 events and the output contains 200 IDs. Returning the number of unique
IDs as the processed count would fail the reference check. To try another
failure, reverse the candidate's list and collect in a new directory. The
record count will still match, but the changed order will yield **REJECTED**.

## What the plan records

`build_plan` creates a [v1 plan](experiment-format.md) in memory. It hashes
the input snapshot and the independent reference output with SHA-256.
Pass both as bytes. Use the same encoder for the reference and measured
outputs. Keep your own copy of the input so you can repeat the comparison.
The plan contains the digests, declared identifiers and settings.

Choose the threshold before measuring. Here `2000` basis points means
20% less time. The defaults are four pairs per phase and two untimed
warmups per implementation per phase. Set `pairs` to an even integer from
2 to 200 and `warmup` to an integer from 0 to 100 to change them.
Invalid plan values raise `ValueError`. Non-byte inputs to `dataset_bytes`
or `reference_bytes` raise `TypeError`.

The environment digest covers the operating system, release, architecture,
Python implementation and Python version. It cannot distinguish identical
runtimes on different machines or detect changes in load, dependencies or
build flags. Check these separately. For a dataset too large to encode in
memory or a custom environment ID, pass a [v1 dictionary](experiment-format.md)
directly to `collect`.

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
python3 -m deltatrial report first
```

Only for **ELIGIBLE**, replace the call with the one below. Use the same
trusted implementations and plan. Check the runtime, input, reference and
timing conditions again before collecting. Run the whole script again so
`build_plan` captures the current runtime. Loading the old plan unchanged
would skip that check. For example, switching Python versions between
batches now causes a plan mismatch when you rebuild.

```python
collect(plan, baseline=scan, candidate=indexed, encode=encode,
        confirm_from="first", out="combined")
```

```sh
python3 compare_events.py &&
python3 -m deltatrial report combined
```

The collector checks the saved plan against the supplied plan and recomputes
the initial decision before creating the output directory or invoking any
callbacks. It copies the original observations into the new evidence and
runs only the confirmation warmups and pairs. Review the combined files.
Choose a new output directory outside the source tree. The original files
remain unchanged. A plan mismatch, an incomplete first batch or any
existing confirmation observations block collection. You cannot combine
`initial_only=True` and `confirm_from`.

An empty `confirm_from` string raises `ValueError`. Pass the original string
when reading a path from an environment variable. Converting an empty
string to `Path` first turns it into `.`, which selects the current directory.

The check compares declared IDs and evidence. It cannot detect a changed
function behind the same ID or another confirmation stored elsewhere.
Retain all attempts. Never repeat confirmation until a favorable result
appears. If conditions change, start a new comparison.

## Adapt the measurement

- **Freeze the task.** Give each implementation a distinct version ID.
  Update the evaluator ID when the reference or encoder changes. The
  collector validates and copies the plan, then writes it before calling
  either implementation.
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
  partial evidence. A hard process stop or storage failure can leave missing
  or unreadable files. Discard any acceptance claim from an interrupted run.

Use only trusted local callbacks. They run with your process permissions,
without a sandbox, timeout or rollback. Collection returns `None` and does
not decide whether to adopt a change. Review the saved files with
[`verify` or `report`](decision-rules.md#verify-and-report).

## Interpret an interrupted warmup

The collector reserves the first planned baseline entry before each
phase's warmups. If either function raises during warmup, the elapsed
time, count and digest in that entry remain null. Warmups contribute no
measurements. The baseline ID identifies the planned call, so check the
exception to see which function failed.

After a passing initial batch, a failed confirmation warmup now yields
**INCONCLUSIVE**. You cannot use that partial result as `confirm_from`.
Older collectors could leave the confirmation list empty in this case.
If you know collection failed, keep the failed attempt for diagnosis and
start a new comparison after correcting the problem, even if an older
report says **ELIGIBLE**.
