# Collect your own Python benchmark

Suppose an event processor must preserve the first occurrence of every ID.
A list scan and a dictionary can both do the job. Before comparing them,
define the expected order independently. Here the first 200 events are
distinct and deliberately unsorted. The remaining nine blocks are exact
repeats, so sorting the unique IDs would give the wrong answer.

Run the [complete example](../examples/compare_events.py) from the root of
a trusted checkout with Python 3.11+. Choose a fresh output directory for
each collection. Exit 0 from the example means it saved both files. Check
the report for the decision. If you already collected `.trials/events`
from the README, [skip to the ordering error](#locate-an-ordering-error).

```sh
mkdir -p .trials &&
python3 -m examples.compare_events --out .trials/events &&
python3 -m deltatrial report .trials/events
```

Inspect the correctness and speed columns separately. The input contains
2,000 events and the output contains 200 IDs. Returning the number of unique
IDs as the processed count would fail the reference check.

## Locate an ordering error

Run the deliberately reversed candidate. Its count and set of IDs match,
but changing the order changes the digest and yields **REJECTED**
(report exit 1).

```sh
mkdir -p .trials &&
python3 -m examples.compare_events --reverse --out .trials/reversed &&
python3 -m deltatrial report .trials/reversed
```

The evidence stores digests. To find the first difference, run one fresh,
untimed call on the same synthetic input.

```sh
python3 -m examples.compare_events --reverse --diagnose
```

Expect `First mismatch at index 0: expected 11, got 174.` and exit 1.
Without `--reverse`, the check succeeds with exit 0. This local check
neither reads nor changes saved measurements. It cannot tell you what
a previous call returned. For private workloads,
[report only the position](#find-a-difference-in-your-own-output) and
inspect values locally.

## Use the collector in your own project

For a separate project, activate its virtual environment and run
`python3 -m pip install .` from the trusted DeltaTrial checkout root.
Pip may need network access to fetch build tools. The checkout examples
above run without installation.

For a single-file example, copy [compare_events.py](../examples/compare_events.py)
into your project. Run `python3 compare_events.py --help` from its folder.
You can [collect both stages](../README.md#run-both-stages-from-your-project)
with this file alone.

To call the Python API from a separate script, save the following as
`bench.py` beside the copy. It reads the command line
before importing the workload, so `python3 bench.py --help` can show the
options without preparing any data. When adapting the example, replace
the functions, encoder, input and reference together.

```python
from hashlib import sha256
from pathlib import Path

from deltatrial.arguments import parse_collection_args
from deltatrial.collect import build_plan, collect


def main():
    options = parse_collection_args()
    import compare_events as events

    sources = (Path(__file__), Path(events.__file__))
    plan = build_plan(
        name="event-order", baseline="list-v1", candidate="dict-v1",
        source_bytes=b"".join(sha256(path.read_bytes()).digest() for path in sources),
        dataset_bytes=events.encode(events.EVENTS),
        reference_bytes=events.encode(events.EXPECTED),
        records=len(events.EVENTS), evaluator="ordered-ids-v1",
        timing="deduplicate-and-materialize", min_improvement_bps=2000,
    )
    collect(plan, baseline=events.scan, candidate=events.indexed,
            encode=events.encode, **options)


if __name__ == "__main__":
    main()
```

Run both phases in one process and review the result.

```sh
python3 bench.py --out trial-1 --max-calls 24 &&
python3 -m deltatrial report trial-1
```

## Run your script in stages

`parse_collection_args()` reads the script's arguments and returns
`out`, `initial_only`, `confirm_from` and `max_calls` as keyword arguments
for `collect`. Call it before preparing data. You can also pass a list
of argument strings without the script name.

Keep both files unchanged. The example [checks both scripts](#track-more-than-one-source-file)
because changing which function `bench.py` passes to `collect` can change
the timed work even when `compare_events.py` stays the same. Choose a
fresh output directory for each run. Start with the initial batch.

```sh
python3 bench.py --out first-api --initial-only --max-calls 12 &&
python3 -m deltatrial report first-api
```

Only if the report says **ELIGIBLE** (exit 1), collect confirmation and
compare the combined result with your retained first batch.

```sh
python3 bench.py --out combined-api --confirm-from first-api --max-calls 12 &&
python3 -m deltatrial report combined-api --initial first-api
```

The helper requires `--out DIR`. It selects both phases by default.
Choose at most one of `--initial-only` and `--confirm-from DIR`.
Without [`--max-calls`](#limit-workload-calls), the plan alone determines
the number of calls. A limit of zero blocks every valid schedule.

`--help` exits 0. Usage errors, including empty paths, abbreviated long options
and repeated options that take values, exit 2. Parsing does not read the
trial or check its budget. `collect` checks the plan, saved evidence and
call limit. An insufficient budget raises `ValueError` after preparation,
before warmups or output creation. A successful collection still needs a
separate review.

## Find a difference in your own output

If a report flags `output_sha256`, first check the processed count and
the encoder. To locate a difference without printing private values,
compare the independent answer with one fresh, untimed result from
trusted code. Use the same input and encoding as the trial.

Run this example from the checkout root. If you are working beside the
standalone copy instead, replace `from examples import compare_events as events`
with `import compare_events as events`. The example calls the reversed
candidate once and prints only the zero-based byte position.

```python
from deltatrial.diagnose import first_differing_byte
from examples import compare_events as events

count, actual = events.reversed_ids()
if count != len(events.EVENTS):
    raise ValueError("processed count differs")

offset = first_differing_byte(events.encode(events.EXPECTED), events.encode(actual))
if offset is not None:
    print(f"First differing byte at offset {offset}")
```

Expect offset **2**. Both JSON arrays start with `[1`, then the first
ID differs. A difference at the very first byte returns `0`. Test with
`is not None` so that case stays visible. A matching prefix followed
by missing or extra bytes differs at the shorter length.

For an encoding with one record per line, count newlines before the
offset to get the zero-based record index. Here the final row is missing.

```python
from deltatrial.diagnose import first_differing_byte

expected = b"north\nsouth\n"
offset = first_differing_byte(expected, b"north\n")
if offset is not None:
    print(expected.count(b"\n", 0, offset))  # 1
```

Each side accepts `bytes` or a fresh, independent stream of
[byte chunks](#encode-large-results-in-chunks). Chunk boundaries can
differ. Use `b""` for an empty encoding. A stream with no data or the
same iterator on both sides raises `ValueError`. Non-byte chunks raise
`TypeError`. Comparison stops at the first difference without checking
the remaining chunks. Close your own streams and keep any read errors
private. They propagate and can include data.

`None` means the supplied encodings match. This helper cannot recover a
past output from a digest. It never reads the saved trial or changes
the decision.

## What the plan records

`build_plan` creates a [v1 plan](experiment-format.md) in memory. It hashes
the input snapshot and the independent reference output with SHA-256.
Pass the input as bytes or [read it in chunks](#read-a-large-input-in-chunks).
Use the same encoder for the reference and measured outputs. Keep your
own copy of the input so you can repeat the comparison.
The plan contains the digests, declared identifiers and settings.

Choose the threshold before measuring. Here `2000` basis points means
20% less time. The defaults are four pairs per phase and two untimed
warmups per implementation per phase. Set `pairs` to an even integer from
2 to 200 and `warmup` to an integer from 0 to 100 to change them.
Invalid plan values raise `ValueError`. Non-byte inputs to `dataset_bytes`
or `reference_bytes` raise `TypeError`.

The default environment digest covers the operating system, release,
architecture, Python implementation and Python version. It does not
distinguish identical runtimes on different machines or track load,
dependencies or runtime flags. For a custom environment ID, pass a
[v1 dictionary](experiment-format.md) directly to `collect`.

## Track extra runtime settings

Starting Python with `-O` can change the work done inside a timed function
while leaving the Python version unchanged. To check the optimization
level, import `sys` and add the keyword argument
`environment_bytes=f"optimize={sys.flags.optimize}".encode("ascii")`
to the `build_plan` call above. Recompute the setting in each process
before collection. The bundled examples use the default fingerprint.

For several settings, encode the effective values in a stable order.
Include only nonsecret details relevant to the comparison, such as a
worker count or a library version. Avoid dumping the process environment.
Even a digest can reveal whether a guessed value matches.

`build_plan` adds the snapshot's SHA-256 digest to the runtime information
before computing `context.environment`. The plan stores only the combined
digest. An empty snapshot raises `ValueError` and a non-byte snapshot
raises `TypeError`. Omitting the argument or passing `None` keeps the
default fingerprint. Adding, removing or changing the snapshot between
batches blocks confirmation before warmups. Restore the original settings
or start a fresh trial.

## Read a large input in chunks

If the input snapshot is too large to load at once, use `dataset_chunks`
in place of `dataset_bytes`. This helper takes a local file and the other
`build_plan` arguments from your benchmark.

```python
from deltatrial.collect import build_plan

def plan_for_file(path, **settings):
    with open(path, "rb") as stream:
        chunks = iter(lambda: stream.read(1024 * 1024), b"")
        return build_plan(dataset_chunks=chunks, **settings)
```

The helper reads up to 1 MiB at a time before measurement. The plan
contains the digest of the concatenated bytes. Chunk sizes do not affect
the dataset digest. Include any delimiters in the data. DeltaTrial adds none.
Use the same fixed snapshot for both implementations and rebuild the plan
from a fresh stream before confirmation. Reading the snapshot for the plan
does not pass its contents to your functions.

Supply exactly one input. The collector consumes a finite iterable of
`bytes` once. It ignores empty chunks among data and raises `ValueError`
if the entire stream is empty or exhausted. For an intentionally empty
snapshot, use `dataset_bytes=b""`. Passing both inputs, neither input or
a non-byte chunk raises `TypeError`. Read errors propagate without a
partial plan or retry. The caller owns the stream and closes it.

## Encode large results in chunks

If the result fits in memory but a second, serialized copy would be
expensive, pass `reference_chunks` to `build_plan` and `encode_chunks`
to `collect`. For the [event example](#use-the-collector-in-your-own-project),
define this function before building the plan.

```python
import json

def encode_ids(ids):
    encoder = json.JSONEncoder(separators=(",", ":"))
    for part in encoder.iterencode(ids):
        yield part.encode("ascii")
```

Replace `reference_bytes=events.encode(events.EXPECTED)` with
`reference_chunks=encode_ids(events.EXPECTED)` and `encode=events.encode`
with `encode_chunks=encode_ids`. Leave the input and timing unchanged.
For these integer IDs the concatenated bytes match the original compact
JSON, including brackets and commas. The reference and measured output
digests stay the same. Editing `bench.py` changes the [source snapshot](#track-more-than-one-source-file),
so start a new trial and use the same encoder for both batches.

The timed functions must still [finish their work](#keep-computation-inside-the-timer).
Only the encoder may yield chunks. After each measurement, the collector
calls it once and hashes the chunks in order without joining them. Use a
fresh, finite iterable of `bytes` for every call. Include any separators
needed to distinguish different results.

Supply exactly one reference and one encoder. Conflicting or missing
arguments, a single byte string in place of a stream, or non-byte chunks
raise `TypeError`. A stream with no data raises `ValueError`, including an
iterator reused after exhaustion. For intentionally empty encodings, use
`reference_bytes=b""` and an `encode` function returning `b""`.

A reference read error prevents plan creation. If an encoder fails after
yielding some chunks, collection stops without retry and propagates the
error. The partial observation keeps its time and count with a null digest.
A prefix alone cannot satisfy the reference check.

## Check the source before confirmation

Two implementations can produce identical answers but take different
amounts of time. If you edit the candidate between batches while keeping
the same version label, a check of the outputs alone will miss the change.

Pass the current source file as `source_bytes` to `build_plan` before each
batch. The event example reads `compare_events.py`, which contains both
implementations and the evaluator. The plan appends a hyphen and the
snapshot's SHA-256 digest to each of the three IDs. It stores no source
text or file path. Use labels of 1–63 characters to fit the v1 ID limit.
An empty snapshot raises `ValueError`. Non-byte snapshots raise `TypeError`.
Omit the argument or use `None` to keep the IDs you supply.

Any byte change, including a comment or line ending, changes the plan.
Confirmation then stops before running either function or creating output.
Keep a trusted copy of the original script. You can still review older
trials. To confirm one, use the original trusted collector and matching
plan. For revised code, start a new trial.

### Track more than one source file

The [two-file example](#use-the-collector-in-your-own-project) takes a
32-byte SHA-256 digest of `bench.py`, then another of `compare_events.py`.
It joins the two digests in that order and passes the resulting 64 bytes
as `source_bytes`. Fixed-size digests preserve the boundary between files.
If another module defines the evaluator, add its path to `sources` before
the first batch and keep the same order for confirmation.

An edit to either script changes `baseline`, `candidate` and
`context.evaluator`. If you see those fields in a plan mismatch, compare
both files with your original copies. Older versions of this example
tracked only `compare_events.py`. Start a new trial when switching to the
two-file snapshot. Existing evidence remains reviewable.

The digest identifies only the supplied bytes. It cannot establish which
code ran or cover dependencies outside the snapshot. Check the revisions
of any other dependencies separately.

## Limit workload calls

Set `max_calls` when each run is expensive. The collector counts both
implementations, including warmups, across all phases in this invocation.
The example uses four pairs and two warmups per implementation per phase.

| Mode | Warmup calls | Timed calls | Total |
| --- | ---: | ---: | ---: |
| Both batches | 8 | 16 | 24 |
| Initial only | 4 | 8 | 12 |
| Confirm a saved batch | 4 | 8 | 12 |

The limit accepts a nonnegative integer. Omit it or pass `None` to run
the requested phases without an additional limit. If the schedule exceeds the
limit, `collect` raises `ValueError` with the required and allowed counts
before creating the output directory or calling either implementation. It never
shortens a batch. A limit of zero blocks every valid plan.

The repository examples [compare_events.py](../examples/compare_events.py)
and [batch-processing/collect.py](../examples/batch-processing/collect.py)
exit 2 if you repeat a value option or exceed the call limit.
The [`bench.py` script](#run-your-script-in-stages) also exits 2 for
repeated value options. It leaves a budget error to Python, which prints
the `ValueError` and exits 1.

For example, `--max-calls 12` permits either single phase below.
Each invocation has its own limit. It does not bound elapsed
time, preparation, encoding or work inside a callback. The limit stays
local to the collector and does not change the plan or the decision.

## Confirm a saved first batch

The commands below run from the checkout root. For a standalone copy,
replace `python3 -m examples.compare_events` with `python3 compare_events.py`.

Use `--initial-only` to review the first batch before confirming. An
**ELIGIBLE** report exits with code 1 because the change still needs
fresh measurements.

```sh
mkdir -p .trials &&
python3 -m examples.compare_events --initial-only --max-calls 12 --out .trials/first &&
python3 -m deltatrial report .trials/first
```

Only for **ELIGIBLE**, run the same script with `--confirm-from`. Check
the runtime, input, reference and timing conditions again. The example
rebuilds the plan, so changing the script or switching Python versions
causes a plan mismatch.
Loading the old plan unchanged in your own script would skip that check.

```sh
python3 -m examples.compare_events --confirm-from .trials/first \
    --max-calls 12 --out .trials/combined &&
python3 -m deltatrial report .trials/combined --initial .trials/first
```

Here `--confirm-from` tells the collector which batch to extend.
[`--initial`](decision-rules.md#compare-with-a-saved-first-batch) tells
the reviewer which saved copy to compare against. For an independent
review, use the copy you kept before confirmation.

A plan mismatch lists the fields that changed. For `context.environment`,
check the runtime and any [extra settings](#track-extra-runtime-settings).
For `context.dataset`, compare the input snapshots.
If `baseline`, `candidate` and `context.evaluator` changed together in
the event example, check the [script bytes](#check-the-source-before-confirmation).
Use the original conditions for confirmation or start a new comparison.
Keep the saved files intact.

In Python, pass `initial_only=True` for the first batch and
`confirm_from=".trials/first"` for the second call to `collect`.
The collector checks the saved plan against the supplied plan and recomputes
the initial decision before creating the output directory or invoking any
callbacks. It copies the original observations into the new evidence and
runs only the confirmation warmups and pairs. Review the combined files.
Choose a new directory outside the initial batch directory. Here
`.trials/combined` is a sibling of `.trials/first`. The original files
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
  [lazy work inside the timed call](#keep-computation-inside-the-timer).
  Use immutable inputs or reset state fairly.
  Use a batch large enough to measure on your system. A zero clock delta
  stops collection with a ValueError. The collector never rounds it up.
- **Define equality.** Supply a deterministic encoder returning bytes or
  [yielding byte chunks](#encode-large-results-in-chunks). Encode
  the independent answer and both outputs the same way. Keep all fields and
  ordering that matter. Encoding and hashing happen after timing. Only the
  count and digest enter the observation alongside its timing and metadata.
- **Budget calls.** Each implementation runs `warmup + pairs` times per
  phase. The default runs two phases in one process. Use
  [`max_calls`](#limit-workload-calls) to enforce a limit before starting.
- **Handle failure.** Use a new directory under a trusted existing parent.
  A collision fails before executing the workload. Callback errors abort
  collection and propagate without retry. The collector attempts to save
  partial evidence. A hard process stop or storage failure can leave missing
  or unreadable files. [Check for interruptions](#check-for-interruptions)
  before relying on a result.

Use only trusted local callbacks. They run with your process permissions,
without a sandbox, timeout or rollback. Collection returns `None` and does
not decide whether to adopt a change. Review the saved files with
[`verify` or `report`](decision-rules.md#verify-and-report).

## Keep computation inside the timer

If a function returns `(count, map(transform, rows))`, the timer stops
before `transform` runs. An encoder that consumes the iterator can then
produce the right digest while the recorded time covers only setup.

Return `(count, list(map(transform, rows)))` so the timed function finishes
the work. Apply the same timing boundary to both implementations.

The same timing error occurs when a function submits work to a thread
pool and the encoder waits for it. Call `future.result()` inside the timed
function and return the completed value. Apply the same timeout and
cleanup policy to both implementations.

For measured calls, `collect` raises `TypeError` if the output itself is
an iterator, async iterator, awaitable or `concurrent.futures.Future`.
This includes generators, iterators over existing lists and even completed
futures. Whether a future happens to finish before the check cannot
change the outcome. The collector stops before encoding and keeps the
reported count with a null time and digest. That pair shows no speed result.

The collector never awaits, cancels or closes returned objects. Submitted
work can continue after the error. The caller owns cleanup, including
closing unused coroutines and shutting down executors.

The check does not inspect warmup results, nested values or work hidden
in custom objects. Saved v1 files cannot show when an encoder did the
work. If an earlier comparison deferred work to the encoder, correct
the functions and collect both batches again in a new directory.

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

## Check for interruptions

An interruption can happen just after the last digest is recorded, or
before the collector reserves the first confirmation run. In either case
the file could look like a complete trial or an eligible first batch.

If collection stops at such a boundary, the collector preserves the
observations and adds `"interrupted": true` to `evidence.json` when it can.
This extra field deliberately makes the diagnostic file **INVALID** under
[v1](experiment-format.md#evidence). Both review commands exit 2 and
`confirm_from` refuses the file. Keep it intact for diagnosis. Start a
new trial in a fresh directory after addressing the cause.

If the last batch is visibly incomplete, the usual rules for partial
evidence still apply. For example, a missing time can produce
**INCONCLUSIVE**, and a wrong candidate output still gives **REJECTED**.

A missing marker cannot prove the process exited normally. Older collectors
could save apparently complete results on interruption. A process can also
stop after writing the file. If you know a collection failed, discard any
acceptance claim even if a report says **ELIGIBLE** or **VERIFIED**.
