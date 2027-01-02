# DeltaTrial

**Would you merge a faster implementation that credits the wrong accounts?**

DeltaTrial reviews a performance change against an independent reference
and two batches of paired measurements. Share the plan and observations
with a reviewer. They can recompute the decision without running your code.

[简体中文](README.zh-CN.md) · [Decision rules](docs/decision-rules.md) · [Input format](docs/experiment-format.md) · [Codex skill](skills/deltatrial/SKILL.md)

## Run the offline demo

The local example processes 10,000 transactions across 100 accounts.
One candidate preserves the transaction count, account count and grand
total while assigning each balance to the next account. An independent
sort-and-group calculation catches the error.

Use Python 3.11+ and a POSIX shell. If you already have a trusted checkout,
start at its root. Otherwise, clone the repository first.

```sh
git clone https://github.com/coder999o/deltatrial.git && cd deltatrial
```

To keep the measurements, start with the commands below. For a quick
look without saving them, run `python3 -m deltatrial demo` on its own.
Both options use only the Python standard library.

## Save and review one run

Use a new directory. The first command prints a two-row summary and
saves both trials. Exit 0 means the demo finished. The second command
prints the report for **wrong**. Expect **REJECTED** and exit 1 because
the balances are wrong.

```sh
python3 -m deltatrial demo --out .trials &&
python3 -m deltatrial report .trials/wrong
```

If collection fails, the report command won't run. If `.trials` already
exists, choose a fresh name and use it in every command that follows.

In the report, each pair shows **Fail** under **Correct** even if it
shows **Met** under **Speed target**. The report flags an output digest
mismatch. To see which balance went wrong, look at the
[ledger example](examples/batch-processing/). Account 0 received 1,372
cents instead of −2,385.

After a successful collection, review **indexed** from that same run.
Compare the decision with the indexed row in the summary. This command
reads the saved files without measuring again.

```sh
python3 -m deltatrial report .trials/indexed
```

Start with the [median times for each batch](docs/decision-rules.md#compare-elapsed-times-across-batches).
Both versions can slow down together while showing the same percentage
reduction. Then check each pair under **Initial** and **Confirmation**.
**VERIFIED** requires correct balances and at least 20% less time in
every pair across both batches. Timings depend on your machine. If a
percentage rounds to the target but the pair misses it, the report shows
[the gap in nanoseconds](docs/decision-rules.md#read-a-rounded-percentage).

| Evidence | Decision |
| --- | --- |
| Measurement context changed or the baseline is wrong | INVALID |
| An account balance is wrong | REJECTED |
| No initial pair meets the threshold | BELOW_THRESHOLD |
| Initial checks pass, no confirmation yet | ELIGIBLE |
| Only some initial pairs pass or a confirmation pair misses the target | INCONCLUSIVE |
| Every pair passes both checks in both batches | VERIFIED |

On your first try, could you explain why **wrong** was rejected?
[Share feedback on the demo](CONTRIBUTING.md#first-run-feedback) without
uploading any files.

## Review someone else's measurements

Ask for both JSON files and a link to the reviewed code revision. Check
the [collection notes](docs/experiment-format.md#what-to-share-with-a-reviewer)
for the workload, reference and threshold. From your trusted DeltaTrial
checkout, point `verify` at the directory containing `plan.json` and
`evidence.json`. For custom filenames, use `--plan PATH --evidence PATH`.

```sh
python3 -m deltatrial verify .trials/indexed
```

Exit 0 means verified under the supplied plan. Exit 1 means the review
did not verify the claim. Exit 2 means the inputs or arguments are invalid.
A matching plan digest cannot authenticate a collector or prove fresh runs.
The result covers the declared workload and checks only.

If you already reviewed the first batch, keep your copy. When confirmation
arrives, add [`--initial DIR`](docs/decision-rules.md#compare-with-a-saved-first-batch)
to check that every original observation is unchanged. A matching plan
alone cannot tell you whether the first timings were replaced.

## Bring your own benchmark

Try the [event deduplication example](examples/compare_events.py) from
the checkout root. It processes 2,000 events and checks that all 200
distinct IDs appear in the order first seen. Use a new output directory.

```sh
mkdir -p .trials &&
python3 -m examples.compare_events --out .trials/events &&
python3 -m deltatrial report .trials/events
```

### Run both stages from your project

Activate your project's virtual environment. From the trusted DeltaTrial
checkout root, run `python3 -m pip install .` once. Pip may need network
access for build tools. Copy just [compare_events.py](examples/compare_events.py)
to your project. Run the following commands from the folder containing
that copy, with the same environment active. Choose fresh output directories.

```sh
python3 compare_events.py --initial-only --out first --max-calls 12 &&
python3 -m deltatrial report first
```

Keep `first` and the [script contents](docs/collect.md#check-the-source-before-confirmation)
unchanged. Run the second batch only if the report says **ELIGIBLE**.
The report exits 1 in this case because confirmation is still pending.

```sh
python3 compare_events.py --confirm-from first --out combined --max-calls 12 &&
python3 -m deltatrial report combined --initial first
```

Each batch needs [12 calls](docs/collect.md#limit-workload-calls),
including warmups. A lower limit stops collection before any calls or
output (exit 2). The final report checks the combined trial against
`first`. On a mismatch, keep both directories and check what changed.

To see an ordering error on synthetic data, run
`python3 compare_events.py --reverse --diagnose` in the same folder.
It makes one fresh, untimed call. At index 0 it prints the expected
ID (11) and the actual ID (174), then exits 1. For private data,
[locate the first differing byte](docs/collect.md#find-a-difference-in-your-own-output)
instead.

### Adapt the workload

Replace the input, independent answer, encoder and both functions together.
Each function returns the processed count and completed output. Update
the plan's version labels, timing boundary and target before starting a
new comparison. If you already have a benchmark script, reuse the
[collection options](docs/collect.md#run-your-script-in-stages) in it.
If your script imports the functions from another module,
[track both files](docs/collect.md#track-more-than-one-source-file)
to catch edits between batches.

For large input files, [build the plan in chunks](docs/collect.md#read-a-large-input-in-chunks)
without loading the entire file into memory. For large results,
[encode the reference and outputs in chunks](docs/collect.md#encode-large-results-in-chunks)
to avoid a second full copy during serialization.

If you already have measurements, you can also [prepare v1 evidence](docs/experiment-format.md)
directly and review it without running the workload again.

## Ask Codex to review the result

From the trusted checkout, ask Codex to use the bundled instructions directly.
This works without replacing an existing personal skill.

```text
Use skills/deltatrial/SKILL.md to review .trials/indexed/plan.json and
.trials/indexed/evidence.json. Which claims are supported, and what
should I check before merging? Do not rerun the benchmark.
```

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changes](CHANGELOG.md) · [Apache-2.0](LICENSE)

Maintained by [@coder999o](https://github.com/coder999o).
The fixed evaluation loop was inspired by [Andrej Karpathy's autoresearch](https://github.com/karpathy/autoresearch).
