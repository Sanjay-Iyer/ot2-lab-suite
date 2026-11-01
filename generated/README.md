# Generated protocol outputs

Builders and runners use `protocols/current/`. Its directory depth deliberately
matches the former `src/protocols/generated/` location, preserving an existing
standard-protocol custom-labware fallback without modifying method bytes.

Thirty-two existing compatibility snapshots remain tracked here so fresh
checkouts and existing manual defaults retain their artifacts. Their bytes are
unchanged; they are not promoted as newly physically validated protocols.
Timestamped `*_run_*` outputs are ignored by Git. A rebuilt tracked file shows as
a change to review, because a snapshot holds its last build rather than the current
YAML. Authoritative methods remain under `src/protocols/`; three handwritten checks
are now in `src/protocols/checks/`.

The 394 old timestamped protocols and one obsolete combined host/robot artifact
are preserved in the private external C4 archive. Its manifest retains original
paths, checksums, relocation destinations and associations with historical logs.
Old logs and simulation records were not rewritten. Restore selected members
to a new directory and verify their hashes; do not overwrite a newer artifact.
