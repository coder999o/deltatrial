# Changelog

## 0.1.0 (unreleased)

- Review paired elapsed times and independent correctness evidence offline.
- Export JSON or Markdown with per-pair measurements and decision reasons.
- Try the ledger example and the optional Codex review skill.
- Keep Markdown reports readable on ASCII output streams.
- Compare two real ledger implementations offline with `python3 -m deltatrial demo`.
- Collect paired evidence from trusted Python functions with `deltatrial.collect.collect`.
- Confirm a saved eligible batch without repeating its initial measurements.
- Save both demo trials with `demo --out DIR` and review saved directories with `report DIR` or `verify DIR`.
- Build a validated v1 plan from input and reference bytes with `deltatrial.collect.build_plan`, including a runtime fingerprint.
- Reject empty confirmation paths so a missing directory name cannot select an unrelated trial in the working directory.
- Keep failed confirmation warmups from making partial evidence look eligible for another confirmation.
- Run the event-order example, diagnose a reversed result and confirm a saved batch without editing the script.
- Compare a combined trial against the first batch you kept with `verify --initial DIR` or `report --initial DIR`.
- Set `max_calls` in Python or `--max-calls` in either example collector to refuse a schedule over budget before running it.
- Reject repeated options that take a value so a second argument cannot silently replace the evidence, candidate or output directory.
- Reject iterator outputs from measured Python calls so work deferred to the encoder cannot earn a speedup.
- Show the exact gap in nanoseconds for missed speed targets in Markdown reports.
- Pass `source_bytes` to `build_plan` to track a source snapshot. The event example now requires the same script bytes for confirmation.
- Build a plan from large inputs with `dataset_chunks`. Identical bytes produce the same plan regardless of chunk size.
- Reject async iterators, awaitables and futures returned as measured outputs so the encoder cannot finish the work outside the timer.
- Guide Codex reviewers to compare combined trials with the original first batch when available.
- Identify changed plan fields and the first differing initial run when checking a saved batch.
- Include selected runtime settings in the environment fingerprint with `build_plan(environment_bytes=...)`.
- Hash large reference and output encodings incrementally with `reference_chunks` and `encode_chunks`.
- Use `parse_collection_args` in your own Python script to select the output directory, phase and call limit.
- Locate the first differing byte in fresh output encodings with `deltatrial.diagnose.first_differing_byte`.
- Compare median baseline and candidate times across batches in Markdown reports.
- Prevent interrupted collection at a batch boundary from producing a verified or reusable trial.
