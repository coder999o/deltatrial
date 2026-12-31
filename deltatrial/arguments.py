"""Shared argument handling for review and collection commands."""

import argparse


class StoreOnce(argparse.Action):
    """Reject a repeated value option instead of silently taking the last one."""

    def __call__(self, parser, namespace, values, option_string=None):
        # All value options start at None. Zero and empty strings are supplied values.
        if getattr(namespace, self.dest, None) is not None:
            raise argparse.ArgumentError(self, "supply this option only once")
        setattr(namespace, self.dest, values)


def parse_collection_args(argv: list[str] | None = None) -> dict:
    """Parse a benchmark script's arguments into keyword arguments for collect.

    Omit argv to use the command line, or pass arguments without the script
    name. Help and usage errors exit before collection. The collector checks
    the saved batch and call budget against the plan.
    """
    parser = argparse.ArgumentParser(
        description="Collect paired observations for this benchmark. By default run both phases.",
        allow_abbrev=False,
    )
    parser.add_argument("--out", action=StoreOnce, required=True, metavar="DIR",
                        help="New output directory under an existing parent")
    parser.add_argument("--max-calls", action=StoreOnce, type=int, metavar="N",
                        help="Cap calls including warmups (no extra limit by default)")
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument("--initial-only", action="store_true", help="Run only the initial phase")
    phase.add_argument("--confirm-from", action=StoreOnce, metavar="DIR",
                       help="Run confirmation using an eligible initial batch")
    args = parser.parse_args(argv)
    if not args.out or args.confirm_from == "":
        parser.error("directory paths cannot be empty")
    if args.max_calls is not None and args.max_calls < 0:
        parser.error("--max-calls must be nonnegative")
    return vars(args)
