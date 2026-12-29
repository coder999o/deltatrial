"""Shared argument handling for review and collection commands."""

import argparse


class StoreOnce(argparse.Action):
    """Reject a repeated value option instead of silently taking the last one."""

    def __call__(self, parser, namespace, values, option_string=None):
        # All value options start at None. Zero and empty strings are supplied values.
        if getattr(namespace, self.dest, None) is not None:
            raise argparse.ArgumentError(self, "supply this option only once")
        setattr(namespace, self.dest, values)
