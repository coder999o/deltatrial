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

To inspect the individual timings, collect each candidate in a fresh directory.
If collection fails, the commands below stop before reading an old report.

```sh
mkdir -p .trials &&
python3 examples/batch-processing/collect.py --candidate wrong --out .trials/wrong &&
python3 -m deltatrial report --plan .trials/wrong/plan.json --evidence .trials/wrong/evidence.json
```

**REJECTED** (exit 1) is the expected result. Even when the speed target
shows **Met**, the **Correct** column shows **Fail**. The digest covers every
balance, including [account 0](examples/batch-processing/), which received
1,372 cents instead of −2,385.

Now try a single-pass implementation that keeps the account IDs.

```sh
python3 examples/batch-processing/collect.py --candidate indexed --out .trials/indexed &&
python3 -m deltatrial report --plan .trials/indexed/plan.json --evidence .trials/indexed/evidence.json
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
checkout, substitute the paths to the two files in this example.

```sh
python3 -m deltatrial verify --plan .trials/indexed/plan.json --evidence .trials/indexed/evidence.json
```

Exit 0 means verified under the supplied plan. Exit 1 means the review
did not verify the claim. Exit 2 means the inputs or arguments are invalid.
A matching plan digest cannot authenticate a collector or prove fresh runs.
The result covers the declared workload and checks only.

## Bring your own benchmark

Use the [Python collector](docs/collect.md) with two trusted functions and
an independent reference. Both functions return the number of records
processed and the completed output. DeltaTrial times each call, then encodes
the output and checks it against the reference during review.

```python
from deltatrial.collect import collect

collect(plan, baseline=scan, candidate=indexed, encode=encode, out="trial-1")
```

The [runnable example](docs/collect.md) checks event order as well as count.
To review a first batch before confirming it, use `initial_only=True`.
Once it qualifies, [confirm the saved observations](docs/collect.md#confirm-a-saved-first-batch)
with `confirm_from` in a fresh output directory. Only the second batch runs.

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
