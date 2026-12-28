"""Read two local documents and write a review to standard output."""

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
        epilog="Exit 0: VERIFIED. Exit 1: other decision. Exit 2: invalid input.",
    )
    parser.add_argument("action", choices=("verify", "report"),
                        help="verify defaults to JSON, report to Markdown")
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--format", choices=("json", "markdown"))
    args = parser.parse_args()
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
