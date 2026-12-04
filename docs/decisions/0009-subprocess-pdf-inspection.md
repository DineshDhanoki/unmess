# ADR 0009: Inspect untrusted PDFs in a bounded subprocess

- Status: Accepted
- Date: 2026-12-04

## Context

Local-first processing prevents remote disclosure but does not make a PDF trustworthy. Merely
opening a malformed or extreme document inside an API or long-lived worker can consume time and
memory before routing limits are considered. The Phase 4 service does not yet exist, so its parser
process boundary cannot be implemented honestly in this slice.

## Decision

Require a reusable pre-ingest inspection boundary. A short-lived Python subprocess validates a
regular non-symlink file, PDF signature, byte size, encryption state, page count, finite positive
page geometry, per-page rendered-pixel estimate, and total rendered-pixel estimate. It computes the
source SHA-256 and returns only bounded metadata. The parent enforces a wall-clock timeout and maps
all failures to typed messages that omit source paths and content. Offline model environment flags
are forced in the child.

## Consequences

Malformed and obviously excessive inputs can be rejected before API/worker parsing, and a hung
inspection process can be terminated. Subprocess startup adds a small unmeasured cost. This is not
a malware sandbox, does not impose a portable hard memory limit, and does not yet isolate Docling,
PyMuPDF extraction, or VLM rendering after inspection. Phase 4 must copy accepted input into managed
storage, verify the recorded hash to close the check/use gap, and run parser work under its own
CPU/memory/time/cancellation boundary.
