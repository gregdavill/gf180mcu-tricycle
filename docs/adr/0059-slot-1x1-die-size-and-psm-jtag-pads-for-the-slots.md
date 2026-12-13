# 0059. Slot 1x1 die size, and PSM/jtag pads for the slots

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The 1x1 slot is 3880 um x 5070 um including 26 um for the sealring on all sides.

## Decision

DIE_AREA [0 0 3932 5122].

## Consequences

Other slots' DIE_AREA values follow the same 26 um sealring allowance.

## Source

librelane/slots/slot_1x1.yaml (DIE_AREA)
