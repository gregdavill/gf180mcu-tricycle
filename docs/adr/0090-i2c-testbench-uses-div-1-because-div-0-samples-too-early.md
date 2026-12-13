# 0090. I2C testbench uses DIV = 1 because DIV = 0 samples too early

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

DIV = 1 makes a quarter bit 2 clks. It is the least that works: with DIV = 0 the master sees an old SCL high level in quarter 1, because the loop through the pads (output enable flop, input flop) is 4 clks, and samples too early.

## Decision

Use DIV = 1 in the figures.

## Consequences

The pad loop length bounds the usable I2C divider; the testbench shows the limit.

## Source

docs/wave/i2c_tb.sv (DIV), docs/wave/gen_i2c.py
