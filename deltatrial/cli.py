"""Review local performance evidence or run the built-in ledger demo."""

import argparse
import json
import stat
import sys
from pathlib import Path

from .decision import review
from .report import markdown
from .validation import Invalid, read_json


def _path(value):
    # Path("") means ".", which might silently review a different trial.
    if not value:
        raise argparse.ArgumentTypeError("path cannot be empty")
    return Path(value)


def main():
    parser = argparse.ArgumentParser(
        prog="deltatrial", description=__doc__, allow_abbrev=False,
        epilog="Exit 0: verified or demo completed. Exit 1: other review decision. "
               "Exit 2: invalid input or demo failure.",
    )
    parser.add_argument("action", choices=("verify", "report", "demo"),
                        help="verify outputs JSON, report outputs Markdown, demo runs both ledger candidates")
    parser.add_argument("directory", nargs="?", type=_path,
                        help="review a directory containing plan.json and evidence.json")
    parser.add_argument("--plan", type=_path, help="explicit review plan path")
    parser.add_argument("--evidence", type=_path, help="explicit review evidence path")
    parser.add_argument("--out", type=_path, help="save demo candidates in a new directory")
    parser.add_argument("--format", choices=("json", "markdown"))
    args = parser.parse_intermixed_args()
    if args.action == "demo":
        if any((args.directory, args.plan, args.evidence, args.format)):
            parser.error("demo does not accept input files or format options")
        from .demo import run_demo

        try:
            summary = run_demo(args.out)
        except FileExistsError:
            parser.error("demo output exists, choose a new directory")
        except (ValueError, OSError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "cannot access demo files"
            print(f"Demo failed: {reason}", file=sys.stderr)
            return 2
        print(summary)
        return 0
    if args.out is not None:
        parser.error("--out is only available for demo")
    if args.directory is not None:
        if args.plan or args.evidence:
            parser.error("use a directory or explicit files, not both")
        args.plan = args.directory / "plan.json"
        args.evidence = args.directory / "evidence.json"
    elif not args.plan or not args.evidence:
        parser.error("review requires a directory or both --plan and --evidence")
    try:
        if args.directory and not stat.S_ISDIR(args.directory.lstat().st_mode):
            raise Invalid("expected a directory without a final symlink")
        result = review(read_json(args.plan), read_json(args.evidence))
    except (Invalid, OSError) as exc:
        reason = str(exc) if isinstance(exc, Invalid) else "cannot read experiment files"
        print(f"INVALID: {reason}", file=sys.stderr)
        return 2
    output = args.format or ("json" if args.action == "verify" else "markdown")
    text = json.dumps(result, indent=2) if output == "json" else markdown(result)
    if output == "markdown" and sys.stdout.encoding:
        try:
            text.encode(sys.stdout.encoding)
        except UnicodeEncodeError:
            text = text.replace("·", "-").replace("—", "N/A")
    print(text)
    return 0 if result["decision"] == "VERIFIED" else 1
