# Phase 3b replacement TEST freeze

## Status

The original TEST split is **contaminated**. Its ground truth was viewed during DEV work and it
must not be described as sealed or used for confirmation, regardless of whether the runner opens
it. The current Phase 3b work is DEV-only.

## Replacement procedure

Before any confirmation claim, a maintainer who did not tune the retrieval systems must:

1. generate a new `phase3b-test-v2` split from new, recorded seeds and keep its ground truth out
   of the development checkout;
2. publish only the document inputs, schema, counts, and SHA-256 commitment needed to register
   the split—never answers or answer regions;
3. freeze the query generator, retrieval-unit definition, model revisions, criteria, lockfile,
   and code revision in a signed `freeze-v2` tag;
4. run the confirmation evaluation once from that tag and publish all failures and unavailable
   systems; an infrastructure failure may be rerun only with the failed attempt preserved; and
5. rotate to another unseen split if any ground truth is inspected before the frozen run.

The DEV loader rejects every payload whose split is not exactly `dev`; unit tests exercise this
boundary with a synthetic replacement-TEST payload. A future TEST runner must be a separate entry
point that verifies the registered commitment and freeze tag before loading answers.
