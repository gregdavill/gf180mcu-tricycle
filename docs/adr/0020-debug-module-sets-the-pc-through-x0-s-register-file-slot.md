# 0020. Debug module sets the pc through x0's register file slot

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Dpc reads the halted hart's fetch address. Moving the pc (a dpc write, or returning after the program buffer) must reach any 32-bit target without clobbering a register. Program buffer is 2 words plus an implicit ebreak, 32-bit instructions only. SERV decodes MISC-MEM (fence, fence.i) like a load, a data access at x0 + imm, which may never complete.

## Decision

The target is written into x0's slot in the register file (the hart never writes it, x0 reads 0) and the DM injects "jalr x0, 0(x0)" with hart_x0real set, so that this one instruction reads x0 from its slot. Without hart_x0real the same jalr moves the hart to 0. Program buffer execution: the pc is kept in x0's slot, the hart is moved to 0 (same jalr, hart_x0real clear) and runs the words at 0 and 4, so it must end at 4 x words (ebreak or c.ebreak is the end; otherwise it trapped: cmderr 3), then the saved pc is restored the same way. fence and fence.i words are decoded when written and skipped. Injected beats: the relay comes from constants, two beats if split, as the hart's aligner expects; program buffer words and jal run at 0 and 4.

## Consequences

X0's slot must never be written by the hart. hart_x0real must be set only for the single restoring jalr. Program buffer words are decoded (end, fence) at write time, so the decode depends on the progbuf register write path.

## Source

src/debug/dbg_dm.sv (dbg_dm; X_SLOT, X_GOTO, X_PB*, hart_x0real, program buffer decode)
