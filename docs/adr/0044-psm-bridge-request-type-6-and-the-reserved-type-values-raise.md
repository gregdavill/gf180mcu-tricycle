# 0044. PSM bridge request type 6 and the reserved TYPE values raise IRQ flag 7

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The dispatch table has 16 entries ({SEQ, TYPE}). Entries 6, 14 and 15 (TYPE 6, and SEQ with TYPE 6 and 7) are not used by the bridge.

## Decision

They jump to `bad`: `irq set 7` raises PSM IRQ flag 7 and `jmp csh side(cs=1)` drops the request and releases CS (Y = 0).

## Consequences

Software can detect an unexpected request type by IRQ flag 7 of the PSM. In flash.s the write types 1-4 and 9-12 go to `wdrop`, not to `bad`.

## Source

fw/psm/flash.s, fw/psm/psram.s (bad)
