"""Compare two ways to deduplicate event IDs in first-seen order."""

import argparse
import json
from pathlib import Path

from deltatrial.arguments import StoreOnce
from deltatrial.collect import build_plan, collect

# A stride coprime to 200 visits each ID once, in a different order from sorted().
EXPECTED = tuple((11 + 37 * i) % 200 for i in range(200))
EVENTS = EXPECTED * 10


def encode(ids):
    return json.dumps(ids, separators=(",", ":")).encode("ascii")


def scan():
    unique = []
    processed = 0
    for event in EVENTS:
        if event not in unique:
            unique.append(event)
        processed += 1
    return processed, unique


def indexed():
    unique = {}
    processed = 0
    for event in EVENTS:
        unique[event] = None
        processed += 1
    return processed, list(unique)


def reversed_ids():
    processed, ids = indexed()
    ids.reverse()
    return processed, ids


def diagnose(candidate):
    """Check a fresh local result outside the benchmark, without saving it."""
    count, actual = candidate()
    if count != len(EVENTS):
        print(f"Processed {count} events, expected {len(EVENTS)}.")
        return 1
    if len(actual) != len(EXPECTED):
        print(f"Returned {len(actual)} IDs, expected {len(EXPECTED)}.")
        return 1
    for index, (got, expected) in enumerate(zip(actual, EXPECTED)):
        if got != expected:
            print(f"First mismatch at index {index}: expected {expected}, got {got}.")
            return 1
    print(f"All {len(actual)} IDs match in order across {count} events.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", action=StoreOnce, metavar="DIR", help="Save evidence in a new directory")
    mode.add_argument("--diagnose", action="store_true", help="Check one untimed candidate call")
    parser.add_argument("--reverse", action="store_true", help="Try a candidate with the wrong order")
    parser.add_argument("--max-calls", action=StoreOnce, type=int, metavar="N",
                        help="Limit total baseline and candidate calls, including warmups")
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument("--initial-only", action="store_true", help="Save just the initial batch")
    phase.add_argument("--confirm-from", action=StoreOnce, metavar="DIR", help="Confirm a saved eligible batch")
    args = parser.parse_args()
    candidate = reversed_ids if args.reverse else indexed
    if args.diagnose:
        if args.initial_only or args.confirm_from is not None or args.max_calls is not None:
            parser.error("phase options and --max-calls require --out")
        return diagnose(candidate)

    if not args.out:
        parser.error("output directory cannot be empty")
    try:
        source = Path(__file__).read_bytes()
    except OSError:
        parser.error("cannot read the event collector source")
    plan = build_plan(
        source_bytes=source,
        name="event-order", baseline="list-v1",
        candidate="reverse-v1" if args.reverse else "dict-v1",
        dataset_bytes=encode(EVENTS), reference_bytes=encode(EXPECTED),
        records=len(EVENTS), evaluator="ordered-ids-v1",
        timing="deduplicate-and-materialize", min_improvement_bps=2000,
    )
    try:
        collect(plan, baseline=scan, candidate=candidate, encode=encode, out=args.out,
                initial_only=args.initial_only, confirm_from=args.confirm_from, max_calls=args.max_calls)
    except FileExistsError:
        parser.error("output exists, choose a new directory")
    except OSError:
        parser.error("check the output parent, confirmation source and permissions")
    except ValueError as exc:
        parser.error(str(exc))
    print("Saved plan.json and evidence.json. Review them with deltatrial report.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
