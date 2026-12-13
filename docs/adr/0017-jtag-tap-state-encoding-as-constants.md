# 0017. JTAG TAP: state encoding as constants

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The next-state table is written with ternaries.

## Decision

TAP states are plain constants rather than an enum so the ternaries in the next-state table need no casts.

## Consequences

None beyond keeping the constants untyped.

## Source

src/jtag/jtag_tap.sv (TLR..UP_IR localparams)
