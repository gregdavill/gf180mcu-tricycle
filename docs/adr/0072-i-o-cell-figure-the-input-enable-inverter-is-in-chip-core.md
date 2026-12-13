# 0072. I/O cell figure: the input-enable inverter is in chip_core

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The drawing shows a NOT gate from pad_oe to the pad input enable. The inverter is not part of io_cell.

## Decision

In chip_core, IE = ~pad_oe (bidir_ie is derived from bidir_oe there).

## Consequences

Moving the inversion into io_cell requires redrawing the figure.

## Source

docs/tools/figs/io_cell.py (inverter drawn after the u_oe flop)
