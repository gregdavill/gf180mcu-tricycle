# 0043. PSM programs send their opcode bit-reversed through X

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The programs shift the data out MSB first from OSR on IO0, but the opcode is loaded with `set x <value>`, and `mov osr, ::x` reverses the bits when moving to OSR; the address word was saved in ISR (`mov isr, osr`) before OSR is reused for the opcode.

## Decision

The opcode is loaded bit-reversed into X: 0x03 as 0xC0 (flash read), 0xEB as 0xD7 (PSRAM quad read), 0x38 as 0x1C (PSRAM quad write); `mov osr, ::x` restores the bit order so the opcode goes out MSB first on IO0 (OSR then takes the saved address from ISR).

## Consequences

Changing an opcode needs its reversed value in `set x`.

## Source

fw/psm/flash.s (rd), fw/psm/psram.s (rd, wr)
