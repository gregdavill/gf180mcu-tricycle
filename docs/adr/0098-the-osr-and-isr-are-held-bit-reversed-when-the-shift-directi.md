# 0098. The OSR and ISR are held bit-reversed when the shift direction is right

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

SHIFT supports legal widths 1, 2, 4 and WIDE (8, 16, 32) in both directions (OUT_LEFT, IN_LEFT).

## Decision

The OSR and ISR always shift left by a legal width. When the configured direction is right (LSB first) they are held bit-reversed, and their readers and writers (TX pull, RX push, MOV, DBG_OSR, DBG_ISR) reverse them. In MOV the held-reversed ISR/OSR source and destination views and the bit-reverse operation combine into one reversal (mrev), because bit reversal commutes with invert and byte swap.

## Consequences

Every new reader or writer of osr_q or isr_q must apply the reversal when out_left/in_left is 0. Changing SHIFTCTRL direction while running is not possible because the register is locked (L).

## Source

Src/psm/psm_core.sv (osr_q, isr_q, r_isr, MOV execution, dbg_osr/dbg_isr), src/psm/psm_pkg.sv (shl, top, bitrev)
