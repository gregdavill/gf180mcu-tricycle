# 0123. The TCK gate is a latch plus AND built from library cells that must not be restructured

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The gf180mcu_as_sc_mcu7t3v3 library has no integrated clock-gate cell.

## Decision

Cjtag_icg is gclk = clk & latch(en), the latch transparent while clk is low (dlxtn_2) followed by an and2_2; this is the same function as an integrated latch-posedge gate. With GF180_CELLS defined the cells are instantiated directly and kept dont_touch in P&R; otherwise a behavioural model with the same function is used. STA needs a clock-gating setup/hold check on the and2 latch input.

## Consequences

If the cells are not dont_touch, synthesis or P&R can restructure the gate and create glitches on TCK. Without the gating check the enable path to the latch is not timed.

## Source

Src/cjtag/cjtag_cells.sv (cjtag_icg)
