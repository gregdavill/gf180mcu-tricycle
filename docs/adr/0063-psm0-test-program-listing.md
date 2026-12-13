# 0063. PSM0 test program listing

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The test loads machine words into PSM0. Their source in src/psm assembler syntax was: .wrap_target set pins, 0x101          ; pins 0 and 8 high (SET_BASE 0, SET_COUNT 9) set pins, 0 shift in pins w16 x1     ; IN_BASE 0, IN_LEFT: pins 15-0 into ISR[15:0] push irq set 0 .wrap PSM_SET_PINDIRS (0x5000_0501) is "set pindirs, 0x101". PSM0 pin n is pad 30 + n (GPIO A 30-31, B 0-13). Pins 0 and 8 are outputs, so the expected pattern masks 0x0101.

## Decision

The program toggles two output pins, samples 16 pins into the input shift register, pushes it and raises irq 0; the RX FIFO fills at 128 pushes and the PSM stalls in push.

## Consequences

Changing the words requires re-deriving them from this listing; the expected-pattern mask and the SET_COUNT 9 / WIDE 16 register values in the test depend on it.

## Source

cocotb/chip_top_tb.py (test using PSM_SET_PINDIRS and the PSM0 program words)
