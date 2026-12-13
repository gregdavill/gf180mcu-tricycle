# 0081. SPI testbench slave model

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

Modes 0-3 are run at DIV 0, 1 and 4 against a slave model that sees the pins through the I/O cell flops (one clk out, one clk in) and answers with a clock-to-output delay (TV), giving full-duplex data both ways. A DATA write during a transfer is dropped; DONE is write 1 to clear.

## Decision

The pad and flop delays are modelled so that the master's sample point is checked against a real-looking slave.

## Consequences

Changing the I/O cell flop depth changes the achievable SCK rate and the model.

## Source

tb/spi_tb.sv (slave model, pad delays)
