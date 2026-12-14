# 0132. Releases are versioned by silicon revision, with semver for docs and firmware

Status: Accepted (2026-12-14)

## Context

Once the mask set is made, the RTL and GDS of that silicon cannot change, but the documents, errata, firmware and examples for it keep changing. A release must say which silicon it describes and how far its software and documents moved since. The repository also carries the wafer.space template's tags (0.0.0 to 1.6.3, no prefix), which must not be confused with ours.

## Decision

- Tags are vMAJOR.MINOR.PATCH, signed, on main.
- MAJOR is the silicon revision (the mask set). v1 is the first tape-out. Any change to RTL or GDS needs new silicon and starts a new MAJOR.
- MINOR: additions that leave the hardware alone: firmware and SDK features, examples, document chapters, tools.
- PATCH: errata, document corrections, firmware and example bug fixes.
- Candidates before submission are vX.0.0-rc.N. vX.0.0 is the design submitted for fabrication.
- The GDS of every vX.Y.Z is the one released with vX.0.0; each release carries tricycle-<version>-chip_top.gds.sha256, the SHA-256 of the uncompressed GDS, so the claim can be checked.
- make release builds dist/<VERSION>/: final/ as tar.gz, chip_top.gds.gz and chip_top.gds.sha256, the specification and TRM PDFs, SHA256SUMS of the release files. The documents print VERSION as their revision; it defaults to git describe --match 'v[0-9]*', so the template's tags are ignored.

## Consequences

A post-tape-out RTL fix waits for the next MAJOR, and the errata of the current one describe the bug. The release notes of a vX.0.0 record the harden run and its sign-off figures.

## Source

Makefile (VERSION, DOCS_REV, release), .gitignore (dist/)
