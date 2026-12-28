"""Review local performance evidence or run the built-in ledger demo."""

import argparse
import json
import sys
from pathlib import Path

from .decision import review
from .report import markdown
from .validation import Invalid, read_json


def main():
    parser = argparse.ArgumentParser(
        prog="deltatrial", description=__doc__, allow_abbrev=False,
        epilog="Exit 0: verified or demo completed. Exit 1: other review decision. "
               "Exit 2: invalid input or demo failure.",
    )
    parser.add_argument("action", choices=("verify", "report", "demo"),
                        help="verify outputs JSON, report outputs Markdown, demo runs both ledger candidates")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--format", choices=("json", "markdown"))
    args = parser.parse_args()
    if args.action == "demo":
        if any((args.plan, args.evidence, args.format)):
            parser.error("demo does not accept input files or format options")
        from .demo import run_demo

        try:
            summary = run_demo()
        except (Invalid, OSError) as exc:
            reason = str(exc) if isinstance(exc, Invalid) else "cannot access temporary files"
            print(f"Demo failed: {reason}", file=sys.stderr)
            return 2
        print(summary)
        return 0
    if not args.plan or not args.evidence:
        parser.error("review requires --plan and --evidence")
    try:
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
