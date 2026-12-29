# Contributing

Run `python3 -m unittest discover -v` from the repository root with
Python 3.11 or newer. Tests run locally with the standard library.
Try the [ledger example](examples/batch-processing/) in a fresh directory.

The [test workflow](.github/workflows/tests.yml) runs the same suite on
pushes to the public repository's `main` branch. It covers Python 3.11 and
3.14 on Linux, 3.12 on Intel macOS and 3.13 on Windows. For a pull request,
include the Python version, operating system, architecture and local test
results. If you use Apple silicon, run the suite with a native interpreter
to complement the Intel job.

For a change to the decision policy, include the smallest plan and
measurements that demonstrate the old and intended outcomes. Test both
sides of the boundary, including an incomplete run. Document any effects
on existing reports and exit codes. Keep machine timings out of assertions.

For new examples, use synthetic data and an independent reference. Show a
plausible incorrect optimization alongside the valid one. Explain timing
boundaries and which business properties are checked.

Write contributions in English. Update both README files when changing
the quick start. Remove private data and local paths before sharing artifacts.
