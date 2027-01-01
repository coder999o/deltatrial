# Contributing

## First-run feedback

Tried the [ledger demo](README.md#save-and-review-one-run)? You can
[open a public issue](https://github.com/coder999o/deltatrial/issues/new)
in English, even if everything worked. A few sentences are enough.

- Which step did you reach, and roughly how long did it take?
- What did the report tell you about the two candidates?
- Where, if anywhere, did you get stuck? What did you expect instead?

Describe the bundled example in your own words. Leave out files, logs,
paths, digests and personal details. For sensitive issues, follow the
[security policy](SECURITY.md).

## Code and documentation changes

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
