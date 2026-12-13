# 0077. GPIO testbench input timing

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

One pin's input is changed for one clock at the falling edge, as the io_cell flop would. PEND follows one clock later. IRQ_CFG is at offset + 4 * {line, inv, mode}.

## Decision

Pin stimulus changes at the falling clock edge so the design samples a clean value at the rising edge.

## Consequences

Driving inputs on the rising edge changes which clock sees a one-clock pulse.

## Source

tb/gpio_tb.sv (pin drive task)
