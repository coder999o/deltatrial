"""Keep the example CLI available directly from a source checkout."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deltatrial.demo import CANDIDATES, collect


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--candidate", required=True, choices=CANDIDATES)
    parser.add_argument("--out", type=Path, required=True, help="New directory in an existing parent")
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument("--initial-only", action="store_true", help="Omit the confirmation phase")
    phase.add_argument("--confirm-from", type=Path, metavar="DIR",
                       help="Run only the confirmation phase for an eligible initial batch")
    args = parser.parse_args()
    try:
        collect(args.out, args.candidate, args.initial_only, confirm_from=args.confirm_from)
    except ValueError as exc:
        parser.error(str(exc))
    except FileExistsError:
        parser.error("output exists, choose a new directory")
    except OSError as exc:
        locations = "confirmation source and output parent" if args.confirm_from else "output parent"
        sys.exit(f"Collection failed ({exc.strerror}). Check the {locations} and permissions.")
    print(f"Collected plan.json and evidence.json in {args.out}")


if __name__ == "__main__":
    main()
