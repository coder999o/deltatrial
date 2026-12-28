# Decision rules

Use this policy when a consistent reduction in elapsed time matters on a
fixed workload. Set the smallest useful reduction before reviewing results.
For instance, 2,000 basis points means saving at least 20% of baseline time.

Each pair compares two executions of the same work. A is the baseline and
B the candidate. The measurement order alternates AB, BA within each phase.
DeltaTrial tests `(A - B) × 10000 >= A × min_improvement_bps` using integers.
A change from 100 to 80 ns meets a 20% threshold exactly. A change to 81 ns
misses it. The displayed median and range describe paired percentage reductions
within each batch. They do not determine the decision.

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

Run from the checkout with Python 3.11 or newer.

### Demo

`python3 -m deltatrial demo` takes no options or input files. It runs the
bundled ledger workload for two candidates, reviews the generated documents
and removes its temporary directory. The summary shows median time saved
in each phase. Exit 0 means the demo completed, including the expected
rejection of the faulty candidate. Exit 2 indicates invalid arguments or a
demo failure. Use the review commands for automated acceptance checks.

### Verify and report

Both review commands require
`--plan PATH --evidence PATH` and accept `--format json` or `--format markdown`.
Use local regular files, up to 2 MiB each, with no final symlink. The verifier
does not execute commands from either file or modify the experiment.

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
phase and identify the first affected run. Missing times yield null comparisons. Phase summaries use
only pairs with both times, even if correctness failed. Always check the
decision before interpreting timing data. Keep both inputs alongside the report.
