# Decision rules

Use this policy when a consistent reduction in elapsed time matters on a
fixed workload. Set the smallest useful reduction before reviewing results.
For instance, 2,000 basis points means saving at least 20% of baseline time.

Each pair compares two executions of the same work. A is the baseline and
B the candidate. The measurement order alternates AB, BA within each phase.
DeltaTrial tests `(A - B) × 10000 >= A × min_improvement_bps` using integers.
A change from 100 to 80 ns meets a 20% threshold exactly. A change to 81 ns
misses it. Each batch shows the median and range of paired percentage
reductions. They do not determine the decision.

## Compare elapsed times across batches

A baseline of 1,000,000 ns and a candidate of 800,000 ns show a 20%
reduction. Multiply both times by 1,000 and the reduction stays at 20%.
The Markdown report compares the two batches in a single table.

| Batch | Timed pairs | Baseline median (ns) | Candidate median (ns) |
| :--- | ---: | ---: | ---: |
| Initial | 2 | 1,000,000 | 800,000 |
| Confirmation | 2 | 1,000,000,000 | 800,000,000 |

Here the baseline rose from 1 ms to 1 s. Check the timer units, input
and machine conditions before relying on the result. The table cannot
explain the change. The decision still uses each pair's reduction.

Both columns use the same pairs within a batch. A pair counts if both
times are present, even if the output is wrong or unchecked. The table
appears only when each batch has at least one such pair. With an even
count, each median averages the two middle times. Computing a reduction
from the column medians can give a different value from the median of
the individual pairs' reductions.

## Read a rounded percentage

For a 20% target and a 1,000,000 ns baseline, the candidate must finish
in at most 800,000 ns. At 800,001 ns the reduction rounds to 20.00%. The Markdown
report shows **Missed by 1 ns** in the speed column.

The gap is the candidate time minus the largest passing whole number of
nanoseconds. For a 101 ns baseline, 80.8 ns rounds down to a limit of
80 ns. If the limit is below 1 ns, no positive measurement can pass.
Time a larger batch under a new plan. Missing times show **Unknown**.

## Precedence

Apply the first matching rule after validating both files.

| Decision | Trigger | Next step |
| --- | --- | --- |
| INVALID | Malformed or unreadable input, plan mismatch, unexpected version or order, reused ID, changed context, or baseline differs from reference | Repair the measurement setup and collect again |
| REJECTED | Any candidate count or output differs from the reference, even in a partial run | Investigate the first mismatch before timing again |
| INCONCLUSIVE | Missing measurements, incomplete initial phase or partial confirmation | Account for failures and gather a complete batch |
| BELOW_THRESHOLD | Every initial pair misses the target | Keep the baseline under this policy |
| INCONCLUSIVE | Some initial pairs miss the target | Investigate variability and order effects |
| ELIGIBLE | Initial batch passes and confirmation is empty | Measure both versions again |
| INCONCLUSIVE | Any confirmation pair misses the target | Investigate the discrepancy |
| VERIFIED | Both complete batches match the reference and every pair meets the threshold | Review the change and the collection method |

An empty list means no observations. A null field represents an unavailable
measurement. Omitting a required key is a format error. A baseline mismatch
invalidates the comparison even when the candidate makes the same mistake.

The strict rule can reject useful but noisy optimizations. It supplies no
statistical significance guarantee, protection against cherry-picked inputs
or proof of production performance. Fresh measurements on the same input
check repeatability only. For generalization, use another representative
dataset and review it under a separate plan.

## Command contract

Run from the checkout with Python 3.11 or newer. Supply each option that
takes a value at most once. For example, passing two `--evidence` paths
exits with code 2 before DeltaTrial reads either file or issues a decision.

### Demo

`python3 -m deltatrial demo` runs the bundled ledger workload for two
candidates and shows the median time saved in each phase. By default it
removes its temporary directory. To keep the files, specify `--out DIR`
with a new directory under an existing trusted parent. Each of `DIR/wrong`
and `DIR/indexed` will contain a separate `plan.json` and `evidence.json`.
Existing output directories are refused, even if empty.

Exit 0 means the demo completed, including the expected rejection of the
faulty candidate. Exit 2 indicates invalid arguments or a demo failure.
An interrupted demo with `--out` may retain partial files for diagnosis.
Use a fresh directory for a new run. Use the review commands for automated
acceptance checks.

### Verify and report

Both commands accept a directory containing `plan.json` and `evidence.json`.
For example, `python3 -m deltatrial report .trials/indexed` reads only those
two files. For other filenames or locations, use `--plan PATH --evidence PATH`
instead of a directory. Mixing these forms is a usage error. There is no
recursive search or automatic selection of a candidate.

Use local regular files up to 2 MiB each. The final component of the
directory argument and of each input file must not be a symlink. The
verifier does not run the workload or modify the experiment. Both forms
accept `--format json` or `--format markdown`.

- `python3 -m deltatrial verify` defaults to JSON.
- `python3 -m deltatrial report` defaults to Markdown. On ASCII streams,
  a hyphen separates the title and `N/A` indicates an unavailable value.
- Exit 0 means VERIFIED. Exit 1 gives a valid review with another decision.
  Both write the review to stdout. Exit 2 means invalid input or usage and
  writes a diagnostic to stderr. Treat every nonzero status as a stop signal.

JSON reports contain a schema version, experiment name, implementation IDs,
plan fingerprint, threshold, decision, reasons and two phase summaries.
Each complete pair includes IDs, order, raw times, percentage reduction and
threshold result. The pair's `correct` field is true when both runs match
the reference, false for a detected mismatch, and null if a required check
is unavailable without a known mismatch. Reasons group repeated issues by
phase and identify the first affected run. Missing times yield null
comparisons. Phase summaries use only pairs with both times, even if
correctness failed. Always check the decision before interpreting timing
data. Keep both inputs alongside the report.

### Compare with a saved first batch

A candidate that took 80 ns against a 100 ns baseline meets a 20% target.
Replacing 80 with 79 would still pass under the same plan. To detect such
changes, keep the original `plan.json` and `evidence.json` together when
you review the first batch. After [collecting confirmation](collect.md#confirm-a-saved-first-batch),
check the combined trial against that saved directory.

```sh
python3 -m deltatrial verify .trials/combined --initial .trials/first
```

Both `verify` and `report` accept one `--initial DIR` with either review
input form. The saved directory follows the same file and symlink rules
as the reviewed directory. The original must be **ELIGIBLE** under the
same plan. Both inputs are validated before comparing the initial runs
in order, including IDs, context, times, counts and output digests.
Whitespace and JSON object key order do not matter.

A mismatch or invalid original exits 2 with a diagnostic and no report.
For different valid plans, the diagnostic names the changed fields.
For the same plan, it reports unequal initial run counts or identifies
the first changed run and its fields. For example,
`run 2, mismatch in elapsed_ns` points to the second entry in the
`initial` list. Compare it with the retained copy before relying on
the result.

A match adds a note to the reasons and preserves the normal decision.
Missing confirmation still cannot earn **VERIFIED**. Without `--initial`,
the review checks only the supplied trial. Matching two copies cannot
establish who collected them or whether confirmation runs are fresh.
