# 0007. I/O cells: registered pad signals, DDR only for PSM pins, static pad controls

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

GPIO pads go through I/O cells with registered output, output enable and input at the pad. Usage reference: https://gf180mcu-pdk.readthedocs.io/en/latest/IPs/IO/gf180mcu_fd_io/digital.html

## Decision

The cells are DDR capable. GPIO drives single data rate (o_fall = o_rise). PSM pins (ALT mode) drive the cells directly and use both halves of the clock: PSM0 pin n is pad 30 + n, PSM1 pin n is pad 2 + n. Pad controls (pull, slew, Schmitt) are static configuration, not registered at the pad. The input buffer follows the registered output enable (bidir_ie = ~bidir_oe).

## Consequences

Pad control changes take effect asynchronously to clk.

## Source

src/chip_core.sv (gen_iob, iob_*, bidir_ie/pd/pu/sl/cs); src/io/io_cell.sv
