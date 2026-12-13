# 0037. M-extension emulation frame and the t0 hand-over

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The handler must not use RAM of its own and gets control with all registers as at the trap except t0 (in mscratch). It needs working registers and cannot move sp.

## Decision

It saves ra, t0-t2, s0, a0-a5 in a 64-byte frame at sp - 64, slot n at sp - 64 + 4n for register xn. Slot 0 holds the 32-bit instruction (read as two halfwords, so a 2-byte aligned instruction works), slot 2 a flag (1 = not an M instruction, 0 = emulated; set before the checks, cleared once the result is written), slots 3 and 4 the operands x and y. W_MASK (0x0000FDE2) marks the registers that are in the frame (x1, x5-x8, x10-x15); the others are read and written in the core's register file in its SRAM at RF_X0 (0x1FC) - 4n with the bytes reversed (tm_bswap). The saved t0 (slot 5) is returned through mscratch at the end (rd may be t0, so the result is written first, then the old or new t0 is put back in mscratch and loaded from there with the final `csrr t0, mscratch`). On the fallback path `tm_fallback` jumps to (mtvec & ~3) + 12 with t0 still in mscratch.

## Consequences

Sp must have 64 free bytes below it whenever an M instruction can execute. Programs must not use mscratch (TRM). Changing W_MASK, RF_X0 or the slot numbers needs the offsets in `rom_trap_m` and `tm_out` to change together.

## Source

fw/boot/rom_rt.S (rom_trap_m, tm_regaddr, tm_getreg, tm_rd, W_MASK)
