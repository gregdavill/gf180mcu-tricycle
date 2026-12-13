# 0064. Debug-module test details that depend on the core and the firmware

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

X31 is the register used to check an abstract register write because upstream servile zeroed x31. In the program-buffer trap test (misaligned load: cmderr 3, pc kept) mtvec is out of jal range of the pc, so the restore code relays through address 0. The C M-extension test (traps for M instructions, results at GRAM word OUT + 5 i: x*y, x/y, x%y, unsigned x/y, unsigned x%y; count at word OUT - 1; the last two only with N > 4) builds the SRAM version with N = 1, and that version must fit in 368 bytes (0x170) together with its stack and the routines, 126 bytes of which are the routines. In the ROM M-emulation test, cores 0 and 2 run from SRAM (core 0 the pairs, core 2 the special cases and then, once cores 0 and 1 are done and the ROM is uncontended, the timings) because SRAM is too small for everything with the 64-byte trap frame; core 1 runs everything from flash. The SBA test reads PSM0 RXF to see sbbusy and sbbusyerror on an access that waits for the PSM window timeout (4095 clks, then sberror 7); STREAM resets to 3 (the memory bridge owns both FIFOs), and an RXF read then returns 0 at once, so the test writes STREAM = 0 first.

## Decision

Those assignments and sizes are fixed by the SRAM budget (0x170 bytes, fw/link/sram.ld). test_sba takes PSM0's FIFOs for the bus (STREAM = 0) before the blocking RXF read.

## Consequences

A larger stack, trap frame or routine growth breaks the N = 1 build; a different split of the ROM-emulation work needs the ROM to be uncontended for the timing measurement.

## Source

cocotb/chip_top_tb.py (debug register test around write_reg GPR + 31; program-buffer trap test; ROM M-emulation test; M-extension C test; core-SRAM size; test_sba PSM0 STREAM write)
