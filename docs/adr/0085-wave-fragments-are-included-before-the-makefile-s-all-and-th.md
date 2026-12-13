# 0085. Wave fragments are included before the Makefile's `all` and the JSON outputs are committed

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Each block has a fragment <block>.mk that adds its WaveJSON outputs to WAVES and gives the rules: simulate a waveform source into build/*.vcd, then sample it with a Python script using v2w.py into <name>.json. The fragments are included before the Makefile's `all` target is defined, so the first rule in a fragment would become the default goal.

## Decision

The JSON files are committed. After an RTL change run `make waves` from the project root to regenerate them. The Makefile and the fragments that include rules before `all` set `.DEFAULT_GOAL := all`, so fragment rules never become the default goal.

## Consequences

A new fragment whose rules precede `all` needs the same `.DEFAULT_GOAL := all` line. Committed JSON goes stale silently if `make waves` is not re-run after an RTL change that alters a figure.

## Source

docs/wave/Makefile, docs/wave/io.mk, mbist.mk, psm.mk, psm_extmem.mk (WAVES, .DEFAULT_GOAL)
