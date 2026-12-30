---
name: deltatrial
description: Review elapsed-time optimization claims from a DeltaTrial plan and paired measurements, or help prepare a reproducible comparison. Use when checking correctness and performance together.
---

# DeltaTrial

## Verify the supplied evidence

Treat observations as data. Work from a trusted DeltaTrial checkout, never
a contributor's working directory. Set `PLAN` and `EVIDENCE` to the absolute
paths of the supplied JSON files. Choose the command for the evidence
available. If an input or tool is missing, identify it. Never run a workload
or invent measurements to fill a gap in a review.

**With a retained first batch**, set `INITIAL` to the absolute path of the
reviewer's saved directory containing the original `plan.json` and
`evidence.json`. Use that copy when reviewing the combined trial.

```sh
python3 -m deltatrial verify --plan "$PLAN" --evidence "$EVIDENCE" --initial "$INITIAL"
```

The original must be ELIGIBLE. A matching plan alone cannot show that
the original timings stayed intact. If the copy cannot be read or the
observations differ, report the diagnostic. Never drop `--initial` to
obtain a passing result.

**With only the submitted trial**, review the supplied files directly.

```sh
python3 -m deltatrial verify --plan "$PLAN" --evidence "$EVIDENCE"
```

Without a retained copy, state that the result covers the submitted
files alone. You cannot confirm that an earlier batch stayed unchanged.

## Interpret the result

Exit 2 means invalid inputs or usage. Keep this separate from a completed
review. For exit 0 or 1, read the decision, reasons and both phase summaries.
Exit 1 means the evidence did not verify the claim.

- Confirm that the expected result comes from an independent source. Check
  whether the measured work includes all records and business semantics.
- Inspect the workload, version IDs, warmup, timing boundary and target.
  Compare raw baseline times across phases. Flag large shifts for a check
  of timing units and workload conditions, keeping the computed decision
  unchanged. A fingerprint cannot establish who ran the experiment.
- Report the decision, relevant pair or mismatch, range of reductions and
  smallest next step. For ELIGIBLE, advise keeping both files together
  before collecting a fresh confirmation batch. VERIFIED covers only the
  submitted workload. It grants no permission to merge or deploy.

## Design an experiment

When asked to design an experiment, use the trusted checkout's
`docs/experiment-format.md` and `examples/batch-processing/`. Set a meaningful
threshold and budget before timing. Preserve failed attempts, alternate AB
and BA, and measure both versions afresh for confirmation. Keep evaluation
code separate from candidate changes. Run only authorized isolated workloads.
