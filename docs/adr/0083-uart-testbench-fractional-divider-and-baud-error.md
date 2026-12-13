# 0083. UART testbench fractional divider and baud error

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

The divider 0x149 gives 20.5625 clks per bit, so a 10-bit frame is 205.6 clks. The TX test measures the average bit length over 16 frames back to back, edge to edge. The RX pin model is driven at 2 % fast.

## Decision

A fractional divider is checked on average, not per bit.

## Consequences

Per-bit length checks would fail by design.

## Source

tb/uart_tb.sv (divider constant, frame checks, RX pin model)
