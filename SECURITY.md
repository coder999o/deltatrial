# Security

Review evidence using a trusted copy of DeltaTrial. Python imports local
modules, so running a command inside an untrusted checkout can execute its
code. The example collector runs Python functions and requires separate
review. Use synthetic data and a trusted output directory.

Treat plans, run IDs and digests as potentially sensitive. A digest can
reveal whether a guessed input matches. Do not share private workloads,
secrets or machine identifiers.

Report sensitive issues privately to the maintainer via a private channel
agreed with [@coder999o](https://github.com/coder999o). If none is available,
request one without including sensitive details in a public issue.
