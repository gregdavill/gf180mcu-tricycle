# 0082. Timer testbench expected values

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

PWM with TOP 9, CMP 3 gives a period of 10 ticks of 16 clks and a high time of 3 ticks. Prescaler 2 with TOP 4, CMP 1 on channel 1 gives 5 * 16 * 3 = 240 clks per period. Capture: channel 3 counts down from 999 with a rising edge on input 2 about 800 clks (50 ticks) after start. TIME advances by 1 per clk and a read returns the value at its strobe, so two reads a known number of clks apart differ by that many.

## Decision

Expected values are derived from the bit-serial timer's 16 clk tick.

## Consequences

A change of the tick length changes all these expected numbers.

## Source

tb/timer_tb.sv (PWM, prescaler, capture, TIME checks)
