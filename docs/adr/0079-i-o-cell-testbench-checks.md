# 0079. I/O cell testbench checks

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

The test compares io_cell (DDR and SDR variants) with the standard cell Verilog models using random output data, enable and pad input. Pad transitions on the DDR output are counted while o_fall == o_rise; the count must equal the number of data changes, so no extra toggles. In the second half of the run the DDR cell is used at single data rate; inputs are counted only after they have been SDR for a full cycle.

## Decision

The no-extra-toggle check guards the DDR output glitch-free property; the second half checks the SDR use of the DDR cell.

## Consequences

Removing the XOR/feedback structure of the DDR output would fail the toggle count.

## Source

tb/io_cell_tb.sv (DDR toggle counter, SDR phase)
