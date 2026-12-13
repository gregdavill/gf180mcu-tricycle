# 0087. The processor/CLIC testbench copies chip_core's interrupt serialiser and reset-time logic

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The interrupt sources reach the CLIC as in src/chip_core.sv: a snapshot every 32 clks, shifted out one source per clk (irq_ser, irq_sof). The logic in the testbench is a copy of chip_core's. The program enables CLIC source 5 and makes one peripheral load and store; the testbench then raises source 5 and the handler claims it through NEXT and clears it in the peripheral. Target word 0 holds the level of source 5 and reads and writes take 1 clk.

## Decision

Keep the copy so the figure shows the real snapshot-and-rotate timing (index 0 to 6 for bit 5, claim on index 31) instead of a made-up one.

## Consequences

A change to the interrupt serialiser in chip_core.sv must be mirrored in core_tb.sv, and the slot positions in gen_core.py (rotation, claim, complete windows) re-checked.

## Source

docs/wave/core_tb.sv (irq_ser, irq_sof, src5), docs/wave/gen_core.py
