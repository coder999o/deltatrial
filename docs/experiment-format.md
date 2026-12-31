# Experiment format v1

Save the reviewed plan before collecting data. Give the reviewer both JSON files.
Use UTF-8, unique keys, integers for counts and times, and no extra fields.
Each file is limited to 2 MiB. Identifiers are 1–128 ASCII letters, digits,
dots or hyphens, starting with a letter or digit. Digests are 64 lowercase
hex digits (SHA-256). Use opaque identifiers without personal data.

## Plan

```json
{
  "schema_version": 1,
  "name": "balances",
  "baseline": "scan-v1",
  "candidate": "indexed-v1",
  "context": {
    "dataset": "ledger-v1",
    "environment": "local-1",
    "evaluator": "balances-v1",
    "timing": "aggregation-only",
    "warmup": 2
  },
  "expected": {
    "records": 10000,
    "output_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
  },
  "pairs": 4,
  "min_improvement_bps": 2000
}
```

The digest above is illustrative. Compute the expected output independently
and use the same canonical encoding for every observation. Include every
business field that must agree. Count the records actually processed.
Use distinct version identifiers for the implementations. The context
identifies the fixed input snapshot, machine and runtime configuration,
checker, timing boundary and number of untimed warmups per implementation
per phase (0–100). Change identifiers when their meaning changes.
Choose an even number of pairs per phase (2–200) and a required reduction
in elapsed time (1–9999 basis points, e.g. 2000 means 20%).

## Evidence

```json
{
  "schema_version": 1,
  "plan_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "initial": [],
  "confirmation": []
}
```

Hash the plan as parsed JSON serialized with Python
`json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("ascii")`.
Every value in the plan is an ASCII string, an integer or an object.
Each phase is a flat list of runs in execution order. Start each phase with
baseline then candidate, reverse the next pair, and repeat. Use fresh runs
for confirmation. Leave confirmation empty for a first review.

```json
{
  "id": "trial-1",
  "version": "indexed-v1",
  "context": {
    "dataset": "ledger-v1",
    "environment": "local-1",
    "evaluator": "balances-v1",
    "timing": "aggregation-only",
    "warmup": 2
  },
  "elapsed_ns": 1300000,
  "records": 10000,
  "output_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
}
```

Run IDs must be unique across phases. Elapsed nanoseconds are positive.
Record counts are nonnegative (positive for the reference). Both fit
signed 64-bit integers. Use null for an unavailable elapsed time, count
or digest. A first entry with all three values null can indicate an
[interrupted warmup](collect.md#interpret-an-interrupted-warmup) or a failed
first timed call. It provides no timing or correctness result. Preserve
interrupted and failed observations. Never drop a slow pair or replace a
failed run. See [decision rules](decision-rules.md).

A [collection interrupted at a batch boundary](collect.md#check-for-interruptions)
can leave a diagnostic file with an extra `interrupted` field. This file
is invalid for v1 review. Never remove the field to reuse the observations.

A matching fingerprint binds the evidence to the supplied plan. It cannot
establish when the plan was written, authenticate the collector or prove
a fresh experiment actually ran. Review the reference, collection code
and machine conditions before relying on a result.

## What to share with a reviewer

Send the plan and observations with a short note in the change description.
For the ledger example, a reviewer should be able to trace each claim below.

| Question | Example answer |
| --- | --- |
| What changed? | The indexed implementation replaces one scan per account with one pass over the ledger. Include the reviewed revision of both source files. |
| What was timed? | Aggregation of 10,000 synthetic transactions. Generation, hashing and file writes were excluded. |
| What protects correctness? | The reference groups sorted transactions independently. Each observation covers the processed count and a digest of all sorted account balances in cents. |
| Why this target? | The demo illustrates a strict 20% cutoff. For a real change, explain the workload budget or cost that makes your threshold meaningful. |
| How was the result repeated? | Four new pairs in the same process after another warmup. State the runtime, machine class, known load changes and any interruptions. |

Use a trusted link to the exact collector and reference revision, even if
the two input files travel separately. Remove sensitive details before
sharing. When a digest differs, inspect the first affected run locally
and compare its outputs to the reference. The verifier has no raw balances.
