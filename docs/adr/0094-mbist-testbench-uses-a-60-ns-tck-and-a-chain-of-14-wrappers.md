# 0094. MBIST testbench uses a 60 ns TCK and a chain of 14 wrappers

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The IEEE 1500 chain of src/chip_core.sv has 14 wrappers in chip order with the same sizes, instance IDs, COLMUX / ROW_LSB and P2_CLK_MUX = 0. The cJTAG bridge is left out: TCK, TMS and TDI are driven directly. clk is 20 ns, TCK is 60 ns (3 clk periods) so that both clocks fit in one figure; clk rises at 5 + 20k ns, TCK at 95 + 60k ns, TMS/TDI change on the falling edge, TCK rises 30 ns later. A stuck-at-1 cell (address 1, bit 0) is rewritten just after every clock edge. Scan vectors hold position 0 (next to TDI) in the top bits and position N-1 (next to TDO) in the low bits, which shift first. IMEM macros use suffix _m2 and the FIFOs _m1. The run checks the results and prints the cycle counts.

## Decision

Keep the chain identical to the chip's and compress TCK to 3 clks.

## Consequences

Adding or reordering MBIST wrappers in chip_core.sv changes the chain length and the bit ranges in gen_mbist.py (cuts of bits 3-39, 6-191, 3-38, 8-529).

## Source

docs/wave/mbist_tb.sv, docs/wave/gen_mbist.py
