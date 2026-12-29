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

```sh
python3 -m deltatrial demo
```

Compare the two rows. Both candidates can save time. **wrong** fails the
balance check and earns **REJECTED**. **indexed** earns **VERIFIED** only if
it preserves every balance and saves at least 20% in every pair. The demo
measures both implementations locally and removes its temporary files.
Exit 0 means the demonstration completed.

## Keep the evidence for review

Add `--out` to keep the measurements behind the summary. This runs a new
demo and saves both candidates in separate folders. Choose a new directory
each time. The commands stop if collection fails, so a previous result
cannot pass for a fresh one.

```sh
python3 -m deltatrial demo --out .trials &&
python3 -m deltatrial report .trials/wrong
```

**REJECTED** (exit 1) is the expected result. Even when the speed target
shows **Met**, the **Correct** column shows **Fail**. The digest covers every
balance, including [account 0](examples/batch-processing/), which received
1,372 cents instead of −2,385.

After a successful collection, review the indexed candidate from that
same demo without running the workload again.

```sh
python3 -m deltatrial report .trials/indexed
```

Read each row as a pair of timings. The example requires at least 20% less
time in every pair across both batches. Timings depend on your machine.
A fast median alone cannot earn **VERIFIED**.

| Evidence | Decision |
| --- | --- |
| Measurement context changed or the baseline is wrong | INVALID |
| An account balance is wrong | REJECTED |
| No initial pair meets the threshold | BELOW_THRESHOLD |
| Initial checks pass, no confirmation yet | ELIGIBLE |
| Only some initial pairs pass or a confirmation pair misses the target | INCONCLUSIVE |
| Every pair passes both checks in both batches | VERIFIED |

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

## Bring your own benchmark

The [runnable Python example](docs/collect.md) compares two ways to
remove duplicate events while preserving their order. Use trusted local
functions that return the number of records processed and the completed
output. Once you have the functions, encoder and independent answer,
build the plan and collect both batches.

```python
from deltatrial.collect import build_plan, collect

plan = build_plan(
    name="event-order", baseline="list-v1", candidate="dict-v1",
    dataset_bytes=encode(events), reference_bytes=encode(expected),
    records=len(events), evaluator="ordered-ids-v1",
    timing="deduplicate-and-materialize", min_improvement_bps=2000,
)

collect(plan, baseline=scan, candidate=indexed, encode=encode, out="trial-1")
```

`build_plan` hashes the input, reference and runtime details. DeltaTrial
times each function call and encodes the output afterwards. Run
`python3 -m deltatrial report trial-1` to check correctness and timing.

To review the first batch separately, use `initial_only=True`. Once it
qualifies, [confirm the saved observations](docs/collect.md#confirm-a-saved-first-batch)
with `confirm_from` in a fresh output directory. Rebuild the plan before
confirmation to catch changes such as a Python version switch.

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
