# Faster, but wrong

Two single-pass implementations process the same 10,000 transactions.
Both produce 100 account balances totaling −10,590 cents. One credits
account 0 with 1,372 cents when its balance should be −2,385 cents.

Run `python3 -m deltatrial demo` from the repository root for a temporary
comparison. Follow the steps below to keep the evidence for review.

## Catch the error

From the repository root with Python 3.11 or newer, run these commands in
a shell. Choose a fresh directory under a trusted, existing parent for
each collection. The collector refuses to overwrite previous runs.
To [limit workload calls](../../docs/collect.md#limit-workload-calls), add
`--max-calls 24` to the collector command for both phases or `--max-calls 12`
for a single phase. These totals include warmups.

```sh
mkdir -p .trials &&
python3 examples/batch-processing/collect.py --candidate wrong --out .trials/wrong &&
python3 -m deltatrial report --plan .trials/wrong/plan.json --evidence .trials/wrong/evidence.json
```

Expect `REJECTED` and exit code 1. The faulty implementation shifts account
IDs by one. The record count and grand total conceal the error. Comparing
the digest of all sorted account and balance pairs catches it.

## Test the fix

```sh
python3 examples/batch-processing/collect.py --candidate indexed --out .trials/indexed &&
python3 -m deltatrial report --plan .trials/indexed/plan.json --evidence .trials/indexed/evidence.json
```

The baseline scans the ledger once per account. The indexed version adds
each transaction directly to its account. Look for `VERIFIED` (exit 0)
if every timed pair meets the 20% reduction target. Actual times vary.

## Review before confirmation

To split the two phases, start with a fresh directory under `.trials`.
The first report exits with code 1 even when it says `ELIGIBLE`.

```sh
mkdir -p .trials &&
python3 examples/batch-processing/collect.py --candidate indexed --initial-only --out .trials/first &&
python3 -m deltatrial report --plan .trials/first/plan.json --evidence .trials/first/evidence.json
```

If the decision is `ELIGIBLE`, keep the same runtime and workload and
measure only the confirmation batch in a new process.

```sh
python3 examples/batch-processing/collect.py --candidate indexed --confirm-from .trials/first --out .trials/combined &&
python3 -m deltatrial report --plan .trials/combined/plan.json --evidence .trials/combined/evidence.json
```

The combined evidence includes the original observations. The source
directory stays unchanged. Keep both directories for review.

## What gets measured

[ledger.py](../../deltatrial/ledger.py) generates deterministic integer amounts. The independent
reference sorts and groups transactions before either implementation runs.
The [shared collector](../../deltatrial/collect.py) writes the plan first, then measures aggregation
with a monotonic nanosecond timer. Data generation, output checks and file
writes are outside the timer.

Each phase warms up both implementations twice and measures four pairs
in AB, BA, AB, BA order. By default, confirmation uses fresh calls in the
same process on the same input. It tests repeatability on this machine and workload.
The environment digest covers OS, release, architecture and Python runtime.
It cannot detect a competing workload or prove machine identity.

## Adapt the example

For a separate project, start with the [Python collector guide](../../docs/collect.md).
To modify the ledger workload itself, follow these steps.

1. Replace the generator and the two functions under test in [ledger.py](../../deltatrial/ledger.py).
   Pass immutable input and return the actual number of processed records and
   the output. Keep counts and version labels meaningful.
2. Supply an independent reference. Adapt [`encode_balances`](../../deltatrial/demo.py) to include every
   result field that matters, with consistent ordering and units.
3. Review `make_plan` before collecting. Choose the threshold, number of
   pairs and timing boundary for your workload. Update the evaluator ID if
   you change the output encoding. The example versions include a digest
   of the ledger source.
4. Share both files with the reviewer. See the
   [experiment format](../../docs/experiment-format.md) for the evidence
   required to reproduce the decision.
